"""Environment-gated live PostgreSQL integration tests (Phase 5 & Phase 6 API verification).

Executes only when TEST_POSTGRES_URL points to a disposable PostgreSQL test database
(never against the primary `cognitive_twin` database).
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
import uuid

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import (
    login_rate_limiter,
    password_change_rate_limiter,
    rate_limiter,
    register_rate_limiter,
    telemetry_ingest_rate_limiter,
)
from app.api.schemas.telemetry import TelemetryRecordInput
from app.core.config import get_settings
from app.core.security import get_password_hash
from app.db.models.history import AgentExecutionRecord
from app.db.models.revoked_token import RevokedToken
from app.db.models.telemetry import BehavioralTelemetryRecord
from app.db.models.user import User
from app.db.session import create_app_engine, reset_engine, set_engine
from app.main import app
from app.services.telemetry_service import TelemetryConflictError, TelemetryService

_TEST_POSTGRES_URL = (os.environ.get("TEST_POSTGRES_URL") or "").strip()


def _build_record_inputs(n_days: int = 21, prefix: str = "pg") -> list[dict]:
    today = datetime.now(timezone.utc).date()
    rows = []
    for idx in range(n_days):
        day = today - timedelta(days=n_days - 1 - idx)
        recent = idx >= n_days - 7
        ts = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=18)
        rows.append(
            {
                "event_id": f"{prefix}_evt_{day.isoformat()}",
                "observed_at": ts.isoformat(),
                "record_date": day.isoformat(),
                "sleep_hours": 5.3 if recent else 7.8,
                "sleep_quality": 2 if recent else 4,
                "focus_duration_hours": 2.1 if recent else 5.7,
                "screen_time_hours": 11.2 if recent else 6.6,
                "tasks_planned": 8,
                "tasks_completed": 3 if recent else 7,
                "task_difficulty_avg": 3.5 if recent else 3.0,
                "work_session_duration_hours": 6.4 if recent else 7.3,
                "inactivity_duration_hours": 1.3 if recent else 0.5,
                "interruption_count": 11 if recent else 2,
                "mood_score": 2 if recent else 4,
                "perceived_stress": 5 if recent else 2,
                "productivity_score": 52.0 if recent else 85.0,
            }
        )
    return rows


@pytest.fixture
def pg_test_env(monkeypatch):
    """Prepare a clean Alembic-migrated disposable PostgreSQL database and FastAPI TestClient."""
    if not _TEST_POSTGRES_URL:
        pytest.skip("TEST_POSTGRES_URL not configured")

    parsed = make_url(_TEST_POSTGRES_URL)
    if not parsed.drivername.startswith("postgresql"):
        pytest.fail("TEST_POSTGRES_URL must use a postgresql SQLAlchemy driver.")
    if (parsed.database or "").lower() == "cognitive_twin" and os.environ.get("ALLOW_TEST_POSTGRES_RESET") != "1":
        pytest.fail("Refusing to run destructive PostgreSQL tests against primary 'cognitive_twin' database.")

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ALLOW_DEV_TOKENS", "false")
    monkeypatch.setenv("AGENT_MODE", "mock")
    monkeypatch.setenv("DATABASE_URL", _TEST_POSTGRES_URL)
    monkeypatch.setenv("API_AUTH_SECRET", "pg-integration-strong-secret-key-2026-verify!")
    get_settings.cache_clear()

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", _TEST_POSTGRES_URL)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    engine = create_app_engine(_TEST_POSTGRES_URL)
    set_engine(engine)

    for lim in (
        rate_limiter,
        login_rate_limiter,
        register_rate_limiter,
        password_change_rate_limiter,
        telemetry_ingest_rate_limiter,
    ):
        lim.history.clear()

    yield engine

    reset_engine()
    get_settings.cache_clear()


@pytest.mark.skipif(not _TEST_POSTGRES_URL, reason="TEST_POSTGRES_URL not configured")
def test_postgres_telemetry_rollback_concurrency_and_cascade(pg_test_env):
    """Verify atomic batch rollback, concurrent idempotent ingestion, and ON DELETE CASCADE in PostgreSQL."""
    engine = pg_test_env
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    suffix = uuid.uuid4().hex[:8]
    uid = f"usr_pg_{suffix}"

    with SessionLocal() as db:
        db.add(
            User(
                id=uid,
                username=f"pg_user_{suffix}",
                email=f"pg_user_{suffix}@example.com",
                display_name="PG Test User",
                hashed_password=get_password_hash("PgUserPass123!"),
                role="user",
                is_active=True,
            )
        )
        db.commit()

        # 1. Atomic batch rollback on conflicting duplicate date
        valid_rows = _build_record_inputs(3, prefix=f"rb_{suffix}")
        first = TelemetryRecordInput.model_validate(valid_rows[0])
        TelemetryService.ingest_record(db, uid, first)

        conflict_row = dict(valid_rows[0])
        conflict_row["event_id"] = f"different_evt_{suffix}"
        conflict_row["sleep_hours"] = 9.9  # Conflicts on same (user_id, record_date)
        bad_batch = [
            TelemetryRecordInput.model_validate(valid_rows[1]),
            TelemetryRecordInput.model_validate(conflict_row),
        ]
        with pytest.raises(TelemetryConflictError):
            TelemetryService.ingest_batch(db, uid, bad_batch)

        count_after_rollback = db.execute(
            select(func.count()).select_from(BehavioralTelemetryRecord).where(BehavioralTelemetryRecord.user_id == uid)
        ).scalar_one()
        assert count_after_rollback == 1

    # 2. Concurrent identical batch ingestion across independent PostgreSQL sessions (3 genuinely new dates)
    conc_rows = [TelemetryRecordInput.model_validate(r) for r in _build_record_inputs(6, prefix=f"conc_{suffix}")[:3]]

    def _worker():
        with SessionLocal() as wdb:
            return TelemetryService.ingest_batch(wdb, uid, conc_rows)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: _worker(), range(4)))

    assert sum(ingested for _, ingested, _ in results) == 3
    with SessionLocal() as db:
        total_rows = db.execute(
            select(func.count()).select_from(BehavioralTelemetryRecord).where(BehavioralTelemetryRecord.user_id == uid)
        ).scalar_one()
        assert total_rows == 4

        # 3. Verify ON DELETE CASCADE removes telemetry, execution records, and revoked tokens cleanly
        db.add(
            AgentExecutionRecord(
                id=f"exec_{suffix}",
                request_id=f"req_{suffix}",
                user_id=uid,
                status="COMPLETED",
                user_goal="Cascade test",
                provider="mock",
                model="mock",
                execution_mode="mock",
                execution_latency=0.1,
                tools_called=[],
            )
        )
        db.add(
            RevokedToken(
                jti=f"jti_{suffix}",
                user_id=uid,
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            )
        )
        db.commit()

        user_obj = db.get(User, uid)
        db.delete(user_obj)
        db.commit()

        assert (
            db.execute(
                select(func.count()).select_from(BehavioralTelemetryRecord).where(BehavioralTelemetryRecord.user_id == uid)
            ).scalar_one()
            == 0
        )
        assert (
            db.execute(
                select(func.count()).select_from(AgentExecutionRecord).where(AgentExecutionRecord.user_id == uid)
            ).scalar_one()
            == 0
        )
        assert (
            db.execute(
                select(func.count()).select_from(RevokedToken).where(RevokedToken.user_id == uid)
            ).scalar_one()
            == 0
        )


@pytest.mark.skipif(not _TEST_POSTGRES_URL, reason="TEST_POSTGRES_URL not configured")
def test_postgres_full_workflow_rbac_and_admin_diagnostics(pg_test_env):
    """Verify full API workflow end-to-end against PostgreSQL including auth, telemetry, ML, agent, snapshots, and admin."""
    engine = pg_test_env
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with SessionLocal() as db:
        db.add(
            User(
                id="usr_pg_admin",
                username="pg_admin",
                email="pg.admin@example.com",
                display_name="PG Admin",
                hashed_password=get_password_hash("PgAdminPass123!"),
                role="admin",
                is_active=True,
            )
        )
        db.commit()

    with TestClient(app) as client:
        # Health readiness confirms live PostgreSQL dialect cleanly
        ready = client.get("/health/ready")
        assert ready.status_code == 200
        assert ready.json()["components"]["database"]["dialect"] == "postgresql"

        # 1. Register user A and user B
        reg_a = client.post(
            "/api/v1/auth/register",
            json={"name": "PG Alice", "display_name": "PG Alice", "email": "pg.alice@example.com", "password": "AlicePgPass123!"},
        )
        assert reg_a.status_code == 201
        tok_a = reg_a.json()["token"]
        hdr_a = {"Authorization": f"Bearer {tok_a}"}

        reg_b = client.post(
            "/api/v1/auth/register",
            json={"name": "PG Bob", "display_name": "PG Bob", "email": "pg.bob@example.com", "password": "BobPgPass123!"},
        )
        assert reg_b.status_code == 201
        hdr_b = {"Authorization": f"Bearer {reg_b.json()['token']}"}

        # 2. Password change invalidates prior token; new password logs in
        pw_res = client.post(
            "/api/v1/auth/change-password",
            headers=hdr_a,
            json={"current_password": "AlicePgPass123!", "new_password": "AlicePgPass456!"},
        )
        assert pw_res.status_code == 200
        assert client.get("/api/v1/users/me", headers=hdr_a).status_code == 401

        login_a = client.post(
            "/api/v1/auth/login",
            json={"email_or_username": "pg.alice@example.com", "password": "AlicePgPass456!"},
        )
        assert login_a.status_code == 200
        tok_a2 = login_a.json()["token"]
        hdr_a2 = {"Authorization": f"Bearer {tok_a2}"}

        # 3. Single + batch telemetry ingestion and ownership scoping
        records = _build_record_inputs(21, prefix="flow")
        single = client.post("/api/v1/telemetry", headers=hdr_a2, json=records[0])
        assert single.status_code == 201

        batch = client.post("/api/v1/telemetry/batch", headers=hdr_a2, json={"records": records[1:]})
        assert batch.status_code == 201
        assert batch.json()["ingested_count"] == 20

        listed_a = client.get("/api/v1/telemetry", headers=hdr_a2)
        assert listed_a.status_code == 200
        assert listed_a.json()["total"] == 21
        assert client.get("/api/v1/telemetry", headers=hdr_b).json()["total"] == 0

        # 4. Insights, drift, recommendations, baseline & simulation
        insights = client.get("/api/v1/telemetry/insights?days=14", headers=hdr_a2)
        assert insights.status_code == 200
        assert insights.json()["has_data"] is True

        drift = client.get("/api/v1/telemetry/drift?reference_days=14&comparison_days=7", headers=hdr_a2)
        assert drift.status_code == 200
        assert drift.json()["has_data"] is True

        recs = client.get("/api/v1/telemetry/recommendations?monitoring_days=7", headers=hdr_a2)
        assert recs.status_code == 200
        assert recs.json()["has_data"] is True

        sim = client.post(
            "/api/v1/telemetry/simulate",
            headers=hdr_a2,
            json={
                "task_type": "retrospective",
                "parameter_mode": "absolute",
                "modifications": {
                    "focus_duration_hours": 5.0,
                    "interruption_count": 2,
                },
            },
        )
        assert sim.status_code == 200
        assert sim.json()["training_data_source"] == "synthetic_cohort"

        # 5. Agent run, snapshot persistence, and cross-user isolation
        agent_res = client.post(
            "/api/v1/agent/run",
            headers=hdr_a2,
            json={"goal": "Analyze my recent productivity drift and provide prioritized actions"},
        )
        assert agent_res.status_code == 200
        req_id = agent_res.json()["request_id"]

        hist_detail = client.get(f"/api/v1/agent/history/{req_id}", headers=hdr_a2)
        assert hist_detail.status_code == 200
        assert hist_detail.json()["data_source"] == "real_user_telemetry"
        assert len(hist_detail.json()["findings"]) >= 1
        assert client.get(f"/api/v1/agent/history/{req_id}", headers=hdr_b).status_code == 404

        # 6. Regular user denied admin; admin inspects PostgreSQL diagnostics
        assert client.get("/api/v1/admin/overview", headers=hdr_a2).status_code == 403
        admin_login = client.post(
            "/api/v1/auth/login",
            json={"email_or_username": "pg.admin@example.com", "password": "PgAdminPass123!"},
        )
        assert admin_login.status_code == 200
        hdr_adm = {"Authorization": f"Bearer {admin_login.json()['token']}"}

        cfg_res = client.get("/api/v1/admin/configuration", headers=hdr_adm)
        assert cfg_res.status_code == 200
        assert cfg_res.json()["database"]["dialect"] == "PostgreSQL (psycopg)"
        assert cfg_res.json()["database"]["database_name"] == "cognitive_twin_test"

        # 7. Logout revokes token cleanly
        assert client.post("/api/v1/auth/logout", headers=hdr_a2).status_code == 200
        assert client.get("/api/v1/users/me", headers=hdr_a2).status_code == 401
