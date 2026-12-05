"""PostgreSQL migration compatibility & offline DDL verification tests (Milestone 2.4.9).

Normal test runs stay completely independent of a running PostgreSQL server:
- Offline PostgreSQL DDL, revision-length, ORM parity, and RFC-8259 JSON sanitization
  checks run unconditionally.
- Full live PostgreSQL execution (upgrade, legacy-row preservation, nested JSON round-trip,
  FK/uniqueness rollback, downgrade, and re-upgrade) runs automatically when TEST_POSTGRES_URL
  points to a disposable PostgreSQL database.
"""

from datetime import date, datetime, timezone
import json
import os
import uuid

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import app.db.models  # noqa: F401
from app.core.security import get_password_hash
from app.db.base import Base
from app.db.models.history import AgentExecutionRecord
from app.db.models.telemetry import BehavioralTelemetryRecord
from app.db.models.user import User
from app.services.history_service import HistoryService, _sanitize_json_value

_TEST_POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL", "").strip()


# ---------------------------------------------------------------------------
# Unconditional PostgreSQL DDL / Dialect / JSON Compatibility Tests
# ---------------------------------------------------------------------------


def test_alembic_revisions_fit_postgres_alembic_version_limit():
    cfg = Config("alembic.ini")
    script = ScriptDirectory.from_config(cfg)
    revisions = list(script.walk_revisions())
    assert len(revisions) >= 5
    for rev in revisions:
        assert len(rev.revision) <= 32, (
            f"Revision '{rev.revision}' exceeds PostgreSQL alembic_version.version_num VARCHAR(32) limit."
        )


def test_postgres_offline_ddl_upgrade_and_005_downgrade_are_clean(capsys):
    pg_offline_url = "postgresql+psycopg://postgres:change_me@localhost:5432/verify_pg_offline"

    cfg_up = Config("alembic.ini")
    cfg_up.set_main_option("sqlalchemy.url", pg_offline_url)
    command.upgrade(cfg_up, "head", sql=True)
    up_captured = capsys.readouterr()
    upgrade_sql = up_captured.out

    assert "CREATE TABLE users" in upgrade_sql
    assert "CREATE TABLE agent_execution_records" in upgrade_sql
    assert "CREATE TABLE revoked_tokens" in upgrade_sql
    assert "CREATE TABLE behavioral_telemetry" in upgrade_sql
    assert "ALTER TABLE agent_execution_records ADD COLUMN provider_mode VARCHAR(96)" in upgrade_sql
    assert "ALTER TABLE agent_execution_records ADD COLUMN verification_details JSON" in upgrade_sql
    assert "ALTER TABLE behavioral_telemetry ADD COLUMN data_source VARCHAR(32)" in upgrade_sql
    assert "ALTER TABLE behavioral_telemetry ADD COLUMN energy_level INTEGER" in upgrade_sql
    assert "CREATE TABLE suggestion_feedback" in upgrade_sql
    assert "UPDATE alembic_version SET version_num='007_suggestion_feedback'" in upgrade_sql

    cfg_down = Config("alembic.ini")
    cfg_down.set_main_option("sqlalchemy.url", pg_offline_url)
    command.downgrade(cfg_down, "006_daily_checkin_provenance:005_execution_snapshots", sql=True)
    down_006 = capsys.readouterr().out
    assert "ALTER TABLE behavioral_telemetry DROP COLUMN notes" in down_006
    assert "ALTER TABLE behavioral_telemetry DROP COLUMN data_source" in down_006
    assert "UPDATE alembic_version SET version_num='005_execution_snapshots'" in down_006
    assert "DROP TABLE behavioral_telemetry" not in down_006

    command.downgrade(cfg_down, "005_execution_snapshots:004_behavioral_telemetry", sql=True)
    down_captured = capsys.readouterr()
    downgrade_sql = down_captured.out

    assert "ALTER TABLE agent_execution_records DROP COLUMN verification_details" in downgrade_sql
    assert "ALTER TABLE agent_execution_records DROP COLUMN error_detail" in downgrade_sql
    assert "UPDATE alembic_version SET version_num='004_behavioral_telemetry'" in downgrade_sql
    # PostgreSQL downgrade must use ALTER TABLE DROP COLUMN rather than rebuilding the table
    assert "DROP TABLE agent_execution_records" not in downgrade_sql


