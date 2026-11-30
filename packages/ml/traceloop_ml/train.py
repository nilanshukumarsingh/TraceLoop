"""
TraceLoop Dual-Model Training, Calibration & MLflow Governance Pipeline.

- Strict time-ordered train (60%) / validation (20%) / test (20%) splits
- Baseline: L2-regularized Logistic Regression with StandardScaler & coefficient export
- Challenger: Calibrated LightGBM Classifier (isotonic calibration on temporal val split)
- Logs dataset SHA-256, feature schema version, hyperparameters, ROC-AUC, PR-AUC, F1,
  Brier Score, calibration curve bins, and artifact SHA-256 checksums to MLflow.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import joblib
import mlflow
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.calibration import CalibratedClassifierCV, calibration_curve
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, f1_score, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from traceloop_ml.drift import compute_psi_report
from traceloop_ml.features import FEATURE_COLUMNS, FEATURE_SCHEMA_VERSION, prepare_feature_matrix
from traceloop_ml.governance import ModelGovernanceRegistry

ROOT_DIR = Path(__file__).resolve().parents[3]
PROCESSED_CSV = ROOT_DIR / "data" / "processed" / "traceloop_corpus.csv"
MANIFEST_JSON = ROOT_DIR / "data" / "processed" / "corpus_manifest.json"
ARTIFACTS_DIR = Path(os.getenv("ML_ARTIFACTS_DIR", str(ROOT_DIR / "ml_artifacts")))


def _ensure_corpus() -> tuple[pd.DataFrame, dict[str, Any]]:
    if not PROCESSED_CSV.exists() or not MANIFEST_JSON.exists():
        scripts_dir = str(ROOT_DIR / "data" / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from download_datasets import build_training_corpus

        build_training_corpus()
    df = pd.read_csv(PROCESSED_CSV)
    manifest = json.loads(MANIFEST_JSON.read_text())
    return df, manifest


def _evaluate_model(y_true: np.ndarray, y_prob: np.ndarray) -> dict[str, Any]:
    y_pred = (y_prob >= 0.5).astype(int)
    roc = float(roc_auc_score(y_true, y_prob))
    pr = float(average_precision_score(y_true, y_prob))
    f1 = float(f1_score(y_true, y_pred, zero_division=0))
    brier = float(brier_score_loss(y_true, y_prob))
    prob_true, prob_pred = calibration_curve(y_true, y_prob, n_bins=10, strategy="uniform")
    return {
        "roc_auc": round(roc, 4),
        "pr_auc": round(pr, 4),
        "f1": round(f1, 4),
        "brier_score": round(brier, 4),
        "calibration_curve": [
            {"mean_predicted": round(float(p), 4), "fraction_positive": round(float(t), 4)}
            for p, t in zip(prob_pred, prob_true)
        ],
    }


def _configure_mlflow() -> str:
    uri = os.getenv("MLFLOW_TRACKING_URI", f"sqlite:///{(ARTIFACTS_DIR / 'mlflow.db').as_posix()}")
    try:
        mlflow.set_tracking_uri(uri)
        mlflow.set_experiment("traceloop-pr-risk")
        return uri
    except Exception:
        os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")
        fallback = f"file:///{(ARTIFACTS_DIR / 'mlruns').as_posix()}"
        mlflow.set_tracking_uri(fallback)
        mlflow.set_experiment("traceloop-pr-risk")
        return fallback


def train_and_register() -> dict[str, Any]:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    df, manifest = _ensure_corpus()

    # Strict temporal ordering: never random shuffle
    df = df.sort_values("commit_timestamp", kind="mergesort").reset_index(drop=True)
    n = len(df)
    train_end = int(n * 0.60)
    val_end = int(n * 0.80)

    train_df = df.iloc[:train_end].copy()
    val_df = df.iloc[train_end:val_end].copy()
    test_df = df.iloc[val_end:].copy()

    X_train, imp_stats = prepare_feature_matrix(train_df)
    X_val, _ = prepare_feature_matrix(val_df, imp_stats["median_coverage"], imp_stats["median_reviewers"])
    X_test, _ = prepare_feature_matrix(test_df, imp_stats["median_coverage"], imp_stats["median_reviewers"])

    y_train = train_df["fix_bug"].to_numpy(dtype=int)
    y_val = val_df["fix_bug"].to_numpy(dtype=int)
    y_test = test_df["fix_bug"].to_numpy(dtype=int)

    # Save baseline reference slice for PSI drift monitoring
    baseline_ref_path = ARTIFACTS_DIR / "baseline_features.parquet"
    X_train.sample(min(2000, len(X_train)), random_state=42).to_parquet(baseline_ref_path, index=False)

    tracking_uri = _configure_mlflow()
    registry = ModelGovernanceRegistry(ARTIFACTS_DIR)
    dataset_source = manifest.get("dataset_source", "unknown")
    source_urls = manifest.get("source_urls", [])

    # -------------------------------------------------------------------------
    # 1. Baseline: L2-regularized Logistic Regression
    # -------------------------------------------------------------------------
    logreg_params = {"C": 1.0, "solver": "lbfgs", "max_iter": 1000, "class_weight": "balanced"}
    logreg_pipe = Pipeline([
        ("scaler", StandardScaler()),
        ("clf", LogisticRegression(**logreg_params)),
    ])
    logreg_pipe.fit(X_train, y_train)

    val_prob_lr = logreg_pipe.predict_proba(X_val)[:, 1]
    test_prob_lr = logreg_pipe.predict_proba(X_test)[:, 1]
    val_metrics_lr = _evaluate_model(y_val, val_prob_lr)
    test_metrics_lr = _evaluate_model(y_test, test_prob_lr)

    scaler: StandardScaler = logreg_pipe.named_steps["scaler"]
    clf_lr: LogisticRegression = logreg_pipe.named_steps["clf"]
    coefficients = {
        "intercept": round(float(clf_lr.intercept_[0]), 6),
        "weights": {col: round(float(w), 6) for col, w in zip(FEATURE_COLUMNS, clf_lr.coef_[0])},
        "scaler_mean": {col: round(float(m), 6) for col, m in zip(FEATURE_COLUMNS, scaler.mean_)},
        "scaler_scale": {col: round(float(s), 6) for col, s in zip(FEATURE_COLUMNS, scaler.scale_)},
    }

    lr_path = ARTIFACTS_DIR / "logreg_baseline_v1.joblib"
    joblib.dump({"model": logreg_pipe, "imputation": imp_stats, "coefficients": coefficients}, lr_path)
    lr_sha = registry.file_sha256(lr_path)

    with mlflow.start_run(run_name="logreg-baseline-v1") as run_lr:
        mlflow.log_params({
            **logreg_params,
            "penalty": "l2",
            "feature_schema_version": FEATURE_SCHEMA_VERSION,
            "dataset_sha256": manifest["sha256"],
            "dataset_source": dataset_source,
        })
        mlflow.log_metrics({
            "val_roc_auc": val_metrics_lr["roc_auc"],
            "val_pr_auc": val_metrics_lr["pr_auc"],
            "val_f1": val_metrics_lr["f1"],
            "val_brier": val_metrics_lr["brier_score"],
            "test_roc_auc": test_metrics_lr["roc_auc"],
            "test_pr_auc": test_metrics_lr["pr_auc"],
            "test_f1": test_metrics_lr["f1"],
            "test_brier": test_metrics_lr["brier_score"],
        })
        mlflow.log_artifact(str(lr_path))
        lr_run_id = run_lr.info.run_id

    # -------------------------------------------------------------------------
    # 2. Challenger: Calibrated LightGBM Classifier
    # -------------------------------------------------------------------------
    lgbm_params = {
        "n_estimators": 220,
        "learning_rate": 0.05,
        "num_leaves": 31,
        "subsample_for_bin": 50000,
        "colsample_bytree": 0.85,
        "subsample": 0.85,
        "class_weight": "balanced",
        "random_state": 42,
        "verbose": -1,
    }
    base_lgbm = LGBMClassifier(**lgbm_params)
    base_lgbm.fit(X_train, y_train)

    # Calibrate on temporal validation set (strictly post-train, pre-test)
    try:
        from sklearn.frozen import FrozenEstimator

        cal_lgbm = CalibratedClassifierCV(FrozenEstimator(base_lgbm), method="isotonic")
        cal_lgbm.fit(X_val, y_val)
    except ImportError:
        cal_lgbm = CalibratedClassifierCV(base_lgbm, method="isotonic", cv="prefit")
        cal_lgbm.fit(X_val, y_val)

    val_prob_lgb = cal_lgbm.predict_proba(X_val)[:, 1]
    test_prob_lgb = cal_lgbm.predict_proba(X_test)[:, 1]
    val_metrics_lgb = _evaluate_model(y_val, val_prob_lgb)
    test_metrics_lgb = _evaluate_model(y_test, test_prob_lgb)

    importances = {
        col: round(float(imp), 4) for col, imp in zip(FEATURE_COLUMNS, base_lgbm.feature_importances_)
    }

    lgb_path = ARTIFACTS_DIR / "lightgbm_calibrated_v1.joblib"
    joblib.dump(
        {"model": cal_lgbm, "base_lgbm": base_lgbm, "imputation": imp_stats, "feature_importances": importances},
        lgb_path,
    )
    lgb_sha = registry.file_sha256(lgb_path)

    with mlflow.start_run(run_name="lightgbm-calibrated-v1") as run_lgb:
        mlflow.log_params({
            **lgbm_params,
            "calibration": "isotonic",
            "feature_schema_version": FEATURE_SCHEMA_VERSION,
            "dataset_sha256": manifest["sha256"],
            "dataset_source": dataset_source,
        })
        mlflow.log_metrics({
            "val_roc_auc": val_metrics_lgb["roc_auc"],
            "val_pr_auc": val_metrics_lgb["pr_auc"],
            "val_f1": val_metrics_lgb["f1"],
            "val_brier": val_metrics_lgb["brier_score"],
            "test_roc_auc": test_metrics_lgb["roc_auc"],
            "test_pr_auc": test_metrics_lgb["pr_auc"],
            "test_f1": test_metrics_lgb["f1"],
            "test_brier": test_metrics_lgb["brier_score"],
        })
        mlflow.log_artifact(str(lgb_path))
        lgb_run_id = run_lgb.info.run_id

    # Register both in governance registry
    registry.register_model({
        "model_id": "logreg-baseline-v1",
        "name": "L2 Logistic Regression (Baseline)",
        "algorithm": "LogisticRegression",
        "stage": "shadow",
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "dataset_sha256": manifest["sha256"],
        "artifact_path": str(lr_path),
        "artifact_sha256": lr_sha,
        "mlflow_run_id": lr_run_id,
        "val_metrics": val_metrics_lr,
        "test_metrics": test_metrics_lr,
        "coefficients": coefficients,
    })
    registry.register_model({
        "model_id": "lightgbm-calibrated-v1",
        "name": "Calibrated LightGBM (Challenger)",
        "algorithm": "LightGBM + Isotonic",
        "stage": "production",
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "dataset_sha256": manifest["sha256"],
        "artifact_path": str(lgb_path),
        "artifact_sha256": lgb_sha,
        "mlflow_run_id": lgb_run_id,
        "val_metrics": val_metrics_lgb,
        "test_metrics": test_metrics_lgb,
        "feature_importances": importances,
    })

    # Compute initial PSI report between train and test slices
    psi_report = compute_psi_report(X_train, X_test)
    (ARTIFACTS_DIR / "latest_psi_report.json").write_text(json.dumps(psi_report, indent=2))

    summary = {
        "tracking_uri": tracking_uri,
        "dataset_source": dataset_source,
        "source_urls": source_urls,
        "corpus_rows": n,
        "splits": {"train": len(train_df), "val": len(val_df), "test": len(test_df)},
        "dataset_sha256": manifest["sha256"],
        "logreg_test": {k: v for k, v in test_metrics_lr.items() if k != "calibration_curve"},
        "lightgbm_test": {k: v for k, v in test_metrics_lgb.items() if k != "calibration_curve"},
        "psi_overall": psi_report["overall_status"],
    }
    print(f"\n[train] Dataset source: {dataset_source} ({', '.join(source_urls) if source_urls else 'local'})")
    print(
        f"[train] L2 Logistic Regression (test): "
        f"ROC-AUC={test_metrics_lr['roc_auc']:.4f}, PR-AUC={test_metrics_lr['pr_auc']:.4f}, "
        f"F1={test_metrics_lr['f1']:.4f}, Brier={test_metrics_lr['brier_score']:.4f}"
    )
    print(
        f"[train] Calibrated LightGBM (test):   "
        f"ROC-AUC={test_metrics_lgb['roc_auc']:.4f}, PR-AUC={test_metrics_lgb['pr_auc']:.4f}, "
        f"F1={test_metrics_lgb['f1']:.4f}, Brier={test_metrics_lgb['brier_score']:.4f}"
    )
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    train_and_register()
