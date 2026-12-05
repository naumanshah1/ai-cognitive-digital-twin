# AI Cognitive Digital Twin

An AI/ML research project for behavioural pattern analysis, productivity estimation, behavioural drift detection, personalized recommendations, and conditional what-if simulation.

- **Institution:** Nagarjuna College of Engineering and Technology, Bengaluru, Karnataka, India
- **Research Team:** Anas Mirza Baig, Arcot Sadiq Basha, Atharv Bhardwaj, Nauman Shah
- **Working Paper Title:** *AI Cognitive Digital Twin: An Agentic Framework for Behavioural Intelligence and Productivity Prediction*

---

## Current Status

- **Milestone 1 (Completed):** Initial environment, FastAPI application, configuration, and testing setup.
- **Milestone 2 (Completed):** Complete Dataset Engineering Pipeline:
  - Dataset schema definition (`0.1.0`) and Pydantic validation models.
  - Reproducible synthetic behavioural data generator with simulated baselines and shift scenarios.
  - Comprehensive data validation and markdown/JSON quality reporting.
  - Leakage-safe feature engineering (task completion, session utilization, 7-day lagged rolling metrics).
  - Strict chronological train/validation/test splitting (70% / 15% / 15%) without date overlap.
  - Preprocessing pipeline with training-fitted median imputation, IQR outlier clipping, and StandardScaler.
- **Milestone 3 (Completed):** Exploratory Data Analysis and Research-Grade Behavioural Clustering:
  - Statistical profiling across 4,500 records and 50 users (univariate, bivariate, temporal, and user heterogeneity).
  - Unsupervised feature selection strictly excluding targets (`productivity_score`), target-derived metrics, and identifiers.
  - Experiment A: Daily Behavioural Pattern Clustering ($N = 4,500$, candidate $k=2..8$; metric-optimal baseline $k=2$ with silhouette 0.1942, exploratory 3-state operational model $k=3$ with silhouette 0.1600 and mean ARI 1.0000).
  - Experiment B: User-Level Behavioural Profile Clustering ($N = 50$, candidate $k=2..6$; recommended primary model $k=2$ with silhouette 0.2997 and mean ARI 1.0000; exploratory candidate $k=3$ with silhouette 0.2170 and mean ARI 0.7910).
  - Neutral cluster profiling in original physical units (no clinical or psychological diagnostic claims).
  - Multi-seed stability analysis and publication-quality visualization exports.
- **Milestone 4 (Completed):** Regression-Based Productivity Prediction:
  - Strict leakage-safe continuous modeling excluding ground truth `productivity_score` and target-derived rolling aggregates.
  - Chronological 70% / 15% / 15% date splitting (Train: 3,150, Val: 650, Test: 700) with train-only preprocessing.
  - Evaluated Baselines: `DummyRegressor(strategy='mean')` (Val RMSE: 11.183, Val $R^2$: -0.0058) and Lag-1 Persistence Baseline $\hat{y}_{u,t} = y_{u,t-1}$ (Val RMSE: 14.687, Val $R^2$: -0.7349) with strict causal split boundary handling.
  - Evaluated Candidates: Linear Regression (Val RMSE: 7.369, $R^2$: 0.5633), Ridge Regression (Val RMSE: 7.369), Random Forest (Val RMSE: 7.667, $R^2$: 0.5272), Gradient Boosting (Val RMSE: 7.607, $R^2$: 0.5346).
  - Validation-based selection chose Linear Regression; final test evaluation achieved Test MAE: 5.645, Test RMSE: 6.965, Test $R^2$: 0.5862 (closely aligning with the empirical finite-sample Oracle benchmark of RMSE = 6.956).
  - Full automated test suite (90 passing tests).
- **Milestone 5 (Completed):** Temporal Modelling and LSTM Evaluation:
  - Genuine future-prediction task definition: day-ahead forecasting ($t \to t+1$) strictly isolating future contemporaneous features and preventing target leakage.
  - Leakage-safe chronological sliding sequence construction ($L=7$d default, $L=14$d comparative) with daily continuity enforcement and causal boundary context.
  - Fair, matched evaluation across Training-Mean (Val RMSE: 11.182, Test RMSE: 10.842), Lag-1 Persistence (Val RMSE: 14.687, Test RMSE: 13.799), and Lagged Ridge Regression (Val RMSE: 10.579, Test RMSE: 10.141).
  - Compact PyTorch LSTM architecture trained with Adam, MSE loss, early stopping, and checkpoint restoration on unseen validation loss.
  - Rigorous scientific assessment: Champion LSTM (14d lookback) achieved Test RMSE = 10.123 ($R^2$: 0.1259) vs. Lagged Ridge Test RMSE = 10.141 ($R^2$: 0.1227), demonstrating that recurrent architectures add no material benefit over simpler regularized linear models due to the conditional independence of daily fluctuations in the synthetic generator.
  - Full automated test suite (103 passing tests).
