from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models import Commit, Deployment, ErrorEvent, IncidentFeedback, PullRequest
from app.schemas import (
    CorrelationResponse,
    ErrorIngestRequest,
    ErrorIngestResponse,
    FeedbackRequest,
    PRRiskAnalysisResponse,
)
from app.services.correlation_engine import correlate_error, to_candidate_models
from app.services.eval_runner import run_benchmark_evaluation
from app.services.llm_explainer import synthesize_root_cause
from app.services.risk_engine import build_github_bot_markdown, score_pr_features
from app.services.stack_parser import compute_error_signature, parse_stack_trace

router = APIRouter(prefix="/v1", tags=["traceloop"])


@router.post("/errors", response_model=ErrorIngestResponse)
async def ingest_error(payload: ErrorIngestRequest, db: AsyncSession = Depends(get_db)) -> ErrorIngestResponse:
    frames = parse_stack_trace(payload.stack_trace)
    sig = compute_error_signature(payload.error_type, payload.message, frames)
    now = payload.timestamp or datetime.now(timezone.utc)

    existing = (await db.execute(select(ErrorEvent).where(ErrorEvent.normalized_signature == sig))).scalars().first()
    if existing:
        existing.occurrence_count += 1
        existing.last_seen = now
        existing.spike_detected = existing.occurrence_count >= 5
        err = existing
    else:
        err = ErrorEvent(
            normalized_signature=sig,
            error_type=payload.error_type,
            message=payload.message,
            service=payload.service,
            environment=payload.environment,
            release_id=payload.release_id,
            stack_trace=payload.stack_trace,
            parsed_frames=frames,
            occurrence_count=1,
            spike_detected=False,
            first_seen=now,
            last_seen=now,
        )
        db.add(err)

    await db.commit()
    await db.refresh(err)
    return ErrorIngestResponse(
        error_id=err.id,
        normalized_signature=err.normalized_signature,
        occurrence_count=err.occurrence_count,
        spike_detected=err.spike_detected,
    )


@router.get("/errors")
async def list_errors(db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(ErrorEvent).options(selectinload(ErrorEvent.feedback_entries)).order_by(ErrorEvent.last_seen.desc())
        )
    ).scalars().all()
    return [
        {
            "id": e.id,
            "normalized_signature": e.normalized_signature,
            "error_type": e.error_type,
            "message": e.message,
            "service": e.service,
            "environment": e.environment,
            "release_id": e.release_id,
            "stack_trace": e.stack_trace,
            "parsed_frames": e.parsed_frames,
            "occurrence_count": e.occurrence_count,
            "spike_detected": e.spike_detected,
            "first_seen": e.first_seen.isoformat(),
            "last_seen": e.last_seen.isoformat(),
            "feedback": [
                {"id": f.id, "pr_id": f.pr_id, "verdict": f.verdict, "notes": f.notes, "reviewer": f.reviewer}
                for f in e.feedback_entries
            ],
        }
        for e in rows
    ]


