# TraceLoop — Architecture, Design & Mathematical Specification

**Explainable AI System for Code & Dependency Change-to-Incident Correlation**

TraceLoop correlates pull requests, commits, and dependency updates with production runtime incidents through a unified relational **Change Graph**, strict temporal-leakage controls, calibrated dual-model PR risk scoring, PSI drift monitoring, deterministic multi-signal correlation, and grounded LLM root-cause synthesis.

---

## 1. Repository & Folder Structure

```text
Capstone/
├── apps/
│   ├── api/                                # Python FastAPI Backend & Correlation Engine
│   │   ├── alembic/                        # Database migrations
│   │   ├── app/
│   │   │   ├── main.py                     # FastAPI app entrypoint & startup seeding
│   │   │   ├── config.py                   # Environment & service settings
│   │   │   ├── database.py                 # Async SQLAlchemy 2.0 engine & session
│   │   │   ├── models.py                   # Relational Change Graph ORM models
│   │   │   ├── schemas.py                  # Pydantic v2 request/response schemas
│   │   │   ├── routers/
│   │   │   │   ├── webhooks.py             # GitHub HMAC-SHA256 & Sentry ingestion
│   │   │   │   ├── analysis.py             # PR risk scoring, correlation, & eval endpoints
│   │   │   │   └── mlops.py                # Registry, promotion/rollback, & PSI drift
│   │   │   └── services/
│   │   │       ├── risk_engine.py          # Dual-model PR risk scoring & attribution
│   │   │       ├── correlation_engine.py   # Deterministic S(c, e) root-cause ranking
│   │   │       ├── llm_explainer.py        # Grounded LLM synthesis via instructor
│   │   │       ├── manifest_parser.py      # SemVer diff parser (npm & Python manifests)
│   │   │       ├── stack_parser.py         # JS/TS & Python stack-trace parser & hashing
│   │   │       ├── eval_runner.py          # 15-scenario benchmark & ablation runner
│   │   │       └── seed_service.py         # Demo PR & scenario database seeder
│   │   ├── Dockerfile
│   │   └── pyproject.toml
│   └── web/                                # Next.js 16 (App Router) Frontend Console
│       ├── src/
│       │   ├── app/
│       │   │   ├── page.tsx                # Overview dashboard
│       │   │   ├── pull-requests/page.tsx  # Proactive PR risk & feature attribution UI
│       │   │   ├── incidents/page.tsx      # Reactive incident correlation & LLM synthesis
│       │   │   ├── benchmarks/page.tsx     # 15-scenario Precision@K / MRR & ablations
│       │   │   └── mlops/page.tsx          # Model registry, calibration, & PSI drift UI
│       │   ├── components/
│       │   │   └── AppShell.tsx            # Navigation shell & layout
│       │   └── lib/
│       │       └── api.ts                  # Typed FastAPI client
│       ├── Dockerfile
│       └── package.json
├── packages/
│   ├── ml/                                 # ML Training, Calibration, Drift & Governance
│   │   ├── traceloop_ml/
│   │   │   ├── features.py                 # 21-feature schema & temporal anti-leakage guard
│   │   │   ├── train.py                    # Time-ordered split, LogReg + LightGBM + MLflow
│   │   │   ├── drift.py                    # Population Stability Index (PSI) detector
│   │   │   └── governance.py               # Model registry, promotion, rollback, SHA-256
│   │   └── pyproject.toml
│   ├── sdk-node/                           # @traceloop/sdk (<5KB TS error-ingestion SDK)
│   │   ├── src/index.ts                    # TraceLoopClient & captureException()
│   │   ├── dist/
│   │   └── package.json
│   └── target-demo-service/                # Fragile Node.js microservice for live fault injection
│       ├── server.mjs                      # Exposes 15 fault-injection endpoints
│       ├── Dockerfile
│       └── package.json
├── data/
│   ├── raw/                                # NASA PROMISE (promise_cm1.csv, promise_jm1.csv)
│   ├── processed/
│   │   ├── traceloop_corpus.csv            # 10,000-row training corpus
│   │   ├── traceloop_corpus.parquet
│   │   └── corpus_manifest.json            # Dataset SHA-256 & metadata
│   ├── manifests/
│   │   └── scenarios.json                  # 15 fault-injection scenarios & ground-truth PRs
│   └── scripts/
│       ├── download_datasets.py            # Automated corpus builder
│       └── fallback_seed_dataset.py        # Deterministic local fallback corpus generator
├── ml_artifacts/                           # Persisted model artifacts & governance state
│   ├── logreg_baseline_v1.joblib           # L2 Logistic Regression pipeline + scaler + coefs
│   ├── lightgbm_calibrated_v1.joblib       # Isotonic-calibrated LightGBM + importances
│   ├── baseline_features.parquet           # 2,000-row training reference slice for PSI
│   ├── latest_psi_report.json              # Latest PSI drift report
│   ├── registry.json                       # Active/shadow model registry & metrics
│   └── mlflow.db                           # MLflow SQLite tracking store
├── scripts/
│   ├── start-dev.ps1                       # Local Windows dev launcher
│   └── verify.py                           # End-to-end verification script
├── docs/
│   └── ARCHITECTURE.md                     # This architecture & formula specification
├── docker-compose.yml                      # Full-stack orchestration (Postgres, Redis, MLflow, API, Web, Demo)
└── README.md
```

