"""Milestone 2.5.0 — End-to-End Production Readiness & Cross-Module Verification Tests."""

from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.agent.agent import CognitiveTwinAgent
from app.agent.models import (
    AgentResponse,
    DataProvenance,
    ExecutionStatus,
    PersonalizationScope,
    TrainingDataProvenance,
    VerificationFindings,
    VerificationStatus,
)
from app.agent.providers import MockLLMProvider
from app.api.dependencies import (
    login_rate_limiter,
    password_change_rate_limiter,
    rate_limiter,
    register_rate_limiter,
    telemetry_ingest_rate_limiter,
)
from app.core.config import get_settings
from app.core.security import get_password_hash
from app.db.models.history import AgentExecutionRecord
from app.db.models.user import User
from app.db.session import create_app_engine, get_engine, reset_engine, set_engine
from app.main import app
from app.services.agent_service import agent_service


def _build_realistic_telemetry_batch(n_days: int = 21) -> list[dict]:
    """Generate a realistic 21-day telemetry trajectory with measurable recent drift."""
    today = datetime.now(timezone.utc).date()
    records = []
    for idx in range(n_days):
        day = today - timedelta(days=n_days - 1 - idx)
        is_recent = idx >= n_days - 7
        observed_at = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=18)
        records.append(
            {
                "event_id": f"e2e_evt_{day.isoformat()}",
                "observed_at": observed_at.isoformat(),
                "record_date": day.isoformat(),
                "sleep_hours": 5.4 if is_recent else 7.8,
                "sleep_quality": 2 if is_recent else 4,
                "focus_duration_hours": 2.1 if is_recent else 5.6,
                "screen_time_hours": 11.4 if is_recent else 6.8,
                "tasks_planned": 8,
                "tasks_completed": 3 if is_recent else 7,
                "task_difficulty_avg": 3.5 if is_recent else 3.0,
                "work_session_duration_hours": 6.5 if is_recent else 7.2,
                "inactivity_duration_hours": 1.2 if is_recent else 0.5,
                "interruption_count": 12 if is_recent else 2,
                "mood_score": 2 if is_recent else 4,
                "perceived_stress": 5 if is_recent else 2,
                "productivity_score": 52.0 if is_recent else 84.0,
            }
        )
    return records


