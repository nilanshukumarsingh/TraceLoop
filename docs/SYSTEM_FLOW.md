# TraceLoop — End-to-End Flow: Frontend, Backend, Infrastructure (DB/Redis) & ML Models

This document explains **how TraceLoop works end-to-end** across the **Frontend (Next.js 16)**, **Backend (FastAPI)**, **Database & Cache/Infrastructure (PostgreSQL / SQLite / Redis / MLflow)**, and **ML Models (LogReg & Calibrated LightGBM)**.

---

## 1. Full Stack Architecture Flow

```mermaid
flowchart TB
    subgraph Client["Frontend: Next.js 16 (Port 3000)"]
        UI1["/ (Change Graph)\nReact Flow (@xyflow/react)"]
        UI2["/pull-requests (PR Risk Queue)\nTanStack Table"]
        UI3["/incidents (Incident Workbench)\nCorrelation & LLM Panel"]
        UI4["/mlops (MLOps & Drift)\nRecharts Calibration & PSI"]
        UI5["/benchmarks (Fault & Ablation Lab)\n15-Scenario Runner"]
        API_CLIENT["src/lib/api.ts\napiFetch() -> NEXT_PUBLIC_API_URL"]
    end

    subgraph Backend["Backend: FastAPI (Port 8000)"]
        WH["/webhooks/github & /webhooks/sentry"]
        ERR["/v1/errors (@traceloop/sdk)"]
        AN["/v1/graph, /v1/pull-requests,\n/v1/analyze/pr/{id}, /v1/correlate/error/{id},\n/v1/eval/run"]
        MLOPS["/v1/mlops/registry, /promote,\n/rollback, /drift"]
        RISK["risk_engine.py\n(_MODEL_CACHE + Scoring)"]
        CORR["correlation_engine.py\n(S(c,e) Ranking)"]
        LLM["llm_explainer.py\n(instructor + Pydantic)"]
    end

    subgraph Infra["Infrastructure & Storage (docker-compose.yml)"]
        PG[("PostgreSQL 16 (Port 5432)\nor Local SQLite (traceloop.db)")]
        REDIS[("Redis 7 (Port 6379)\nREDIS_URL=redis://redis:6379/0")]
        MLF["MLflow Server (Port 5000)\n& ml_artifacts/"]
        DEMO["Target Demo Service (Port 8080)\n15 Fault Endpoints + @traceloop/sdk"]
    end

    UI1 & UI2 & UI3 & UI4 & UI5 --> API_CLIENT
    API_CLIENT -->|"HTTP JSON (REST)"| AN & MLOPS & ERR
    DEMO -->|"@traceloop/sdk POST /v1/errors"| ERR
    WH & ERR & AN --> PG
    AN --> RISK & CORR
    CORR --> LLM
    RISK -->|"Reads joblib + registry.json"| MLF
    MLOPS -->|"Reads/Updates registry.json + PSI"| MLF
    Backend -.->|"Configured via REDIS_URL\n(health-checked dependency)"| REDIS
```

---

## 2. Frontend Layer (`apps/web`, Port `3000`)

All 5 pages share the navigation shell in `apps/web/src/components/AppShell.tsx` and communicate with the FastAPI backend via `apiFetch<T>()` in `apps/web/src/lib/api.ts` (using `NEXT_PUBLIC_API_URL`, defaulting to `http://localhost:8000`, with `cache: "no-store"` for live telemetry).