---

## 2. High-Level System Architecture

```mermaid
flowchart LR
    subgraph Ingestion["1. Ingestion Layer"]
        GH["GitHub Webhooks\n(HMAC-SHA256)"]
        SDK["@traceloop/sdk\n& Sentry"]
        DEMO["Target Demo Service\n(15 Fault Scenarios)"]
    end

    subgraph Core["2. FastAPI Backend & Change Graph"]
        MP["Manifest Parser\n(SemVer Diffs)"]
        SP["Stack Parser\n(JS/TS & Python)"]
        DB[("Relational Change Graph\nPostgreSQL / SQLite")]
        RISK["Proactive Risk Engine\n(Dual-Model + Attribution)"]
        CORR["Reactive Correlation Engine\nS(c,e) Ranking"]
        LLM["Grounded LLM Explainer\n(instructor + Pydantic)"]
    end

    subgraph MLOps["3. ML & MLOps Governance"]
        TRAIN["Offline Training\n(LogReg + LightGBM)"]
        MLFLOW["MLflow + Registry\n(SHA-256 Checksums)"]
        PSI["PSI Drift Monitor\n(No Auto-Retrain)"]
    end

    subgraph UI["4. Next.js 16 Console"]
        WEB["Dashboard | PRs | Incidents\nBenchmarks | MLOps"]
    end

    GH --> MP --> DB
    SDK --> SP --> DB
    DEMO --> SDK
    DB --> RISK
    DB --> CORR --> LLM
    TRAIN --> MLFLOW --> RISK
    TRAIN --> PSI
    DB --> PSI
    RISK --> WEB
    LLM --> WEB
    MLFLOW --> WEB
    PSI --> WEB
```

### Technology Stack
* **Frontend:** Next.js 16 (App Router), React 19, TypeScript 5.8, Tailwind CSS v4, TanStack Table, Recharts, React Flow (`@xyflow/react`), Lucide Icons.
* **Backend:** Python, FastAPI, SQLAlchemy 2.0 (Async), Alembic, Pydantic v2, `instructor`, `httpx`.
* **ML & MLOps:** Scikit-Learn, LightGBM, MLflow, Joblib, Pandas, NumPy, Parquet.
* **Runtime SDK:** `@traceloop/sdk` (TypeScript).
* **Infrastructure:** Docker Compose (PostgreSQL 16, Redis, MLflow Server, FastAPI, Target Demo Service, Next.js 16).

---

## 3. Relational Change Graph & Evidence Integrity

Implemented in `apps/api/app/models.py`:

```mermaid
erDiagram
    Repository ||--o{ PullRequest : contains
    PullRequest ||--o{ Commit : includes
    Commit ||--o{ ChangedFile : modifies
    PullRequest ||--o{ DependencyDiff : updates
    PullRequest ||--o{ CIRun : executes
    Deployment }o..o{ PullRequest : "included_pr_ids (JSON)"
    ErrorEvent }o..o{ PullRequest : "query-time candidate edge only"
```

