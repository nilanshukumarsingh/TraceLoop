# TraceLoop

**Explainable AI System for Code & Dependency Change-to-Incident Correlation**

TraceLoop correlates pull requests, commits, and dependency updates with production runtime incidents through a unified relational **Change Graph**, strict temporal-leakage controls, calibrated dual-model PR risk scoring, and grounded LLM root-cause synthesis.

---

## Repository Architecture

```text
traceloop/
├── apps/
│   ├── web/                  # Next.js 16 (App Router), React 19, Tailwind CSS v4, TanStack Table, Recharts, React Flow
│   └── api/                  # Python 3.12 + FastAPI, SQLAlchemy 2.0 (Async), Alembic, Pydantic v2, Instructor
├── packages/
│   ├── ml/                   # Scikit-Learn, LightGBM, MLflow governance, PSI drift detection
│   ├── sdk-node/             # Lightweight (<5KB) TypeScript runtime error-ingestion SDK (@traceloop/sdk)
│   └── target-demo-service/  # Fragile microservice + 15 scripted fault-injection scenarios
├── data/
│   ├── scripts/              # Automated downloaders for NASA PROMISE (JM1/CM1/KC1) & Kamei JIT SZZ + npm breaking-change enrichment
│   └── manifests/            # 15 fault-injection scenario manifests & ground-truth mappings
└── docker-compose.yml        # PostgreSQL 16, Redis, MLflow Server, FastAPI, Demo Service, Next.js 16
```

---

## Quick Start (Under 5 Minutes)

### Option A: Docker Compose (Full Stack)

```bash
cp .env.example .env
docker compose up --build -d
```

- **Frontend Console:** http://localhost:3000
- **FastAPI Docs:** http://localhost:8000/docs
- **MLflow UI:** http://localhost:5000
- **Demo Service:** http://localhost:8080/healthz

### Option B: Local Development

1. **Create Python virtual environment & install ML + API packages:**
   ```bash
   python -m venv .venv
   # Windows: .venv\Scripts\activate | macOS/Linux: source .venv/bin/activate
   pip install -e packages/ml -e apps/api
   ```

2. **Download real public datasets & train/calibrate ML models:**
   ```bash
   python data/scripts/download_datasets.py
   python -m traceloop_ml.train
   ```

3. **Start FastAPI backend (auto-creates schema & seeds 20 PRs + 15 scenarios):**
   ```bash
   cd apps/api
   uvicorn app.main:app --reload --port 8000
   ```

4. **Start Demo Service & Next.js 16 Console (in separate terminals):**
   ```bash
   node packages/target-demo-service/server.mjs
   npm --workspace=apps/web run dev
   ```

---

## Mathematical & MLOps Guarantees

- **Temporal Anti-Leakage:** Feature vectors $x_c$ are frozen strictly at `pr_opened_at` / `ci_completed_at`. Train/validation/test splits are strictly time-ordered. Missing CI coverage or reviewer metadata uses explicit indicator flags (`has_coverage`, `has_review_meta`).
- **Dual-Model Calibration:** L2-regularized Logistic Regression baseline ($\hat{p}_c = \sigma(\beta_0 + \sum \beta_j x_{cj})$) vs. Isotonic-calibrated LightGBM challenger, tracked in MLflow with dataset SHA-256 and artifact SHA-256 checksums.
- **PSI Drift Detection:** Population Stability Index alerts on feature drift ($\text{PSI} \ge 0.10$ warning, $\ge 0.25$ alert) without auto-retraining on unverified incident labels.
- **Deterministic Reactive Correlation:**
  $$S(c, e) = w_t T(c, e) + w_f F(c, e) + w_d D(c, e) + w_r M(c, e)$$
  combining temporal decay $T$, stack-trace AST/file overlap $F$, dependency package overlap $D$, and deployment release membership $M$.
- **Grounded LLM Synthesis:** Uses `instructor` with strict Pydantic structured outputs (`RootCauseSynthesis`), passing only the top-$k$ deterministically ranked candidates and enforcing exact SHA/PR/file citations.

---

## Key API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/webhooks/github` | HMAC-SHA256 verified GitHub PR/push/deployment ingestion & manifest diff parser |
| `POST` | `/v1/errors` | High-speed runtime error ingestion for `@traceloop/sdk` |
| `POST` | `/webhooks/sentry` | Sentry webhook adapter |
| `POST` | `/v1/analyze/pr/{pr_id}` | Proactive PR risk scoring & feature attribution |
| `POST` | `/v1/correlate/error/{error_id}` | Deterministic $S(c,e)$ ranking + grounded LLM root-cause synthesis |
| `POST` | `/v1/eval/run` | Executes 15 fault-injection scenarios & computes Precision@1, Precision@3, MRR, and ablations |
| `GET` | `/v1/mlops/registry` | Model registry state, metrics, and SHA-256 checksums |
| `POST` | `/v1/mlops/promote` / `/rollback` | Staged promotion (shadow/production) & one-click rollback |
| `GET` | `/v1/mlops/drift` | Live PSI feature drift report |