| Route | Page Title | UI Library / Component | Backend Endpoints Called | What It Does |
|---|---|---|---|---|
| `/` | **Change Graph** | `@xyflow/react` (`ReactFlow`) | `GET /v1/graph` | Visualizes the relational Change Graph (`PullRequest`, `Commit`, `DependencyDiff`, `Deployment`, `ErrorEvent`) as interactive nodes and edges. |
| `/pull-requests` | **PR Risk Queue** | `@tanstack/react-table` (`useReactTable`) | `GET /v1/pull-requests`<br>`POST /v1/analyze/pr/{pr_id}` | Lists PRs with their frozen `risk_score`, `risk_tier` (`LOW`/`MEDIUM`/`HIGH`), CI status, dependency diffs, and top feature attributions. Allows re-scoring a PR on demand. |
| `/incidents` | **Incident Workbench** | Custom Workbench + Evidence Panel | `GET /v1/errors`<br>`POST /v1/correlate/error/{error_id}`<br>`POST /v1/errors/{error_id}/feedback` | Lists deduplicated runtime `ErrorEvent`s, triggers deterministic $S(c, e)$ correlation + grounded LLM synthesis, and submits human-verified `incident_feedback`. |
| `/mlops` | **MLOps & Drift** | `recharts` (`ResponsiveContainer`) | `GET /v1/mlops/registry`<br>`GET /v1/mlops/drift`<br>`POST /v1/mlops/promote`<br>`POST /v1/mlops/rollback` | Displays model metrics (ROC-AUC, PR-AUC, F1, Brier Score), calibration curves, live PSI drift per feature, and one-click model promotion/rollback. |
| `/benchmarks` | **Fault & Ablation Lab** | Scenario Matrix & Ablation Table | `POST /v1/eval/run?live_http=true` | Triggers all 15 fault-injection scenarios against `target-demo-service` and displays Precision@1, Precision@3, MRR, and the 4-way ablation table. |

---

## 3. Backend Layer (`apps/api`, Port `8000`)

### 3.1 Startup & Lifespan (`apps/api/app/main.py`)
1. `init_db()` creates all Change Graph tables (`repositories`, `pull_requests`, `commits`, `changed_files`, `dependency_diffs`, `ci_runs`, `deployments`, `error_events`, `incident_feedback`).
2. `seed_demo_data()` seeds demo PRs, commits, deployments, and scenarios on first run if the database is empty.
3. Registers three FastAPI routers:
   * `webhooks.py` (`/webhooks/github`, `/webhooks/sentry`)
   * `analysis.py` (`/v1/errors`, `/v1/graph`, `/v1/pull-requests`, `/v1/analyze/pr/{pr_id}`, `/v1/correlate/error/{error_id}`, `/v1/errors/{error_id}/feedback`, `/v1/eval/run`)
   * `mlops.py` (`/v1/mlops/registry`, `/v1/mlops/promote`, `/v1/mlops/rollback`, `/v1/mlops/drift`)

### 3.2 How Each Backend Service Works
1. **Webhook & Manifest Ingestion (`webhooks.py` + `manifest_parser.py`):**
   * Verifies `X-Hub-Signature-256` using `HMAC-SHA256` against `GITHUB_WEBHOOK_SECRET`.
   * Parses `package.json`, `package-lock.json`, `requirements.txt`, and `pyproject.toml` unified diffs to extract `DependencyDiff` records (`major`, `minor`, `patch`, `added`).
   * Freezes the 21-feature `feature_snapshot` at `pr_opened_at` / `ci_completed_at` and immediately calls `score_pr_features()`.
2. **Error Ingestion & Deduplication (`analysis.py` + `stack_parser.py`):**
   * Receives exceptions from `@traceloop/sdk` (`POST /v1/errors`).
   * Strips container paths (`/app/`, `/usr/src/app/`, `packages/target-demo-service/`), normalizes UUIDs/numbers, and hashes `error_type + norm_msg[:160] + top_3_frames` into `sig_<sha256[:16]>`.
   * Increments `occurrence_count` if the signature already exists, otherwise inserts a new `ErrorEvent`.
3. **Proactive Risk Engine (`risk_engine.py`):**
   * Loads `ml_artifacts/registry.json` to find the `active_model_id` (`lightgbm-calibrated-v1`) and `shadow_model_id` (`logreg-baseline-v1`).
   * Caches loaded `.joblib` model bundles in-memory in `_MODEL_CACHE` keyed by `(artifact_path, mtime)` so disk I/O is avoided on repeated requests.
   * Computes `risk_score`, `risk_tier`, `shadow_score`, and top-10 `feature_contributions`.
4. **Reactive Correlation Engine (`correlation_engine.py`):**
   * Queries `PullRequest`s opened within `72` hours before the error and the latest `Deployment`.
   * Computes $S(c, e) = 0.20 T(c, e) + 0.40 F(c, e) + 0.25 D(c, e) + 0.15 M(c, e)$ at query time (no hardcoded causal FKs).
