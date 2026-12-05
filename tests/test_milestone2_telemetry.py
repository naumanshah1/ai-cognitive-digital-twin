"""Regression tests for Milestone 2.2: Persistent Behavioural Telemetry & Ingestion."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import threading
from unittest.mock import patch
import uuid

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pandas as pd
import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.agent.agent import CognitiveTwinAgent
from app.agent.providers import MockLLMProvider
from app.agent.tools import (
    ToolExecutionContext,
    detect_behavioral_drift,
    generate_recommendations,
    get_behavioral_summary,
    predict_productivity,
    run_what_if_simulation,
    tool_execution_scope,
)
from app.api.dependencies import (
    login_rate_limiter,
    rate_limiter,
    telemetry_ingest_rate_limiter,
)
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.models.history import AgentExecutionRecord
from app.db.models.telemetry import BehavioralTelemetryRecord
from app.db.models.user import User
from app.db.session import create_app_engine, reset_engine, set_engine
from app.main import app
from app.services.agent_service import agent_service
from app.services.telemetry_service import TelemetryService

client = TestClient(app, raise_server_exceptions=False)


def _sample_record_payload(
    day: str = "2026-05-01",
    observed_at: str | None = None,
    event_id: str | None = None,
    sleep_hours: float = 7.5,
    sleep_quality: int = 4,
    focus_duration_hours: float = 4.5,
    screen_time_hours: float = 7.0,
    tasks_planned: int = 6,
    tasks_completed: int = 5,
    task_difficulty_avg: float = 3.2,
    work_session_duration_hours: float = 7.0,
    inactivity_duration_hours: float = 1.0,
    interruption_count: int = 2,
    mood_score: int = 4,
    perceived_stress: int = 2,
    productivity_score: float = 78.5,
) -> dict:
    payload = {
        "observed_at": observed_at or f"{day}T18:30:00Z",
        "record_date": day,
        "sleep_hours": sleep_hours,
        "sleep_quality": sleep_quality,
        "focus_duration_hours": focus_duration_hours,
        "screen_time_hours": screen_time_hours,
        "tasks_planned": tasks_planned,
        "tasks_completed": tasks_completed,
        "task_difficulty_avg": task_difficulty_avg,
        "work_session_duration_hours": work_session_duration_hours,
        "inactivity_duration_hours": inactivity_duration_hours,
        "interruption_count": interruption_count,
        "mood_score": mood_score,
        "perceived_stress": perceived_stress,
        "productivity_score": productivity_score,
    }
    if event_id is not None:
        payload["event_id"] = event_id
    return payload


def _build_batch_records(
    start_day: str,
    count: int,
    focus_hours: float = 4.5,
    productivity_base: float = 76.0,
    event_prefix: str = "evt",
) -> list[dict]:
    start = date.fromisoformat(start_day)
    items: list[dict] = []
    for idx in range(count):
        d = (start + timedelta(days=idx)).isoformat()
        items.append(
            _sample_record_payload(
                day=d,
                observed_at=f"{d}T19:00:00Z",
                event_id=f"{event_prefix}-{idx:03d}",
                focus_duration_hours=focus_hours,
                work_session_duration_hours=max(focus_hours + 1.5, 6.5),
                productivity_score=min(100.0, productivity_base + idx * 0.2),
            )
        )
    return items


@pytest.fixture(autouse=True)
def isolated_telemetry_env(monkeypatch):
    """Configure isolated SQLite DB, rate limiters, and secure defaults per test."""
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ALLOW_DEV_TOKENS", "false")
    monkeypatch.setenv("API_AUTH_SECRET", "dev-secret-key-change-in-production")
    get_settings.cache_clear()

    engine = create_app_engine("sqlite:///:memory:")
    set_engine(engine)
    Base.metadata.create_all(engine)

    rate_limiter.history.clear()
    login_rate_limiter.history.clear()
    telemetry_ingest_rate_limiter.history.clear()
    rate_limiter.limit = 100
    telemetry_ingest_rate_limiter.limit = 60

    with Session(engine) as session:
        session.add_all(
            [
                User(
                    id="usr_alpha_01",
                    username="alpha_user",
                    display_name="Alpha User",
                    email="alpha@example.com",
                    hashed_password=hash_password("AlphaPass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
                User(
                    id="usr_beta_02",
                    username="beta_user",
                    display_name="Beta User",
                    email="beta@example.com",
                    hashed_password=hash_password("BetaPass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
                User(
                    id="usr_0001",
                    username="digit_real_01",
                    display_name="Digit Real User",
                    email="digit01@example.com",
                    hashed_password=hash_password("DigitPass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
                User(
                    id="usr_inactive_03",
                    username="inactive_user",
                    display_name="Inactive User",
                    email="inactive@example.com",
                    hashed_password=hash_password("InactivePass123!"),
                    role="user",
                    is_active=False,
                    token_version=1,
                ),
            ]
        )
        session.commit()

    ctx = ToolExecutionContext.get_instance()
    ctx.clear_user_telemetry()
    agent_service._agent = CognitiveTwinAgent(provider=MockLLMProvider())

    yield engine

    ctx.clear_user_telemetry()
    agent_service._agent = None
    reset_engine()
    get_settings.cache_clear()


def _login(username: str, password: str) -> str:
    res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": username, "password": password},
    )
    assert res.status_code == 200, res.text
    return res.json()["token"]


# ---------------------------------------------------------------------------
# 1. Database Schema, Constraints, Cascade Delete & Alembic Migration Tests
# ---------------------------------------------------------------------------


def test_db_telemetry_crud_chronological_and_constraints(isolated_telemetry_env):
    engine = isolated_telemetry_env
    with Session(engine) as session:
        r2 = BehavioralTelemetryRecord(
            id=f"tel_{uuid.uuid4().hex[:12]}",
            user_id="usr_alpha_01",
            event_id="evt-day-2",
            observed_at=datetime(2026, 5, 2, 18, 0, tzinfo=timezone.utc),
            record_date=date(2026, 5, 2),
            sleep_hours=7.0,
            sleep_quality=4,
            focus_duration_hours=4.0,
            screen_time_hours=6.5,
            tasks_planned=5,
            tasks_completed=4,
            task_difficulty_avg=3.0,
            work_session_duration_hours=6.0,
            inactivity_duration_hours=1.0,
            interruption_count=3,
            mood_score=4,
            perceived_stress=2,
            productivity_score=74.0,
        )
        r1 = BehavioralTelemetryRecord(
            id=f"tel_{uuid.uuid4().hex[:12]}",
            user_id="usr_alpha_01",
            event_id="evt-day-1",
            observed_at=datetime(2026, 5, 1, 18, 0, tzinfo=timezone.utc),
            record_date=date(2026, 5, 1),
            sleep_hours=8.0,
            sleep_quality=5,
            focus_duration_hours=5.0,
            screen_time_hours=6.0,
            tasks_planned=5,
            tasks_completed=5,
            task_difficulty_avg=3.0,
            work_session_duration_hours=7.0,
            inactivity_duration_hours=1.0,
            interruption_count=1,
            mood_score=5,
            perceived_stress=1,
            productivity_score=84.0,
        )
        session.add_all([r2, r1])
        session.commit()

        ordered = session.scalars(
            select(BehavioralTelemetryRecord)
            .where(BehavioralTelemetryRecord.user_id == "usr_alpha_01")
            .order_by(BehavioralTelemetryRecord.record_date.asc())
        ).all()
        assert [row.record_date.isoformat() for row in ordered] == ["2026-05-01", "2026-05-02"]

    # Foreign key rejects nonexistent user_id (SQLite PRAGMA foreign_keys=ON)
    with Session(engine) as session:
        session.add(
            BehavioralTelemetryRecord(
                id="tel_orphan",
                user_id="usr_does_not_exist",
                event_id="evt-orphan",
                observed_at=datetime(2026, 5, 3, 18, 0, tzinfo=timezone.utc),
                record_date=date(2026, 5, 3),
                sleep_hours=7.0,
                sleep_quality=4,
                focus_duration_hours=4.0,
                screen_time_hours=6.5,
                tasks_planned=5,
                tasks_completed=4,
                task_difficulty_avg=3.0,
                work_session_duration_hours=6.0,
                inactivity_duration_hours=1.0,
                interruption_count=3,
                mood_score=4,
                perceived_stress=2,
                productivity_score=74.0,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

    # Check constraint rejects tasks_completed > tasks_planned at DB level
    with Session(engine) as session:
        session.add(
            BehavioralTelemetryRecord(
                id="tel_bad_check",
                user_id="usr_alpha_01",
                event_id="evt-bad-check",
                observed_at=datetime(2026, 5, 4, 18, 0, tzinfo=timezone.utc),
                record_date=date(2026, 5, 4),
                sleep_hours=7.0,
                sleep_quality=4,
                focus_duration_hours=4.0,
                screen_time_hours=6.5,
                tasks_planned=2,
                tasks_completed=5,
                task_difficulty_avg=3.0,
                work_session_duration_hours=6.0,
                inactivity_duration_hours=1.0,
                interruption_count=3,
                mood_score=4,
                perceived_stress=2,
                productivity_score=74.0,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

    # Unique constraint rejects duplicate (user_id, event_id)
    with Session(engine) as session:
        session.add(
            BehavioralTelemetryRecord(
                id="tel_dup_evt",
                user_id="usr_alpha_01",
                event_id="evt-day-1",
                observed_at=datetime(2026, 5, 5, 18, 0, tzinfo=timezone.utc),
                record_date=date(2026, 5, 5),
                sleep_hours=7.0,
                sleep_quality=4,
                focus_duration_hours=4.0,
                screen_time_hours=6.5,
                tasks_planned=5,
                tasks_completed=4,
                task_difficulty_avg=3.0,
                work_session_duration_hours=6.0,
                inactivity_duration_hours=1.0,
                interruption_count=3,
                mood_score=4,
                perceived_stress=2,
                productivity_score=74.0,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

    # Cascade delete removes owned telemetry when user is deleted
    with Session(engine) as session:
        user = session.get(User, "usr_alpha_01")
        session.delete(user)
        session.commit()

        remaining = session.scalars(
            select(BehavioralTelemetryRecord).where(
                BehavioralTelemetryRecord.user_id == "usr_alpha_01"
            )
        ).all()
        assert remaining == []


def test_alembic_004_upgrade_downgrade_preserves_existing_tables(tmp_path: Path):
    db_file = tmp_path / "alembic_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    repo_root = Path(__file__).resolve().parent.parent
    alembic_cfg = Config(str(repo_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(repo_root / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    # Upgrade cleanly to 003 first and seed pre-existing rows using 003-era schema
    command.upgrade(alembic_cfg, "003_security_hardening")
    engine = create_engine(db_url)
    with Session(engine) as session:
        session.add(
            User(
                id="usr_existing",
                username="existing_user",
                display_name="Existing User",
                email="existing@example.com",
                hashed_password=hash_password("ExistingPass123!"),
                role="user",
                is_active=True,
                token_version=1,
            )
        )
        session.commit()

    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO agent_execution_records "
                "(id, request_id, user_id, status, user_goal, provider, model, execution_mode, execution_latency, tools_called, "
                "findings_count, recommendations_count, simulation_performed, verification_passed, created_at, updated_at) "
                "VALUES ('exec_existing', 'req_existing', 'usr_existing', 'completed', 'How am I doing?', 'mock', 'mock-v1', 'mock', 12.5, '[]', "
                "0, 0, 0, 1, '2026-11-29 00:00:00', '2026-11-29 00:00:00')"
            )
        )

    # Upgrade to 004_behavioral_telemetry
    command.upgrade(alembic_cfg, "004_behavioral_telemetry")
    inspector = inspect(engine)
    assert "behavioral_telemetry" in inspector.get_table_names()
    with engine.connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert rev == "004_behavioral_telemetry"
        user_count = conn.execute(text("SELECT COUNT(*) FROM users")).scalar_one()
        exec_count = conn.execute(text("SELECT COUNT(*) FROM agent_execution_records")).scalar_one()
        assert user_count == 1
        assert exec_count == 1

    # Downgrade to 003 and verify existing tables survive untouched
    command.downgrade(alembic_cfg, "003_security_hardening")
    inspector = inspect(engine)
    assert "behavioral_telemetry" not in inspector.get_table_names()
    assert "users" in inspector.get_table_names()
    assert "agent_execution_records" in inspector.get_table_names()
    with engine.connect() as conn:
        user_count = conn.execute(text("SELECT COUNT(*) FROM users")).scalar_one()
        exec_count = conn.execute(text("SELECT COUNT(*) FROM agent_execution_records")).scalar_one()
        assert user_count == 1
        assert exec_count == 1

    # Re-upgrade cleanly to head (007_suggestion_feedback)
    command.upgrade(alembic_cfg, "head")
    assert "behavioral_telemetry" in inspect(engine).get_table_names()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "007_suggestion_feedback"
    engine.dispose()


# ---------------------------------------------------------------------------
# 2. API Authentication, Validation, Idempotency & Isolation Tests
# ---------------------------------------------------------------------------


def test_telemetry_auth_and_client_userid_override_rejected(isolated_telemetry_env):
    engine = isolated_telemetry_env
    # Unauthenticated requests fail closed
    assert client.post("/api/v1/telemetry", json=_sample_record_payload()).status_code == 401
    assert client.get("/api/v1/telemetry").status_code == 401

    token_alpha = _login("alpha_user", "AlphaPass123!")

    # Spoofed user_id in request body is ignored; record strictly owned by current_user
    body = _sample_record_payload(day="2026-05-01", event_id="evt-alpha-1")
    body["user_id"] = "usr_beta_02"
    res = client.post(
        "/api/v1/telemetry",
        json=body,
        headers={"Authorization": f"Bearer {token_alpha}"},
    )
    assert res.status_code == 201, res.text
    data = res.json()
    assert data["status"] == "created"
    assert data["deduplicated"] is False
    assert data["record"]["user_id"] == "usr_alpha_01"
    assert data["record"]["observed_at"].endswith("Z") or "+00:00" in data["record"]["observed_at"]

    # Deactivated / deleted user cannot ingest or read telemetry
    with Session(engine) as session:
        alpha = session.get(User, "usr_alpha_01")
        alpha.is_active = False
        session.commit()
    res_inactive = client.post(
        "/api/v1/telemetry",
        json=_sample_record_payload(day="2026-05-02"),
        headers={"Authorization": f"Bearer {token_alpha}"},
    )
    assert res_inactive.status_code in (401, 403)

    with Session(engine) as session:
        alpha = session.get(User, "usr_alpha_01")
        session.delete(alpha)
        session.commit()
    res_deleted = client.get(
        "/api/v1/telemetry",
        headers={"Authorization": f"Bearer {token_alpha}"},
    )
    assert res_deleted.status_code in (401, 403)


def test_telemetry_strict_validation_and_bounds():
    token = _login("alpha_user", "AlphaPass123!")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Booleans rejected for numeric/int fields
    bad_bool = _sample_record_payload()
    bad_bool["sleep_hours"] = True
    assert client.post("/api/v1/telemetry", json=bad_bool, headers=headers).status_code == 422

    bad_bool_int = _sample_record_payload()
    bad_bool_int["tasks_planned"] = False
    assert client.post("/api/v1/telemetry", json=bad_bool_int, headers=headers).status_code == 422

    # 2. NaN / Infinity rejected (raw JSON body)
    nan_raw = json.dumps(_sample_record_payload()).replace("7.5", "NaN", 1)
    res_nan = client.post(
        "/api/v1/telemetry",
        content=nan_raw,
        headers={**headers, "Content-Type": "application/json"},
    )
    assert res_nan.status_code == 422

    inf_raw = json.dumps(_sample_record_payload()).replace("7.5", "Infinity", 1)
    res_inf = client.post(
        "/api/v1/telemetry",
        content=inf_raw,
        headers={**headers, "Content-Type": "application/json"},
    )
    assert res_inf.status_code == 422

    # 3. Naive timestamp rejected
    naive_ts = _sample_record_payload(observed_at="2026-05-01T18:30:00")
    assert client.post("/api/v1/telemetry", json=naive_ts, headers=headers).status_code == 422

    # 4. Cross-field violations rejected
    bad_tasks = _sample_record_payload(tasks_planned=3, tasks_completed=5)
    assert client.post("/api/v1/telemetry", json=bad_tasks, headers=headers).status_code == 422

    bad_focus = _sample_record_payload(focus_duration_hours=8.0, work_session_duration_hours=6.0)
    assert client.post("/api/v1/telemetry", json=bad_focus, headers=headers).status_code == 422

    # 5. Out-of-range measurements rejected
    bad_range = _sample_record_payload(productivity_score=105.0)
    assert client.post("/api/v1/telemetry", json=bad_range, headers=headers).status_code == 422

    # 6. Oversized batch (>100) rejected
    oversized_batch = {"records": _build_batch_records("2026-01-01", 101)}
    assert client.post("/api/v1/telemetry/batch", json=oversized_batch, headers=headers).status_code == 422


def test_telemetry_payload_size_limit_and_rate_limiting(monkeypatch):
    token = _login("alpha_user", "AlphaPass123!")
    headers = {"Authorization": f"Bearer {token}"}

    # Payload size enforcement (413)
    monkeypatch.setenv("TELEMETRY_MAX_PAYLOAD_BYTES", "1024")
    get_settings.cache_clear()
    big_batch = {"records": _build_batch_records("2026-05-01", 5)}
    res_large = client.post("/api/v1/telemetry/batch", json=big_batch, headers=headers)
    assert res_large.status_code == 413

    monkeypatch.delenv("TELEMETRY_MAX_PAYLOAD_BYTES", raising=False)
    get_settings.cache_clear()

    # Rate limit enforcement (429 + Retry-After)
    telemetry_ingest_rate_limiter.history.clear()
    telemetry_ingest_rate_limiter.limit = 2
    assert (
        client.post(
            "/api/v1/telemetry",
            json=_sample_record_payload(day="2026-05-01", event_id="rl-1"),
            headers=headers,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/telemetry",
            json=_sample_record_payload(day="2026-05-02", event_id="rl-2"),
            headers=headers,
        ).status_code
        == 201
    )
    limited = client.post(
        "/api/v1/telemetry",
        json=_sample_record_payload(day="2026-05-03", event_id="rl-3"),
        headers=headers,
    )
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers


def test_telemetry_idempotency_conflict_and_cross_user_isolation():
    token_alpha = _login("alpha_user", "AlphaPass123!")
    token_beta = _login("beta_user", "BetaPass123!")
    h_alpha = {"Authorization": f"Bearer {token_alpha}"}
    h_beta = {"Authorization": f"Bearer {token_beta}"}

    # Empty state returns clean 200 empty response
    empty_res = client.get("/api/v1/telemetry", headers=h_alpha)
    assert empty_res.status_code == 200
    assert empty_res.json() == {"total": 0, "limit": 30, "offset": 0, "items": []}

    # First ingest -> 201 Created
    payload = _sample_record_payload(day="2026-05-01", event_id="evt-idemp-1", productivity_score=80.0)
    r1 = client.post("/api/v1/telemetry", json=payload, headers=h_alpha)
    assert r1.status_code == 201
    record_id_alpha = r1.json()["record"]["id"]

    # Identical retry -> 200 deduplicated without inserting duplicate row
    r2 = client.post("/api/v1/telemetry", json=payload, headers=h_alpha)
    assert r2.status_code == 200
    assert r2.json()["status"] == "duplicate"
    assert r2.json()["deduplicated"] is True
    assert r2.json()["record"]["id"] == record_id_alpha

    # Conflicting payload for same event_id/record_date -> 409 Conflict
    conflict_payload = _sample_record_payload(
        day="2026-05-01", event_id="evt-idemp-1", productivity_score=55.0
    )
    r_conflict = client.post("/api/v1/telemetry", json=conflict_payload, headers=h_alpha)
    assert r_conflict.status_code == 409

    # Batch ingestion preserves chronological list + filters + pagination
    batch_res = client.post(
        "/api/v1/telemetry/batch",
        json={"records": _build_batch_records("2026-05-02", 4, event_prefix="alpha-batch")},
        headers=h_alpha,
    )
    assert batch_res.status_code == 201
    assert batch_res.json()["ingested_count"] == 4
    assert batch_res.json()["duplicate_count"] == 0

    # User Beta ingests own observation on same date -> isolated
    beta_res = client.post(
        "/api/v1/telemetry",
        json=_sample_record_payload(day="2026-05-01", event_id="evt-idemp-1", productivity_score=62.0),
        headers=h_beta,
    )
    assert beta_res.status_code == 201

    # Alpha retrieves paginated ascending/descending and date-filtered telemetry
    list_asc = client.get(
        "/api/v1/telemetry?start_date=2026-05-02&end_date=2026-05-05&limit=2&offset=1&order=asc",
        headers=h_alpha,
    )
    assert list_asc.status_code == 200
    body_asc = list_asc.json()
    assert body_asc["total"] == 4
    assert [item["record_date"] for item in body_asc["items"]] == ["2026-05-03", "2026-05-04"]

    list_desc = client.get("/api/v1/telemetry?order=desc&limit=2", headers=h_alpha)
    assert list_desc.status_code == 200
    assert [item["record_date"] for item in list_desc.json()["items"]] == ["2026-05-05", "2026-05-04"]

    # Cross-user denial: Beta cannot read Alpha's record by ID or list
    assert client.get(f"/api/v1/telemetry/{record_id_alpha}", headers=h_beta).status_code == 404
    beta_list = client.get("/api/v1/telemetry", headers=h_beta).json()
    assert beta_list["total"] == 1
    assert beta_list["items"][0]["user_id"] == "usr_beta_02"
    assert beta_list["items"][0]["productivity_score"] == pytest.approx(62.0)


# ---------------------------------------------------------------------------
# 3. ML Pipeline & Agent Integration Using Persistent DB Telemetry
# ---------------------------------------------------------------------------


def test_ml_pipeline_and_agent_use_db_telemetry_without_synthetic_fallback(isolated_telemetry_env):
    engine = isolated_telemetry_env
    token_alpha = _login("alpha_user", "AlphaPass123!")
    token_digit = _login("digit_real_01", "DigitPass123!")
    h_alpha = {"Authorization": f"Bearer {token_alpha}"}
    h_digit = {"Authorization": f"Bearer {token_digit}"}

    # 1. User with only 4 persisted days (<7) gets explicit insufficient-data signal, no synthetic fallback
    res_short = client.post(
        "/api/v1/telemetry/batch",
        json={"records": _build_batch_records("2026-05-01", 4, focus_hours=3.5, productivity_base=65.0)},
        headers=h_alpha,
    )
    assert res_short.status_code == 201

    with Session(engine) as session:
        with tool_execution_scope(authorized_user="usr_alpha_01", db=session, allow_demo_mode=True):
            short_forecast = predict_productivity(user_id="usr_alpha_01", task_type="forecasting")
            assert short_forecast["insufficient_data"] is True
            assert "Insufficient" in short_forecast["error"]

    # 2. Digit-suffix registered user with 0 DB rows NEVER maps to synthetic demo_user_01
    with Session(engine) as session:
        with tool_execution_scope(authorized_user="usr_0001", db=session, allow_demo_mode=True):
            digit_summary = get_behavioral_summary(user_id="usr_0001", days=7)
            assert digit_summary["insufficient_data"] is True
            assert digit_summary["error_code"] == "INSUFFICIENT_DATA"

    # 3. Ingest 8 more consecutive days (total 12 >= 7 and >= min ref+cmp drift samples) into persistent DB
    res_more = client.post(
        "/api/v1/telemetry/batch",
        json={
            "records": _build_batch_records(
                "2026-05-05",
                8,
                focus_hours=5.2,
                productivity_base=82.0,
                event_prefix="evt-more",
            )
        },
        headers=h_alpha,
    )
    assert res_more.status_code == 201

    # Verify DB -> feature engineering -> BehavioralDataPreprocessor alignment directly
    with Session(engine) as session:
        eng_df = TelemetryService.get_user_telemetry_dataframe(
            session, "usr_alpha_01", include_engineered=True
        )
        assert len(eng_df) == 12
        assert list(eng_df["record_date"]) == sorted(list(eng_df["record_date"]))
        ctx = ToolExecutionContext.get_instance()
        transformed = ctx.retro_prep.transform(eng_df)
        assert transformed.X.shape[0] == 12

        # Execute all core ML tools strictly against persistent DB telemetry
        with tool_execution_scope(authorized_user="usr_alpha_01", db=session, allow_demo_mode=False):
            summary = get_behavioral_summary(user_id="usr_alpha_01", days=7)
            assert summary.get("error") is None
            assert summary["records_analyzed"] == 7
            assert summary["data_source"] == "real_user_telemetry"

            forecast = predict_productivity(user_id="usr_alpha_01", task_type="forecasting")
            assert forecast.get("error") is None
            assert forecast["task_type"] == "prospective_forecasting"
            assert isinstance(forecast["predicted_next_day_score"], float)

            sim = run_what_if_simulation(
                user_id="usr_alpha_01",
                modifications={"focus_duration_hours": 0.5, "sleep_hours": 0.5},
                task_type="forecasting",
            )
            assert sim.get("error") is None
            assert sim["task_type"] == "future_forecasting"
            assert isinstance(sim["simulated_prediction"], float)

            drift_default = detect_behavioral_drift(user_id="usr_alpha_01")
            assert drift_default["overall_status"] == "insufficient_data"

            drift = detect_behavioral_drift(user_id="usr_alpha_01", ref_window=7, cmp_window=5)
            assert drift.get("error") is None
            assert drift["overall_status"] != "insufficient_data"

            recs = generate_recommendations(user_id="usr_alpha_01")
            assert recs.get("error") is None
            assert isinstance(recs["recommendations"], list)
            assert "safeguard_notice" in recs

    # 4. End-to-end API agent run pulls persisted DB telemetry cleanly
    agent_res = client.post(
        "/api/v1/agent/run",
        json={"goal": "Summarize my recent behavioral metrics"},
        headers=h_alpha,
    )
    assert agent_res.status_code == 200, agent_res.text
    agent_data = agent_res.json()
    assert agent_data["status"] == "COMPLETED"
    assert agent_data["user_id"] == "usr_alpha_01"
    assert any("Analyzed" in f and "usr_alpha_01" in f for f in agent_data["findings"])

    # Separate registered user with no DB rows still gets insufficient data through API agent
    digit_res = client.post(
        "/api/v1/agent/run",
        json={"goal": "Summarize my recent behavioral metrics"},
        headers=h_digit,
    )
    assert digit_res.status_code == 200
    assert any("Insufficient" in f for f in digit_res.json()["findings"])


# ---------------------------------------------------------------------------
# 4. Concurrent DB Ingestion & Agent Execution Isolation Tests
# ---------------------------------------------------------------------------


def test_concurrent_db_ingestion_and_agent_execution_isolation(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ALLOW_DEV_TOKENS", "false")
    monkeypatch.setenv("API_AUTH_SECRET", "dev-secret-key-change-in-production")
    get_settings.cache_clear()

    db_file = tmp_path / "concurrent_telemetry.db"
    engine = create_app_engine(f"sqlite:///{db_file.as_posix()}")
    set_engine(engine)
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        session.add_all(
            [
                User(
                    id="usr_conc_a",
                    username="conc_alpha",
                    display_name="Conc Alpha",
                    email="conc.a@example.com",
                    hashed_password=hash_password("ConcAlpha123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
                User(
                    id="usr_conc_b",
                    username="conc_beta",
                    display_name="Conc Beta",
                    email="conc.b@example.com",
                    hashed_password=hash_password("ConcBeta123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
            ]
        )
        session.commit()

    token_a = _login("conc_alpha", "ConcAlpha123!")
    token_b = _login("conc_beta", "ConcBeta123!")

    # Pre-warm shared ML context once
    ToolExecutionContext.get_instance()

    # Concurrent ingestion for two users simultaneously
    ingest_barrier = threading.Barrier(2)

    def _ingest_user(token: str, prefix: str, focus: float, prod_base: float):
        ingest_barrier.wait(timeout=5)
        return client.post(
            "/api/v1/telemetry/batch",
            json={
                "records": _build_batch_records(
                    "2026-06-01",
                    10,
                    focus_hours=focus,
                    productivity_base=prod_base,
                    event_prefix=prefix,
                )
            },
            headers={"Authorization": f"Bearer {token}"},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_a = pool.submit(_ingest_user, token_a, "conc-a", 2.0, 50.0)
        f_b = pool.submit(_ingest_user, token_b, "conc-b", 6.5, 90.0)
        res_a = f_a.result()
        res_b = f_b.result()

    assert res_a.status_code == 201, res_a.text
    assert res_b.status_code == 201, res_b.text
    assert res_a.json()["ingested_count"] == 10
    assert res_b.json()["ingested_count"] == 10

    # Verify strict telemetry list isolation
    rows_a = client.get("/api/v1/telemetry", headers={"Authorization": f"Bearer {token_a}"}).json()
    rows_b = client.get("/api/v1/telemetry", headers={"Authorization": f"Bearer {token_b}"}).json()
    assert rows_a["total"] == 10
    assert rows_b["total"] == 10
    assert all(item["user_id"] == "usr_conc_a" and item["focus_duration_hours"] == 2.0 for item in rows_a["items"])
    assert all(item["user_id"] == "usr_conc_b" and item["focus_duration_hours"] == 6.5 for item in rows_b["items"])

    # Concurrent summary & forecasting tool calls synchronized with barrier
    exec_barrier = threading.Barrier(2)

    def _summarize_user(user_id: str) -> dict:
        with Session(engine) as thread_session:
            with tool_execution_scope(authorized_user=user_id, db=thread_session, allow_demo_mode=False):
                exec_barrier.wait(timeout=5)
                summary = get_behavioral_summary(user_id=user_id, days=7)
                forecast = predict_productivity(user_id=user_id, task_type="forecasting")
                return {"summary": summary, "forecast": forecast}

    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(_summarize_user, "usr_conc_a")
        fb = pool.submit(_summarize_user, "usr_conc_b")
        out_a = fa.result()
        out_b = fb.result()

    assert out_a["summary"]["user_id"] == "usr_conc_a"
    assert out_a["summary"]["averages"]["focus_duration_hours"] == pytest.approx(2.0, abs=0.05)
    assert out_a["forecast"]["user_id"] == "usr_conc_a"

    assert out_b["summary"]["user_id"] == "usr_conc_b"
    assert out_b["summary"]["averages"]["focus_duration_hours"] == pytest.approx(6.5, abs=0.05)
    assert out_b["forecast"]["user_id"] == "usr_conc_b"

    # Concurrent HTTP agent requests backed directly by persisted DB telemetry
    http_barrier = threading.Barrier(2, timeout=10)
    shared_agent = agent_service.get_agent()
    orig_exec = shared_agent.executor.execute

    def synced_http_execute(proposal, authorized_user=None, db=None, allow_demo_mode=None):
        http_barrier.wait()
        return orig_exec(
            proposal,
            authorized_user=authorized_user,
            db=db,
            allow_demo_mode=allow_demo_mode,
        )

    with patch.object(shared_agent.executor, "execute", side_effect=synced_http_execute):
        with ThreadPoolExecutor(max_workers=2) as pool:
            http_a = pool.submit(
                client.post,
                "/api/v1/agent/run",
                headers={"Authorization": f"Bearer {token_a}"},
                json={"goal": "Summarize my recent focus hours"},
            )
            http_b = pool.submit(
                client.post,
                "/api/v1/agent/run",
                headers={"Authorization": f"Bearer {token_b}"},
                json={"goal": "Summarize my recent focus hours"},
            )
            http_res_a = http_a.result()
            http_res_b = http_b.result()

    assert http_res_a.status_code == 200, http_res_a.text
    assert http_res_b.status_code == 200, http_res_b.text
    data_a, data_b = http_res_a.json(), http_res_b.json()
    assert data_a["user_id"] == "usr_conc_a"
    assert data_b["user_id"] == "usr_conc_b"
    assert any("usr_conc_a" in f and "Avg Focus: 2.0h" in f for f in data_a["findings"])
    assert any("usr_conc_b" in f and "Avg Focus: 6.5h" in f for f in data_b["findings"])

    # Exception during tool scope still resets context cleanly
    with Session(engine) as session:
        with pytest.raises(RuntimeError):
            with tool_execution_scope(authorized_user="usr_conc_a", db=session, allow_demo_mode=False):
                raise RuntimeError("Simulated mid-execution failure")
        # Next request outside scope has no leftover scope
        res = get_behavioral_summary(user_id="usr_conc_a", days=7)
        assert res["error_code"] == "INSUFFICIENT_DATA"

    engine.dispose()


# ---------------------------------------------------------------------------
# 5. Milestone 2.2.2 – Atomic Batch Ingestion & DB-Authoritative Resolution
# ---------------------------------------------------------------------------


def test_atomic_batch_rollback_on_mid_batch_conflict_and_db_error(isolated_telemetry_env):
    engine = isolated_telemetry_env
    token = _login("alpha_user", "AlphaPass123!")
    headers = {"Authorization": f"Bearer {token}"}

    # Baseline committed day (2026-07-01)
    baseline = _sample_record_payload(day="2026-07-01", event_id="base-0701", productivity_score=75.0)
    assert client.post("/api/v1/telemetry", json=baseline, headers=headers).status_code == 201

    # 1. Batch with valid new rows (07-02, 07-03) and a conflicting middle row (07-01 with different score)
    # must roll back ALL new rows (zero partial commits).
    conflicting_batch = {
        "records": [
            _sample_record_payload(day="2026-07-02", event_id="atom-0702", productivity_score=80.0),
            _sample_record_payload(day="2026-07-03", event_id="atom-0703", productivity_score=81.0),
            _sample_record_payload(day="2026-07-01", event_id="base-0701", productivity_score=40.0),
            _sample_record_payload(day="2026-07-04", event_id="atom-0704", productivity_score=82.0),
        ]
    }
    res_conflict = client.post("/api/v1/telemetry/batch", json=conflicting_batch, headers=headers)
    assert res_conflict.status_code == 409

    listed = client.get("/api/v1/telemetry", headers=headers).json()
    assert listed["total"] == 1
    assert [item["record_date"] for item in listed["items"]] == ["2026-07-01"]

    # 2. Real SQLite DB trigger failure on 3rd new row rolls back earlier flushed rows in same batch
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TRIGGER abort_on_0704
                BEFORE INSERT ON behavioral_telemetry
                WHEN NEW.record_date = '2026-07-04'
                BEGIN
                    SELECT RAISE(ABORT, 'simulated database failure mid-batch');
                END;
                """
            )
        )

    failing_batch = {
        "records": [
            _sample_record_payload(day="2026-07-02", event_id="trig-0702", productivity_score=80.0),
            _sample_record_payload(day="2026-07-03", event_id="trig-0703", productivity_score=81.0),
            _sample_record_payload(day="2026-07-04", event_id="trig-0704", productivity_score=82.0),
        ]
    }
    res_db_err = client.post("/api/v1/telemetry/batch", json=failing_batch, headers=headers)
    assert res_db_err.status_code >= 400

    with Session(engine) as session:
        rows = session.scalars(
            select(BehavioralTelemetryRecord).where(BehavioralTelemetryRecord.user_id == "usr_alpha_01")
        ).all()
        assert len(rows) == 1
        assert rows[0].record_date == date(2026, 7, 1)

    with engine.begin() as conn:
        conn.execute(text("DROP TRIGGER IF EXISTS abort_on_0704"))

    # 3. Valid batch succeeds atomically and commits all rows together
    good_batch = {"records": _build_batch_records("2026-07-02", 3, event_prefix="good-07")}
    res_ok = client.post("/api/v1/telemetry/batch", json=good_batch, headers=headers)
    assert res_ok.status_code == 201
    assert res_ok.json()["ingested_count"] == 3
    assert client.get("/api/v1/telemetry", headers=headers).json()["total"] == 4