* **Evidence Integrity Rule:** `ErrorEvent` **never** stores a hardcoded causal foreign key to `PullRequest` or `Commit`. Temporal proximity creates a query-time candidate edge only.
* **Temporal Anti-Leakage:** `PullRequest.feature_snapshot` is frozen strictly at `pr_opened_at` / `ci_completed_at`. In `packages/ml/traceloop_ml/features.py`, `prepare_feature_matrix()` raises a `ValueError` if any `FORBIDDEN_LEAKAGE_FIELDS` are present:
  * `deployed_at`, `deployment_id`, `rollback`, `incident_id`, `error_count`, `post_merge_errors`, `resolved_at`.

---

## 4. Dataset & Feature Engineering (`v1.0.0`)

### Training Corpus (`data/processed/corpus_manifest.json`)
* **Rows:** `10,000` (`positive_rate = 0.2108`)
* **Strict Time-Ordered Split** (sorted by `commit_timestamp`, no random shuffling):
  * **Train:** 60% (`6,000` rows)
  * **Validation (Isotonic Calibration):** 20% (`2,000` rows)
  * **Test:** 20% (`2,000` rows)

### 21 Features Across 4 Feature Groups (`packages/ml/traceloop_ml/features.py`)
1. **Change Magnitude (7):** `la` (lines added), `ld` (lines deleted), `lt` (total lines), `nd` (directories touched), `nf` (files touched), `entropy` (change entropy), `structural_complexity`.
2. **Historical File Incident Density (3):** `nuc` (unique changes), `exp` (developer experience), `rexp` (recent developer experience).
3. **Dependency Context (6):** `dep_count`, `major_bumps`, `minor_bumps`, `patch_bumps`, `has_lockfile_change`, `non_semver_risk_score`.
4. **Quality / CI Signals (5):** `has_coverage`, `coverage_delta_filled`, `has_review_meta`, `reviewer_count_filled`, `ci_failed`.

> Missing CI coverage or reviewer metadata is represented explicitly via `has_coverage` and `has_review_meta` indicator flags alongside training-median imputation (`coverage_delta_filled`, `reviewer_count_filled`) rather than silently imputing zero.

---

## 5. Mathematical Formulas & Algorithms

### 5.1 Proactive PR Risk Scoring (`packages/ml/traceloop_ml/train.py`, `apps/api/app/services/risk_engine.py`)

#### Feature Standardization (Z-Score)
$$z_{cj} = \frac{x_{cj} - \mu_j}{\max(\sigma_j, 10^{-6})}$$
where $\mu_j$ and $\sigma_j$ are the training-split mean and standard deviation (`StandardScaler`).

#### Baseline: L2-Regularized Logistic Regression
Hyperparameters: `C = 1.0`, `penalty = "l2"`, `solver = "lbfgs"`, `max_iter = 1000`, `class_weight = "balanced"`.
$$\hat{p}_c = \sigma\!\left(\beta_0 + \sum_{j=1}^{21} \beta_j z_{cj}\right) = \frac{1}{1 + \exp\!\left(-\left(\beta_0 + \sum_{j=1}^{21} \beta_j z_{cj}\right)\right)}$$
* Learned intercept: $\beta_0 = -0.139644$.
* Per-feature attribution: $\text{contrib}_{cj} = \beta_j \cdot z_{cj}$.

#### Challenger (Active Production): Isotonic-Calibrated LightGBM
Hyperparameters: `n_estimators = 220`, `learning_rate = 0.05`, `num_leaves = 31`, `colsample_bytree = 0.85`, `subsample = 0.85`, `class_weight = "balanced"`.
* Calibrated on $(X_{\text{val}}, y_{\text{val}})$ via Isotonic Regression (`CalibratedClassifierCV(..., method="isotonic")`):
  $$\hat{p}_c = f_{\text{iso}}\!\left(\hat{p}_{\text{LGBM}}(x_c)\right)$$
* Per-feature attribution (direction from Logistic Regression, magnitude from LightGBM split importance $\text{FI}_j$):
  $$\text{contrib}_{cj} = \text{sign}(\beta_j z_{cj}) \cdot \frac{\text{FI}_j}{\sum_{k=1}^{21} \text{FI}_k} \cdot (\hat{p}_c - 0.35) \cdot 4.0$$

#### Risk Tier Classification
$$\text{Tier}(\hat{p}_c) = \begin{cases} \text{HIGH} & \text{if } \hat{p}_c \ge 0.70 \\ \text{MEDIUM} & \text{if } 0.40 \le \hat{p}_c < 0.70 \\ \text{LOW} & \text{if } \hat{p}_c < 0.40 \end{cases}$$

