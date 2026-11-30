from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models import PullRequest
from app.schemas import PromoteModelRequest
from traceloop_ml.drift import compute_psi_report
from traceloop_ml.features import prepare_feature_matrix
from traceloop_ml.governance import ModelGovernanceRegistry

router = APIRouter(prefix="/v1/mlops", tags=["mlops"])


@router.get("/registry")
async def get_registry() -> dict[str, Any]:
    registry = ModelGovernanceRegistry(settings.ml_artifacts_dir)
    return registry.get_state()


@router.post("/promote")
async def promote_model(req: PromoteModelRequest) -> dict[str, Any]:
    registry = ModelGovernanceRegistry(settings.ml_artifacts_dir)
    try:
        return registry.promote(req.model_id, req.target_stage)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/rollback")
async def rollback_model() -> dict[str, Any]:
    registry = ModelGovernanceRegistry(settings.ml_artifacts_dir)
    try:
        return registry.rollback()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/drift")
async def get_drift_report(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    artifacts_dir = Path(settings.ml_artifacts_dir)
    baseline_path = artifacts_dir / "baseline_features.parquet"
    cached_report = artifacts_dir / "latest_psi_report.json"

    prs = (await db.execute(select(PullRequest))).scalars().all()
    if baseline_path.exists() and prs:
        baseline_df = pd.read_parquet(baseline_path)
        current_raw = pd.DataFrame([p.feature_snapshot for p in prs if p.feature_snapshot])
        if not current_raw.empty:
            current_df, _ = prepare_feature_matrix(current_raw)
            return compute_psi_report(baseline_df, current_df)

    if cached_report.exists():
        return json.loads(cached_report.read_text())

    return {
        "overall_status": "ok",
        "max_psi": 0.0,
        "alert_count": 0,
        "warning_count": 0,
        "auto_retrain_blocked": True,
        "policy": "Run packages/ml/traceloop_ml/train.py to populate baseline PSI reference.",
        "features": [],
    }