def test_atomic_batch_intra_batch_duplicates_and_concurrent_batch_safety(monkeypatch, tmp_path: Path):
    # Test intra-batch identical & conflicting duplicates + concurrent identical batch races
    token = _login("alpha_user", "AlphaPass123!")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Identical duplicate event_id and identical duplicate record_date inside one batch -> 1 created, 2 deduplicated
    item_a = _sample_record_payload(day="2026-08-01", event_id="intra-evt-1", productivity_score=83.0)
    item_same_event = _sample_record_payload(day="2026-08-01", event_id="intra-evt-1", productivity_score=83.0)
    item_same_date = _sample_record_payload(day="2026-08-01", event_id="intra-evt-2", productivity_score=83.0)
    res_dup = client.post(
        "/api/v1/telemetry/batch",
        json={"records": [item_a, item_same_event, item_same_date]},
        headers=headers,
    )
    assert res_dup.status_code == 201, res_dup.text
    body_dup = res_dup.json()
    assert body_dup["ingested_count"] == 1
    assert body_dup["duplicate_count"] == 2
    assert client.get("/api/v1/telemetry", headers=headers).json()["total"] == 1

    # Retrying identical batch stays strictly idempotent (200 OK)
    res_retry = client.post(
        "/api/v1/telemetry/batch",
        json={"records": [item_a, item_same_event]},
        headers=headers,
    )
    assert res_retry.status_code == 200
    assert res_retry.json()["ingested_count"] == 0
    assert res_retry.json()["duplicate_count"] == 2

    # 2. Intra-batch conflicting event_id or conflicting record_date -> 409 and ZERO new rows persisted
    conflict_same_event = {
        "records": [
            _sample_record_payload(day="2026-08-02", event_id="new-0802", productivity_score=77.0),
            _sample_record_payload(day="2026-08-03", event_id="intra-conf", productivity_score=79.0),
            _sample_record_payload(day="2026-08-04", event_id="intra-conf", productivity_score=79.0),
        ]
    }
    assert client.post("/api/v1/telemetry/batch", json=conflict_same_event, headers=headers).status_code == 409
    assert client.get("/api/v1/telemetry", headers=headers).json()["total"] == 1

    conflict_same_date = {
        "records": [
            _sample_record_payload(day="2026-08-02", event_id="new-0802b", productivity_score=77.0),
            _sample_record_payload(day="2026-08-05", event_id="date-conf-a", productivity_score=70.0),
            _sample_record_payload(day="2026-08-05", event_id="date-conf-b", productivity_score=91.0),
        ]
    }
    assert client.post("/api/v1/telemetry/batch", json=conflict_same_date, headers=headers).status_code == 409
    assert client.get("/api/v1/telemetry", headers=headers).json()["total"] == 1

    # 3. Concurrent identical batch submissions on file-backed SQLite remain duplicate-free and consistent
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ALLOW_DEV_TOKENS", "false")
    monkeypatch.setenv("API_AUTH_SECRET", "dev-secret-key-change-in-production")
    get_settings.cache_clear()

    conc_db = tmp_path / "concurrent_batch.db"
    conc_engine = create_app_engine(f"sqlite:///{conc_db.as_posix()}")
    set_engine(conc_engine)
    Base.metadata.create_all(conc_engine)

    with Session(conc_engine) as s:
        s.add(
            User(
                id="usr_race_01",
                username="race_user",
                display_name="Race User",
                email="race@example.com",
                hashed_password=hash_password("RacePass123!"),
                role="user",
                is_active=True,
                token_version=1,
            )
        )
        s.commit()

    race_token = _login("race_user", "RacePass123!")
    race_headers = {"Authorization": f"Bearer {race_token}"}
    race_batch = {"records": _build_batch_records("2026-09-01", 5, event_prefix="race")}

    barrier = threading.Barrier(2, timeout=10)

    def _submit_batch():
        barrier.wait()
        return client.post("/api/v1/telemetry/batch", json=race_batch, headers=race_headers)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_submit_batch)
        f2 = pool.submit(_submit_batch)
        r1 = f1.result()
        r2 = f2.result()

    assert {r1.status_code, r2.status_code}.issubset({200, 201}), (r1.text, r2.text)
    assert client.get("/api/v1/telemetry", headers=race_headers).json()["total"] == 5
    conc_engine.dispose()


