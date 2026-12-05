# Production Setup & Operational Readiness Guide

This document describes the verified PostgreSQL 19 setup, production environment configuration, health checks, rate-limiting constraints, and backup/restore procedures for the **AI Cognitive Digital Twin** application.

---

## 1. Architecture Summary

- **Frontend:** React 19 + TypeScript 5 + Vite 8 + Tailwind CSS v4 SPA served statically in production (`frontend/dist/`).
- **Backend:** FastAPI + SQLAlchemy 2.x + Alembic REST API (`app/main.py`) with OWASP PBKDF2-HMAC-SHA256 (`600,000` iterations) and HS256 JWT authentication, database-backed token revocation (`revoked_tokens`), atomic failed-login lockout, and server-enforced RBAC.
- **Database:** PostgreSQL (`postgresql+psycopg`, tested on PostgreSQL `19.0`) with Alembic schema revisions `001_initial_schema` through `005_execution_snapshots`.
- **Agent & ML Runtime:** LangGraph stateful orchestrator (`app/agent/agent.py`) supporting Google Gemini (`LLM_PROVIDER=gemini`, `AGENT_MODE=llm`) and explicit deterministic fallback (`AGENT_MODE=deterministic`), backed by scikit-learn and PyTorch inference inside `ToolExecutionContext`.

---

## 2. Environment Variable Reference (No Secrets Included)

Configure backend variables in `.env` (git-ignored) and frontend build variables in `frontend/.env`.

### Backend Variables

| Variable | Default / Example | Required in Staging/Production | Description |
| :--- | :--- | :---: | :--- |
| `APP_ENV` | `development` / `production` | Yes | Outside `development`/`dev`/`local`/`test`/`testing`, strict security startup checks apply. |
| `DATABASE_URL` | `postgresql+psycopg://<user>:<password>@<host>:5432/cognitive_twin` | Yes | Must start with `postgresql`, specify host and DB name, and use a non-placeholder password. SQLite is rejected outside dev/test. |
| `DATABASE_POOL_SIZE` | `5` | No | SQLAlchemy persistent connection pool size for PostgreSQL. |
| `DATABASE_MAX_OVERFLOW` | `10` | No | Maximum overflow connections above `DATABASE_POOL_SIZE`. |
| `DATABASE_POOL_TIMEOUT` | `10` | No | Connection acquisition & `connect_timeout` in seconds. |
| `API_AUTH_SECRET` | `<32+ char high-entropy random secret>` | Yes | HS256 JWT signing key. Placeholder/short/low-entropy secrets fail startup cleanly outside dev/test. |
| `ALLOW_DEV_TOKENS` | `false` | Must be `false` | Synthetic dev tokens are completely ignored outside dev/test environments. |
| `AUTH_TOKEN_EXPIRE_HOURS` | `24` (range `1..720`) | No | JWT lifetime in hours. |
| `API_ALLOWED_ORIGINS` | `https://app.example.com` | Yes | Comma-separated or JSON array of explicit CORS origins. Wildcard `*` and empty lists fail startup in staging/production. |
| `TRUST_PROXY_HEADERS` | `false` | Optional | Set `true` only behind trusted reverse proxies AND alongside `TRUSTED_PROXY_IPS`. |
| `TRUSTED_PROXY_IPS` | `""` / CIDR list | Conditional | Required if `TRUST_PROXY_HEADERS=true`; right-to-left parsing prevents `X-Forwarded-For` spoofing. |
| `RATE_LIMIT_BACKEND` | `memory` | Must be `memory` | Process-local sliding window limiter; other values fail startup cleanly. |
| `API_RATE_LIMIT_PER_MINUTE` | `60` | No | Per-client limit for `/api/v1/agent/run` and `/api/v1/telemetry/simulate`. |
| `AUTH_LOGIN_RATE_LIMIT_PER_MINUTE` | `15` | No | Per-client limit for `/api/v1/auth/login`. |
| `AUTH_REGISTER_RATE_LIMIT_PER_MINUTE` | `10` | No | Per-client limit for `/api/v1/auth/register`. |
| `AUTH_PASSWORD_CHANGE_RATE_LIMIT_PER_MINUTE` | `10` | No | Per-client limit for `/api/v1/auth/change-password`. |
| `TELEMETRY_INGEST_RATE_LIMIT_PER_MINUTE` | `60` | No | Per-client limit for `/api/v1/telemetry` and `/batch`. |
| `TELEMETRY_MAX_BATCH_SIZE` | `100` (`1..500`) | No | Maximum records accepted per batch ingestion call. |
| `TELEMETRY_MAX_PAYLOAD_BYTES` | `262144` (`1024..1048576`) | No | Request body size guard on telemetry ingestion routes. |
| `AUTH_MAX_FAILED_LOGIN_ATTEMPTS` | `5` | No | Consecutive failed password attempts before account lockout. |
| `AUTH_LOCKOUT_MINUTES` | `15` | No | Account lockout duration after reaching max failed attempts. |
| `AGENT_MODE` | `llm` | Yes (`llm`/`deterministic`) | `mock` mode fails startup in staging/production. |
| `LLM_PROVIDER` | `gemini` | No | LLM provider identifier. |
| `LLM_MODEL` | `gemini-3.5-flash-lite` | Yes for `llm` mode | Google Gemini model identifier. |
| `LLM_TIMEOUT_SECONDS` | `30.0` (`1.0..120.0`) | No | Bounded HTTP timeout for Gemini requests. |
| `LLM_MAX_RETRIES` | `2` (`0..5`) | No | Bounded retry attempts before triggering deterministic fallback. |
| `GEMINI_API_KEY` | `<server-only secret>` | Required for `llm` mode | Server-side API key; never logged, printed, or sent to browser clients. |
| `AGENT_MAX_STEPS` | `8` | No | LangGraph step budget ceiling. |
| `AGENT_MAX_TOOL_CALLS` | `5` | No | Per-execution tool call budget ceiling. |

