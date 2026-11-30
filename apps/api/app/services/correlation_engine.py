from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Commit, Deployment, ErrorEvent, PullRequest
from app.schemas import CandidateCause, ScoreBreakdown


def _ensure_tz(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


async def correlate_error(
    db: AsyncSession,
    error: ErrorEvent,
    lookback_hours: int = 72,
    top_k: int = 5,
    weights: tuple[float, float, float, float] = (0.20, 0.40, 0.25, 0.15),
    preloaded_prs: list[PullRequest] | None = None,
    preloaded_deployments: list[Deployment] | None = None,
) -> list[dict[str, Any]]:
    """
    Deterministic Reactive Root-Cause Correlation Engine:
      S(c, e) = w_t * T(c, e) + w_f * F(c, e) + w_d * D(c, e) + w_r * M(c, e)
    Temporal proximity creates a query-time candidate edge only (no hardcoded causal FKs).
    """
    w_t, w_f, w_d, w_r = weights
    err_time = _ensure_tz(error.last_seen)
    window_start = err_time - timedelta(hours=lookback_hours)

    if preloaded_prs is not None:
        prs = [
            p for p in preloaded_prs
            if window_start <= _ensure_tz(p.pr_opened_at) <= err_time + timedelta(minutes=5)
        ]
    else:
        stmt = (
            select(PullRequest)
            .options(
                selectinload(PullRequest.commits).selectinload(Commit.changed_files),
                selectinload(PullRequest.dependency_diffs),
            )
            .where(PullRequest.pr_opened_at >= window_start)
            .where(PullRequest.pr_opened_at <= err_time + timedelta(minutes=5))
        )
        prs = (await db.execute(stmt)).scalars().all()

    if preloaded_deployments is not None:
        deployments = [d for d in preloaded_deployments if _ensure_tz(d.deployed_at) <= err_time + timedelta(minutes=5)]
    else:
        dep_stmt = select(Deployment).where(Deployment.deployed_at <= err_time + timedelta(minutes=5)).order_by(Deployment.deployed_at.desc())
        deployments = (await db.execute(dep_stmt)).scalars().all()

    target_deployment: Deployment | None = None
    if error.release_id:
        target_deployment = next((d for d in deployments if d.release_id == error.release_id), None)
    if target_deployment is None and deployments:
        target_deployment = deployments[0]

    frames = error.parsed_frames or []
    frame_files = {f.get("file", "").lower() for f in frames if f.get("file")}
    frame_symbols = {f.get("symbol", "").lower() for f in frames if f.get("symbol") and f.get("symbol") != "<anonymous>"}
    err_text = f"{error.error_type} {error.message} {error.stack_trace}".lower()

    candidates: list[dict[str, Any]] = []
    for pr in prs:
        pr_time = _ensure_tz(pr.merged_at or pr.ci_completed_at or pr.pr_opened_at)
        delta_hours = max(0.0, (err_time - pr_time).total_seconds() / 3600.0)
        # T(c, e): exponential temporal decay (half-life ~ 18h)
        t_score = round(math.exp(-0.0385 * delta_hours), 4)

        # F(c, e): stack-trace file & symbol AST overlap
        matched_files: list[str] = []
        matched_commits: list[str] = []
        file_hits = 0.0
        symbol_hits = 0.0
        for commit in pr.commits:
            commit_matched = False
            for cf in commit.changed_files:
                cf_path = cf.file_path.lower()
                file_match = any(ff.endswith(cf_path) or cf_path.endswith(ff) for ff in frame_files) or (cf_path in err_text)
                sym_match = any(sym.lower() in frame_symbols or sym.lower() in err_text for sym in (cf.symbol_names or []))
                if file_match:
                    file_hits += 1.0
                    matched_files.append(cf.file_path)
                    commit_matched = True
                if sym_match:
                    symbol_hits += 1.0
                    if cf.file_path not in matched_files:
                        matched_files.append(cf.file_path)
                    commit_matched = True
            if commit_matched or (commit.sha and len(matched_commits) == 0 and pr.commits):
                if commit_matched:
                    matched_commits.append(commit.sha)

        if not matched_commits and pr.commits:
            matched_commits = [c.sha for c in pr.commits[:2]]

        f_score = round(min(1.0, 0.65 * min(1.0, file_hits) + 0.35 * min(1.0, symbol_hits)), 4)

        # D(c, e): dependency package overlap
        matched_deps: list[dict[str, str]] = []
        d_raw = 0.0
        for dep in pr.dependency_diffs:
            pkg_lower = dep.package.lower()
            if pkg_lower in err_text:
                bump_boost = 1.0 if dep.semver_bump_type in {"minor", "patch"} else 0.9
                d_raw = max(d_raw, bump_boost)
                matched_deps.append({
                    "package": dep.package,
                    "old_version": dep.old_version,
                    "new_version": dep.new_version,
                    "semver_bump_type": dep.semver_bump_type,
                    "manifest": dep.manifest,
                    "release_note_excerpt": dep.release_note_excerpt,
                })
        d_score = round(min(1.0, d_raw), 4)

        # M(c, e): deployment release membership
        m_score = 0.0
        dep_release_id: str | None = None
        if target_deployment and pr.id in (target_deployment.included_pr_ids or []):
            m_score = 1.0
            dep_release_id = target_deployment.release_id

        composite = round(w_t * t_score + w_f * f_score + w_d * d_score + w_r * m_score, 4)

        # Collect raw diffs for grounded LLM context
        raw_patches = [
            f"{cf.file_path}:\n{cf.patch[:500]}"
            for c in pr.commits
            for cf in c.changed_files
            if cf.patch
        ]

        candidates.append({
            "pr_id": pr.id,
            "pr_number": pr.pr_number,
            "pr_title": pr.title,
            "author": pr.author,
            "composite_score": composite,
            "breakdown": ScoreBreakdown(T=t_score, F=f_score, D=d_score, M=m_score),
            "matched_commits": matched_commits,
            "matched_files": list(dict.fromkeys(matched_files)),
            "matched_dependencies": matched_deps,
            "deployment_release_id": dep_release_id,
            "raw_patches": raw_patches[:4],
        })

    candidates.sort(key=lambda c: c["composite_score"], reverse=True)
    top = candidates[:top_k]
    for idx, item in enumerate(top, start=1):
        item["rank"] = idx
    return top


def to_candidate_models(raw_candidates: list[dict[str, Any]]) -> list[CandidateCause]:
    return [
        CandidateCause(
            rank=c["rank"],
            pr_id=c["pr_id"],
            pr_number=c["pr_number"],
            pr_title=c["pr_title"],
            author=c["author"],
            composite_score=c["composite_score"],
            breakdown=c["breakdown"],
            matched_commits=c["matched_commits"],
            matched_files=c["matched_files"],
            matched_dependencies=c["matched_dependencies"],
            deployment_release_id=c["deployment_release_id"],
        )
        for c in raw_candidates
    ]