def test_db_authoritative_resolution_never_uses_in_memory_fallback(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ALLOW_DEV_TOKENS", "false")
    monkeypatch.setenv("API_AUTH_SECRET", "dev-secret-key-change-in-production")
    get_settings.cache_clear()

    db_file = tmp_path / "db_authoritative.db"
    engine = create_app_engine(f"sqlite:///{db_file.as_posix()}")
    set_engine(engine)
    Base.metadata.create_all(engine)

    with Session(engine) as s:
        s.add_all(
            [
                User(
                    id="usr_alpha_01",
                    username="alpha_user",
                    display_name="Alpha User",
                    email="alpha@example.com",
                    hashed_password=hash_password("AlphaPass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
                User(
                    id="usr_beta_02",
                    username="beta_user",
                    display_name="Beta User",
                    email="beta@example.com",
                    hashed_password=hash_password("BetaPass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
                User(
                    id="usr_0001",
                    username="digit_real_01",
                    display_name="Digit Real User",
                    email="digit01@example.com",
                    hashed_password=hash_password("DigitPass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
            ]
        )
        s.commit()

    token_alpha = _login("alpha_user", "AlphaPass123!")
    token_beta = _login("beta_user", "BetaPass123!")
    token_digit = _login("digit_real_01", "DigitPass123!")
    h_alpha = {"Authorization": f"Bearer {token_alpha}"}
    h_beta = {"Authorization": f"Bearer {token_beta}"}
    h_digit = {"Authorization": f"Bearer {token_digit}"}

    ctx = ToolExecutionContext.get_instance()

    def _make_memory_df(user_id: str, focus: float) -> pd.DataFrame:
        start = date(2026, 10, 1)
        return pd.DataFrame(
            [
                {
                    "user_id": user_id,
                    "record_date": (start + timedelta(days=i)).isoformat(),
                    "sleep_hours": 7.5,
                    "sleep_quality": 4,
                    "focus_duration_hours": focus,
                    "screen_time_hours": 6.0,
                    "tasks_planned": 5,
                    "tasks_completed": 5,
                    "task_difficulty_avg": 3.0,
                    "work_session_duration_hours": max(focus + 1.0, 6.0),
                    "inactivity_duration_hours": 1.0,
                    "interruption_count": 2,
                    "mood_score": 4,
                    "perceived_stress": 2,
                    "productivity_score": 80.0,
                }
                for i in range(10)
            ]
        )

    # Register in-memory telemetry for alpha, beta, and digit-suffix real user
    ctx.register_user_telemetry("usr_alpha_01", _make_memory_df("usr_alpha_01", focus=9.0))
    ctx.register_user_telemetry("usr_beta_02", _make_memory_df("usr_beta_02", focus=8.8))
    ctx.register_user_telemetry("usr_0001", _make_memory_df("usr_0001", focus=7.7))

    # 1. With DB present & EMPTY table, ALL users MUST get explicit INSUFFICIENT_DATA (never in-memory, never synthetic)
    with Session(engine) as session:
        with tool_execution_scope(authorized_user="usr_alpha_01", db=session, allow_demo_mode=True):
            empty_db_summary = get_behavioral_summary("usr_alpha_01", days=7)
            assert empty_db_summary["insufficient_data"] is True
            assert empty_db_summary["error_code"] == "INSUFFICIENT_DATA"

        with tool_execution_scope(authorized_user="usr_0001", db=session, allow_demo_mode=True):
            digit_db_summary = get_behavioral_summary("usr_0001", days=7)
            assert digit_db_summary["insufficient_data"] is True
            assert digit_db_summary["error_code"] == "INSUFFICIENT_DATA"

    # API route also returns honest insufficient data even though process memory contains stale rows
    api_empty = client.post(
        "/api/v1/agent/run",
        json={"goal": "Summarize my recent behavioral metrics"},
        headers=h_alpha,
    )
    assert api_empty.status_code == 200
    assert any("Insufficient" in f for f in api_empty.json()["findings"])

    api_digit = client.post(
        "/api/v1/agent/run",
        json={"goal": "Summarize my recent behavioral metrics"},
        headers=h_digit,
    )
    assert api_digit.status_code == 200
    assert any("Insufficient" in f for f in api_digit.json()["findings"])

    # 2. Populate DB for alpha ONLY (10 days with focus=2.5h, NOT memory's 9.0h) -> never merges with memory
    res_seed = client.post(
        "/api/v1/telemetry/batch",
        json={"records": _build_batch_records("2026-10-01", 10, focus_hours=2.5, event_prefix="auth-db")},
        headers=h_alpha,
    )
    assert res_seed.status_code == 201

    with Session(engine) as session:
        with tool_execution_scope(authorized_user="usr_alpha_01", db=session, allow_demo_mode=False):
            db_summary = get_behavioral_summary("usr_alpha_01", days=14)
            assert db_summary.get("error") is None
            assert db_summary["records_analyzed"] == 10
            assert db_summary["averages"]["focus_duration_hours"] == pytest.approx(2.5, abs=0.05)

    # 3. Concurrent isolation: alpha has DB rows (2.5h), beta has 0 DB rows (despite 8.8h in memory)
    conc_barrier = threading.Barrier(2, timeout=10)
    shared_agent = agent_service.get_agent()
    orig_exec = shared_agent.executor.execute

    def synced_exec(proposal, authorized_user=None, db=None, allow_demo_mode=None):
        conc_barrier.wait()
        return orig_exec(
            proposal,
            authorized_user=authorized_user,
            db=db,
            allow_demo_mode=allow_demo_mode,
        )

    with patch.object(shared_agent.executor, "execute", side_effect=synced_exec):
        with ThreadPoolExecutor(max_workers=2) as pool:
            fa = pool.submit(
                client.post,
                "/api/v1/agent/run",
                headers=h_alpha,
                json={"goal": "Summarize my recent focus hours"},
            )
            fb = pool.submit(
                client.post,
                "/api/v1/agent/run",
                headers=h_beta,
                json={"goal": "Summarize my recent focus hours"},
            )
            ra = fa.result()
            rb = fb.result()

    assert ra.status_code == 200
    assert rb.status_code == 200
    assert any("usr_alpha_01" in f and "Avg Focus: 2.5h" in f for f in ra.json()["findings"]), ra.json()
    assert any("Insufficient" in f for f in rb.json()["findings"]), rb.json()

    # 4. Non-DB dev/test execution (scope.db is None) preserves explicitly permitted in-memory telemetry
    with tool_execution_scope(authorized_user="usr_beta_02", db=None, allow_demo_mode=False):
        non_db_summary = get_behavioral_summary("usr_beta_02", days=7)
        assert non_db_summary.get("error") is None
        assert non_db_summary["averages"]["focus_duration_hours"] == pytest.approx(8.8, abs=0.05)

    engine.dispose()


def test_telemetry_insights_endpoint_real_user_periods_empty_and_isolation(isolated_telemetry_env):
    h_alpha = {"Authorization": f"Bearer {_login('alpha_user', 'AlphaPass123!')}"}
    h_beta = {"Authorization": f"Bearer {_login('beta_user', 'BetaPass123!')}"}

    # 1. Empty user gets has_data=False, data_source='unknown', zero synthetic fallback
    empty_res = client.get("/api/v1/telemetry/insights?days=14", headers=h_alpha)
    assert empty_res.status_code == 200, empty_res.text
    empty_body = empty_res.json()
    assert empty_body["has_data"] is False
    assert empty_body["data_source"] == "unknown"
    assert empty_body["records_analyzed"] == 0
    assert empty_body["series"] == []

    # 2. Seed distinct persisted records for alpha across 20 days (first 10 days focus=3.0h, recent 10 days focus=5.5h)
    older = _build_batch_records("2026-05-01", 10, focus_hours=3.0, event_prefix="m241-old")
    newer = _build_batch_records("2026-05-11", 10, focus_hours=5.5, event_prefix="m241-new")
    assert client.post("/api/v1/telemetry/batch", json={"records": older}, headers=h_alpha).status_code == 201
    assert client.post("/api/v1/telemetry/batch", json={"records": newer}, headers=h_alpha).status_code == 201

    # Seed different values for beta to verify strict cross-user isolation
    beta_recs = _build_batch_records("2026-05-01", 5, focus_hours=1.2, event_prefix="m241-beta")
    assert client.post("/api/v1/telemetry/batch", json={"records": beta_recs}, headers=h_beta).status_code == 201

    # 3. 7-day insights reflect ONLY latest 7 days (May 14..20, focus=5.5h)
    ins_7 = client.get("/api/v1/telemetry/insights?days=7", headers=h_alpha)
    assert ins_7.status_code == 200, ins_7.text
    b7 = ins_7.json()
    assert b7["has_data"] is True
    assert b7["data_source"] == "real_user_telemetry"
    assert b7["records_analyzed"] == 7
    assert b7["total_available_records"] == 20
    assert b7["date_range"] == {"start": "2026-05-14", "end": "2026-05-20"}
    assert b7["summary"]["focus_duration_hours"] == pytest.approx(5.5, abs=0.05)
    assert len(b7["series"]) == 7
    assert b7["series"][-1]["work_session_utilization"] is not None

    # 4. 30-day insights cover all 20 days (mean focus ~4.25h)
    ins_30 = client.get("/api/v1/telemetry/insights?days=30", headers=h_alpha)
    assert ins_30.status_code == 200
    b30 = ins_30.json()
    assert b30["records_analyzed"] == 20
    assert b30["summary"]["focus_duration_hours"] == pytest.approx(4.25, abs=0.05)

    # 5. Explicit date range filtering works and inverted range returns 422
    ins_rng = client.get(
        "/api/v1/telemetry/insights?start_date=2026-05-01&end_date=2026-05-10",
        headers=h_alpha,
    )
    assert ins_rng.status_code == 200
    assert ins_rng.json()["records_analyzed"] == 10
    assert ins_rng.json()["summary"]["focus_duration_hours"] == pytest.approx(3.0, abs=0.05)

    bad_rng = client.get(
        "/api/v1/telemetry/insights?start_date=2026-05-20&end_date=2026-05-01",
        headers=h_alpha,
    )
    assert bad_rng.status_code == 422

    # 6. Beta sees only beta's 1.2h telemetry; alpha cannot read synthetic or beta data
    ins_beta = client.get("/api/v1/telemetry/insights?days=14", headers=h_beta)
    assert ins_beta.status_code == 200
    assert ins_beta.json()["user_id"] == "usr_beta_02"
    assert ins_beta.json()["records_analyzed"] == 5
    assert ins_beta.json()["summary"]["focus_duration_hours"] == pytest.approx(1.2, abs=0.05)

    syn_res = client.get("/api/v1/telemetry/insights?days=14", headers={"Authorization": "Bearer dev-synthetic-00"})
    assert syn_res.status_code in (401, 403)


def test_telemetry_drift_endpoint_states_methodology_and_isolation(isolated_telemetry_env):
    h_alpha = {"Authorization": f"Bearer {_login('alpha_user', 'AlphaPass123!')}"}
    h_beta = {"Authorization": f"Bearer {_login('beta_user', 'BetaPass123!')}"}

    # 1. Empty user gets has_data=False, data_source='unknown', overall_status='insufficient_data'
    empty_res = client.get("/api/v1/telemetry/drift?reference_days=14&comparison_days=7", headers=h_alpha)
    assert empty_res.status_code == 200, empty_res.text
    empty_body = empty_res.json()
    assert empty_body["has_data"] is False
    assert empty_body["data_source"] == "unknown"
    assert empty_body["overall_status"] == "insufficient_data"
    assert empty_body["feature_results"] == []
    assert "Mann-Whitney U" in empty_body["methodology"]["hypothesis_test"]
    assert "Benjamini-Hochberg" in empty_body["methodology"]["multiple_testing_correction"]
    assert "Kolmogorov" not in empty_body["methodology"]["hypothesis_test"]

    # 2. Insufficient historical depth (5 days for alpha) -> real_user_telemetry + insufficient_data, no fabricated stats
    short_recs = _build_batch_records("2026-05-01", 5, focus_hours=4.8, event_prefix="m243-short")
    assert client.post("/api/v1/telemetry/batch", json={"records": short_recs}, headers=h_alpha).status_code == 201

    insuff_res = client.get("/api/v1/telemetry/drift?reference_days=14&comparison_days=7", headers=h_alpha)
    assert insuff_res.status_code == 200, insuff_res.text
    insuff_body = insuff_res.json()
    assert insuff_body["has_data"] is True
    assert insuff_body["data_source"] == "real_user_telemetry"
    assert insuff_body["overall_status"] == "insufficient_data"
    assert insuff_body["drifted_features_count"] == 0
    assert "Insufficient historical data" in insuff_body["summary_narrative"]
    for item in insuff_body["feature_results"]:
        assert item["status"] == "insufficient_data"
        assert item["cohens_d"] is None
        assert item["p_value_adjusted"] is None

    # 3. Extend beta with 21 consistent days -> overall_status='no_drift' (distinct from insufficient_data)
    stable_recs = _build_batch_records("2026-05-01", 21, focus_hours=5.0, productivity_base=75.0, event_prefix="m243-stable")
    assert client.post("/api/v1/telemetry/batch", json={"records": stable_recs}, headers=h_beta).status_code == 201

    stable_res = client.get("/api/v1/telemetry/drift?reference_days=14&comparison_days=7", headers=h_beta)
    assert stable_res.status_code == 200, stable_res.text
    stable_body = stable_res.json()
    assert stable_body["user_id"] == "usr_beta_02"
    assert stable_body["data_source"] == "real_user_telemetry"
    assert stable_body["overall_status"] == "no_drift"
    assert stable_body["drifted_features_count"] == 0
    assert stable_body["reference_sample_count"] == 14
    assert stable_body["comparison_sample_count"] == 7
    assert len(stable_body["longitudinal_windows"]) >= 2

    # 4. Extend alpha across 21 days with strong recent drop in focus & productivity shift -> real drift detected
    alpha_base = _build_batch_records(
        "2026-05-06", 9, focus_hours=5.2, productivity_base=82.0, event_prefix="m243-abase"
    )
    # Days May 1..5 were 4.8h (total 14 reference days May 1..14), now add May 15..21 with sharp focus drop + variance
    alpha_shift = []
    for idx in range(7):
        day_str = (date(2026, 5, 15) + timedelta(days=idx)).isoformat()
        rec = _sample_record_payload(
            day=day_str,
            event_id=f"m243-ashift-{idx}",
            focus_duration_hours=1.8 + (idx % 3) * 0.2,
            sleep_hours=5.5 + (idx % 2) * 0.3,
            screen_time_hours=11.0 + (idx % 3) * 0.4,
            interruption_count=8 + idx,
            productivity_score=54.0 + idx,
            mood_score=2,
            perceived_stress=5,
        )
        alpha_shift.append(rec)
    assert client.post("/api/v1/telemetry/batch", json={"records": alpha_base}, headers=h_alpha).status_code == 201
    assert client.post("/api/v1/telemetry/batch", json={"records": alpha_shift}, headers=h_alpha).status_code == 201

    drift_res = client.get("/api/v1/telemetry/drift?reference_days=14&comparison_days=7", headers=h_alpha)
    assert drift_res.status_code == 200, drift_res.text
    drift_body = drift_res.json()
    assert drift_body["user_id"] == "usr_alpha_01"
    assert drift_body["data_source"] == "real_user_telemetry"
    assert drift_body["overall_status"] in ("strong_drift", "tentative_drift")
    assert drift_body["drifted_features_count"] >= 1
    focus_item = next(f for f in drift_body["feature_results"] if f["feature"] == "focus_duration_hours")
    assert focus_item["status"] in ("strong_drift", "tentative_drift")
    assert focus_item["cohens_d"] is not None and focus_item["cohens_d"] < -1.0
    assert focus_item["p_value_adjusted"] is not None and focus_item["p_value_adjusted"] < 0.05
    assert focus_item["psi"] is not None

    # 5. Beta remains isolated (still no_drift)
    beta_recheck = client.get("/api/v1/telemetry/drift?reference_days=14&comparison_days=7", headers=h_beta)
    assert beta_recheck.status_code == 200
    assert beta_recheck.json()["overall_status"] == "no_drift"


def test_telemetry_recommendations_endpoint_provenance_evidence_and_isolation(isolated_telemetry_env):
    h_alpha = {"Authorization": f"Bearer {_login('alpha_user', 'AlphaPass123!')}"}
    h_beta = {"Authorization": f"Bearer {_login('beta_user', 'BetaPass123!')}"}

    # 1. Empty user -> has_data=False, data_source='unknown', zero synthetic recommendations
    empty_res = client.get("/api/v1/telemetry/recommendations?monitoring_days=7", headers=h_alpha)
    assert empty_res.status_code == 200, empty_res.text
    empty_body = empty_res.json()
    assert empty_body["has_data"] is False
    assert empty_body["insufficient_data"] is True
    assert empty_body["data_source"] == "unknown"
    assert empty_body["training_data_source"] == "not_applicable"
    assert empty_body["personalization_scope"] == "user_observations_only"
    assert empty_body["recommendations"] == []

    # 2. Insufficient recent telemetry (2 days < min_monitoring_days=4) -> REC-DAT-001 with real_user_telemetry provenance
    sparse_recs = _build_batch_records("2026-05-01", 2, focus_hours=4.5, event_prefix="m244-sparse")
    assert client.post("/api/v1/telemetry/batch", json={"records": sparse_recs}, headers=h_alpha).status_code == 201

    insuff_res = client.get("/api/v1/telemetry/recommendations?monitoring_days=7", headers=h_alpha)
    assert insuff_res.status_code == 200, insuff_res.text
    insuff_body = insuff_res.json()
    assert insuff_body["has_data"] is True
    assert insuff_body["insufficient_data"] is True
    assert insuff_body["data_source"] == "real_user_telemetry"
    assert insuff_body["training_data_source"] == "not_applicable"
    assert insuff_body["personalization_scope"] == "user_observations_only"
    assert len(insuff_body["recommendations"]) == 1
    assert insuff_body["recommendations"][0]["recommendation_id"] == "REC-DAT-001"
    assert insuff_body["recommendations"][0]["observed_evidence"]["recorded_days"] == 2

    # 3. Beta with balanced 7-day telemetry -> healthy path (insufficient_data=False, 0 rules triggered)
    balanced_recs = _build_batch_records("2026-05-01", 7, focus_hours=4.5, productivity_base=78.0, event_prefix="m244-bal")
    assert client.post("/api/v1/telemetry/batch", json={"records": balanced_recs}, headers=h_beta).status_code == 201
    bal_res = client.get("/api/v1/telemetry/recommendations?monitoring_days=7", headers=h_beta)
    assert bal_res.status_code == 200, bal_res.text
    bal_body = bal_res.json()
    assert bal_body["user_id"] == "usr_beta_02"
    assert bal_body["has_data"] is True
    assert bal_body["insufficient_data"] is False
    assert bal_body["recommendations"] == []
    assert len(bal_body["rules_evaluated"]) > 0

    # 4. Alpha with high interruptions, low sleep, high stress over 7 days -> real prioritized recommendations with evidence
    strained_recs = []
    for idx in range(7):
        day_str = (date(2026, 5, 10) + timedelta(days=idx)).isoformat()
        strained_recs.append(
            _sample_record_payload(
                day=day_str,
                event_id=f"m244-strain-{idx}",
                sleep_hours=5.2,
                focus_duration_hours=1.5,
                work_session_duration_hours=6.0,
                inactivity_duration_hours=1.0,
                tasks_planned=6,
                tasks_completed=2,
                interruption_count=9,
                perceived_stress=5,
                mood_score=2,
                productivity_score=52.0,
            )
        )
    assert client.post("/api/v1/telemetry/batch", json={"records": strained_recs}, headers=h_alpha).status_code == 201

    rec_res = client.get("/api/v1/telemetry/recommendations?monitoring_days=7", headers=h_alpha)
    assert rec_res.status_code == 200, rec_res.text
    rec_body = rec_res.json()
    assert rec_body["user_id"] == "usr_alpha_01"
    assert rec_body["has_data"] is True
    assert rec_body["insufficient_data"] is False
    assert rec_body["data_source"] == "real_user_telemetry"
    assert rec_body["training_data_source"] == "not_applicable"
    assert rec_body["personalization_scope"] == "user_observations_only"
    recs = rec_body["recommendations"]
    assert len(recs) >= 3
    scores = [r["priority_score"] for r in recs]
    assert scores == sorted(scores, reverse=True)
    rec_ids = {r["recommendation_id"] for r in recs}
    assert {"REC-INT-001", "REC-SLP-001", "REC-STR-001"}.issubset(rec_ids)
    int_item = next(r for r in recs if r["recommendation_id"] == "REC-INT-001")
    assert int_item["observed_evidence"]["mean_interruption_count"] == pytest.approx(9.0, abs=0.05)

    # 5. User beta remains isolated
    beta_recheck = client.get("/api/v1/telemetry/recommendations?monitoring_days=7", headers=h_beta)
    assert beta_recheck.status_code == 200
    assert beta_recheck.json()["recommendations"] == []


def test_telemetry_simulation_endpoints_baseline_mapping_validation_and_isolation(isolated_telemetry_env):
    h_alpha = {"Authorization": f"Bearer {_login('alpha_user', 'AlphaPass123!')}"}
    h_beta = {"Authorization": f"Bearer {_login('beta_user', 'BetaPass123!')}"}

    # 1. Empty user -> has_data=False, no synthetic baseline substitution
    empty_base = client.get("/api/v1/telemetry/simulation/baseline", headers=h_alpha)
    assert empty_base.status_code == 200, empty_base.text
    eb = empty_base.json()
    assert eb["has_data"] is False
    assert eb["data_source"] == "unknown"
    assert eb["training_data_source"] == "not_applicable"
    assert eb["baseline_inputs"] is None

    empty_sim = client.post(
        "/api/v1/telemetry/simulate",
        headers=h_alpha,
        json={"task_type": "retrospective", "parameter_mode": "absolute", "modifications": {"focus_duration_hours": 5.0}},
    )
    assert empty_sim.status_code == 200, empty_sim.text
    assert empty_sim.json()["has_data"] is False
    assert empty_sim.json()["insufficient_data"] is True
    assert empty_sim.json()["data_source"] == "unknown"

    # 2. Validation rejects NaN, Infinity, booleans, extra user_id, unknown feature, focus > work_session with HTTP 422
    alpha_recs = _build_batch_records("2026-05-01", 3, focus_hours=3.5, productivity_base=70.0, event_prefix="m245-a")
    assert client.post("/api/v1/telemetry/batch", json={"records": alpha_recs}, headers=h_alpha).status_code == 201

    bad_payloads = [
        '{"task_type":"retrospective","parameter_mode":"absolute","modifications":{"focus_duration_hours":NaN}}',
        '{"task_type":"retrospective","parameter_mode":"absolute","modifications":{"focus_duration_hours":true}}',
        '{"task_type":"retrospective","parameter_mode":"absolute","modifications":{"unknown_col":2.0}}',
        '{"task_type":"retrospective","parameter_mode":"absolute","modifications":{"focus_duration_hours":12.0,"work_session_duration_hours":4.0}}',
        '{"task_type":"retrospective","parameter_mode":"absolute","target_user_id":"usr_beta_02","modifications":{"focus_duration_hours":4.0}}',
    ]
    for raw_json in bad_payloads:
        bad_res = client.post(
            "/api/v1/telemetry/simulate",
            headers={**h_alpha, "Content-Type": "application/json"},
            content=raw_json,
        )
        assert bad_res.status_code == 422, (raw_json, bad_res.text)

    # 3. Sparse user (3 days < 7): baseline + retrospective succeed with global training provenance; forecasting reports insufficient_data
    base_res = client.get("/api/v1/telemetry/simulation/baseline", headers=h_alpha)
    assert base_res.status_code == 200, base_res.text
    base_body = base_res.json()
    assert base_body["user_id"] == "usr_alpha_01"
    assert base_body["has_data"] is True
    assert base_body["data_source"] == "real_user_telemetry"
    assert base_body["training_data_source"] == "synthetic_cohort"
    assert base_body["personalization_scope"] == "user_observations_and_global_model"
    assert base_body["baseline_inputs"]["focus_duration_hours"] == pytest.approx(3.5, abs=0.01)
    assert base_body["forecasting_eligible"] is False

    fc_sparse = client.post(
        "/api/v1/telemetry/simulate",
        headers=h_alpha,
        json={"task_type": "forecasting", "parameter_mode": "absolute", "modifications": {"focus_duration_hours": 5.0}},
    )
    assert fc_sparse.status_code == 200
    fc_body = fc_sparse.json()
    assert fc_body["insufficient_data"] is True
    assert fc_body["data_source"] == "real_user_telemetry"
    assert fc_body["training_data_source"] == "not_applicable"
    assert fc_body["personalization_scope"] == "user_observations_only"

    # 4. Run multiple hypothetical scenarios using absolute mode -> coupled feature recalculation + zero DB mutation
    sim1 = client.post(
        "/api/v1/telemetry/simulate",
        headers=h_alpha,
        json={
            "task_type": "retrospective",
            "parameter_mode": "absolute",
            "modifications": {"focus_duration_hours": 5.5, "work_session_duration_hours": 7.0, "interruption_count": 1},
        },
    )
    assert sim1.status_code == 200, sim1.text
    s1 = sim1.json()
    assert s1["has_data"] is True
    assert s1["insufficient_data"] is False
    assert s1["persisted"] is False
    assert s1["parameter_mode"] == "absolute"
    assert s1["simulated_input"]["focus_duration_hours"] == pytest.approx(5.5, abs=0.01)
    assert s1["baseline_input"]["focus_duration_hours"] == pytest.approx(3.5, abs=0.01)
    assert "work_session_utilization" in s1["recalculated_features"]
    assert s1["simulated_input"]["work_session_utilization"] == pytest.approx(5.5 / 7.0, abs=0.01)

    sim2 = client.post(
        "/api/v1/telemetry/simulate",
        headers=h_alpha,
        json={
            "task_type": "retrospective",
            "parameter_mode": "absolute",
            "modifications": {"focus_duration_hours": 2.0, "sleep_hours": 5.0},
        },
    )
    assert sim2.status_code == 200
    assert sim2.json()["baseline_input"]["focus_duration_hours"] == pytest.approx(3.5, abs=0.01)

    # Confirm persisted DB telemetry untouched after multiple simulations
    persisted_list = client.get("/api/v1/telemetry", headers=h_alpha)
    assert persisted_list.status_code == 200
    assert persisted_list.json()["total"] == 3
    assert persisted_list.json()["items"][-1]["focus_duration_hours"] == pytest.approx(3.5, abs=0.01)

    # 5. Seed beta with 8 consecutive days -> beta forecasting eligible & strictly isolated from alpha
    beta_recs = _build_batch_records("2026-05-01", 8, focus_hours=6.0, productivity_base=85.0, event_prefix="m245-b")
    assert client.post("/api/v1/telemetry/batch", json={"records": beta_recs}, headers=h_beta).status_code == 201

    beta_fc = client.post(
        "/api/v1/telemetry/simulate",
        headers=h_beta,
        json={
            "task_type": "forecasting",
            "parameter_mode": "absolute",
            "modifications": {"focus_duration_hours": 7.0, "work_session_duration_hours": 8.0},
        },
    )
    assert beta_fc.status_code == 200, beta_fc.text
    bfb = beta_fc.json()
    assert bfb["user_id"] == "usr_beta_02"
    assert bfb["insufficient_data"] is False
    assert bfb["task_type"] == "future_forecasting"
    assert bfb["simulated_input"]["focus_duration_hours"] == pytest.approx(7.0, abs=0.01)
    assert "work_session_utilization" in bfb["recalculated_features"]
    assert isinstance(bfb["baseline_prediction"], float)
    assert isinstance(bfb["simulated_prediction"], float)