def test_json_snapshot_sanitization_is_strict_rfc8259_for_postgres_json():
    payload = {
        "findings": ["Mean focus: 5.5h", float("nan")],
        "recommendations": [
            {
                "title": "Protect focus block",
                "priority_score": 0.91,
                "evidence": {"delta": float("inf"), "days": 14},
            }
        ],
        "simulation_result": {
            "simulated_prediction": 78.4,
            "baseline_prediction": float("-inf"),
            "origin_date": date(2026, 11, 29),
        },
        "verification_details": {
            "is_verified": True,
            "verification_status": "verified",
            "unsupported_claims": [],
        },
    }
    cleaned = _sanitize_json_value(payload)
    # PostgreSQL JSON rejects NaN/Infinity; allow_nan=False verifies strict RFC-8259 JSON compliance
    dumped = json.dumps(cleaned, allow_nan=False)
    reloaded = json.loads(dumped)
    assert reloaded["findings"][1] is None
    assert reloaded["recommendations"][0]["evidence"]["delta"] is None
    assert reloaded["simulation_result"]["baseline_prediction"] is None
    assert reloaded["simulation_result"]["origin_date"] == "2026-11-29"


def test_orm_metadata_matches_migrated_schema_across_all_tables(tmp_path, monkeypatch):
    db_file = tmp_path / "orm_parity.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    engine = create_engine(db_url)
    try:
        insp = inspect(engine)
        migrated_tables = set(insp.get_table_names())
        assert set(Base.metadata.tables.keys()).issubset(migrated_tables)

        for table_name, table_obj in Base.metadata.tables.items():
            migrated_cols = {c["name"] for c in insp.get_columns(table_name)}
            orm_cols = {c.name for c in table_obj.columns}
            assert orm_cols == migrated_cols, f"Schema drift on table '{table_name}'"
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# Environment-Gated Live PostgreSQL Migration Verification
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not _TEST_POSTGRES_URL,
    reason="TEST_POSTGRES_URL not configured; no disposable PostgreSQL server available.",
)
def test_disposable_postgres_migration_chain_and_snapshot_integrity():
    parsed = make_url(_TEST_POSTGRES_URL)
    if not parsed.drivername.startswith("postgresql"):
        pytest.fail("TEST_POSTGRES_URL must use a postgresql SQLAlchemy driver.")
    if (parsed.database or "").lower() == "cognitive_twin" and os.environ.get("ALLOW_TEST_POSTGRES_RESET") != "1":
        pytest.fail("Refusing to run destructive migration test against 'cognitive_twin' database.")

    engine = create_engine(_TEST_POSTGRES_URL)
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", _TEST_POSTGRES_URL)

    try:
        # 1. Start clean on disposable test DB and run full 001 -> 007 chain
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")

        with engine.connect() as conn:
            ver = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert ver == "007_suggestion_feedback"

        insp = inspect(engine)
        assert {"users", "agent_execution_records", "revoked_tokens", "behavioral_telemetry", "suggestion_feedback"}.issubset(
            set(insp.get_table_names())
        )

        # 2. Downgrade 006 -> 004, seed pre-005 user and execution record, then re-upgrade 004 -> head (006)
        command.downgrade(cfg, "004_behavioral_telemetry")
        suffix = uuid.uuid4().hex[:8]
        uid = f"pg_user_{suffix}"
        now_utc = datetime.now(timezone.utc)

        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (id, username, display_name, email, hashed_password, role, is_active, token_version, failed_login_attempts, created_at, updated_at) "
                    "VALUES (:id, :u, 'PG User', :e, :hp, 'user', true, 1, 0, :ts, :ts)"
                ),
                {"id": uid, "u": f"pg_{suffix}", "e": f"pg_{suffix}@example.com", "hp": get_password_hash("PgPass123!"), "ts": now_utc},
            )
            conn.execute(
                text(
                    "INSERT INTO agent_execution_records "
                    "(id, request_id, user_id, status, user_goal, provider, model, execution_mode, execution_latency, tools_called, "
                    "findings_count, recommendations_count, simulation_performed, verification_passed, findings_summary, created_at, updated_at) "
                    "VALUES (:id, :rid, :uid, 'COMPLETED', 'Pre-005 legacy query', 'mock', 'mock', 'mock', 0.2, '[]'::json, 1, 0, false, true, 'Legacy summary', :ts, :ts)"
                ),
                {"id": f"exec_pre_{suffix}", "rid": f"req_pre_{suffix}", "uid": uid, "ts": now_utc},
            )

        command.upgrade(cfg, "head")

        with Session(engine) as session:
            legacy = session.get(AgentExecutionRecord, f"exec_pre_{suffix}")
            assert legacy is not None
            assert legacy.findings_summary == "Legacy summary"
            assert legacy.findings is None
            assert legacy.verification_details is None
            assert legacy.data_source is None

            # 3. Insert complete nested JSON snapshot + telemetry row (with 006 check-in fields) and verify round-trip
            session.add(
                BehavioralTelemetryRecord(
                    id=f"tel_pg_{suffix}",
                    user_id=uid,
                    event_id=f"evt_pg_{suffix}",
                    observed_at=now_utc,
                    record_date=now_utc.date(),
                    sleep_hours=7.5,
                    sleep_quality=4,
                    focus_duration_hours=5.5,
                    screen_time_hours=7.0,
                    tasks_planned=5,
                    tasks_completed=4,
                    task_difficulty_avg=3.0,
                    work_session_duration_hours=6.0,
                    inactivity_duration_hours=0.5,
                    interruption_count=2,
                    mood_score=4,
                    perceived_stress=2,
                    productivity_score=81.0,
                    data_source="user_reported",
                    energy_level=8,
                    stress_level_10=3,
                    mood_label="Calm",
                    breaks_count=3,
                    distractions="Notifications",
                    notes="Deep morning focus",
                )
            )
            session.commit()

            created = HistoryService.create_record(
                db=session,
                request_id=f"req_full_{suffix}",
                user_id=uid,
                status="PARTIAL",
                user_goal="Verify full PostgreSQL JSON snapshot",
                provider="deterministic_fallback",
                model="deterministic-template",
                execution_mode="deterministic_fallback",
                execution_latency=0.33,
                tools_called=[
                    {
                        "tool_name": "generate_recommendations",
                        "status": "SUCCESS",
                        "executed": True,
                        "duration_ms": 14.2,
                        "data_source": "real_user_telemetry",
                    }
                ],
                findings_count=1,
                recommendations_count=1,
                simulation_performed=True,
                verification_passed=False,
                findings_summary="Full snapshot persisted cleanly.",
                provider_mode="llm:deterministic_fallback",
                fallback_used=True,
                findings=["Focus measured at 5.5h/day"],
                recommendations=[{"title": "Keep block", "evidence": {"days": 1, "nan_safe": float("nan")}}],
                simulation_result={"baseline_prediction": 75.0, "simulated_prediction": 82.0, "prediction_delta": 7.0},
                verification_details={"is_verified": False, "verification_status": "partially_verified", "unsupported_claims": []},
                data_source="real_user_telemetry",
                training_data_source="synthetic_cohort",
                personalization_scope="user_observations_and_global_model",
                disclaimer="Non-clinical research twin.",
                error_detail={"category": "PARTIAL", "message": "Fallback note"},
            )
            assert created is not None
            reloaded = session.get(AgentExecutionRecord, created.id)
            assert reloaded.recommendations[0]["evidence"]["nan_safe"] is None
            assert reloaded.simulation_result["prediction_delta"] == 7.0
            assert reloaded.verification_details["verification_status"] == "partially_verified"

            # 4. FK & uniqueness rollback check
            bad = AgentExecutionRecord(
                id=f"exec_bad_{suffix}",
                request_id=f"req_bad_{suffix}",
                user_id="nonexistent_user_fk",
                status="FAILED",
                user_goal="FK fail",
                provider="mock",
                model="mock",
                execution_mode="mock",
                execution_latency=0.1,
                tools_called=[],
            )
            session.add(bad)
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

        # 5. Downgrade 006 -> 005 -> 004 preserves existing rows, then re-upgrade 004 -> head (006)
        command.downgrade(cfg, "005_execution_snapshots")
        cols_005 = {c["name"] for c in inspect(engine).get_columns("behavioral_telemetry")}
        assert "data_source" not in cols_005
        assert "energy_level" not in cols_005

        command.downgrade(cfg, "004_behavioral_telemetry")
        cols_004 = {c["name"] for c in inspect(engine).get_columns("agent_execution_records")}
        assert "verification_details" not in cols_004

        with engine.connect() as conn:
            count_rows = conn.execute(
                text("SELECT COUNT(*) FROM agent_execution_records WHERE user_id = :uid"),
                {"uid": uid},
            ).scalar_one()
            assert count_rows == 2

        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            ver_final = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert ver_final == "007_suggestion_feedback"
    finally:
        engine.dispose()