---

### 5.2 Model Evaluation & Observed Metrics (`ml_artifacts/registry.json`)

* **Brier Score:** $\text{BS} = \frac{1}{N} \sum_{i=1}^{N} (\hat{p}_i - y_i)^2$
* **F1-Score (at $\tau = 0.5$):** $F_1 = \frac{2 \cdot \text{Precision} \cdot \text{Recall}}{\text{Precision} + \text{Recall}}$

| Model | Split | ROC-AUC | PR-AUC | F1 | Brier Score | Registry Stage |
|---|---|---:|---:|---:|---:|---|
| **L2 Logistic Regression** | Validation | 0.7043 | 0.4216 | 0.4269 | 0.2167 | `shadow` |
| **L2 Logistic Regression** | Test | **0.6688** | **0.3799** | **0.4058** | 0.2254 | `shadow` |
| **Calibrated LightGBM** | Validation | 0.6801 | 0.3603 | 0.1437 | **0.1547** | `production` |
| **Calibrated LightGBM** | Test | 0.6338 | 0.3398 | 0.1434 | **0.1629** | `production` |

---

### 5.3 Population Stability Index (PSI) Drift Detection (`packages/ml/traceloop_ml/drift.py`)

Compares the frozen training reference (`baseline_features.parquet`, $n=2000$) against current PRs using $B = 10$ quantile bins:
$$\text{PSI}_j = \sum_{b=1}^{10} \left(A_b - E_b\right) \cdot \ln\!\left(\frac{A_b}{E_b}\right)$$
where $E_b = \max(\text{expected\_pct}_b, 10^{-6})$ and $A_b = \max(\text{actual\_pct}_b, 10^{-6})$.

* **Thresholds:** `< 0.10` (`ok`), `0.10 – 0.25` (`warning`), `>= 0.25` (`alert`).
* **Governance Policy:** `auto_retrain_blocked = True` — drift alerts trigger human-in-the-loop review; auto-retraining on unverified incident labels is disabled.
* **Latest Report (`ml_artifacts/latest_psi_report.json`):** `overall_status = "ok"`, `max_psi = 0.00825` (`ld`), `alert_count = 0`, `warning_count = 0`.

---

### 5.4 Deterministic Reactive Root-Cause Correlation (`apps/api/app/services/correlation_engine.py`)

For each candidate PR $c$ within a `72`-hour lookback window before error $e$:

$$S(c, e) = w_t T(c, e) + w_f F(c, e) + w_d D(c, e) + w_r M(c, e)$$

Default weights: $w_t = 0.20,\; w_f = 0.40,\; w_d = 0.25,\; w_r = 0.15$.

1. **Temporal Decay $T(c, e)$** (half-life $\approx 18\text{ hours}$):
   $$T(c, e) = \exp\!\left(-0.0385 \cdot \Delta t_{\text{hours}}\right), \quad \Delta t_{\text{hours}} = \max\!\left(0, \frac{t_e - t_c}{3600}\right)$$
2. **Stack-Trace File & Symbol AST Overlap $F(c, e)$:**
   $$F(c, e) = \min\!\Big(1.0,\; 0.65 \cdot \min(1.0, \text{file\_hits}) + 0.35 \cdot \min(1.0, \text{symbol\_hits})\Big)$$
3. **Dependency Package Overlap $D(c, e)$:**
   $$D(c, e) = \max_{d \in \text{deps}(c),\; d.\text{pkg} \in \text{err\_text}} \begin{cases} 1.0 & \text{if } d.\text{semver\_bump\_type} \in \{\text{minor}, \text{patch}\} \\ 0.9 & \text{otherwise} \end{cases}$$
4. **Deployment Release Membership $M(c, e)$:**
   $$M(c, e) = \begin{cases} 1.0 & \text{if } c \in \text{target\_deployment.included\_pr\_ids} \\ 0.0 & \text{otherwise} \end{cases}$$

---

### 5.5 Stack-Trace Normalization & Deduplication (`apps/api/app/services/stack_parser.py`)

* Strips container prefixes (`/app/`, `/usr/src/app/`, `packages/target-demo-service/`), replaces UUIDs with `<UUID>` and integers with `<N>`.
* **Signature Hash:**
  $$\text{sig} = \text{"sig\_"} + \text{SHA256}\!\left(\text{error\_type} \mathbin{\Vert} \text{norm\_msg}_{[:160]} \mathbin{\Vert} \text{top\_3\_frames}\right)_{[:16]}$$