@router.post("/errors/{error_id}/feedback")
async def submit_feedback(error_id: int, req: FeedbackRequest, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    err = await db.get(ErrorEvent, error_id)
    if not err:
        raise HTTPException(status_code=404, detail="ErrorEvent not found")
    fb = IncidentFeedback(error_id=error_id, pr_id=req.pr_id, verdict=req.verdict, notes=req.notes, reviewer=req.reviewer)
    db.add(fb)
    await db.commit()
    await db.refresh(fb)
    return {"id": fb.id, "error_id": error_id, "pr_id": req.pr_id, "verdict": fb.verdict}


@router.get("/pull-requests")
async def list_pull_requests(db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    prs = (
        await db.execute(
            select(PullRequest)
            .options(
                selectinload(PullRequest.commits).selectinload(Commit.changed_files),
                selectinload(PullRequest.dependency_diffs),
                selectinload(PullRequest.ci_runs),
            )
            .order_by(PullRequest.pr_number.desc())
        )
    ).scalars().all()
    return [
        {
            "id": p.id,
            "pr_number": p.pr_number,
            "title": p.title,
            "author": p.author,
            "branch": p.branch,
            "status": p.status,
            "pr_opened_at": p.pr_opened_at.isoformat(),
            "risk_score": p.risk_score,
            "risk_tier": p.risk_tier,
            "model_version": p.model_version,
            "feature_snapshot": p.feature_snapshot,
            "feature_contributions": p.feature_contributions,
            "commits": [
                {
                    "sha": c.sha,
                    "message": c.message,
                    "files": [{"file_path": cf.file_path, "la": cf.la, "ld": cf.ld, "patch": cf.patch} for cf in c.changed_files],
                }
                for c in p.commits
            ],
            "dependency_diffs": [
                {
                    "package": d.package,
                    "old_version": d.old_version,
                    "new_version": d.new_version,
                    "semver_bump_type": d.semver_bump_type,
                    "manifest": d.manifest,
                    "release_note_excerpt": d.release_note_excerpt,
                }
                for d in p.dependency_diffs
            ],
            "ci_status": p.ci_runs[0].status if p.ci_runs else "unknown",
            "github_bot_markdown": build_github_bot_markdown(
                p.pr_number,
                p.title,
                p.risk_score or 0.0,
                p.risk_tier or "LOW",
                p.model_version or "unknown",
                p.feature_contributions or [],
            ),
        }
        for p in prs
    ]


@router.post("/analyze/pr/{pr_id}", response_model=PRRiskAnalysisResponse)
async def analyze_pr(pr_id: int, db: AsyncSession = Depends(get_db)) -> PRRiskAnalysisResponse:
    pr = await db.get(PullRequest, pr_id)
    if not pr:
        raise HTTPException(status_code=404, detail="PullRequest not found")

    res = score_pr_features(pr.feature_snapshot or {})
    pr.risk_score = res["risk_score"]
    pr.risk_tier = res["risk_tier"]
    pr.feature_contributions = res["feature_contributions"]
    pr.model_version = res["model_version"]
    await db.commit()

    md = build_github_bot_markdown(
        pr.pr_number,
        pr.title,
        res["risk_score"],
        res["risk_tier"],
        res["model_version"],
        res["feature_contributions"],
    )
    return PRRiskAnalysisResponse(
        pr_id=pr.id,
        pr_number=pr.pr_number,
        risk_score=res["risk_score"],
        risk_tier=res["risk_tier"],
        model_version=res["model_version"],
        shadow_score=res["shadow_score"],
        feature_contributions=res["feature_contributions"],
        github_bot_markdown=md,
    )


@router.post("/correlate/error/{error_id}", response_model=CorrelationResponse)
async def correlate_error_endpoint(
    error_id: int,
    lookback_hours: int = Query(default=72, ge=1, le=720),
    top_k: int = Query(default=5, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
) -> CorrelationResponse:
    err = await db.get(ErrorEvent, error_id)
    if not err:
        raise HTTPException(status_code=404, detail="ErrorEvent not found")

    raw_candidates = await correlate_error(db, err, lookback_hours=lookback_hours, top_k=top_k)
    synthesis = await synthesize_root_cause(err, raw_candidates)
    return CorrelationResponse(
        error_id=err.id,
        normalized_signature=err.normalized_signature,
        lookback_hours=lookback_hours,
        candidates=to_candidate_models(raw_candidates),
        llm_synthesis=synthesis,
    )


@router.post("/eval/run")
async def run_eval_endpoint(live_http: bool = Query(default=True), db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await run_benchmark_evaluation(db, live_http=live_http)


@router.get("/graph")
async def get_change_graph(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Build React Flow nodes and edges for PR -> Commits -> Dependency Diffs -> CI Run -> Deployment -> Error."""
    prs = (
        await db.execute(
            select(PullRequest)
            .options(
                selectinload(PullRequest.commits).selectinload(Commit.changed_files),
                selectinload(PullRequest.dependency_diffs),
                selectinload(PullRequest.ci_runs),
            )
            .order_by(PullRequest.pr_number.desc())
            .limit(8)
        )
    ).scalars().all()
    deployments = (await db.execute(select(Deployment).order_by(Deployment.deployed_at.desc()).limit(2))).scalars().all()
    errors = (await db.execute(select(ErrorEvent).order_by(ErrorEvent.last_seen.desc()).limit(4))).scalars().all()

    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []

    for idx, pr in enumerate(prs):
        y = idx * 140
        pr_nid = f"pr-{pr.id}"
        nodes.append({
            "id": pr_nid,
            "type": "changeNode",
            "position": {"x": 40, "y": y},
            "data": {
                "kind": "pr",
                "label": f"PR #{pr.pr_number}",
                "subtitle": pr.title[:46],
                "risk_score": pr.risk_score,
                "risk_tier": pr.risk_tier,
                "details": {
                    "pr_number": pr.pr_number,
                    "title": pr.title,
                    "author": pr.author,
                    "branch": pr.branch,
                    "risk_score": pr.risk_score,
                    "risk_tier": pr.risk_tier,
                    "feature_contributions": pr.feature_contributions,
                },
            },
        })

        if pr.commits:
            c = pr.commits[0]
            c_nid = f"commit-{c.id}"
            nodes.append({
                "id": c_nid,
                "type": "changeNode",
                "position": {"x": 320, "y": y},
                "data": {
                    "kind": "commit",
                    "label": c.sha[:10],
                    "subtitle": f"{len(c.changed_files)} file(s)",
                    "details": {
                        "sha": c.sha,
                        "author": c.author,
                        "message": c.message,
                        "files": [{"file_path": cf.file_path, "la": cf.la, "ld": cf.ld, "patch": cf.patch} for cf in c.changed_files],
                    },
                },
            })
            edges.append({"id": f"e-{pr_nid}-{c_nid}", "source": pr_nid, "target": c_nid})

            if pr.dependency_diffs:
                d = pr.dependency_diffs[0]
                d_nid = f"dep-{d.id}"
                nodes.append({
                    "id": d_nid,
                    "type": "changeNode",
                    "position": {"x": 580, "y": y - 35},
                    "data": {
                        "kind": "dependency",
                        "label": f"{d.package}@{d.new_version}",
                        "subtitle": f"{d.semver_bump_type} bump",
                        "details": {
                            "package": d.package,
                            "old_version": d.old_version,
                            "new_version": d.new_version,
                            "semver_bump_type": d.semver_bump_type,
                            "manifest": d.manifest,
                            "release_note_excerpt": d.release_note_excerpt,
                        },
                    },
                })
                edges.append({"id": f"e-{c_nid}-{d_nid}", "source": c_nid, "target": d_nid})

            if pr.ci_runs:
                ci = pr.ci_runs[0]
                ci_nid = f"ci-{ci.id}"
                nodes.append({
                    "id": ci_nid,
                    "type": "changeNode",
                    "position": {"x": 580, "y": y + 35},
                    "data": {
                        "kind": "ci",
                        "label": f"CI: {ci.status.upper()}",
                        "subtitle": ci.test_summary,
                        "status": ci.status,
                        "details": {
                            "status": ci.status,
                            "test_summary": ci.test_summary,
                            "coverage_delta": ci.coverage_delta,
                        },
                    },
                })
                edges.append({"id": f"e-{c_nid}-{ci_nid}", "source": c_nid, "target": ci_nid})

    if deployments:
        dep = deployments[0]
        dep_nid = f"deploy-{dep.id}"
        nodes.append({
            "id": dep_nid,
            "type": "changeNode",
            "position": {"x": 860, "y": 240},
            "data": {
                "kind": "deployment",
                "label": dep.release_id,
                "subtitle": f"{dep.environment} ({len(dep.included_pr_ids or [])} PRs)",
                "details": {
                    "release_id": dep.release_id,
                    "environment": dep.environment,
                    "deployed_at": dep.deployed_at.isoformat(),
                    "included_pr_ids": dep.included_pr_ids,
                },
            },
        })
        for pr in prs:
            if pr.ci_runs:
                edges.append({"id": f"e-ci-{pr.ci_runs[0].id}-{dep_nid}", "source": f"ci-{pr.ci_runs[0].id}", "target": dep_nid})

        for e_idx, err in enumerate(errors):
            err_nid = f"err-{err.id}"
            nodes.append({
                "id": err_nid,
                "type": "changeNode",
                "position": {"x": 1150, "y": 80 + e_idx * 150},
                "data": {
                    "kind": "error",
                    "label": err.error_type,
                    "subtitle": f"{err.occurrence_count} events · {err.normalized_signature[:12]}",
                    "details": {
                        "error_id": err.id,
                        "normalized_signature": err.normalized_signature,
                        "message": err.message,
                        "stack_trace": err.stack_trace,
                        "occurrence_count": err.occurrence_count,
                    },
                },
            })
            edges.append({"id": f"e-{dep_nid}-{err_nid}", "source": dep_nid, "target": err_nid, "animated": True})

    return {"nodes": nodes, "edges": edges}