- **Milestone 6 (Completed):** Behavioural Drift Detection:
  - Longitudinal, per-user drift detection pipeline operating across 12 behavioural telemetry features (focus, sleep, interruptions, work sessions, task completion, stress, mood).
  - Strict causal sliding window formulation: 14-day historical reference baseline ($W_{\text{ref}}$) vs. 7-day recent comparison window ($W_{\text{cmp}}$) with causal isolation preventing future-data leakage.
  - Distribution metrics & hypothesis testing: Two-sample Mann-Whitney $U$ test, standardized effect size (Cohen's $d$), Earth Mover's Distance (Wasserstein metric), and Population Stability Index (PSI).
  - Multi-hypothesis safety: Benjamini–Hochberg False Discovery Rate (FDR) adjustment controlling multiple testing across all candidate features at $\alpha = 0.05$.
  - Explicit multi-tier decision policy: `STRONG_DRIFT` ($p_{\text{adj}} < 0.05$ with $|d| \ge 0.50$), `TENTATIVE_DRIFT` (moderate shift or large magnitude under review), `NO_DRIFT`, and `INSUFFICIENT_DATA`.
  - Controlled scenario benchmarking ($N=50$ users, $T=90$ days):
    - Stable Control: 3.50% false alarm rate (21/600 tests), strictly conforming to the theoretical $\alpha = 0.05$ limit.
    - Focus-Drop Scenario: 60.0% sensitivity (30/50 users flagged, Cohen's $d \approx -1.5$), with unaffected features maintaining 16.60% FPR.
    - Stress-Spike Scenario: 84.0% sensitivity (42/50 users flagged), with unrelated features maintaining 3.78% FPR.
    - Recovery Scenario: 64.0% shift detection during active perturbation, with 66.0% returning verified normalized to baseline upon withdrawal.
  - Responsible AI guardrails: strictly non-clinical framing (no burnout/depression diagnosis), neutral directionality, no causal assertions, and explicit sample sufficiency gating.
  - Full automated test suite (118 passing tests).
- **Milestone 7 (Completed):** Personalized Recommendations & What-If Simulation:
  - Evidence-based, deterministic recommendation engine (`app/ml/recommendations.py`) synthesizing multi-signal behavioral telemetry, detected drift alerts, and unsupervised cluster context across 7 operational categories: interruption management, session pacing, focus optimization, sleep recovery, stress pacing, task calibration, and data collection.
  - Explainable multi-factor priority scoring formula ($S = 0.35M + 0.30E + 0.20C + 0.15P$) combining effect magnitude, statistical evidence quality, goal relevance, and telemetry completeness into a transparent $[0.0, 1.0]$ score.
  - Responsible AI guardrails: deterministic duplicate suppression, cautious data collection prompts for insufficient observations ($N < 5$), non-clinical language safeguards (strictly prohibiting burnout/depression claims), and prominent disclaimers that suggestions are exploratory and non-diagnostic.
  - Transparent what-if simulation engine (`app/ml/simulation.py`) enabling counterfactual feature explorations with input validation, strict domain bounds checking, out-of-distribution (OOD) flagging, and source input immutability.
  - Task and target separation: explicit support for both retrospective productivity score estimation (Milestone 4 Linear Regression) and prospective day-ahead forecasting (Milestone 5 LSTM), strictly enforcing the forecast origin boundary to prevent future-data leakage.
  - Controlled experimental evaluation ($N=50$ users, $T=90$ days): baseline cohort produced 37 structured recommendations with 60.0% sensitivity on focus-drop cohorts; simulation scenarios demonstrated exact reproduction of baseline predictions ($\Delta = +0.00$), realistic sensitivity to focus, interruption, and sleep interventions, and appropriate OOD warnings for extreme modifications.
  - Non-causal counterfactual framing: model-generated differences are explicitly presented as conditional predictions under model assumptions, never as proven causal effects of real-world behavioral changes.
  - Full automated test suite (136 passing tests).
- **Milestone 8 (Completed):** Autonomous Behavioural Intelligence Agent via LangGraph & Google Gemini:
  - Genuine LLM-driven autonomous agent architecture orchestrated with **LangGraph** as the state machine execution engine, **LangChain** as the model integration layer, and **Google Gemini** (`gemini-2.5-flash`) as the LLM provider.
  - Graph State Machine Architecture: Request Validation $\to$ LLM Planning $\to$ Policy Check $\to$ Tool Execution $\to$ Progress Evaluation $\to$ Evidence Verification $\to$ Final Response Synthesis, using real LangGraph nodes, typed state, and conditional edges.
  - Real Tool Integration: 5 registered tools wrapping existing project capabilities (`get_behavioral_summary`, `detect_behavioral_drift`, `generate_recommendations`, `run_what_if_simulation`, `predict_productivity`).
  - Security & Safety Policy Layer: hard tool allowlist, strict cross-user data isolation (preventing unauthorized cross-user access), prompt injection defense (blocking `eval`, `exec`, `os.system`, `DROP TABLE`), non-overridable step/call budgets (`AGENT_MAX_STEPS=8`, `AGENT_MAX_TOOL_CALLS=5`), non-clinical guardrails (blocking burnout/depression claims), and non-causal simulation disclaimers.
  - Evidence-Grounded Verification: application-side `EvidenceVerifier` auditing all generated response claims against execution traces and tool outputs.
  - Transparent Dual Modes: supports both live Google Gemini execution (`AGENT_MODE=llm`) and pure deterministic rule fallback (`AGENT_MODE=deterministic`), with explicit response provenance labeling.
  - Live Gemini Tool Calling Verified: passed live Gemini connectivity and LangGraph tool execution test in 6.66s without exposing credentials.
  - 14-scenario controlled evaluation suite achieving 100.0% benchmark pass rate.
  - Full automated test suite (177 passing tests).
- **Milestone 9 (Completed):** FastAPI REST Backend and PostgreSQL Integration:
  - Production-grade FastAPI service integrating the LangGraph-orchestrated Gemini agent with relational persistence and security controls.
  - Relational Persistence: SQLAlchemy 2.x Declarative models for `users` and `agent_execution_records` with JSON telemetry storage and cascade relationships.
  - Database Migrations: Versioned Alembic schema migrations (`001_initial_schema.py`) validated for both clean forward upgrades and rollbacks.
  - Dual-Tier Health Monitoring: Strict architectural separation between service liveness (`GET /health`) and subsystem readiness (`GET /health/ready`), verifying database and ML readiness without exposing credentials or SQL tracebacks.
  - Authentication & Authorization: Maintainable Bearer token / API-key dependencies with cryptographic key hashing and explicit caller-to-telemetry ownership verification.
  - Security & Reliability: Cross-user data isolation, in-memory sliding-window request throttling (HTTP 429), safe error serialization, and non-clinical/non-causal guardrails.
  - Full automated test suite (197 passing tests across all Milestones 1–9).
- **Milestone 10 (Completed):** Full React Frontend Dashboard:
  - Responsive Single-Page Application (SPA) built with React 19, TypeScript 5, Vite, and Tailwind CSS v4.
  - Real FastAPI Contract Integration: Direct binding to `/health`, `/health/ready`, `/api/v1/users/me`, `/api/v1/agent/run`, `/api/v1/agent/history`, and `/api/v1/agent/history/{request_id}`.
  - Interactive Visualizations: Recharts-powered observed metric charts and baseline-versus-simulated productivity comparison charts with explicit non-causal disclaimers.
  - Automated Quality Assurance: 19 Vitest unit/integration tests (100% pass rate), strict TypeScript type checking (`tsc -b`), production Vite build, and 197 full repository backend tests.
- **Commercial Product Transformation (Completed):**
  - Partitioned 3-tier product architecture: Public Marketing (`/`), User Workspace (`/app/*`), and Admin Console (`/admin/*`).
  - Production-grade authentication: OWASP-compliant PBKDF2-HMAC-SHA256 password hashing and cryptographically signed HS256 JWT tokens with server-enforced role-based access control (RBAC).
  - Regular user workspace completely sanitized of internal infrastructure diagnostics, focused on personal behavioural intelligence.
  - Dedicated admin console displaying live PostgreSQL connection pool metrics, cognitive engine diagnostics, user account management, and multi-tenant audit logs.
  - Context & identity consistency: regular users strictly isolated to authorized records, blocking cross-tenant queries with HTTP 403.
  - Verified across 33 backend pytest tests, 24 frontend Vitest tests, clean production build, and automated browser subagent validation.

---

## Requirements

- Windows 10/11 (or Linux/macOS)
- Python 3.11+ (verified on Python 3.12)
- PostgreSQL 19 (or PostgreSQL 15+) for primary application persistence (`cognitive_twin`) and live DB integration verification (`cognitive_twin_test`)
- Node.js 18+ and npm (for the React + TypeScript frontend)
- Git

---

## Fresh Windows Setup

Create and activate a virtual environment:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install backend dependencies:

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Create local configuration (never commit `.env`):

```powershell
Copy-Item .env.example .env
```

Apply PostgreSQL database migrations (`001_initial_schema` through `005_execution_snapshots`):

```powershell
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe current
```

Install frontend dependencies and verify configuration:

```powershell
cd frontend
npm install
Copy-Item .env.example .env
```

For full production configuration, PostgreSQL provisioning, backup/restore (`pg_dump` / `pg_restore`), health checks, and single-instance rate-limiter deployment constraints, see [docs/OPERATIONS_AND_PRODUCTION.md](docs/OPERATIONS_AND_PRODUCTION.md). For step-by-step live Windows demo startup and pre-release checks, see [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md) and [docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md).

---

## Run Tests

Run the full backend suite (SQLite unit/ML/API suites; PostgreSQL suites automatically activate when `TEST_POSTGRES_URL` is configured):

```powershell
.\.venv\Scripts\python.exe -m pytest -q --tb=short
```

Run live PostgreSQL migration compatibility and full-stack integration tests against the disposable `cognitive_twin_test` database:

```powershell
$env:TEST_POSTGRES_URL="postgresql+psycopg://<app_user>:<app_password>@127.0.0.1:5432/cognitive_twin_test"
$env:ALLOW_TEST_POSTGRES_RESET="1"
.\.venv\Scripts\python.exe -m pytest tests/test_postgres_migration_compatibility.py tests/test_postgres_live_integration.py -v --tb=short
```

Run frontend unit/integration tests and production build verification:

```powershell
cd frontend
npm test -- --run
npm run build
```

---

## Dataset Taxonomy & Runtime Provenance

The platform maintains strict boundaries across **five** data categories:

1. **Synthetic Offline Training Cohort (`data/synthetic/behavioral_records.csv`):** 4,500 simulated user-day observations (`50` users × `90` days, `seed=42`).
2. **Processed Chronological Splits (`data/processed/`):** Leakage-audited `train` (`3,150`), `val` (`650`), and `test` (`700`) partitions with training-fitted medians, IQR bounds, and `StandardScaler`.
3. **Scenario-Perturbed Synthetic Validation Cohorts:** Programmatic drift cohorts (`focus_drop`, `stress_spike`, recovery cohort).
4. **Frontend Demo Personas (`frontend/src/services/demoData.ts`):** Client-side synthetic personas strictly gated behind explicit Demo Mode opt-in (`isExplicitDemo === true`).
5. **Real Persisted User Telemetry (`behavioral_telemetry`):** Authenticated user-owned observations via `/api/v1/telemetry` endpoints (`real_user_telemetry`).

- **Offline Artifacts vs. Live Runtime (`ToolExecutionContext`):** Saved `.joblib` regressors and `.pt` LSTMs (`lookback=7` and champion `lookback=14`) reside in `artifacts/` for offline research benchmarks. At runtime, `app.agent.tools.ToolExecutionContext` does **not** load `.joblib`/`.pt` files from disk; instead it fits a fresh `LinearRegression` and `ProductivityLSTM` (`lookback=7`, `hidden_dim=32`, `epochs=5`) in memory on the synthetic baseline cohort (`seed=42`). Predictive models are never trained on individual users' real telemetry (`training_data_source = "synthetic_cohort"`, `data_source = "real_user_telemetry"`).

---

## Data Pipeline CLI Usage (Milestone 2)

The data engineering pipeline provides an integrated CLI for data generation, validation, and end-to-end preprocessing:

### 1. Generate Synthetic Behavioural Records

```powershell
python -m app.data_pipeline.cli generate --users 50 --days 90 --seed 42 --output data/synthetic/behavioral_records.csv --overwrite
```

### 2. Validate Dataset and View Quality Report

```powershell
python -m app.data_pipeline.cli validate --input data/synthetic/behavioral_records.csv --report data/data_quality_report.json
```

### 3. Run End-to-End Pipeline

```powershell
python -m app.data_pipeline.cli run-all --users 50 --days 90 --seed 42 --output-dir data --overwrite
```

---

## EDA & Behavioural Clustering (Milestone 3)

Execute the complete EDA, feature selection, daily clustering, and user-level clustering workflow:

```powershell
python scripts/run_milestone3.py --users 50 --days 90 --seed 42
```

This generates:
- Research Reports:
  - `research/experiments/milestone3/eda_report.md`
  - `research/experiments/milestone3/feature_selection.md`
  - `research/experiments/milestone3/clustering_report.md`
  - `research/experiments/milestone3/experiment_metadata.json`
- Visualization Charts (`research/experiments/milestone3/results/`):
  - `feature_distributions.png`, `correlation_matrix.png`, `missingness_overview.png`, `temporal_trends.png`, `user_heterogeneity.png`
  - `daily_elbow_and_silhouette.png`, `daily_pca_clusters_k2.png`, `daily_pca_clusters_k3.png`
  - `user_elbow_and_silhouette.png`, `user_pca_clusters_k2.png`, `user_pca_clusters_k3.png`
- Trained Model Artifacts:
  - `artifacts/daily_kmeans_k2.joblib`, `artifacts/daily_kmeans_k3.joblib`
  - `artifacts/user_kmeans_k2.joblib`, `artifacts/user_kmeans_k3.joblib`

---

## Productivity Regression (Milestone 4)

Execute the complete chronological regression training, candidate selection, test evaluation, and diagnostic reporting:

```powershell
python scripts/run_milestone4.py --users 50 --days 90 --seed 42
```

This generates:
- Research Reports:
  - `research/experiments/milestone4/regression_report.md`
  - `research/experiments/milestone4/experiment_metadata.json`
- Diagnostic Charts (`research/experiments/milestone4/results/`):
  - `actual_vs_predicted.png` (validation scatter plot against 1:1 diagonal)
  - `residuals_vs_predicted.png` (heteroscedasticity inspection)
  - `residuals_distribution.png` (residual normality fit)
  - `feature_importance_or_coefficients.png` (standardized predictor weights)
  - `model_comparison_metrics.png` (train vs. validation RMSE and $R^2$)
- Trained Model Artifacts:
  - `artifacts/dummy_mean_baseline.joblib`
  - `artifacts/linear_regression.joblib`
  - `artifacts/ridge_regression_l2.joblib`
  - `artifacts/random_forest_regressor.joblib`
  - `artifacts/gradient_boosting_regressor.joblib`
  - `artifacts/selected_productivity_regressor.joblib`

---

## Temporal Modelling & LSTM Evaluation (Milestone 5)

Execute the complete chronological sliding-window dataset construction, baseline benchmarking, PyTorch LSTM training, validation-based model selection, and test evaluation:

```powershell
python scripts/run_milestone5.py --users 50 --days 90 --seed 42 --lookback 7 --compare_lookback 14
```

This generates:
- Research Report:
  - `research/experiments/milestone5/temporal_modeling_report.md`
  - `research/experiments/milestone5/experiment_metadata.json`
- Publication Diagnostic Charts (`research/experiments/milestone5/results/`):
  - `loss_curves.png` (PyTorch train/validation MSE loss trajectory and early stopping checkpoint)
  - `forecasting_model_comparison.png` (Validation and test RMSE across Mean, Persistence, Ridge, and LSTMs)
  - `actual_vs_predicted.png` (Test set actual vs. forecasted productivity scores)
  - `residuals_distribution.png` (Test forecast error distribution and mean zero alignment)
- Trained PyTorch Model Artifacts:
  - `artifacts/lstm_forecaster_l7.pt`
  - `artifacts/lstm_forecaster_l14.pt`

---

## Behavioural Drift Detection (Milestone 6)

Execute the end-to-end multi-scenario behavioural drift detection experiments across Stable Control, Focus-Drop, Stress-Spike, and Recovery scenarios:

```powershell
python scripts/run_milestone6.py --users 50 --days 90 --seed 42 --ref-window 14 --cmp-window 7
```

This generates:
- Research Report & Metadata:
  - `research/experiments/milestone6/behavioural_drift_report.md`
  - `research/experiments/milestone6/experiment_metadata.json`
- Publication Diagnostic Charts (`research/experiments/milestone6/results/`):
  - `reference_vs_monitoring_distributions.png` (Kernel density and histogram comparison across baseline and monitoring windows)
  - `drift_timeline.png` (Longitudinal Cohen's $d$ trajectory and drift state transitions for sample user)
  - `scenario_performance_summary.png` (Target detection sensitivity vs. false alarm rates across all evaluated scenarios)

---

## Personalized Recommendations & What-If Simulation (Milestone 7)

Execute the end-to-end recommendation engine evaluation and what-if simulation suite across baseline and perturbed cohorts:

```powershell
python scripts/run_milestone7.py --users 50 --days 90 --seed 42
```

This generates:
- Research Report & Metadata:
  - `research/experiments/milestone7/recommendation_simulation_report.md`
  - `research/experiments/milestone7/experiment_metadata.json`
- Publication Diagnostic Charts (`research/experiments/milestone7/results/`):
  - `recommendations_by_category.png` (Distribution of generated recommendations and mean priority scores across categories)
  - `simulated_productivity_deltas.png` (Before-and-after predicted productivity scores across counterfactual scenarios)
  - `what_if_sensitivity_tornado.png` (Sensitivity analysis of productivity predictions to behavioral modifications)

---

## Autonomous Agentic AI System (Milestone 8+)

The system features an autonomous agent orchestrated with **LangGraph** and integrated with **Google Gemini** (`gemini-3.5-flash-lite` recommended default; configurable via `LLM_MODEL`), with explicit timeout/retry bounds (`LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES`) and transparent deterministic fallback (`llm:deterministic_fallback`).

### 1. Execute Benchmark Evaluation (14 Controlled Scenarios)

```powershell
python scripts/run_milestone8.py --users 50 --days 90 --seed 42
```

### 2. Verify Live Gemini Tool Calling (Bounded Connectivity Check)

```powershell
python scripts/verify_live_gemini.py
```

### 3. Programmatic Usage (Python)

```python
from app.agent import CognitiveTwinAgent, AgentRequest

# Instantiate agent (defaults to live Gemini if GEMINI_API_KEY is configured, or mode="deterministic")
agent = CognitiveTwinAgent(mode="llm")

# Execute natural-language request through LangGraph
response = agent.run(AgentRequest(
    request_id="demo-001",
    query="Review longitudinal drift and simulate what happens if focus duration increases by 1 hour",
    user_id="synthetic_0001",
    simulation_params={"focus_duration_hours": 1.0},
))

print("Status:", response.status.value)
print("Summary:", response.summary)
print("Findings:", response.findings)
print("Trace Steps:", len(response.execution_trace))
```

---

---

## Database Migrations & Backend API

### 1. Database Setup & Migrations (PostgreSQL 19 / Alembic)

Ensure `DATABASE_URL` is configured in `.env` pointing to PostgreSQL (revisions `001_initial_schema` through `005_execution_snapshots`). SQLite fallback is rejected at startup outside `development`/`test` environments. Then apply migrations:

```powershell
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe current
```

To inspect migration history or rollback one revision:
```powershell
.\.venv\Scripts\alembic.exe history
.\.venv\Scripts\alembic.exe downgrade -1
```

### 2. Start the FastAPI Service

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open in your browser (note: `/docs`, `/redoc`, and `/openapi.json` are enabled in `development`/`test` only and disabled automatically in `staging`/`production`):
- Liveness Probe: [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health)
- Readiness Probe: [http://127.0.0.1:8000/health/ready](http://127.0.0.1:8000/health/ready)
- Interactive OpenAPI Documentation (dev/test): [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- ReDoc Documentation (dev/test): [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)

### 3. API Endpoints Overview

| Method | Endpoint | Description | Auth Required |
| :--- | :--- | :--- | :---: |
| `GET` | `/health` | Immediate service liveness and running version | No |
| `GET` | `/health/ready` | Subsystem readiness (database ping/dialect and ML runtime state) | No |
| `POST` | `/api/v1/auth/register` | Create standard user account (`role="user"`) and return signed JWT | No |
| `POST` | `/api/v1/auth/login` | Authenticate credentials and issue signed HS256 JWT | No |
| `POST` | `/api/v1/auth/logout` | Revoke active JWT in PostgreSQL `revoked_tokens` table | Bearer JWT / API Key |
| `POST` | `/api/v1/auth/change-password` | Update password, bump `token_version`, revoke active JWT | Bearer JWT / API Key |
| `POST` | `/api/v1/telemetry` & `/batch` | Ingest validated user-owned behavioural telemetry | Bearer JWT / API Key |
| `GET` | `/api/v1/telemetry/insights`, `/drift`, `/recommendations` | Real-user analytics, drift (Mann-Whitney U + BH-FDR), recommendations | Bearer JWT / API Key |
| `GET` / `POST` | `/api/v1/telemetry/simulation/baseline`, `/simulate` | Persisted baseline retrieval & rate-limited counterfactual simulation | Bearer JWT / API Key |
| `POST` | `/api/v1/agent/run` | Executes LangGraph agent workflow and persists full execution snapshot | Bearer JWT / API Key |
| `GET` | `/api/v1/users/me` | Current authenticated principal profile and authorized scope | Bearer JWT / API Key |
| `GET` | `/api/v1/agent/history` & `/{request_id}` | User-scoped execution audit history and full persisted snapshot detail | Bearer JWT / API Key |
| `GET` / `PATCH` | `/api/v1/admin/*` | Administrator overview, user RBAC management, audit logs, pool & health probes | Admin Role Required |

### 4. Example API Request (cURL)

Register/sign in via `/api/v1/auth/login` to obtain a JWT bearer token, then invoke `/api/v1/agent/run`:

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/agent/run" \
  -H "Authorization: Bearer <your_jwt_access_token>" \
  -H "Content-Type: application/json" \
  -d '{
    "goal": "Review behavioural drift and summarize operational recommendations"
  }'
```

### 5. Run Backend & Integration Benchmarks

```powershell
.\.venv\Scripts\python.exe scripts/run_milestone9.py --seed 42
```

---

## Frontend Dashboard (React & TypeScript)

The responsive single-page application dashboard is built with **React 19**, **TypeScript**, **Vite**, **Tailwind CSS v4**, and **Recharts**.

### 1. Frontend Prerequisites & Installation

Ensure Node.js 18+ and npm are installed:

```powershell
cd frontend
npm install
```

### 2. Frontend Environment Configuration

Create a `.env` file inside `frontend/` (or copy from `frontend/.env.example`):

```bash
VITE_API_BASE_URL=http://127.0.0.1:8000
```

> **Security Note — No Secrets in Browser Builds:** All `VITE_*` variables are bundled into client-side JavaScript. Never place database passwords, signing secrets, dev tokens, or Gemini API keys inside `frontend/.env`.

### 3. Running the Full Stack Locally

**Terminal 1 — Start the FastAPI Service:**
```powershell
# In project root with .venv active:
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Terminal 2 — Start the React Development Server:**
```powershell
cd frontend
npm run dev
```

Open your browser at [http://127.0.0.1:5173](http://127.0.0.1:5173).

### 4. Authentication & Role-Based Access Control

The application enforces cryptographic PBKDF2-HMAC-SHA256 + signed HS256 JWT authentication across partitioned routes:
- **Public Experience (`/`):** Landing page, registration (`/signup`), login (`/signin`), terms of service (`/terms`), and privacy policy (`/privacy`).
- **User Workspace (`/app/*`):** Consumer behavioural workspace isolated strictly to the authenticated user's persisted PostgreSQL telemetry (zero backend infrastructure diagnostics). An explicit **Demo Environment** toggle allows previewing client-side synthetic personas (`isExplicitDemo === true`) clearly labelled as synthetic.
- **Admin Console (`/admin/*`):** Role-gated operational console displaying live PostgreSQL connection pool metrics, engine diagnostics, user account management, and multi-tenant execution snapshots.

### 5. Application Experiences & Routes

- **Public Routes:** Landing (`/`), Sign In (`/signin`), Sign Up (`/signup`), Privacy Policy (`/privacy`), Terms of Use (`/terms`).
- **Regular User Routes (`/app/*`):** Overview (`/app`), Behavioural Insights (`/app/insights`), Drift Detection (`/app/drift` — Mann-Whitney U with Benjamini-Hochberg FDR, Cohen's d, Wasserstein EMD, and PSI), Recommendations (`/app/recommendations`), What-if Simulation (`/app/simulation`), AI Agent Workspace (`/app/agent`), Execution History (`/app/history`), Account & Settings (`/app/settings`).
- **Administrator Routes (`/admin/*`):** Admin Overview (`/admin`), System Health (`/admin/health`), User Directory (`/admin/users`), Audit Trail (`/admin/audit`), Model & Engine Analytics (`/admin/analytics`), Security & Governance (`/admin/security`), System Configuration (`/admin/configuration`).

### 6. Frontend Testing & Production Build

```powershell
cd frontend

# Run automated Vitest test suite (77 tests across 13 suites)
npm test -- --run

# Run TypeScript type check and production Vite bundle build
npm run build
```

---

## Known Limitations

- **Process-Local Rate Limiter:** Built-in request throttling (`RATE_LIMIT_BACKEND=memory`) tracks windows in single-process Python memory. Production multi-worker or multi-instance deployments must either run a single API worker behind a reverse proxy or enforce shared rate limits at the reverse proxy / API gateway (Nginx, Envoy, Cloudflare, etc.). See [docs/OPERATIONS_AND_PRODUCTION.md](docs/OPERATIONS_AND_PRODUCTION.md).
- **External LLM Dependency:** `AGENT_MODE=llm` depends on external Google Gemini API availability and quota; transient upstream `503 UNAVAILABLE`, timeout, or rate-limit responses automatically fall back to rule-based deterministic execution (`llm:deterministic_fallback`) with explicit provenance labeling.
- **Monitoring & Scheduled Backups:** Readiness probes (`/health/ready`) and manual `pg_dump`/`pg_restore` backup procedures are verified, whereas automated scheduled cron backups and external APM/alerting pipelines are deployment responsibilities not bundled inside this repository.

---

## Research Integrity & Documentation

Detailed experimental documentation is located in `research/experiments/`:
- [Data Dictionary](file:///research/experiments/data_dictionary.md): Field definitions, data types, valid ranges, nullability, and leakage roles.
- [Dataset Provenance](file:///research/experiments/dataset_provenance.md): Simulation parameters, heuristic formulas, missingness mechanisms, and scientific limitations.
- [Experiment Protocol](file:///research/experiments/experiment_protocol.md): Experimental baseline parameters, chronological split protocols, and reproducibility standards.
- [EDA Report](file:///research/experiments/milestone3/eda_report.md): Statistical profiling, correlation matrices, and heterogeneity metrics.
- [Feature Selection Rationale](file:///research/experiments/milestone3/feature_selection.md): Unsupervised feature configurations and exclusion justifications.
- [Clustering Report](file:///research/experiments/milestone3/clustering_report.md): Candidate $k$ evaluation, unscaled cluster profiles, stability audits, and responsible AI limitations.
- [Productivity Regression Report](file:///research/experiments/milestone4/regression_report.md): Regression modeling, validation model selection, test evaluation against theoretical noise floor, and causal disclaimers.
- [Temporal Modelling & LSTM Evaluation Report](file:///research/experiments/milestone5/temporal_modeling_report.md): Day-ahead chronological forecasting, leakage-safe sequence sliding windows, matched baselines vs. PyTorch LSTM, and empirical value-add findings.
- [Behavioural Drift Detection Report](file:///research/experiments/milestone6/behavioural_drift_report.md): Longitudinal per-user drift detection, multi-window causal isolation, Mann-Whitney U testing with FDR correction, controlled perturbation sensitivity, and return-to-baseline normalization.
- [Recommendation & Simulation Report](file:///research/experiments/milestone7/recommendation_simulation_report.md): Evidence-based recommendation engine, multi-factor priority scoring, non-clinical safeguards, what-if counterfactual simulation, out-of-distribution detection, and non-causal research limitations.
- [Agentic AI Framework Report](file:///research/experiments/milestone8/agent_framework_report.md): Autonomous agent architecture, LangGraph state machine workflow, Google Gemini integration, application-level policy enforcement, 14-scenario evaluation results, and ethical AI guardrails.
- [Backend Architecture & PostgreSQL Integration Report](file:///research/experiments/milestone9/backend_integration_report.md): Production-grade FastAPI backend, PostgreSQL / SQLAlchemy 2.x persistence, Alembic migrations, dual-tier health probes, API authentication, and benchmark evaluation results.
- [Frontend Dashboard & Visual Intelligence Report](file:///research/experiments/milestone10/frontend_dashboard_report.md): Responsive React 19 / TypeScript single-page application, Recharts data visualizers, full 8-page module integration, accessibility compliance, and 19-scenario automated frontend test results.
- [Commercial Product Transformation Report](file:///research/experiments/product_redesign/commercial_product_transformation_report.md): Comprehensive report detailing the commercial product redesign, partitioned 3-tier UX, PBKDF2/JWT authentication, server-enforced RBAC, identity consistency resolution, and full empirical verification results.

> **Statement of Academic Integrity:**
> Synthetic experiments, real observations, predictions, and causal claims are documented and reported separately. Performance metrics obtained on synthetic datasets demonstrate pipeline correctness and rule recovery, not validated human psychology. Cluster assignments represent objective numerical groupings of behavioral proxies, never psychological or psychiatric diagnoses. Standardized regression coefficients and recurrent neural weights reflect statistical associations, not causal guarantees. Forecasters must never be used as measures of an individual's intrinsic worth, capability, or clinical state. What-if simulation prediction differences represent hypothetical model calculations under specific assumptions, not established real-world intervention outcomes. Autonomous agent plans and outputs are bounded by application-side security policies and evidence verification.