5. **Grounded LLM Explainer (`llm_explainer.py`):**
   * Sends **only** the top-$k$ deterministically ranked candidates + raw patches/dependency diffs to Gemini (`gemini-2.5-flash`), OpenAI-compatible, or Anthropic via `instructor`, enforcing `RootCauseSynthesis` Pydantic output.
   * Falls back to `_deterministic_grounded_synthesis()` if no LLM API key is configured.

---

## 4. Infrastructure: Database, Redis & MLflow (`docker-compose.yml`)

| Service | Container / Port | Role in TraceLoop |
|---|---|---|
| **PostgreSQL 16** | `traceloop-postgres` (`5432`) | Primary persistent relational store for the Change Graph (`DATABASE_URL=postgresql+asyncpg://...`). Locally without Docker, falls back to SQLite (`traceloop.db`). |
| **Redis 7** | `traceloop-redis` (`6379`) | Provisioned and health-checked (`redis-cli ping`) in `docker-compose.yml` and configured in `apps/api/app/config.py` (`REDIS_URL=redis://redis:6379/0`) as the backing cache/broker service for the API container. *(Note: current model artifact caching in `risk_engine.py` runs in-process via `_MODEL_CACHE` keyed by file `mtime`.)* |
| **MLflow v2.20.2** | `traceloop-mlflow` (`5000`) | Tracks training runs, hyperparameters, validation/test metrics, and model artifacts (`ml_artifacts/mlflow.db` + `mlruns/`). |
| **Target Demo Service** | `traceloop-demo-service` (`8080`) | Node.js microservice exposing 15 scripted fault-injection endpoints (`/api/scenarios/trigger/SCEN-01` .. `SCEN-15`) instrumented with `@traceloop/sdk`. |

---

## 5. ML Model Lifecycle & Details (`packages/ml`)

### 5.1 Offline Training Pipeline (`packages/ml/traceloop_ml/train.py`)
1. **Corpus:** `data/processed/traceloop_corpus.csv` (`10,000` rows, `21.08%` positive bug rate, SHA-256 verified).
2. **Strict Time-Ordered Split:** Sorted by `commit_timestamp` $\rightarrow$ **60% Train** (`6,000`), **20% Val** (`2,000`), **20% Test** (`2,000`).
3. **Anti-Leakage Guard (`features.py`):** `prepare_feature_matrix()` blocks any post-merge fields (`deployed_at`, `deployment_id`, `rollback`, `incident_id`, `error_count`, `post_merge_errors`, `resolved_at`) and uses explicit missingness flags (`has_coverage`, `has_review_meta`).
4. **Dual Models Trained:**
   * **Baseline (`logreg-baseline-v1` — `shadow`):** `StandardScaler` + `LogisticRegression(C=1.0, penalty="l2", solver="lbfgs", max_iter=1000, class_weight="balanced")`.
     * Test metrics: `ROC-AUC = 0.6688`, `PR-AUC = 0.3799`, `F1 = 0.4058`, `Brier = 0.2254`.
   * **Challenger (`lightgbm-calibrated-v1` — `production`):** `LGBMClassifier(n_estimators=220, learning_rate=0.05, num_leaves=31, colsample_bytree=0.85, subsample=0.85, class_weight="balanced")` + **Isotonic Calibration** (`CalibratedClassifierCV(..., method="isotonic")`) fit on the 20% validation split.
     * Test metrics: `ROC-AUC = 0.6338`, `PR-AUC = 0.3398`, `F1 = 0.1434`, `Brier = 0.1629` (better probability calibration).
5. **Governance (`registry.json`):** Stores `dataset_sha256`, `artifact_sha256`, `mlflow_run_id`, `coefficients` / `feature_importances`, and supports staged promotion & one-click rollback.

### 5.2 Live Drift Detection (`packages/ml/traceloop_ml/drift.py`)
* `GET /v1/mlops/drift` compares the frozen `baseline_features.parquet` (`2,000` training samples) against current `PullRequest.feature_snapshot` rows in the database.
* Computes **Population Stability Index (PSI)** across 10 quantile bins per feature:
  * `< 0.10`: `ok`
  * `0.10 – 0.25`: `warning`
  * `>= 0.25`: `alert`
* **Human-in-the-Loop Safety:** `auto_retrain_blocked = True` — drift never triggers automatic retraining on unverified incident labels.