### Frontend Build Variables (`frontend/.env`)

- `VITE_API_BASE_URL`: Public URL of the FastAPI gateway (for example `https://api.example.com` or `http://127.0.0.1:8000`). Do not put tokens, passwords, or Gemini keys in `frontend/.env`.

---

## 3. PostgreSQL 19 Provisioning & Migration Commands (Windows)

Run with PostgreSQL admin credentials (`psql`) to provision the least-privilege application role, application database, and disposable test database:

```sql
CREATE ROLE cognitive_twin_app WITH LOGIN PASSWORD '<strong_app_password>' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE cognitive_twin OWNER cognitive_twin_app;
CREATE DATABASE cognitive_twin_test OWNER cognitive_twin_app;

\c cognitive_twin
ALTER SCHEMA public OWNER TO cognitive_twin_app;
GRANT USAGE, CREATE ON SCHEMA public TO cognitive_twin_app;

\c cognitive_twin_test
ALTER SCHEMA public OWNER TO cognitive_twin_app;
GRANT USAGE, CREATE ON SCHEMA public TO cognitive_twin_app;
```

Set `DATABASE_URL` in `.env` using the `cognitive_twin_app` credentials and apply migrations:

```powershell
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe current
```

Expected revision: `005_execution_snapshots (head)`.

---

## 4. Production Deployment & Security Controls

