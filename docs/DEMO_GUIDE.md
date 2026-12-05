# Windows Live Demonstration Runbook & Guide

This runbook covers everything required to launch, verify, walk through, shut down, and recover the **AI Cognitive Digital Twin** live demonstration on Windows with PostgreSQL 19 and Google Gemini (`gemini-3.5-flash-lite`).

---

## 1. Prerequisites & Pre-Flight Checks (Windows PowerShell)

### Check PostgreSQL 19 Service & Connectivity

```powershell
# Confirm PostgreSQL Windows service is Running
Get-Service postgresql-x64-19

# If stopped, start it cleanly from an elevated PowerShell prompt:
# Start-Service postgresql-x64-19

# Verify server accepts connections
& "C:\Program Files\PostgreSQL\19\bin\pg_isready.exe" -h 127.0.0.1 -p 5432
```

### Verify Backend Environment & Alembic Revision

```powershell
cd C:\Users\nauma\OneDrive\Desktop\ai-cognitive-digital-twin

# Confirm virtual environment Python, Gemini config (without printing key), and DB revision
.\.venv\Scripts\python.exe -c "from app.core.config import get_settings; s=get_settings(); print('env=', s.app_env, 'model=', s.llm_model, 'mode=', s.agent_mode, 'has_gemini_key=', bool(s.effective_gemini_api_key))"
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe current
```

Expected: `model= gemini-3.5-flash-lite`, `mode= llm`, `has_gemini_key= True`, and `005_execution_snapshots (head)`.

---

## 2. Startup Procedure (Two Terminals)

### Terminal 1 — Start FastAPI Backend (`http://127.0.0.1:8000`)

```powershell
cd C:\Users\nauma\OneDrive\Desktop\ai-cognitive-digital-twin
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --log-level info
```

Verify readiness in a quick browser or HTTP check:
- `http://127.0.0.1:8000/health` -> `{"status": "ok", ...}`
- `http://127.0.0.1:8000/health/ready` -> `"status": "ready"`, `"dialect": "postgresql"`

### Terminal 2 — Start React Frontend (`http://127.0.0.1:5173`)

Ensure `frontend/.env` sets `VITE_API_BASE_URL=http://127.0.0.1:8000`, then run:

```powershell
cd C:\Users\nauma\OneDrive\Desktop\ai-cognitive-digital-twin\frontend
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open Chrome at: **[http://127.0.0.1:5173](http://127.0.0.1:5173)**

---

## 3. Reproducible Demo Account & Synthetic Telemetry Provisioning

Use `scripts/prepare_demo_env.py` to register (or reuse) a clearly labelled synthetic presenter account (`Synthetic Demo Presenter (Seed 42)`), generate 28 days (`seed=42`, `scenario=focus_drop`) via `app.services.synthetic_data.generate_synthetic_data`, ingest through `POST /api/v1/telemetry/batch` into PostgreSQL, verify cross-module API consistency, and optionally execute a live Gemini query and prepare an admin presenter account:

```powershell
# Prompted interactively for passwords (recommended so secrets stay out of shell history):
.\.venv\Scripts\python.exe scripts/prepare_demo_env.py `
  --base-url http://127.0.0.1:8000 `
  --days 28 --seed 42 --scenario focus_drop `
  --run-live-agent `
  --admin-email admin.presenter@cognitivetwin.local `
  --promote-admin-local
```

> **Note:** `scripts/prepare_demo_env.py` is idempotent. Running it multiple times against the same account reuses existing user registration and deduplicates identical synthetic `event_id` keys cleanly. It never alters unrelated accounts.

---

## 4. Recommended 10-Step Live Presentation Sequence