---

### 5.6 Grounded LLM Synthesis (`apps/api/app/services/llm_explainer.py`)

* Uses `instructor` with strict Pydantic structured outputs (`RootCauseSynthesis`), passing only the top-$k$ deterministically ranked candidates and raw diffs/dependency changelogs.
* **Uncertainty Flag Rule:**
  $$\text{uncertainty\_flag} = \big(S_{\text{top}} < 0.45\big) \;\lor\; \big(F_{\text{top}} = 0 \;\land\; D_{\text{top}} = 0\big)$$
* **Confidence Tiers:** `LOW` if `uncertainty_flag` is true; `HIGH` if $S_{\text{top}} \ge 0.72$; `MEDIUM` otherwise.

---

### 5.7 Benchmark Evaluation & Ablations (`apps/api/app/services/eval_runner.py`)

Evaluated across 15 fault-injection scenarios (`data/manifests/scenarios.json`):
* **Precision@1:** $\frac{1}{|Q|}\sum_{q \in Q} \mathbb{I}(\text{rank}_q = 1)$
* **Precision@3:** $\frac{1}{|Q|}\sum_{q \in Q} \mathbb{I}(\text{rank}_q \le 3)$
* **Mean Reciprocal Rank (MRR):** $\frac{1}{|Q|}\sum_{q \in Q} \frac{1}{\text{rank}_q}$

**Ablation Variants:**
1. `TraceLoop Full (T + F + D + M)` — weights `(0.20, 0.40, 0.25, 0.15)`
2. `Ablation: No Dependency (T + F + M)` — weights `(0.25, 0.55, 0.00, 0.20)`
3. `Baseline: Recency-Only (T only)` — weights `(1.00, 0.00, 0.00, 0.00)`
4. `Baseline: Change-Size-Only (la + ld)` — ranked by `(la + ld)` descending

---

## 6. Key API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/webhooks/github` | HMAC-SHA256 verified GitHub PR/push/deployment ingestion & manifest diff parser |
| `POST` | `/v1/errors` | Runtime error ingestion for `@traceloop/sdk` |
| `POST` | `/webhooks/sentry` | Sentry webhook adapter |
| `POST` | `/v1/analyze/pr/{pr_id}` | Proactive PR risk scoring & feature attribution |
| `POST` | `/v1/correlate/error/{error_id}` | Deterministic $S(c, e)$ ranking + grounded LLM root-cause synthesis |
| `POST` | `/v1/eval/run` | Executes 15 fault-injection scenarios & computes Precision@1, Precision@3, MRR, and ablations |
| `GET` | `/v1/mlops/registry` | Model registry state, metrics, and SHA-256 checksums |
| `POST` | `/v1/mlops/promote` / `/rollback` | Staged promotion (`shadow`/`production`) & one-click rollback |
| `GET` | `/v1/mlops/drift` | Live PSI feature drift report |

---

## 7. End-to-End System Flows

### 7.1 Proactive PR Risk Scoring Flow (Pre-Merge)

```mermaid
sequenceDiagram
    autonumber
    participant GH as "GitHub Webhook"
    participant API as "FastAPI /webhooks/github"
    participant MP as "Manifest Parser"
    participant ML as "Risk Engine (LogReg / LightGBM)"
    participant DB as "Change Graph DB"
    participant UI as "Next.js Console"

    GH->>API: "POST PR event + X-Hub-Signature-256"
    API->>API: "Verify HMAC-SHA256 signature"
    API->>MP: "Parse package.json / requirements.txt / pyproject.toml diffs"
    MP-->>API: "Structured DependencyDiff list (major/minor/patch)"
    API->>API: "Freeze 21-feature snapshot at pr_opened_at"
    API->>ML: "score_pr_features(snapshot)"
    ML->>ML: "Run active production model + shadow model"
    ML-->>API: "risk_score, risk_tier (LOW/MEDIUM/HIGH), top-10 attributions"
    API->>DB: "Persist PullRequest, Commit, ChangedFile, DependencyDiff"
    UI->>API: "Fetch PRs & risk attributions"
    API-->>UI: "Render PR risk badge & SHAP-style feature contributions"
```

