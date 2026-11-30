from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models import Commit, Deployment, ErrorEvent, PullRequest
from app.services.correlation_engine import correlate_error
from app.services.stack_parser import compute_error_signature, parse_stack_trace


async def run_benchmark_evaluation(db: AsyncSession, live_http: bool = True) -> dict[str, Any]:
    """
    Execute the 15 scripted synthetic fault-injection scenarios against the target demo service
    (with graceful local replay fallback if demo-service is not running) and compute:
    - Precision@1, Precision@3, MRR (Mean Reciprocal Rank)
    - Feature-ablation table comparing TraceLoop Full vs. No-Dependency, Recency-Only, and Change-Size-Only.
    """
    scenarios_path = Path(settings.scenarios_path)
    scenarios = json.loads(scenarios_path.read_text())

    prs = (
        await db.execute(
            select(PullRequest).options(
                selectinload(PullRequest.commits).selectinload(Commit.changed_files),
                selectinload(PullRequest.dependency_diffs),
            )
        )
    ).scalars().all()
    deployments = (await db.execute(select(Deployment).order_by(Deployment.deployed_at.desc()))).scalars().all()
    pr_by_number = {p.pr_number: p for p in prs}

    configs = [
        {"name": "TraceLoop Full (T + F + D + M)", "weights": (0.20, 0.40, 0.25, 0.15)},
        {"name": "Ablation: No Dependency (T + F + M)", "weights": (0.25, 0.55, 0.00, 0.20)},
        {"name": "Baseline: Recency-Only (T only)", "weights": (1.00, 0.00, 0.00, 0.00)},
        {"name": "Baseline: Change-Size-Only (la + ld)", "weights": None},
    ]

    scenario_results: list[dict[str, Any]] = []
    errors_by_scen: dict[str, ErrorEvent] = {}

    async with httpx.AsyncClient(timeout=3.0) as client:
        for scen in scenarios:
            stack = ""
            msg = scen["error_signature"]
            ingested_err_id: int | None = None
            if live_http:
                try:
                    resp = await client.post(f"{settings.demo_service_url}{scen['error_endpoint']}")
                    data = resp.json()
                    stack = data.get("stack_trace", "")
                    msg = data.get("message", msg)
                    ingested_err_id = data.get("traceloop_ingestion", {}).get("error_id")
                except Exception:
                    pass

            if ingested_err_id is not None:
                err_obj = await db.get(ErrorEvent, ingested_err_id)
                if err_obj is not None:
                    errors_by_scen[scen["scenario_id"]] = err_obj
                    continue

            if not stack:
                stack = (
                    f"{msg}\n"
                    f"    at {scen['stack_frame_symbol']} (/app/{scen['stack_frame_file']}:24:11)\n"
                    f"    at Router.dispatch (/app/src/server.ts:88:5)"
                )

            frames = parse_stack_trace(stack)
            err_type = msg.split(":")[0] if ":" in msg else "Error"
            sig = compute_error_signature(err_type, msg, frames)

            existing_err = (await db.execute(select(ErrorEvent).where(ErrorEvent.normalized_signature == sig))).scalars().first()
            if existing_err:
                existing_err.occurrence_count += 1
                existing_err.last_seen = datetime.now(timezone.utc)
                err_obj = existing_err
            else:
                err_obj = ErrorEvent(
                    normalized_signature=sig,
                    error_type=err_type,
                    message=msg,
                    service=scen["service"],
                    environment="production",
                    release_id="rel-2026.11.30-rc1",
                    stack_trace=stack,
                    parsed_frames=frames,
                    occurrence_count=1,
                    spike_detected=False,
                )
                db.add(err_obj)
                await db.flush()
            errors_by_scen[scen["scenario_id"]] = err_obj

    await db.commit()

    ablation_table: list[dict[str, Any]] = []
    for cfg in configs:
        p1_hits = 0
        p3_hits = 0
        rr_sum = 0.0

        for scen in scenarios:
            gt_pr = pr_by_number.get(scen["pr_number"])
            if not gt_pr:
                continue
            err_obj = errors_by_scen[scen["scenario_id"]]

            if cfg["weights"] is not None:
                cands = await correlate_error(
                    db,
                    err_obj,
                    lookback_hours=72,
                    top_k=10,
                    weights=cfg["weights"],
                    preloaded_prs=list(prs),
                    preloaded_deployments=list(deployments),
                )
                ranked_pr_ids = [c["pr_id"] for c in cands]
            else:
                # Change-size-only baseline: rank by (la + ld) descending
                sorted_prs = sorted(
                    prs,
                    key=lambda p: (p.feature_snapshot.get("la", 0) + p.feature_snapshot.get("ld", 0)),
                    reverse=True,
                )
                ranked_pr_ids = [p.id for p in sorted_prs[:10]]

            rank = ranked_pr_ids.index(gt_pr.id) + 1 if gt_pr.id in ranked_pr_ids else None
            if rank == 1:
                p1_hits += 1
            if rank is not None and rank <= 3:
                p3_hits += 1
            if rank is not None:
                rr_sum += 1.0 / rank

            if cfg["name"].startswith("TraceLoop Full"):
                scenario_results.append({
                    "scenario_id": scen["scenario_id"],
                    "title": scen["title"],
                    "category": scen["category"],
                    "ground_truth_pr_number": scen["pr_number"],
                    "predicted_rank": rank,
                    "top_predicted_pr_number": cands[0]["pr_number"] if cands else None,
                    "top_score": cands[0]["composite_score"] if cands else 0.0,
                    "hit_at_1": rank == 1,
                })

        total = max(len(scenarios), 1)
        ablation_table.append({
            "variant": cfg["name"],
            "precision_at_1": round(p1_hits / total, 4),
            "precision_at_3": round(p3_hits / total, 4),
            "mrr": round(rr_sum / total, 4),
            "scenarios_evaluated": len(scenarios),
        })

    return {
        "summary": ablation_table[0],
        "ablation_table": ablation_table,
        "scenarios": scenario_results,
    }
