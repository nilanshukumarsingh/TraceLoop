from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import (
    CIRun,
    ChangedFile,
    Commit,
    DependencyDiff,
    Deployment,
    ErrorEvent,
    PullRequest,
    Repository,
)
from app.services.risk_engine import score_pr_features
from app.services.stack_parser import compute_error_signature, parse_stack_trace


async def seed_demo_data(db: AsyncSession) -> dict[str, int]:
    existing = (await db.execute(select(Repository))).scalars().first()
    if existing:
        return {"status": "already_seeded"}

    repo = Repository(
        full_name="traceloop-org/target-demo-service",
        default_branch="main",
        language="TypeScript",
    )
    db.add(repo)
    await db.flush()

    scenarios_file = Path(settings.scenarios_path)
    scenarios = json.loads(scenarios_file.read_text()) if scenarios_file.exists() else []

    now = datetime.now(timezone.utc)
    pr_ids_for_release: list[int] = []

    # Add 5 clean/low-risk background PRs for realistic contrast
    safe_prs = [
        (96, "docs(readme): update local dev setup instructions", "alex.chen", "docs/setup", "README.md", 12, 4, 0.2),
        (97, "test(auth): add unit tests for expired JWT claims", "maya.patel", "test/jwt-expiry", "tests/auth.test.ts", 45, 2, 1.4),
        (98, "style(lint): enforce prettier formatting on pricing", "liam.okafor", "chore/lint", "src/pricing/types.ts", 8, 8, 0.0),
        (99, "ci(workflow): cache npm store in GitHub Actions", "sofia.martinez", "ci/cache", ".github/workflows/ci.yml", 6, 2, 0.0),
        (100, "feat(health): expose uptime seconds on /healthz", "alex.chen", "feat/health-uptime", "src/health.ts", 18, 3, 0.5),
    ]
    for idx, (num, title, author, branch, fpath, la, ld, cov_delta) in enumerate(safe_prs):
        opened = now - timedelta(hours=36 - idx * 2)
        ci_done = opened + timedelta(minutes=12)
        merged = opened + timedelta(minutes=25)
        snap = {
            "la": la,
            "ld": ld,
            "lt": la + ld + 20,
            "nd": 1,
            "nf": 1,
            "entropy": 0.25,
            "structural_complexity": round(math.log1p(la + 10), 4),
            "nuc": 1,
            "exp": 65.0,
            "rexp": 28.0,
            "dep_count": 0,
            "major_bumps": 0,
            "minor_bumps": 0,
            "patch_bumps": 0,
            "has_lockfile_change": 0,
            "non_semver_risk_score": 0.0,
            "has_coverage": 1,
            "coverage_delta": cov_delta,
            "has_review_meta": 1,
            "reviewer_count": 2,
            "ci_failed": 0,
        }
        risk = score_pr_features(snap)
        pr = PullRequest(
            repo_id=repo.id,
            pr_number=num,
            title=title,
            author=author,
            branch=branch,
            status="merged",
            pr_opened_at=opened,
            ci_completed_at=ci_done,
            merged_at=merged,
            feature_snapshot=snap,
            risk_score=risk["risk_score"],
            risk_tier=risk["risk_tier"],
            feature_contributions=risk["feature_contributions"],
            model_version=risk["model_version"],
        )
        db.add(pr)
        await db.flush()
        pr_ids_for_release.append(pr.id)

        commit = Commit(pr_id=pr.id, sha=f"0000safe0000{num:04d}", author=author, message=title, committed_at=opened + timedelta(minutes=4))
        db.add(commit)
        await db.flush()
        db.add(ChangedFile(commit_id=commit.id, file_path=fpath, la=la, ld=ld, patch=f"@@ -1,2 +1,2 @@\n+// {title}", symbol_names=[]))
        db.add(CIRun(pr_id=pr.id, status="passed", test_summary="142 passed, 0 failed", coverage_delta=cov_delta, completed_at=ci_done))

    # Add the 15 scenario PRs
    for idx, scen in enumerate(scenarios):
        opened = now - timedelta(hours=20 - idx)
        ci_done = opened + timedelta(minutes=14)
        merged = opened + timedelta(minutes=30)

        files = scen.get("files", [])
        deps = scen.get("dependency_diffs", [])
        la = sum(f.get("la", 0) for f in files)
        ld = sum(f.get("ld", 0) for f in files)
        major_b = sum(1 for d in deps if d.get("semver_bump_type") == "major")
        minor_b = sum(1 for d in deps if d.get("semver_bump_type") == "minor")
        patch_b = sum(1 for d in deps if d.get("semver_bump_type") == "patch")

        snap = {
            "la": la,
            "ld": ld,
            "lt": max(la + ld, 45),
            "nd": max(1, len({f["path"].split("/")[0] for f in files})),
            "nf": max(1, len(files)),
            "entropy": round(min(3.5, 0.6 + 0.4 * len(files) + 0.3 * len(deps)), 4),
            "structural_complexity": round(math.log1p((la + ld + 25) * max(1, len(files))), 4),
            "nuc": 4 + (idx % 5),
            "exp": 12.0 if idx % 3 == 0 else 28.0,
            "rexp": 4.0 if idx % 3 == 0 else 11.0,
            "dep_count": len(deps),
            "major_bumps": major_b,
            "minor_bumps": minor_b,
            "patch_bumps": patch_b,
            "has_lockfile_change": 1 if any("lock" in f["path"] or deps for f in files) else 0,
            "non_semver_risk_score": 0.84 if (minor_b + patch_b) > 0 else (0.90 if major_b > 0 else 0.0),
            "has_coverage": 1 if idx % 4 != 0 else 0,
            "coverage_delta": -1.4 if idx % 4 != 0 else None,
            "has_review_meta": 1,
            "reviewer_count": 1,
            "ci_failed": 1 if idx % 5 == 0 else 0,
        }
        risk = score_pr_features(snap)
        pr = PullRequest(
            repo_id=repo.id,
            pr_number=scen["pr_number"],
            title=scen["pr_title"],
            author=scen["author"],
            branch=scen["branch"],
            status="merged",
            pr_opened_at=opened,
            ci_completed_at=ci_done,
            merged_at=merged,
            feature_snapshot=snap,
            risk_score=risk["risk_score"],
            risk_tier=risk["risk_tier"],
            feature_contributions=risk["feature_contributions"],
            model_version=risk["model_version"],
        )
        db.add(pr)
        await db.flush()
        pr_ids_for_release.append(pr.id)

        commit = Commit(
            pr_id=pr.id,
            sha=scen["commit_sha"],
            author=scen["author"],
            message=scen["pr_title"],
            committed_at=opened + timedelta(minutes=5),
        )
        db.add(commit)
        await db.flush()

        for f in files:
            db.add(
                ChangedFile(
                    commit_id=commit.id,
                    file_path=f["path"],
                    la=f.get("la", 0),
                    ld=f.get("ld", 0),
                    patch=f.get("patch", ""),
                    symbol_names=[scen["stack_frame_symbol"]],
                )
            )
        for d in deps:
            db.add(
                DependencyDiff(
                    pr_id=pr.id,
                    package=d["package"],
                    old_version=d["old_version"],
                    new_version=d["new_version"],
                    semver_bump_type=d["semver_bump_type"],
                    manifest=d["manifest"],
                    lockfile_hash=f"lock_{scen['scenario_id'].lower()}",
                    release_note_excerpt=d.get("release_note_excerpt", ""),
                )
            )
        db.add(
            CIRun(
                pr_id=pr.id,
                status="failed" if snap["ci_failed"] else "passed",
                test_summary="140 passed, 2 failed" if snap["ci_failed"] else "142 passed, 0 failed",
                coverage_delta=snap["coverage_delta"],
                completed_at=ci_done,
            )
        )

    dep = Deployment(
        release_id="rel-2026.11.30-rc1",
        service="target-demo-service",
        environment="production",
        deployed_at=now - timedelta(minutes=45),
        included_pr_ids=pr_ids_for_release,
    )
    db.add(dep)

    # Seed 3 initial production error events (SCEN-01, SCEN-02, SCEN-04) so Incident Workbench is live immediately
    for scen in [scenarios[0], scenarios[1], scenarios[3]] if len(scenarios) >= 4 else scenarios[:3]:
        stack = (
            f"{scen['error_signature']}\n"
            f"    at {scen['stack_frame_symbol']} (/app/{scen['stack_frame_file']}:24:11)\n"
            f"    at Layer.handle (/app/src/server.ts:88:5)"
        )
        frames = parse_stack_trace(stack)
        err_type = scen["error_signature"].split(":")[0]
        sig = compute_error_signature(err_type, scen["error_signature"], frames)
        db.add(
            ErrorEvent(
                normalized_signature=sig,
                error_type=err_type,
                message=scen["error_signature"],
                service="target-demo-service",
                environment="production",
                release_id="rel-2026.11.30-rc1",
                stack_trace=stack,
                parsed_frames=frames,
                occurrence_count=42 if scen["scenario_id"] == "SCEN-01" else 19,
                spike_detected=True,
                first_seen=now - timedelta(minutes=25),
                last_seen=now - timedelta(minutes=2),
            )
        )

    await db.commit()
    return {"status": "seeded", "prs": len(pr_ids_for_release)}
