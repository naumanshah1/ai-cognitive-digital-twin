"""Tests for agent history and audit endpoints."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine

from app.agent.agent import CognitiveTwinAgent
from app.agent.providers import MockLLMProvider
from app.api.dependencies import rate_limiter
from app.core.config import get_settings
from app.db.base import Base
from app.db.models.history import AgentExecutionRecord
from app.db.models.user import User
from app.db.session import create_app_engine, get_session_factory, reset_engine, set_engine
from app.main import app
from app.services.agent_service import agent_service

client = TestClient(app)


@pytest.fixture(autouse=True)
def setup_isolated_db_and_agent(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ALLOW_DEV_TOKENS", "true")
    get_settings.cache_clear()

    engine = create_app_engine("sqlite:///:memory:")
    set_engine(engine)
    Base.metadata.create_all(engine)
    rate_limiter.history.clear()

    seed_session = get_session_factory()()
    seed_session.add_all(
        [
            User(
                id="synthetic_user_00",
                username="synthetic_user_00",
                display_name="Synthetic User 00",
                is_active=True,
            ),
            User(
                id="synthetic_user_01",
                username="synthetic_user_01",
                display_name="Synthetic User 01",
                is_active=True,
            ),
        ]
    )
    seed_session.commit()
    seed_session.close()

    mock_provider = MockLLMProvider()
    agent_service._agent = CognitiveTwinAgent(provider=mock_provider)

    yield

    agent_service._agent = None
    reset_engine()
    get_settings.cache_clear()


def test_agent_run_persists_history_record():
    # 1. Run agent inquiry
    headers = {"Authorization": "Bearer dev-synthetic-00"}
    run_res = client.post(
        "/api/v1/agent/run",
        headers=headers,
        json={"goal": "Summarize my focus patterns"},
    )
    assert run_res.status_code == 200
    req_id = run_res.json()["request_id"]

    # 2. Query history list
    hist_res = client.get("/api/v1/agent/history", headers=headers)
    assert hist_res.status_code == 200
    hist_data = hist_res.json()
    assert hist_data["total"] >= 1
    matching = [item for item in hist_data["items"] if item["request_id"] == req_id]
    assert len(matching) == 1
    assert matching[0]["user_id"] == "synthetic_user_00"
    assert matching[0]["status"] == "COMPLETED"


def test_history_pagination_limit_and_offset():
    session = get_session_factory()()
    # Insert 5 fake records
    for i in range(5):
        rec = AgentExecutionRecord(
            id=f"rec_{i}",
            request_id=f"req_{i}",
            user_id="synthetic_user_00",
            status="COMPLETED",
            user_goal=f"Goal {i}",
            provider="mock",
            model="mock-model",
            execution_mode="llm",
            execution_latency=0.1,
            tools_called=[],
        )
        session.add(rec)
    session.commit()
    session.close()

    headers = {"Authorization": "Bearer dev-synthetic-00"}
    res = client.get("/api/v1/agent/history?limit=2&offset=0", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 5
    assert len(data["items"]) == 2
    assert data["limit"] == 2
    assert data["offset"] == 0

    res_page2 = client.get("/api/v1/agent/history?limit=2&offset=2", headers=headers)
    assert res_page2.status_code == 200
    data2 = res_page2.json()
    assert len(data2["items"]) == 2


def test_get_history_detail_and_cross_user_isolation():
    session = get_session_factory()()
    # Record belonging to synthetic_user_01
    rec = AgentExecutionRecord(
        id="rec_user_01",
        request_id="req_user_01",
        user_id="synthetic_user_01",
        status="COMPLETED",
        user_goal="Private goal for user 01",
        provider="mock",
        model="mock-model",
        execution_mode="llm",
        execution_latency=0.2,
        tools_called=[{"tool_name": "get_behavioral_summary", "status": "SUCCESS"}],
    )
    session.add(rec)
    session.commit()
    session.close()

    # User 00 attempts to read User 01's history record
    headers_user_00 = {"Authorization": "Bearer dev-synthetic-00"}
    res = client.get("/api/v1/agent/history/req_user_01", headers=headers_user_00)
    assert res.status_code == 404

    # User 01 reads their own record
    headers_user_01 = {"Authorization": "Bearer user:synthetic_user_01"}
    res_own = client.get("/api/v1/agent/history/req_user_01", headers=headers_user_01)
    assert res_own.status_code == 200
    detail = res_own.json()
    assert detail["request_id"] == "req_user_01"
    assert detail["user_id"] == "synthetic_user_01"
    assert len(detail["tools_called"]) == 1


def _seed_real_user_and_telemetry(n_days: int = 10):
    from datetime import datetime, timedelta, timezone
    from app.core.security import get_password_hash
    from app.db.models.telemetry import BehavioralTelemetryRecord

    session = get_session_factory()()
    admin = User(
        id="adm_hist_01",
        username="adm_hist",
        display_name="History Admin",
        email="adm.hist@example.com",
        hashed_password=get_password_hash("AdminPass123!"),
        role="admin",
        is_active=True,
    )
    real_user = User(
        id="real_hist_01",
        username="real_hist",
        display_name="Real History User",
        email="real.hist@example.com",
        hashed_password=get_password_hash("SecretPass123!"),
        role="user",
        is_active=True,
    )
    session.add_all([admin, real_user])
    now = datetime.now(timezone.utc)
    for idx in range(n_days):
        dt = now - timedelta(days=n_days - idx)
        session.add(
            BehavioralTelemetryRecord(
                id=f"tel_h_{idx}",
                user_id="real_hist_01",
                event_id=f"evt_h_{idx}",
                observed_at=dt,
                record_date=dt.date(),
                sleep_hours=5.2,
                sleep_quality=3,
                focus_duration_hours=2.0,
                screen_time_hours=11.5,
                tasks_planned=6,
                tasks_completed=3,
                task_difficulty_avg=3.5,
                work_session_duration_hours=5.0,
                inactivity_duration_hours=0.5,
                interruption_count=11,
                mood_score=3,
                perceived_stress=5,
                productivity_score=55.0,
            )
        )
    session.commit()
    session.close()


def _login_bearer(email_or_username: str, password: str) -> dict:
    res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": email_or_username, "password": password},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['token']}"}


def test_complete_snapshot_persists_findings_recommendations_simulation_verification_and_provenance():
    _seed_real_user_and_telemetry(n_days=10)
    headers = _login_bearer("real.hist@example.com", "SecretPass123!")

    # 1. Recommendation inquiry persists recommendations & supporting evidence
    rec_run = client.post(
        "/api/v1/agent/run",
        headers=headers,
        json={"goal": "Generate actionable recommendations for my focus patterns"},
    )
    assert rec_run.status_code == 200
    live_rec = rec_run.json()

    rec_detail_res = client.get(f"/api/v1/agent/history/{live_rec['request_id']}", headers=headers)
    assert rec_detail_res.status_code == 200
    rec_detail = rec_detail_res.json()

    assert rec_detail["snapshot_complete"] is True
    assert rec_detail["findings"] == live_rec["findings"]
    assert rec_detail["recommendations"] == live_rec["recommendations"]
    assert len(rec_detail["recommendations"]) >= 1
    assert any(
        "evidence" in rec or "observed_evidence" in rec
        for rec in rec_detail["recommendations"]
    )
    assert rec_detail["verification"]["is_verified"] == live_rec["verification"]["is_verified"]
    assert (
        rec_detail["verification"]["verification_status"]
        == live_rec["verification"]["verification_status"]
    )
    assert (
        rec_detail["verification"]["analytical_verification"]
        == live_rec["verification"]["analytical_verification"]
    )
    assert rec_detail["data_source"] == live_rec["data_source"]
    assert rec_detail["training_data_source"] == live_rec["training_data_source"]
    assert rec_detail["personalization_scope"] == live_rec["personalization_scope"]
    assert rec_detail["fallback_used"] is False
    assert rec_detail["disclaimer"] == live_rec["disclaimer"]

    # 2. Simulation inquiry persists simulation_result and tool-level provenance
    sim_run = client.post(
        "/api/v1/agent/run",
        headers=headers,
        json={
            "goal": "Run a what-if simulation if I improve focus duration",
            "simulation_params": {"focus_duration_hours": 1.0},
        },
    )
    assert sim_run.status_code == 200
    live_sim = sim_run.json()
    assert live_sim["simulation_result"] is not None, live_sim

    sim_detail_res = client.get(f"/api/v1/agent/history/{live_sim['request_id']}", headers=headers)
    assert sim_detail_res.status_code == 200
    sim_detail = sim_detail_res.json()

    assert sim_detail["simulation_performed"] is True
    assert sim_detail["simulation_result"] == live_sim["simulation_result"]
    assert "simulated_prediction" in sim_detail["simulation_result"]
    assert "baseline_prediction" in sim_detail["simulation_result"]
    assert sim_detail["tools_called"][0]["executed"] is True
    assert "training_data_source" in sim_detail["tools_called"][0]
    assert "personalization_scope" in sim_detail["tools_called"][0]


def test_partial_fallback_verification_and_rejected_snapshots_persist_accurately():
    from unittest.mock import patch
    from app.agent.models import (
        AgentResponse,
        ExecutionStatus,
        VerificationFindings,
        VerificationStatus,
    )

    _seed_real_user_and_telemetry(n_days=2)
    headers = _login_bearer("real.hist@example.com", "SecretPass123!")

    # Partial / Fallback run with unsupported claims & limitations
    fallback_resp = AgentResponse(
        request_id="req_snap_fallback",
        query="Analyze productivity with fallback",
        status=ExecutionStatus.PARTIAL,
        summary="Deterministic fallback summary after provider outage.",
        findings=["Observed 2 records in database."],
        recommendations=[],
        limitations_and_uncertainty=["Gemini API timed out; deterministic fallback used."],
        execution_trace=[
            {
                "step": "synthesize_response",
                "used_fallback": True,
            },
            {
                "step": "execute_tools",
                "tool": "predict_productivity",
                "status": "insufficient_data",
                "executed": True,
                "duration_ms": 12.4,
                "data_source": "real_user_telemetry",
                "training_data_source": "not_applicable",
                "personalization_scope": "user_observations_only",
                "error_message": "At least 7 consecutive days required.",
            },
        ],
        provider_mode="llm:deterministic_fallback",
        verification=VerificationFindings(
            is_verified=False,
            verification_status=VerificationStatus.INSUFFICIENT_EVIDENCE,
            analytical_verification=False,
            unsupported_claims=["Fabricated future score 95.0 removed"],
            disclosed_limitations=["Insufficient forecasting horizon."],
            missing_evidence=["predict_productivity"],
        ),
        data_source="real_user_telemetry",
        training_data_source="not_applicable",
        personalization_scope="user_observations_only",
    )

    with patch.object(CognitiveTwinAgent, "run", return_value=fallback_resp):
        res = client.post(
            "/api/v1/agent/run",
            headers=headers,
            json={"goal": "Analyze productivity with fallback", "request_id": "req_snap_fallback"},
        )
    assert res.status_code == 200

    hist_res = client.get("/api/v1/agent/history/req_snap_fallback", headers=headers)
    assert hist_res.status_code == 200
    detail = hist_res.json()
    assert detail["status"] == "PARTIAL"
    assert detail["fallback_used"] is True
    assert detail["provider"] == "deterministic_fallback"
    assert detail["provider_mode"] == "llm:deterministic_fallback"
    assert detail["verification"]["verification_status"] == "insufficient_evidence"
    assert detail["verification"]["unsupported_claims"] == ["Fabricated future score 95.0 removed"]
    assert detail["verification"]["missing_evidence"] == ["predict_productivity"]
    assert detail["tools_called"][0]["error_message"] == "At least 7 consecutive days required."

    # Rejected / failed snapshot
    rejected_resp = AgentResponse(
        request_id="req_snap_rejected",
        query="Attempt unauthorized scope",
        status=ExecutionStatus.REJECTED,
        summary="Execution blocked by policy boundary.",
        findings=[],
        limitations_and_uncertainty=["Policy rejected invocation."],
        execution_trace=[
            {
                "step": "policy_rejected",
                "tool": "unauthorized_shell",
                "status": "REJECTED",
                "executed": False,
                "duration_ms": 0.0,
                "data_source": "unknown",
                "training_data_source": "unknown",
                "personalization_scope": "unknown",
                "error_message": "Tool is not in registry.",
            }
        ],
        provider_mode="llm:gemini-2.5-flash",
        verification=VerificationFindings(
            is_verified=False,
            verification_status=VerificationStatus.REJECTED,
            analytical_verification=False,
            unsupported_claims=[],
            disclosed_limitations=["Execution rejected by policy."],
            missing_evidence=[],
        ),
        data_source="unknown",
        training_data_source="unknown",
        personalization_scope="unknown",
    )

    with patch.object(CognitiveTwinAgent, "run", return_value=rejected_resp):
        rej_res = client.post(
            "/api/v1/agent/run",
            headers=headers,
            json={"goal": "Attempt unauthorized scope", "request_id": "req_snap_rejected"},
        )
    assert rej_res.status_code == 200

    rej_detail = client.get("/api/v1/agent/history/req_snap_rejected", headers=headers).json()
    assert rej_detail["status"] == "REJECTED"
    assert rej_detail["error"]["category"] == "REJECTED"
    assert rej_detail["error"]["message"] == "Execution blocked by policy boundary."
    assert rej_detail["verification"]["verification_status"] == "rejected"
    assert rej_detail["tools_called"][0]["executed"] is False
    assert rej_detail["tools_called"][0]["error_message"] == "Tool is not in registry."

    # Admin RBAC check on admin detail route
    adm_headers = _login_bearer("adm.hist@example.com", "AdminPass123!")
    assert client.get("/api/v1/admin/audit/req_snap_rejected", headers=headers).status_code == 403
    adm_detail = client.get("/api/v1/admin/audit/req_snap_rejected", headers=adm_headers)
    assert adm_detail.status_code == 200
    assert adm_detail.json()["error"]["category"] == "REJECTED"


def test_legacy_record_returns_explicit_nulls_without_fabrication():
    session = get_session_factory()()
    session.add(
        AgentExecutionRecord(
            id="rec_pre005",
            request_id="req_pre005",
            user_id="synthetic_user_00",
            status="COMPLETED",
            user_goal="Legacy summary query",
            provider="gemini",
            model="gemini-2.5-flash",
            execution_mode="llm",
            execution_latency=0.35,
            tools_called=[{"tool_name": "get_behavioral_summary", "status": "SUCCESS", "duration_ms": 10.0}],
            findings_count=2,
            recommendations_count=1,
            simulation_performed=True,
            verification_passed=True,
            findings_summary="Legacy text summary only.",
        )
    )
    session.commit()
    session.close()

    headers = {"Authorization": "Bearer dev-synthetic-00"}
    res = client.get("/api/v1/agent/history/req_pre005", headers=headers)
    assert res.status_code == 200
    detail = res.json()
    assert detail["snapshot_complete"] is False
    assert detail["findings"] is None
    assert detail["recommendations"] is None
    assert detail["simulation_result"] is None
    assert detail["verification"] is None
    assert detail["provider_mode"] is None
    assert detail["fallback_used"] is None
    assert detail["disclaimer"] is None
    assert detail["data_source"] is None


def test_persistence_failure_fails_closed_instead_of_misleading_success():
    from unittest.mock import patch
    from app.services.history_service import HistoryService

    headers = {"Authorization": "Bearer dev-synthetic-00"}
    with patch.object(HistoryService, "create_record", return_value=None):
        res = client.post(
            "/api/v1/agent/run",
            headers=headers,
            json={"goal": "Summarize my focus patterns"},
        )
    assert res.status_code == 500


def test_alembic_migration_005_upgrade_and_downgrade(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect as sa_inspect, text

    db_file = tmp_path / "alembic_mig_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)

    # Upgrade to 004 and insert a pre-005 legacy execution row
    command.upgrade(cfg, "004_behavioral_telemetry")
    mig_engine = create_engine(db_url)
    with mig_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, username, display_name, is_active, created_at, updated_at, role, token_version, failed_login_attempts) "
                "VALUES ('u_mig', 'u_mig', 'Mig User', 1, '2026-11-29 00:00:00', '2026-11-29 00:00:00', 'user', 1, 0)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO agent_execution_records "
                "(id, request_id, user_id, status, user_goal, provider, model, execution_mode, execution_latency, tools_called, "
                "findings_count, recommendations_count, simulation_performed, verification_passed, created_at, updated_at) "
                "VALUES ('e_mig', 'req_mig', 'u_mig', 'COMPLETED', 'Legacy goal', 'mock', 'mock', 'mock', 0.1, '[]', 0, 0, 0, 1, '2026-11-29 00:00:00', '2026-11-29 00:00:00')"
            )
        )

    # Upgrade to 005 and verify new snapshot columns exist and legacy row remains readable with NULLs
    command.upgrade(cfg, "005_execution_snapshots")
    cols_005 = {c["name"] for c in sa_inspect(mig_engine).get_columns("agent_execution_records")}
    for expected_col in [
        "provider_mode",
        "fallback_used",
        "findings",
        "recommendations",
        "simulation_result",
        "verification_details",
        "data_source",
        "training_data_source",
        "personalization_scope",
        "disclaimer",
        "error_detail",
    ]:
        assert expected_col in cols_005

    with mig_engine.connect() as conn:
        row = conn.execute(
            text("SELECT user_goal, findings, verification_details FROM agent_execution_records WHERE id = 'e_mig'")
        ).one()
        assert row[0] == "Legacy goal"
        assert row[1] is None
        assert row[2] is None

    # Downgrade back to 004 and verify columns removed cleanly without losing existing record
    command.downgrade(cfg, "004_behavioral_telemetry")
    cols_004 = {c["name"] for c in sa_inspect(mig_engine).get_columns("agent_execution_records")}
    assert "verification_details" not in cols_004
    assert "recommendations" not in cols_004
    with mig_engine.connect() as conn:
        legacy_goal = conn.execute(
            text("SELECT user_goal FROM agent_execution_records WHERE id = 'e_mig'")
        ).scalar_one()
        assert legacy_goal == "Legacy goal"
    mig_engine.dispose()
