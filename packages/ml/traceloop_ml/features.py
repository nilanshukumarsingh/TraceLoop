"""
Feature schema & temporal-freeze extraction for TraceLoop PR Risk Scoring.

Four feature groups (frozen strictly at pr_opened_at / ci_completed_at):
1. Change Magnitude: la, ld, lt, nd, nf, entropy, structural_complexity
2. Historical File Incident Density: nuc, exp, rexp
3. Dependency Context: dep_count, major_bumps, minor_bumps, patch_bumps, has_lockfile_change, non_semver_risk_score
4. Quality / CI Signals: has_coverage, coverage_delta_filled, has_review_meta, reviewer_count_filled, ci_failed

Missing CI coverage or reviewer metadata is represented explicitly via `has_coverage` and
`has_review_meta` indicator flags rather than silently imputing zero.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

FEATURE_SCHEMA_VERSION = "v1.0.0"

FEATURE_GROUPS: dict[str, list[str]] = {
    "change_magnitude": [
        "la",
        "ld",
        "lt",
        "nd",
        "nf",
        "entropy",
        "structural_complexity",
    ],
    "historical_density": [
        "nuc",
        "exp",
        "rexp",
    ],
    "dependency_context": [
        "dep_count",
        "major_bumps",
        "minor_bumps",
        "patch_bumps",
        "has_lockfile_change",
        "non_semver_risk_score",
    ],
    "quality_ci_signals": [
        "has_coverage",
        "coverage_delta_filled",
        "has_review_meta",
        "reviewer_count_filled",
        "ci_failed",
    ],
}

FEATURE_COLUMNS: list[str] = [col for cols in FEATURE_GROUPS.values() for col in cols]

# Post-merge fields that MUST NEVER be present in predictor features
FORBIDDEN_LEAKAGE_FIELDS = {
    "deployed_at",
    "deployment_id",
    "rollback",
    "incident_id",
    "error_count",
    "post_merge_errors",
    "resolved_at",
}


def prepare_feature_matrix(
    df: pd.DataFrame,
    median_coverage: float | None = None,
    median_reviewers: float | None = None,
) -> tuple[pd.DataFrame, dict[str, float]]:
    """
    Build clean feature matrix X with explicit missingness indicators and zero leakage.
    Returns (X, imputation_stats).
    """
    leaked = FORBIDDEN_LEAKAGE_FIELDS.intersection(set(df.columns))
    if leaked:
        raise ValueError(f"Temporal leakage detected! Forbidden post-merge columns present: {sorted(leaked)}")

    out = pd.DataFrame(index=df.index)

    for col in [
        "la",
        "ld",
        "lt",
        "nd",
        "nf",
        "entropy",
        "structural_complexity",
        "nuc",
        "exp",
        "rexp",
        "dep_count",
        "major_bumps",
        "minor_bumps",
        "patch_bumps",
        "has_lockfile_change",
        "non_semver_risk_score",
        "ci_failed",
    ]:
        out[col] = pd.to_numeric(df.get(col, 0.0), errors="coerce").fillna(0.0).astype(float)

    # Explicit missingness flags
    has_cov = df["has_coverage"].astype(int) if "has_coverage" in df.columns else df["coverage_delta"].notna().astype(int)
    has_rev = df["has_review_meta"].astype(int) if "has_review_meta" in df.columns else df["reviewer_count"].notna().astype(int)

    cov_series = pd.to_numeric(df.get("coverage_delta", np.nan), errors="coerce")
    rev_series = pd.to_numeric(df.get("reviewer_count", np.nan), errors="coerce")

    cov_fill = float(median_coverage) if median_coverage is not None else float(cov_series.dropna().median() if cov_series.notna().any() else 0.0)
    rev_fill = float(median_reviewers) if median_reviewers is not None else float(rev_series.dropna().median() if rev_series.notna().any() else 1.0)

    out["has_coverage"] = has_cov.astype(float)
    out["coverage_delta_filled"] = cov_series.fillna(cov_fill).astype(float)
    out["has_review_meta"] = has_rev.astype(float)
    out["reviewer_count_filled"] = rev_series.fillna(rev_fill).astype(float)

    return out[FEATURE_COLUMNS], {"median_coverage": cov_fill, "median_reviewers": rev_fill}


def extract_pr_feature_dict(pr_payload: dict[str, Any], imputation_stats: dict[str, float] | None = None) -> dict[str, float]:
    """Convert a single PR feature snapshot dict into an ordered feature dict."""
    stats = imputation_stats or {"median_coverage": 0.0, "median_reviewers": 1.0}
    row = pd.DataFrame([pr_payload])
    X, _ = prepare_feature_matrix(row, stats.get("median_coverage"), stats.get("median_reviewers"))
    return {col: float(X[col].iloc[0]) for col in FEATURE_COLUMNS}