1. **Public Landing Page (`/`) & Legal Disclosures (`/privacy`, `/terms`):** Show value proposition, Mann-Whitney U + Benjamini-Hochberg FDR drift methodology, Responsible AI boundaries, and separation between persisted telemetry and synthetic benchmarks.
2. **Registration / Login (`/signup`, `/signin`):** Register a fresh user live (or sign in as `demo.presenter@cognitivetwin.local`). If showing a brand-new account first, confirm clean empty-state messaging with zero fabricated charts.
3. **Personal Overview (`/app`):** Confirm telemetry count (`28` persisted observations), focus vs. work session trends, and 7D/14D/30D window selector.
4. **Behavioural Insights (`/app/insights`):** Highlight period averages (`avg_productivity`, `focus_duration_hours`), completeness metrics, and observed longitudinal charts.
5. **Drift Detection (`/app/drift`):** Walk through the `14D` reference baseline vs. `7D` comparison window (`strong_drift` in the `focus_drop` cohort), showing Mann-Whitney U adjusted $p$-values, Cohen's $d$, and PSI — strictly framed as non-clinical observations.
6. **Recommendations Action Centre (`/app/recommendations`):** Show prioritized explainable rules tied directly to `observed_evidence`, complete with non-clinical disclaimers.
7. **What-if Simulation (`/app/simulation`):** Select a counterfactual preset (e.g., *Protect Focus Time*) -> *Run Model Simulation*, highlight `training_data_source: synthetic_cohort` vs. `data_source: real_user_telemetry`, and explicitly emphasize the non-causal disclaimer (`Persisted: false`).
8. **AI Agent Workspace (`/app/agent`):** Submit a natural-language goal (e.g., *"Analyze my productivity patterns and drift over the last 14 days, and suggest prioritized actions"*). Show LangGraph step trace, executed tools, `EvidenceVerifier` (`VERIFIED`), and live Gemini output (`llm:gemini-3.5-flash-lite` or disclosed deterministic fallback if rate-limited).
9. **Execution History & Snapshot Inspection (`/app/history`):** Click **Inspect** on the latest execution row to display the full persisted PostgreSQL JSON snapshot (summary, findings, verification status, tool provenance, latency).
10. **Sign Out & Admin Console (`/admin`):** Sign out as the presenter user (verify JWT revocation), sign in as `admin.presenter@cognitivetwin.local`, and walk through `/admin`, `/admin/users`, `/admin/audit`, `/admin/analytics`, `/admin/security`, `/admin/configuration` (`PostgreSQL (psycopg)`), and `/admin/health` (`cognitive_twin`).

---

## 5. Shutdown Procedure

1. In Terminal 2 (Vite): press `Ctrl + C` to stop the dev server cleanly.
2. In Terminal 1 (FastAPI): press `Ctrl + C` so FastAPI `lifespan` disposes all PostgreSQL pool connections cleanly (`reset_engine()`).
3. Leave `postgresql-x64-19` running (or stop it if powering down manually). Persisted PostgreSQL records remain intact across restarts.

---

## 6. Recovery Procedure if a Service Fails

- **PostgreSQL Connection Error (`503 Service Unavailable` on `/health/ready`):**
  1. Run `& "C:\Program Files\PostgreSQL\19\bin\pg_isready.exe" -h 127.0.0.1 -p 5432`.
  2. If stopped, start `postgresql-x64-19` service and confirm `alembic current` shows `005_execution_snapshots (head)`.
  3. Re-check `http://127.0.0.1:8000/health/ready`.
- **Gemini Upstream `503 UNAVAILABLE` / Quota Exhaustion During Demo:**
  - The backend automatically falls back cleanly to deterministic planning/synthesis (`llm:deterministic_fallback`), preserves tool evidence and verification, and never crashes the UI. For offline/quota-free rehearsal, set `AGENT_MODE=deterministic` temporarily and restart Uvicorn.
- **Frontend Cannot Reach Backend (`Network Error` / CORS):**
  - Confirm backend port matches `frontend/.env`'s `VITE_API_BASE_URL` and origin matches `API_ALLOWED_ORIGINS` (defaults include `http://localhost:5173` and `http://127.0.0.1:5173`).
