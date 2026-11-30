"""
Population Stability Index (PSI) Drift Detection.

Monitors feature distribution shift between the frozen training baseline and recent
production PRs. Alerts on drift (PSI >= 0.1 warning, >= 0.25 critical) WITHOUT
auto-retraining on unverified incident labels.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from traceloop_ml.features import FEATURE_COLUMNS


def _psi_single(expected: np.ndarray, actual: np.ndarray, bins: int = 10) -> float:
    expected = expected[~np.isnan(expected)]
    actual = actual[~np.isnan(actual)]
    if len(expected) == 0 or len(actual) == 0:
        return 0.0

    quantiles = np.linspace(0, 100, bins + 1)
    edges = np.unique(np.percentile(expected, quantiles))
    if len(edges) < 2:
        return 0.0

    edges[0] = -np.inf
    edges[-1] = np.inf

    exp_counts, _ = np.histogram(expected, bins=edges)
    act_counts, _ = np.histogram(actual, bins=edges)

    exp_pct = np.clip(exp_counts / max(len(expected), 1), 1e-6, None)
    act_pct = np.clip(act_counts / max(len(actual), 1), 1e-6, None)

    psi = float(np.sum((act_pct - exp_pct) * np.log(act_pct / exp_pct)))
    return round(max(0.0, psi), 5)


def compute_psi_report(
    baseline_df: pd.DataFrame,
    current_df: pd.DataFrame,
    features: list[str] | None = None,
) -> dict[str, Any]:
    """Compute per-feature PSI and overall drift status."""
    cols = features or FEATURE_COLUMNS
    results: list[dict[str, Any]] = []
    max_psi = 0.0
    alert_count = 0
    warning_count = 0

    for col in cols:
        if col not in baseline_df.columns or col not in current_df.columns:
            continue
        psi_val = _psi_single(baseline_df[col].to_numpy(dtype=float), current_df[col].to_numpy(dtype=float))
        if psi_val >= 0.25:
            status = "alert"
            alert_count += 1
        elif psi_val >= 0.10:
            status = "warning"
            warning_count += 1
        else:
            status = "ok"
        max_psi = max(max_psi, psi_val)
        results.append({
            "feature": col,
            "psi": psi_val,
            "status": status,
            "baseline_mean": round(float(baseline_df[col].mean()), 4),
            "current_mean": round(float(current_df[col].mean()), 4),
        })

    overall_status = "alert" if alert_count > 0 else ("warning" if warning_count > 0 else "ok")
    return {
        "overall_status": overall_status,
        "max_psi": round(max_psi, 5),
        "alert_count": alert_count,
        "warning_count": warning_count,
        "auto_retrain_blocked": True,
        "policy": "PSI drift triggers human-in-the-loop review; auto-retraining on unverified incident labels is disabled.",
        "features": sorted(results, key=lambda r: r["psi"], reverse=True),
    }