1. **Startup Fail-Closed Validation:** `Settings.validate_security_configuration()` prevents `create_application()` from booting outside `development`/`test` if `API_AUTH_SECRET` is weak/default, `DATABASE_URL` points to SQLite or uses placeholder passwords, `API_ALLOWED_ORIGINS` includes `*` or is empty, `AGENT_MODE=mock`, or `TRUST_PROXY_HEADERS=true` lacks explicit `TRUSTED_PROXY_IPS`.
2. **HTTP Hardening:** OpenAPI schema and interactive UI routes (`/docs`, `/redoc`, `/openapi.json`) are disabled when `APP_ENV` is `staging` or `production`. All responses attach `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and `Cache-Control: no-store` on `/api/*`.
3. **Production Server Launch (Example Single-Worker ASGI behind TLS Reverse Proxy):**

```powershell
# Build production frontend bundle:
cd frontend
npm ci
npm run build

# In project root, launch FastAPI (use 1 worker if relying on built-in memory rate limiter):
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

---

## 5. Health Probes, Connection Pooling & Service Restart Behavior

- **`GET /health`:** Lightweight process liveness check returning `200 OK` with app status, environment, and version.
- **`GET /health/ready`:** Readiness probe verifying database `SELECT 1` connectivity (reporting sanitized `dialect: "postgresql"` only when connected) and ML module readiness (`standby` before first inference, `ready` once loaded). Returns HTTP `503 Service Unavailable` with zero SQL/credential details if PostgreSQL is unreachable.
- **Connection Pooling & Shutdown:** FastAPI `lifespan` disposes all pooled SQLAlchemy connections cleanly (`reset_engine()`) on graceful shutdown. All user accounts, revoked JWTs (`revoked_tokens`), behavioral telemetry (`behavioral_telemetry`), and execution snapshots (`agent_execution_records`) persist in PostgreSQL across backend restarts.

---

## 6. Rate-Limiting Scope & Known Single-Instance Constraint

Protected endpoints using `SimpleRateLimiter` (returning `429 Too Many Requests` with `Retry-After` headers):
- `POST /api/v1/auth/register` (`AUTH_REGISTER_RATE_LIMIT_PER_MINUTE`)
- `POST /api/v1/auth/login` (`AUTH_LOGIN_RATE_LIMIT_PER_MINUTE`)
- `POST /api/v1/auth/change-password` (`AUTH_PASSWORD_CHANGE_RATE_LIMIT_PER_MINUTE`)
- `POST /api/v1/telemetry` & `POST /api/v1/telemetry/batch` (`TELEMETRY_INGEST_RATE_LIMIT_PER_MINUTE`)
- `POST /api/v1/telemetry/simulate` & `POST /api/v1/agent/run` (`API_RATE_LIMIT_PER_MINUTE`)

**Architectural Constraint:** `SimpleRateLimiter` uses thread-safe, process-local in-memory state (`RATE_LIMIT_BACKEND=memory`). No Redis server is bundled or required.
- For **single-instance deployments**, run Uvicorn with `--workers 1` (plus proxy header allowlisting if behind Nginx/Caddy/ALB).
- For **multi-worker or horizontally scaled deployments**, enforce distributed rate limiting at the upstream reverse proxy / API gateway in front of Uvicorn so per-client quotas cannot multiply across worker processes.

---

## 7. Practical Backup & Restore Procedure (`pg_dump` / `pg_restore`)

> **Operational Scope Note:** Scheduled automated backup jobs and centralized log/metrics alerting are infrastructure responsibilities configured on the host OS or cloud provider and are not bundled inside the repository.

### Create Custom-Format Logical Backup

```powershell
$env:PGPASSWORD="<app_or_backup_password>"
& "C:\Program Files\PostgreSQL\19\bin\pg_dump.exe" -w -h 127.0.0.1 -p 5432 -U cognitive_twin_app -Fc -f ".\cognitive_twin_backup.dump" cognitive_twin
Remove-Item Env:PGPASSWORD
```

### Restore & Verify into Clean Target Database (e.g. `cognitive_twin_test`)

```powershell
$env:PGPASSWORD="<app_or_backup_password>"
& "C:\Program Files\PostgreSQL\19\bin\pg_restore.exe" -w -h 127.0.0.1 -p 5432 -U cognitive_twin_app --clean --if-exists --no-owner --no-acl -d cognitive_twin_test ".\cognitive_twin_backup.dump"
Remove-Item Env:PGPASSWORD
```

Verify schema revision (`alembic_version`) and row counts across `users`, `behavioral_telemetry`, `agent_execution_records`, and `revoked_tokens` after restoration.