@pytest.fixture
def e2e_env(tmp_path: Path, monkeypatch):
    """Run app lifespan against a clean Alembic-migrated SQLite file (base -> head)."""
    db_file = tmp_path / "e2e_readiness.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ALLOW_DEV_TOKENS", "false")
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()

    repo_root = Path(__file__).resolve().parent.parent
    cfg = Config(str(repo_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(repo_root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    engine = create_app_engine(db_url)
    set_engine(engine)

    for lim in (
        rate_limiter,
        login_rate_limiter,
        register_rate_limiter,
        password_change_rate_limiter,
        telemetry_ingest_rate_limiter,
    ):
        lim.history.clear()

    with Session(engine) as session:
        session.add(
            User(
                id="adm_e2e_01",
                username="e2e_admin",
                display_name="E2E Admin",
                email="admin.e2e@example.com",
                hashed_password=get_password_hash("AdminE2EPass!99"),
                role="admin",
                is_active=True,
            )
        )
        session.commit()

    agent_service._agent = CognitiveTwinAgent(provider=MockLLMProvider())
    with TestClient(app) as client:
        yield client, engine, cfg

    agent_service._agent = None
    reset_engine()
    get_settings.cache_clear()


def test_complete_e2e_user_journey_analytics_consistency_and_isolation(e2e_env):
    client, engine, _cfg = e2e_env

    # Step 1: Register & authenticate two distinct real users (Alice and Bob)
    reg_a = client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice.e2e@example.com",
            "username": "alice_e2e",
            "display_name": "Alice E2E",
            "password": "AlicePass!2026",
        },
    )
    assert reg_a.status_code == 201
    token_a = reg_a.json()["token"]
    user_a_id = reg_a.json()["user"]["id"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    reg_b = client.post(
        "/api/v1/auth/register",
        json={
            "email": "bob.e2e@example.com",
            "username": "bob_e2e",
            "display_name": "Bob E2E",
            "password": "BobPass!2026",
        },
    )
    assert reg_b.status_code == 201
    token_b = reg_b.json()["token"]
    user_b_id = reg_b.json()["user"]["id"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Step 2: Alice ingests realistic 21-day telemetry batch (and single day deduplication check)
    batch = _build_realistic_telemetry_batch(21)
    ingest_res = client.post(
        "/api/v1/telemetry/batch",
        headers=headers_a,
        json={"records": batch},
    )
    assert ingest_res.status_code == 201
    assert ingest_res.json()["ingested_count"] == 21
    assert ingest_res.json()["duplicate_count"] == 0

    # Bob ingests 2 sparse observations to verify cross-user isolation + insufficient data
    sparse_b = client.post(
        "/api/v1/telemetry/batch",
        headers=headers_b,
        json={"records": _build_realistic_telemetry_batch(2)},
    )
    assert sparse_b.status_code == 201

    # Step 3: Retrieve telemetry and verify ownership / cross-user isolation
    list_a = client.get("/api/v1/telemetry?limit=50&order=asc", headers=headers_a)
    assert list_a.status_code == 200
    assert list_a.json()["total"] == 21
    alice_record_id = list_a.json()["items"][0]["id"]
    assert all(item["user_id"] == user_a_id for item in list_a.json()["items"])

    # User B cannot read User A's single telemetry record (404 scoped)
    assert client.get(f"/api/v1/telemetry/{alice_record_id}", headers=headers_b).status_code == 404
    assert client.get("/api/v1/telemetry", headers=headers_b).json()["total"] == 2

    # Step 4: Overview & Behavioural Insights consume the same persisted observations & date range
    insights_14d = client.get("/api/v1/telemetry/insights?days=14", headers=headers_a).json()
    insights_7d = client.get("/api/v1/telemetry/insights?days=7", headers=headers_a).json()
    assert insights_14d["has_data"] is True
    assert insights_14d["data_source"] == "real_user_telemetry"
    assert insights_14d["total_available_records"] == 21
    assert insights_14d["records_analyzed"] == 14
    assert insights_7d["records_analyzed"] == 7

    # Exact arithmetic cross-check: last 7 days have focus=2.1, productivity=52.0
    assert insights_7d["summary"]["focus_duration_hours"] == pytest.approx(2.1, abs=1e-2)
    assert insights_7d["summary"]["productivity_score"] == pytest.approx(52.0, abs=1e-2)
    # 14D includes 7 days at 84.0 + 7 days at 52.0 -> mean 68.0
    assert insights_14d["summary"]["productivity_score"] == pytest.approx(68.0, abs=1e-2)
    assert insights_14d["date_range"]["end"] == batch[-1]["record_date"]
    assert insights_14d["available_date_range"]["end"] == batch[-1]["record_date"]
    focus_metric = next(m for m in insights_14d["feature_metrics"] if m["key"] == "focus_duration_hours")
    assert focus_metric["period_mean"] == pytest.approx(insights_14d["summary"]["focus_duration_hours"], abs=1e-2)

    # Step 5: Drift Detection & Recommendations consistency against real persisted records
    drift_res = client.get(
        "/api/v1/telemetry/drift?reference_days=14&comparison_days=7",
        headers=headers_a,
    )
    assert drift_res.status_code == 200
    drift = drift_res.json()
    assert drift["reference_sample_count"] == 14
    assert drift["comparison_sample_count"] == 7
    assert drift["drifted_features_count"] >= 1
    assert drift["data_source"] == "real_user_telemetry"
    all_drifted = drift["strong_drift_features"] + drift["tentative_drift_features"]
    assert "focus_duration_hours" in all_drifted

    recs_res = client.get(
        "/api/v1/telemetry/recommendations?reference_days=14&monitoring_days=7",
        headers=headers_a,
    )
    assert recs_res.status_code == 200
    recs = recs_res.json()
    assert recs["data_source"] == "real_user_telemetry"
    assert recs["insufficient_data"] is False
    assert len(recs["recommendations"]) >= 1
    assert all("observed_evidence" in r for r in recs["recommendations"])

    # Step 6: Simulation baseline & what-if match latest persisted observation
    base_res = client.get("/api/v1/telemetry/simulation/baseline", headers=headers_a)
    assert base_res.status_code == 200
    baseline = base_res.json()
    assert baseline["has_data"] is True
    assert baseline["data_source"] == "real_user_telemetry"
    assert baseline["origin_date"] == batch[-1]["record_date"]
    assert baseline["baseline_inputs"]["focus_duration_hours"] == pytest.approx(2.1, abs=1e-2)
    assert baseline["retrospective_baseline_prediction"] is not None

    sim_res = client.post(
        "/api/v1/telemetry/simulate",
        headers=headers_a,
        json={
            "task_type": "retrospective",
            "parameter_mode": "absolute",
            "modifications": {"focus_duration_hours": 4.0},
        },
    )
    assert sim_res.status_code == 200
    sim = sim_res.json()
    assert sim["data_source"] == "real_user_telemetry"
    assert sim["training_data_source"] == "synthetic_cohort"
    assert sim["personalization_scope"] == "user_observations_and_global_model"
    assert sim["persisted"] is False
    assert sim["baseline_prediction"] == pytest.approx(
        baseline["retrospective_baseline_prediction"], abs=1e-2
    )

    # Step 7-9: Agent Workspace run -> persisted DB -> History list -> History detail snapshot
    # Attempt cross-user agent execution rejected (403)
    assert (
        client.post(
            "/api/v1/agent/run",
            headers=headers_b,
            json={"goal": "Summarize Alice data", "target_user_id": user_a_id},
        ).status_code
        == 403
    )

    agent_run = client.post(
        "/api/v1/agent/run",
        headers=headers_a,
        json={"goal": "Generate actionable recommendations for my focus patterns"},
    )
    assert agent_run.status_code == 200
    live = agent_run.json()
    req_id = live["request_id"]
    assert live["status"] == "COMPLETED"
    assert live["data_source"] == "real_user_telemetry"
    assert live["verification"]["is_verified"] is True

    hist_list = client.get("/api/v1/agent/history", headers=headers_a).json()
    assert hist_list["total"] == 1
    assert hist_list["items"][0]["request_id"] == req_id

    hist_detail = client.get(f"/api/v1/agent/history/{req_id}", headers=headers_a).json()
    assert hist_detail["snapshot_complete"] is True
    assert hist_detail["findings"] == live["findings"]
    assert hist_detail["recommendations"] == live["recommendations"]
    assert hist_detail["verification"]["verification_status"] == live["verification"]["verification_status"]
    assert hist_detail["data_source"] == live["data_source"]
    assert hist_detail["training_data_source"] == live["training_data_source"]

    # Bob cannot inspect Alice's history list or detail
    assert client.get("/api/v1/agent/history", headers=headers_b).json()["total"] == 0
    assert client.get(f"/api/v1/agent/history/{req_id}", headers=headers_b).status_code == 404

    # Non-admin users cannot access admin endpoints
    assert client.get("/api/v1/admin/overview", headers=headers_a).status_code == 403
    assert client.get(f"/api/v1/admin/audit/{req_id}", headers=headers_a).status_code == 403

    # Step 10: Password change invalidates old JWT; logout revokes new JWT immediately
    pw_res = client.post(
        "/api/v1/auth/change-password",
        headers=headers_a,
        json={"current_password": "AlicePass!2026", "new_password": "AliceNewPass!2026"},
    )
    assert pw_res.status_code == 200
    assert client.get("/api/v1/users/me", headers=headers_a).status_code == 401

    login_a2 = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "alice.e2e@example.com", "password": "AliceNewPass!2026"},
    )
    assert login_a2.status_code == 200
    headers_a2 = {"Authorization": f"Bearer {login_a2.json()['token']}"}
    assert client.get("/api/v1/users/me", headers=headers_a2).status_code == 200

    logout_res = client.post("/api/v1/auth/logout", headers=headers_a2)
    assert logout_res.status_code == 200
    assert client.get("/api/v1/users/me", headers=headers_a2).status_code == 401
    assert client.get("/api/v1/telemetry/insights", headers=headers_a2).status_code == 401


def test_e2e_agent_modes_history_consistency_and_admin_operations(e2e_env):
    client, engine, _cfg = e2e_env

    # Register regular user with sparse telemetry (2 days) & login admin
    reg_u = client.post(
        "/api/v1/auth/register",
        json={
            "email": "modes.user@example.com",
            "username": "modes_user",
            "display_name": "Modes User",
            "password": "ModesPass!2026",
        },
    )
    assert reg_u.status_code == 201
    u_headers = {"Authorization": f"Bearer {reg_u.json()['token']}"}

    batch_2d = _build_realistic_telemetry_batch(2)
    assert (
        client.post("/api/v1/telemetry/batch", headers=u_headers, json={"records": batch_2d}).status_code
        == 201
    )

    adm_login = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "admin.e2e@example.com", "password": "AdminE2EPass!99"},
    )
    assert adm_login.status_code == 200
    adm_headers = {"Authorization": f"Bearer {adm_login.json()['token']}"}

    # Mode 1: Insufficient telemetry (prospective forecast with only 2 days)
    insuff_res = client.post(
        "/api/v1/agent/run",
        headers=u_headers,
        json={"goal": "Forecast my next-day productivity score"},
    )
    assert insuff_res.status_code == 200
    insuff_live = insuff_res.json()
    assert insuff_live["status"] == "PARTIAL"
    assert insuff_live["verification"]["verification_status"] == "insufficient_evidence"

    # Mode 2: Policy rejection (disallowed tool)
    policy_agent = CognitiveTwinAgent(
        provider=MockLLMProvider(simulated_tools=["unauthorized_shell_exec"])
    )
    with patch.object(agent_service, "get_agent", return_value=policy_agent):
        rej_res = client.post(
            "/api/v1/agent/run",
            headers=u_headers,
            json={"goal": "Inspect arbitrary system command"},
        )
    assert rej_res.status_code == 200
    rej_live = rej_res.json()
    assert rej_live["verification"]["verification_status"] == "rejected"

    # Mode 3: Deterministic fallback + Unsupported claim sanitization
    fallback_agent_resp = AgentResponse(
        request_id="req_e2e_fb",
        query="Summarize behavior with fallback and bad claim",
        status=ExecutionStatus.PARTIAL,
        summary="Deterministic fallback synthesis after quota exhaustion.",
        findings=["Mean sleep measured at 5.4h."],
        recommendations=[],
        limitations_and_uncertainty=["Gemini quota unavailable; deterministic fallback applied."],
        execution_trace=[
            {"step": "synthesize_response", "used_fallback": True},
            {
                "step": "execute_tools",
                "tool": "get_behavioral_summary",
                "status": "success",
                "executed": True,
                "duration_ms": 18.0,
                "data_source": DataProvenance.REAL_USER_TELEMETRY.value,
                "training_data_source": TrainingDataProvenance.NOT_APPLICABLE.value,
                "personalization_scope": PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
            },
        ],
        provider_mode="llm:deterministic_fallback",
        verification=VerificationFindings(
            is_verified=False,
            verification_status=VerificationStatus.PARTIALLY_VERIFIED,
            analytical_verification=False,
            unsupported_claims=["Ungrounded 99.9% claim removed"],
            disclosed_limitations=["Provider quota unavailable."],
            missing_evidence=[],
        ),
        data_source=DataProvenance.REAL_USER_TELEMETRY.value,
        training_data_source=TrainingDataProvenance.NOT_APPLICABLE.value,
        personalization_scope=PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
    )
    with patch.object(CognitiveTwinAgent, "run", return_value=fallback_agent_resp):
        fb_res = client.post(
            "/api/v1/agent/run",
            headers=u_headers,
            json={
                "goal": "Summarize behavior with fallback and bad claim",
                "request_id": "req_e2e_fb",
            },
        )
    assert fb_res.status_code == 200
    fb_live = fb_res.json()

    # Cross-check Live <-> DB <-> User History Detail <-> Admin Audit Detail for all 3 modes
    for live_payload in (insuff_live, rej_live, fb_live):
        rid = live_payload["request_id"]
        with Session(engine) as session:
            db_row = session.scalar(
                select(AgentExecutionRecord).where(AgentExecutionRecord.request_id == rid)
            )
            assert db_row is not None
            assert db_row.status == live_payload["status"]
            assert db_row.provider == live_payload["provider"]
            assert db_row.verification_passed == live_payload["verification"]["is_verified"]

        user_det = client.get(f"/api/v1/agent/history/{rid}", headers=u_headers).json()
        adm_det = client.get(f"/api/v1/admin/audit/{rid}", headers=adm_headers).json()
        assert user_det == adm_det
        assert user_det["findings"] == live_payload["findings"]
        assert user_det["verification"]["verification_status"] == live_payload["verification"]["verification_status"]
        assert user_det["data_source"] == live_payload["data_source"]

    assert client.get("/api/v1/agent/history/req_e2e_fb", headers=u_headers).json()["fallback_used"] is True

    # Logout user so a revoked token exists for admin security check
    assert client.post("/api/v1/auth/logout", headers=u_headers).status_code == 200

    # Section 5 & 6: Admin operational verification + Alembic revision + Health/Readiness
    ov = client.get("/api/v1/admin/overview", headers=adm_headers).json()
    assert ov["total_users"] == 2
    assert ov["total_executions"] == 3
    assert ov["database_status"] == "ready"

    usr_search = client.get("/api/v1/admin/users?search=modes_user", headers=adm_headers).json()
    assert usr_search["total"] == 1
    assert usr_search["items"][0]["execution_count"] == 3

    aud_filter = client.get("/api/v1/admin/audit?status=PARTIAL&search=fallback", headers=adm_headers).json()
    assert aud_filter["total"] == 1
    assert aud_filter["items"][0]["request_id"] == "req_e2e_fb"

    an_7d = client.get("/api/v1/admin/analytics?days=7", headers=adm_headers).json()
    assert an_7d["total_executions"] == 3
    assert an_7d["telemetry_records_count"] == 2
    assert an_7d["avg_latency_ms"] is not None

    sec = client.get("/api/v1/admin/security", headers=adm_headers).json()
    assert sec["active_sessions_count"] is None
    assert sec["session_tracking_mode"] == "stateless_jwt"
    assert sec["revoked_tokens_count"] == 1

    cfg = client.get("/api/v1/admin/configuration", headers=adm_headers).json()
    assert cfg["database"]["dialect"] == "SQLite"
    assert cfg["database_migrations"]["current_revision"] == "007_suggestion_feedback"
    assert cfg["database_migrations"]["status"] == "applied"
    assert "change_me" not in json.dumps(cfg)

    # Health & degraded 503 readiness check
    assert client.get("/health").status_code == 200
    assert client.get("/health/ready").status_code == 200
    with patch("app.api.routes.health.check_db_readiness", return_value=(False, "unreachable", 5.0)):
        assert client.get("/health/ready").status_code == 503
