from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models import ChangedFile, Commit, DependencyDiff, Deployment, ErrorEvent, PullRequest, Repository
from app.services.manifest_parser import parse_dependency_diffs_from_patch
from app.services.risk_engine import score_pr_features
from app.services.stack_parser import compute_error_signature, parse_stack_trace

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def _verify_github_signature(body: bytes, signature: str | None) -> None:
    if not settings.github_webhook_secret:
        return
    if not signature or not signature.startswith("sha256="):
        raise HTTPException(status_code=401, detail="Missing or invalid X-Hub-Signature-256")
    expected = "sha256=" + hmac.new(
        settings.github_webhook_secret.encode("utf-8"),
        body,
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=401, detail="HMAC-SHA256 signature verification failed")


@router.post("/github")
async def github_webhook(
    request: Request,
    x_github_event: str = Header(default="pull_request"),
    x_hub_signature_256: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    raw_body = await request.body()
    _verify_github_signature(raw_body, x_hub_signature_256)
    payload = json.loads(raw_body.decode("utf-8"))

    repo_name = payload.get("repository", {}).get("full_name", "traceloop-org/target-demo-service")
    repo = (await db.execute(select(Repository).where(Repository.full_name == repo_name))).scalars().first()
    if not repo:
        repo = Repository(full_name=repo_name)
        db.add(repo)
        await db.flush()

    if x_github_event == "pull_request":
        pr_data = payload.get("pull_request", {})
        pr_num = int(pr_data.get("number", payload.get("number", 0)))
        pr = (await db.execute(select(PullRequest).where(PullRequest.repo_id == repo.id, PullRequest.pr_number == pr_num))).scalars().first()
        files = payload.get("files", [])
        la = sum(int(f.get("additions", 0)) for f in files) or int(pr_data.get("additions", 10))
        ld = sum(int(f.get("deletions", 0)) for f in files) or int(pr_data.get("deletions", 2))

        dep_diffs: list[dict[str, Any]] = []
        for f in files:
            dep_diffs.extend(parse_dependency_diffs_from_patch(f.get("filename", ""), f.get("patch", "")))

        snap = {
            "la": la,
            "ld": ld,
            "lt": la + ld + 20,
            "nd": max(1, len({f.get("filename", "").split("/")[0] for f in files})),
            "nf": max(1, len(files)),
            "entropy": 1.1,
            "structural_complexity": 2.4,
            "nuc": 3,
            "exp": 24.0,
            "rexp": 10.0,
            "dep_count": len(dep_diffs),
            "major_bumps": sum(1 for d in dep_diffs if d["semver_bump_type"] == "major"),
            "minor_bumps": sum(1 for d in dep_diffs if d["semver_bump_type"] == "minor"),
            "patch_bumps": sum(1 for d in dep_diffs if d["semver_bump_type"] == "patch"),
            "has_lockfile_change": 1 if dep_diffs else 0,
            "non_semver_risk_score": 0.78 if any(d["semver_bump_type"] in {"minor", "patch"} for d in dep_diffs) else 0.0,
            "has_coverage": 0,
            "coverage_delta": None,
            "has_review_meta": 1,
            "reviewer_count": 1,
            "ci_failed": 0,
        }
        risk = score_pr_features(snap)

        if not pr:
            pr = PullRequest(
                repo_id=repo.id,
                pr_number=pr_num,
                title=pr_data.get("title", f"PR #{pr_num}"),
                author=pr_data.get("user", {}).get("login", "unknown"),
                branch=pr_data.get("head", {}).get("ref", "feat/unknown"),
                status="merged" if pr_data.get("merged") else pr_data.get("state", "open"),
                feature_snapshot=snap,
                risk_score=risk["risk_score"],
                risk_tier=risk["risk_tier"],
                feature_contributions=risk["feature_contributions"],
                model_version=risk["model_version"],
            )
            db.add(pr)
            await db.flush()
        else:
            pr.status = "merged" if pr_data.get("merged") else pr_data.get("state", pr.status)

        head_sha = pr_data.get("head", {}).get("sha", f"sha_{pr_num}")
        existing_commit = (await db.execute(select(Commit).where(Commit.sha == head_sha))).scalars().first()
        if not existing_commit:
            commit = Commit(pr_id=pr.id, sha=head_sha, author=pr.author, message=pr.title)
            db.add(commit)
            await db.flush()
            for f in files:
                db.add(
                    ChangedFile(
                        commit_id=commit.id,
                        file_path=f.get("filename", "unknown"),
                        la=int(f.get("additions", 0)),
                        ld=int(f.get("deletions", 0)),
                        patch=f.get("patch", ""),
                        symbol_names=[],
                    )
                )
        for d in dep_diffs:
            db.add(DependencyDiff(pr_id=pr.id, **d))

        await db.commit()
        return {"event": "pull_request", "pr_id": pr.id, "risk_score": pr.risk_score, "risk_tier": pr.risk_tier}

    if x_github_event == "push":
        commits_data = payload.get("commits", [])
        pr_obj = (await db.execute(select(PullRequest).where(PullRequest.repo_id == repo.id).order_by(PullRequest.id.desc()))).scalars().first()
        if pr_obj:
            for c in commits_data:
                sha = c.get("id", "")
                if not sha:
                    continue
                exists = (await db.execute(select(Commit).where(Commit.sha == sha))).scalars().first()
                if not exists:
                    db.add(Commit(pr_id=pr_obj.id, sha=sha, author=c.get("author", {}).get("name", "unknown"), message=c.get("message", "")))
            await db.commit()
        return {"event": "push", "commits_ingested": len(commits_data)}

    if x_github_event == "deployment_status":
        dep_info = payload.get("deployment", {})
        rel_id = str(dep_info.get("sha") or f"rel-{int(datetime.now(timezone.utc).timestamp())}")
        recent_prs = (await db.execute(select(PullRequest.id).where(PullRequest.repo_id == repo.id).order_by(PullRequest.id.desc()).limit(5))).scalars().all()
        dep = Deployment(
            release_id=rel_id,
            service=repo_name.split("/")[-1],
            environment=dep_info.get("environment", "production"),
            included_pr_ids=list(recent_prs),
        )
        db.add(dep)
        await db.commit()
        return {"event": "deployment_status", "release_id": rel_id}

    return {"event": x_github_event, "status": "ignored"}


@router.post("/sentry")
async def sentry_webhook(payload: dict[str, Any], db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    event = payload.get("event", payload)
    exc_values = event.get("exception", {}).get("values", [{}])
    first_exc = exc_values[0] if exc_values else {}
    err_type = first_exc.get("type", "SentryError")
    message = first_exc.get("value", event.get("title", "Unknown Sentry error"))
    frames_raw = first_exc.get("stacktrace", {}).get("frames", [])
    stack_trace = "\n".join(f"    at {fr.get('function', '<anon>')} ({fr.get('filename', 'unknown')}:{fr.get('lineno', 1)}:1)" for fr in frames_raw)
    frames = parse_stack_trace(stack_trace)
    sig = compute_error_signature(err_type, message, frames)

    existing = (await db.execute(select(ErrorEvent).where(ErrorEvent.normalized_signature == sig))).scalars().first()
    if existing:
        existing.occurrence_count += 1
        existing.spike_detected = existing.occurrence_count >= 5
        existing.last_seen = datetime.now(timezone.utc)
        err = existing
    else:
        err = ErrorEvent(
            normalized_signature=sig,
            error_type=err_type,
            message=message,
            service=event.get("project", "target-demo-service"),
            environment=event.get("environment", "production"),
            release_id=event.get("release"),
            stack_trace=stack_trace,
            parsed_frames=frames,
            occurrence_count=1,
            spike_detected=False,
        )
        db.add(err)
    await db.commit()
    await db.refresh(err)
    return {"error_id": err.id, "normalized_signature": sig, "occurrence_count": err.occurrence_count}
