# Release Verification & Readiness Checklist

Pre-release gate checklist for **AI Cognitive Digital Twin** (PostgreSQL 19 + FastAPI + React/Vite + LangGraph/Gemini).

---

## 1. Environment & Configuration Hygiene
- [ ] `.env` is ignored by Git (`git check-ignore -v .env`) and contains no committed secrets in Git history.
- [ ] Outside `development`/`test` (`APP_ENV=staging|production`):
  - [ ] `API_AUTH_SECRET` is a strong random secret (>= 32 chars, >= 8 unique chars).
  - [ ] `DATABASE_URL` points to PostgreSQL (SQLite and placeholder DB passwords are rejected cleanly).
  - [ ] `API_ALLOWED_ORIGINS` specifies explicit non-wildcard frontend origin(s).
  - [ ] `ALLOW_DEV_TOKENS=false`.
  - [ ] `AGENT_MODE` is `llm` or `deterministic` (`mock` is prohibited).
  - [ ] `/docs`, `/redoc`, and `/openapi.json` are disabled automatically in staging/production.
- [ ] `frontend/.env` contains only public client configuration (`VITE_API_BASE_URL`), with zero backend secrets or Gemini API keys.

## 2. Database & Migration Verification
- [ ] PostgreSQL role `cognitive_twin_app` is configured with least privilege (`NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`).
- [ ] `alembic current` reports `005_execution_snapshots (head)` on `cognitive_twin`.
- [ ] `/health/ready` returns HTTP `200` with `"dialect": "postgresql"` when healthy and HTTP `503` without credentials/SQL leaks when unreachable.
- [ ] Logical backup (`pg_dump -Fc`) and clean test restore (`pg_restore`) succeed with matching table row counts and `alembic_version`.

## 3. Automated Quality Gates
- [ ] **PostgreSQL Live Compatibility & Integration Tests** (`cognitive_twin_test`):
  ```powershell
  $env:TEST_POSTGRES_URL="postgresql+psycopg://<app_user>:<app_password>@127.0.0.1:5432/cognitive_twin_test"
  $env:ALLOW_TEST_POSTGRES_RESET="1"
  .\.venv\Scripts\python.exe -m pytest tests/test_postgres_migration_compatibility.py tests/test_postgres_live_integration.py -v
  ```
- [ ] **Full Backend Regression Suite** (`tests/`): `pytest -q --tb=short` passes with zero failures/skips.
- [ ] **Frontend Tests & Production Bundle**: `npm test -- --run` and `npm run build` (`tsc -b && vite build`) pass cleanly inside `frontend/`.

## 4. AI Provider & Dataset Integrity
- [ ] Offline model artifacts in `artifacts/` (`*.joblib`, `lstm_forecaster_l7.pt`, `lstm_forecaster_l14.pt`) and research experiment outputs remain intact.
- [ ] Dataset provenance and synthetic-cohort vs. real-telemetry separation tests pass (`tests/test_dataset_reproducibility_and_provenance.py`).
- [ ] Live Gemini integration (`LLM_MODEL=gemini-3.5-flash-lite`) passes or deterministic fallback (`llm:deterministic_fallback`) is verified if upstream capacity is unavailable.

## 5. Browser & Operational Sign-Off
- [ ] Chrome E2E verifies registration, empty state, populated telemetry, overview, insights, drift (Mann-Whitney U + BH-FDR), recommendations, simulation, agent workspace, execution history modal, admin RBAC, logout JWT revocation, zero console errors, and mobile viewport layout without horizontal overflow.
- [ ] Single-instance rate-limiter constraint (`RATE_LIMIT_BACKEND=memory`, `--workers 1` or reverse-proxy limiting) is accounted for in deployment topology.
- [ ] No stray temporary server processes or unintended workspace files remain running or untracked.