**Step-by-Step Flow:**
1. GitHub sends a `pull_request` (or `deployment`) webhook to `POST /webhooks/github`, verified via `HMAC-SHA256`.
2. `manifest_parser.py` extracts SemVer dependency updates (`major`, `minor`, `patch`, `added`) from lockfiles and manifests.
3. The backend freezes the 21-feature vector (`feature_snapshot`) strictly at `pr_opened_at` / `ci_completed_at` (zero post-merge leakage).
4. `risk_engine.py` scores the PR using the active production model (Calibrated LightGBM) and logs the shadow model score (L2 Logistic Regression), returning `risk_score`, `risk_tier`, and per-feature attributions.
5. The Next.js `/pull-requests` page displays the risk tier and top contributing features.

---

### 7.2 Reactive Incident Correlation & Grounded LLM Flow (Post-Deploy)

```mermaid
sequenceDiagram
    autonumber
    participant SVC as "Target Demo Service"
    participant SDK as "@traceloop/sdk"
    participant API as "FastAPI /v1/errors & /v1/correlate"
    participant SP as "Stack Parser"
    participant CE as "Correlation Engine S(c,e)"
    participant LLM as "Grounded LLM (instructor)"
    participant UI as "Next.js Incidents UI"

    SVC->>SDK: "Runtime Exception thrown"
    SDK->>API: "POST /v1/errors (stack_trace, release_id, message)"
    API->>SP: "parse_stack_trace() & compute_error_signature()"
    SP-->>API: "Normalized frames + sig_<sha256[:16]>"
    API->>API: "Deduplicate ErrorEvent & detect spike"
    UI->>API: "POST /v1/correlate/error/{error_id}"
    API->>CE: "Query PRs in 72h window + target Deployment"
    CE->>CE: "Compute S(c,e) = 0.20*T + 0.40*F + 0.25*D + 0.15*M"
    CE-->>API: "Top-k ranked CandidateCauses + raw patches"
    API->>LLM: "synthesize_root_cause(error, top_k)"
    LLM-->>API: "RootCauseSynthesis (summary, citations, uncertainty_flag)"
    API-->>UI: "Render Change Graph + ranked suspects + grounded explanation"
```

**Step-by-Step Flow:**
1. When a runtime error occurs in `target-demo-service` (or any instrumented Node.js app), `@traceloop/sdk` sends the error payload to `POST /v1/errors`.
2. `stack_parser.py` strips container path prefixes, extracts file/symbol/line frames, normalizes UUIDs/numbers, and computes a deterministic `sig_<hash>` for deduplication.
3. On correlation (`POST /v1/correlate/error/{error_id}`), `correlation_engine.py` queries PRs within the `72`-hour lookback window and computes $S(c, e) = w_t T + w_f F + w_d D + w_r M$ dynamically at query time.
4. `llm_explainer.py` passes **only** the top-$k$ deterministically ranked candidates and raw diffs to Gemini / OpenAI / Anthropic via `instructor` (with a deterministic grounded fallback if no API key is configured), enforcing exact SHA/PR/file citations and setting `uncertainty_flag = True` when evidence is weak ($S < 0.45$ or $F=0 \land D=0$).

---

### 7.3 Offline Training, MLOps Governance & Drift Flow

```mermaid
flowchart TD
    A["data/scripts/download_datasets.py\n(10,000-row corpus + SHA-256)"] --> B["packages/ml/traceloop_ml/train.py\nStrict Time-Ordered 60/20/20 Split"]
    B --> C["Train L2 Logistic Regression\n(StandardScaler + C=1.0)"]
    B --> D["Train LightGBM + Isotonic Calibration\n(Calibrated on 20% Val Split)"]
    C --> E["MLflow Tracking + ml_artifacts/registry.json\n(ROC-AUC, PR-AUC, F1, Brier, SHA-256)"]
    D --> E
    B --> F["Save baseline_features.parquet\n(2,000-row reference slice)"]
    F --> G["GET /v1/mlops/drift\nCompute PSI across 10 quantile bins"]
    G -->|"PSI < 0.10"| H["Status: OK"]
    G -->|"0.10 <= PSI < 0.25"| I["Status: Warning"]
    G -->|"PSI >= 0.25"| J["Status: Alert\nHuman-in-the-Loop Review\n(Auto-Retrain Blocked)"]
```
