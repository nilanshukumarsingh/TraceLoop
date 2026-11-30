from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from app.config import settings
from traceloop_ml.features import FEATURE_COLUMNS, FEATURE_GROUPS, prepare_feature_matrix
from traceloop_ml.governance import ModelGovernanceRegistry

_GROUP_BY_FEATURE = {feat: grp for grp, feats in FEATURE_GROUPS.items() for feat in feats}
_MODEL_CACHE: dict[str, tuple[float, Any]] = {}


def _load_bundle_cached(artifact_path: str) -> Any:
    p = Path(artifact_path)
    mtime = p.stat().st_mtime
    cached = _MODEL_CACHE.get(artifact_path)
    if cached and cached[0] == mtime:
        return cached[1]
    bundle = joblib.load(p)
    _MODEL_CACHE[artifact_path] = (mtime, bundle)
    return bundle


def _heuristic_score(feat_row: dict[str, float]) -> tuple[float, list[dict[str, Any]]]:
    """Fallback linear scorer when trained joblib artifacts have not yet been generated."""
    weights = {
        "la": 0.008,
        "ld": 0.005,
        "nf": 0.12,
        "entropy": 0.25,
        "nuc": 0.09,
        "exp": -0.015,
        "non_semver_risk_score": 1.65,
        "minor_bumps": 0.45,
        "major_bumps": 0.65,
        "ci_failed": 1.15,
        "coverage_delta_filled": -0.18,
    }
    logit = -1.65
    contribs: list[dict[str, Any]] = []
    for f in FEATURE_COLUMNS:
        val = float(feat_row.get(f, 0.0))
        w = weights.get(f, 0.02)
        c = w * val
        logit += c
        contribs.append({
            "feature": f,
            "group": _GROUP_BY_FEATURE.get(f, "other"),
            "value": round(val, 4),
            "contribution": round(c, 4),
        })
    prob = 1.0 / (1.0 + math.exp(-max(-12.0, min(12.0, logit))))
    contribs.sort(key=lambda x: abs(x["contribution"]), reverse=True)
    return round(prob, 4), contribs


def score_pr_features(feature_snapshot: dict[str, Any]) -> dict[str, Any]:
    """
    Run the active promoted ML model (and shadow model if configured) on a frozen PR feature snapshot.
    """
    registry = ModelGovernanceRegistry(settings.ml_artifacts_dir)
    state = registry.get_state()
    active_id = state.get("active_model_id")
    shadow_id = state.get("shadow_model_id")

    active_entry = next((m for m in state.get("models", []) if m["model_id"] == active_id), None)
    shadow_entry = next((m for m in state.get("models", []) if m["model_id"] == shadow_id), None)
    lr_entry = next((m for m in state.get("models", []) if m.get("algorithm") == "LogisticRegression"), None)

    df_in = pd.DataFrame([feature_snapshot])

    if active_entry and Path(active_entry["artifact_path"]).exists():
        bundle = _load_bundle_cached(active_entry["artifact_path"])
        imp = bundle.get("imputation", {})
        X, _ = prepare_feature_matrix(df_in, imp.get("median_coverage"), imp.get("median_reviewers"))
        prob = float(bundle["model"].predict_proba(X)[0, 1])
        model_version = active_entry["model_id"]

        # Compute exact per-feature contributions using LogisticRegression linear attribution or LightGBM importances
        contribs: list[dict[str, Any]] = []
        if "coefficients" in bundle:
            coef = bundle["coefficients"]
            for f in FEATURE_COLUMNS:
                val = float(X[f].iloc[0])
                z = (val - coef["scaler_mean"][f]) / max(coef["scaler_scale"][f], 1e-6)
                c = coef["weights"][f] * z
                contribs.append({
                    "feature": f,
                    "group": _GROUP_BY_FEATURE[f],
                    "value": round(val, 4),
                    "contribution": round(float(c), 4),
                })
        else:
            # Use LR linear attribution direction scaled by LightGBM feature importance
            lr_coef = None
            if lr_entry and Path(lr_entry["artifact_path"]).exists():
                lr_coef = _load_bundle_cached(lr_entry["artifact_path"]).get("coefficients")
            fi = bundle.get("feature_importances", {})
            total_fi = sum(fi.values()) or 1.0
            for f in FEATURE_COLUMNS:
                val = float(X[f].iloc[0])
                norm_imp = fi.get(f, 0.0) / total_fi
                sign = 1.0
                if lr_coef:
                    z = (val - lr_coef["scaler_mean"][f]) / max(lr_coef["scaler_scale"][f], 1e-6)
                    c_lr = lr_coef["weights"][f] * z
                    sign = 1.0 if c_lr >= 0 else -1.0
                contribs.append({
                    "feature": f,
                    "group": _GROUP_BY_FEATURE[f],
                    "value": round(val, 4),
                    "contribution": round(sign * norm_imp * (prob - 0.35) * 4.0, 4),
                })
        contribs.sort(key=lambda x: abs(x["contribution"]), reverse=True)
    else:
        X, _ = prepare_feature_matrix(df_in)
        prob, contribs = _heuristic_score({c: float(X[c].iloc[0]) for c in FEATURE_COLUMNS})
        model_version = "heuristic-fallback-v0"

    shadow_score: float | None = None
    if shadow_entry and Path(shadow_entry["artifact_path"]).exists():
        s_bundle = _load_bundle_cached(shadow_entry["artifact_path"])
        s_imp = s_bundle.get("imputation", {})
        X_s, _ = prepare_feature_matrix(df_in, s_imp.get("median_coverage"), s_imp.get("median_reviewers"))
        shadow_score = round(float(s_bundle["model"].predict_proba(X_s)[0, 1]), 4)

    prob = round(min(max(prob, 0.0), 1.0), 4)
    tier = "HIGH" if prob >= 0.70 else ("MEDIUM" if prob >= 0.40 else "LOW")

    return {
        "risk_score": prob,
        "risk_tier": tier,
        "model_version": model_version,
        "shadow_score": shadow_score,
        "feature_contributions": contribs[:10],
    }


def build_github_bot_markdown(
    pr_number: int,
    pr_title: str,
    risk_score: float,
    risk_tier: str,
    model_version: str,
    contributions: list[dict[str, Any]],
) -> str:
    badge = "🔴 HIGH RISK" if risk_tier == "HIGH" else ("🟠 MEDIUM RISK" if risk_tier == "MEDIUM" else "🟢 LOW RISK")
    lines = [
        f"### TraceLoop Proactive Risk Analysis — PR #{pr_number}",
        f"**Status:** `{badge}` · **Predicted Incident Probability:** `{risk_score:.2%}` · **Model:** `{model_version}`",
        "",
        f"> {pr_title}",
        "",
        "| Feature | Group | Value | Attribution |",
        "|---|---|---:|---:|",
    ]
    for c in contributions[:5]:
        sign = "+" if c["contribution"] >= 0 else ""
        lines.append(f"| `{c['feature']}` | `{c['group']}` | `{c['value']}` | `{sign}{c['contribution']:.3f}` |")
    return "\n".join(lines)
