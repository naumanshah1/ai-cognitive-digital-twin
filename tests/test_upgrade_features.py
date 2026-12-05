"""Regression & integration tests for Behavioural Insights, Suggestion Feedback, Ask Your Twin, and Admin visibility."""

from datetime import date, timedelta
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest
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
    rate_limiter,
    telemetry_ingest_rate_limiter,
)
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.models.user import User
from app.db.session import create_app_engine, reset_engine, set_engine
from app.main import app
from app.services.agent_service import agent_service

client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def isolated_upgrade_env(monkeypatch):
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
    rate_limiter.limit = 500
    telemetry_ingest_rate_limiter.limit = 500

    with Session(engine) as session:
        session.add_all(
            [
                User(
                    id="usr_up_01",
                    username="upgrade_user",
                    display_name="Upgrade User",
                    email="upgrade.user@example.com",
                    hashed_password=hash_password("UpgradePass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
                User(
                    id="usr_up_02",
                    username="other_up_user",
                    display_name="Other Upgrade User",
                    email="other.upgrade@example.com",
                    hashed_password=hash_password("OtherPass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
                User(
                    id="usr_up_admin",
                    username="upgrade_admin",
                    display_name="Upgrade Admin",
                    email="upgrade.admin@example.com",
                    hashed_password=hash_password("AdminPass123!"),
                    role="admin",
                    is_active=True,
                    token_version=1,
                ),
            ]
        )
        session.commit()

    yield engine
    reset_engine()
    engine.dispose()
    get_settings.cache_clear()


def _login_headers(identifier: str, password: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": identifier, "password": password},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _seed_days_for_user(headers: dict[str, str], count: int = 14, include_sample: bool = True) -> None:
    start = date.today() - timedelta(days=count)
    records = []
    for i in range(count):
        d = start + timedelta(days=i)
        is_recent = i >= count - 7
        records.append(
            {
                "event_id": f"{'synth_demo' if (include_sample and i < 7) else 'checkin'}_{i:02d}",
                "observed_at": f"{d.isoformat()}T18:00:00Z",
                "record_date": d.isoformat(),
                "sleep_hours": 6.1 if not is_recent else 7.9,
                "sleep_quality": 3 if not is_recent else 5,
                "focus_duration_hours": 2.8 if not is_recent else 5.4,
                "screen_time_hours": 9.2 if not is_recent else 5.8,
                "tasks_planned": 6,
                "tasks_completed": 3 if not is_recent else 5,
                "task_difficulty_avg": 3.0,
                "work_session_duration_hours": 6.8,
                "inactivity_duration_hours": 0.75,
                "interruption_count": 6 if not is_recent else 2,
                "mood_score": 3 if not is_recent else 5,
                "perceived_stress": 4 if not is_recent else 2,
                "productivity_score": 56.0 if not is_recent else 86.0,
                "data_source": "synthetic_demo" if (include_sample and i < 7) else "user_reported",
                "energy_level": 4 if not is_recent else 8,
                "stress_level_10": 8 if not is_recent else 3,
                "mood_label": "Tired" if not is_recent else "Focused",
                "breaks_count": 1 if not is_recent else 3,
                "distractions": "Meetings" if not is_recent else None,
            }
        )
    res = client.post("/api/v1/telemetry/batch", json={"records": records}, headers=headers)
    assert res.status_code == 201, res.text


def test_user_behavioural_insights_thresholds_and_plain_language():
    headers = _login_headers("upgrade_user", "UpgradePass123!")

    # Empty state
    empty_res = client.get("/api/v1/telemetry/behavioural-insights", headers=headers)
    assert empty_res.status_code == 200
    empty_data = empty_res.json()
    assert empty_data["has_data"] is False
    assert empty_data["has_sufficient_data"] is False

    # 3 check-ins -> insufficient threshold (<5)
    for d_off in range(3):
        d = (date.today() - timedelta(days=3 - d_off)).isoformat()
        r = client.post(
            "/api/v1/telemetry/checkin",
            json={
                "record_date": d,
                "sleep_hours": 7.5,
                "sleep_quality": 4,
                "energy_level": 7,
                "focus_hours": 4.5,
                "screen_time_hours": 6.0,
                "tasks_planned": 5,
                "tasks_completed": 4,
                "stress_level": 3,
                "mood_label": "Calm",
                "breaks_count": 3,
            },
            headers=headers,
        )
        assert r.status_code == 201

    insuff_res = client.get("/api/v1/telemetry/behavioural-insights", headers=headers)
    assert insuff_res.status_code == 200
    assert insuff_res.json()["has_data"] is True
    assert insuff_res.json()["has_sufficient_data"] is False
    assert len(insuff_res.json()["series"]) == 3

    # Seed full mixed history for second user & test rich 8-section output + isolation
    headers_2 = _login_headers("other_up_user", "OtherPass123!")
    _seed_days_for_user(headers_2, count=14, include_sample=True)

    rich_res = client.get("/api/v1/telemetry/behavioural-insights?days=30", headers=headers_2)
    assert rich_res.status_code == 200
    rich = rich_res.json()
    assert rich["has_sufficient_data"] is True
    assert rich["data_source"] == "mixed"
    assert rich["user_reported_count"] == 7
    assert rich["synthetic_demo_count"] == 7
    assert rich["focus_analysis"] is not None
    assert rich["sleep_and_productivity"] is not None
    assert len(rich["sleep_groups"]) >= 2
    assert rich["energy_and_stress"] is not None
    assert rich["screen_time_analysis"] is not None
    assert rich["behavioural_consistency"] is not None
    assert len(rich["behavioural_changes"]) >= 1
    assert rich["forecast_preview"]["eligible"] is True
    assert isinstance(rich["forecast_preview"]["predicted_score"], float)

    serialized = str(rich).lower()
    for jargon in ["mann-whitney", "benjamini", "wasserstein", "k-means", "rmse"]:
        assert jargon not in serialized


def test_suggestion_feedback_persistence_and_ownership():
    headers = _login_headers("upgrade_user", "UpgradePass123!")
    fb = client.post(
        "/api/v1/telemetry/recommendations/REC_TEST_SLEEP/status",
        json={"status": "completed"},
        headers=headers,
    )
    assert fb.status_code == 200
    assert fb.json()["status"] == "completed"

    bad = client.post(
        "/api/v1/telemetry/recommendations/REC_TEST_SLEEP/status",
        json={"status": "unknown_state"},
        headers=headers,
    )
    assert bad.status_code == 422


def test_ask_your_twin_isolation_fallback_and_sanitization():
    # Requires authentication
    assert client.post("/api/v1/twin/ask", json={"question": "How is my week?"}).status_code == 401

    u_headers = _login_headers("upgrade_user", "UpgradePass123!")
    # Forbids target_user_id override
    forbid_extra = client.post(
        "/api/v1/twin/ask",
        json={"question": "Show data", "target_user_id": "usr_up_02"},
        headers=u_headers,
    )
    assert forbid_extra.status_code == 422

    # Empty user receives honest insufficient_data guidance
    mock_agent = CognitiveTwinAgent(provider=MockLLMProvider())
    with patch.object(agent_service, "get_agent", return_value=mock_agent):
        empty_ask = client.post(
            "/api/v1/twin/ask",
            json={"question": "Why was my focus lower this week?"},
            headers=u_headers,
        )
    assert empty_ask.status_code == 200
    empty_payload = empty_ask.json()
    assert empty_payload["response_mode"] in ("insufficient_data", "fallback")
    assert "execution_trace_summary" not in empty_payload
    assert "verification" not in empty_payload

    # Seed data and verify Gemini success + deterministic fallback + sanitized conversation persistence
    _seed_days_for_user(u_headers, count=14, include_sample=True)

    ai_resp = AgentResponse(
        request_id="req_twin_ai_1",
        query="Why was my focus higher this week?",
        status=ExecutionStatus.COMPLETED,
        summary="Your focus averaged 5.4h recently alongside longer sleep of 7.9h.",
        findings=["Sleep rose to 7.9h and deep focus averaged 5.4h over recent days."],
        recommendations=[
            {
                "title": "Keep evening wind-down steady",
                "proposed_action": "Close bright screens 30 minutes before bed.",
                "rationale": "Rested nights coincided with stronger focus blocks.",
            }
        ],
        execution_trace=[{"step": "synthesize_response", "used_fallback": False}],
        provider_mode="llm:gemini-3.5-flash-lite",
        verification=VerificationFindings(
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
            analytical_verification=True,
        ),
        data_source=DataProvenance.MIXED.value,
        training_data_source=TrainingDataProvenance.SYNTHETIC_COHORT.value,
        personalization_scope=PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
    )
    with patch.object(CognitiveTwinAgent, "run", return_value=ai_resp):
        ask_ok = client.post(
            "/api/v1/twin/ask",
            json={
                "question": "Why was my focus higher this week?",
                "conversation_history": [{"role": "user", "content": "Hello"}],
            },
            headers=u_headers,
        )
    assert ask_ok.status_code == 200
    ok_data = ask_ok.json()
    assert ok_data["response_mode"] == "ai"
    assert ok_data["fallback_notice"] is None
    assert ok_data["data_provenance"] == "mixed"
    assert "Your check-ins + Sample data" == ok_data["provenance_label"]
    assert ok_data["practical_next_steps"][0]["title"] == "Keep evening wind-down steady"

    # Deterministic fallback mode exposes calm fallback_notice without internals
    fb_resp = ai_resp.model_copy(
        update={
            "request_id": "req_twin_fb_1",
            "status": ExecutionStatus.PARTIAL,
            "provider_mode": "llm:deterministic_fallback",
            "execution_trace": [{"step": "synthesize_response", "used_fallback": True}],
        }
    )
    with patch.object(CognitiveTwinAgent, "run", return_value=fb_resp):
        ask_fb = client.post(
            "/api/v1/twin/ask",
            json={"question": "What patterns stand out?"},
            headers=u_headers,
        )
    assert ask_fb.status_code == 200
    assert ask_fb.json()["response_mode"] == "fallback"
    assert ask_fb.json()["fallback_notice"] is not None

    # Conversation history isolated per caller
    conv_u1 = client.get("/api/v1/twin/conversations", headers=u_headers).json()["items"]
    assert len(conv_u1) >= 2
    other_headers = _login_headers("other_up_user", "OtherPass123!")
    conv_u2 = client.get("/api/v1/twin/conversations", headers=other_headers).json()["items"]
    assert conv_u2 == []

    # Admin RBAC & Analytics operational telemetry breakdown
    assert client.get("/api/v1/admin/analytics", headers=u_headers).status_code == 403
    adm_headers = _login_headers("upgrade_admin", "AdminPass123!")
    adm_an = client.get("/api/v1/admin/analytics", headers=adm_headers)
    assert adm_an.status_code == 200
    adm_data = adm_an.json()
    assert adm_data["user_reported_records_count"] == 7
    assert adm_data["synthetic_demo_records_count"] == 7
    assert adm_data["active_checkin_users_count"] == 1
    assert adm_data["fallback_executions_count"] >= 1


def test_simulation_feature_alias_normalization_and_validation():
    from app.agent.executor import ToolExecutor
    from app.agent.tools import _validate_simulation_modifications, run_what_if_simulation
    from app.data_pipeline.schema import PREDICTOR_COLUMNS
    from app.ml.feature_aliases import humanize_user_facing_text, normalize_simulation_feature_name
    from app.ml.simulation import SimulationScenario, SimulationTaskType

    expected_aliases = {
        "Sleep duration": "sleep_hours",
        "Hours of sleep": "sleep_hours",
        "Sleep quality": "sleep_quality",
        "Deep focus": "focus_duration_hours",
        "Focus hours": "focus_duration_hours",
        "Screen time": "screen_time_hours",
        "Work session length": "work_session_duration_hours",
        "Stress level": "perceived_stress",
        "Energy level": "energy_level",
    }
    for phrase, canon in expected_aliases.items():
        assert normalize_simulation_feature_name(phrase) == canon

    # Normalize supported natural-language keys prior to validation
    mods, err = _validate_simulation_modifications(
        {"Sleep duration": 0.5, "Deep focus": 1.0, "Screen time": -1.0, "Stress level": -1},
        PREDICTOR_COLUMNS,
    )
    assert err is None
    assert mods == {
        "sleep_hours": 0.5,
        "focus_duration_hours": 1.0,
        "screen_time_hours": -1.0,
        "perceived_stress": -1.0,
    }

    # Unsupported mapped concept (energy_level) and arbitrary unknown key return clear messages
    bad_energy, energy_err = _validate_simulation_modifications({"Energy level": 1.0}, PREDICTOR_COLUMNS)
    assert bad_energy is None
    assert energy_err is not None and "Energy level" in energy_err

    bad_unknown, unknown_err = _validate_simulation_modifications({"caffeine cups": 2}, PREDICTOR_COLUMNS)
    assert bad_unknown is None
    assert unknown_err is not None and "Unsupported simulation factor" in unknown_err

    # SimulationScenario normalizes aliases on instantiation too
    sc = SimulationScenario(
        scenario_id="SC-ALIAS",
        name="Alias check",
        task_type=SimulationTaskType.RETROSPECTIVE_ESTIMATION,
        modifications={"Hours of sleep": 1.0},
    )
    assert sc.modifications == {"sleep_hours": 1.0}

    # End-to-end tool execution with natural phrase + absolute mode over seeded user
    u_headers = _login_headers("upgrade_user", "UpgradePass123!")
    _seed_days_for_user(u_headers, count=14, include_sample=False)
    from sqlalchemy import select
    from app.agent.tools import tool_execution_scope
    from app.db.session import get_engine

    db = Session(get_engine())
    try:
        user_obj = db.scalar(select(User).where(User.username == "upgrade_user"))
        with tool_execution_scope(authorized_user=user_obj.id, db=db, allow_demo_mode=False):
            sim_res = run_what_if_simulation(
                user_obj.id,
                modifications={"Sleep duration": 8.0},
                task_type="retrospective",
                parameter_mode="absolute",
            )
        assert "error" not in sim_res
        assert sim_res["features_modified"] == ["sleep_hours"]
        assert isinstance(sim_res["baseline_prediction"], float)
        assert isinstance(sim_res["simulated_prediction"], float)
        assert sim_res["prediction_delta"] != 0.0
    finally:
        db.close()

    # Executor evidence summaries and humanizer strip snake_case/enum tokens
    sample_text = (
        "State 'strong_drift' across focus_duration_hours, sleep_hours, sleep_quality, "
        "screen_time_hours, work_session_duration_hours, inactivity_duration_hours, "
        "perceived_stress, and mood_score."
    )
    cleaned = humanize_user_facing_text(sample_text)
    for raw_token in [
        "strong_drift",
        "focus_duration_hours",
        "sleep_hours",
        "sleep_quality",
        "screen_time_hours",
        "work_session_duration_hours",
        "inactivity_duration_hours",
        "perceived_stress",
        "mood_score",
    ]:
        assert raw_token not in cleaned
    assert "Noticeable change in your recent routine" in cleaned
    assert "Deep focus time" in cleaned
    assert "Sleep duration" in cleaned
    assert "Stress level" in cleaned

    drift_evidence = ToolExecutor()._summarize_evidence(
        "detect_behavioral_drift",
        {
            "user_id": "usr_test",
            "overall_status": "strong_drift",
            "features_flagged_count": 2,
            "flagged_features": [{"feature": "sleep_hours"}, {"feature": "focus_duration_hours"}],
        },
    )
    assert "strong_drift" not in drift_evidence
    assert "sleep_hours" not in drift_evidence
    assert "Noticeable change in your recent routine" in drift_evidence
    assert "Sleep duration" in drift_evidence


def test_ask_your_twin_cleans_technical_terms_from_ai_response():
    u_headers = _login_headers("other_up_user", "OtherPass123!")
    _seed_days_for_user(u_headers, count=10, include_sample=False)

    dirty_resp = AgentResponse(
        request_id="req_twin_clean",
        query="Why did my routine change?",
        status=ExecutionStatus.COMPLETED,
        summary="Analysis of mixed recorded user telemetry and synthetic demo telemetry flagged strong_drift in sleep_hours and focus_duration_hours (7.1h average sleep).",
        findings=[
            "Behavioral drift assessment flagged perceived_stress and screen_time_hours.",
            "Lower mood_score aligned with longer work_session_duration_hours and reduced inactivity_duration_hours.",
        ],
        recommendations=[
            {
                "title": "Improve sleep_quality",
                "proposed_action": "Reduce screen_time_hours in the evening.",
                "rationale": "Supports sleep_hours and focus_duration_hours.",
            }
        ],
        execution_trace=[{"step": "synthesize_response", "used_fallback": False}],
        provider_mode="llm:gemini-3.5-flash-lite",
        verification=VerificationFindings(
            is_verified=True,
            verification_status=VerificationStatus.VERIFIED,
            analytical_verification=True,
        ),
        data_source=DataProvenance.REAL_USER_TELEMETRY.value,
        training_data_source=TrainingDataProvenance.NOT_APPLICABLE.value,
        personalization_scope=PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
    )
    with patch.object(CognitiveTwinAgent, "run", return_value=dirty_resp):
        res = client.post(
            "/api/v1/twin/ask",
            json={"question": "Why did my routine change?"},
            headers=u_headers,
        )
    assert res.status_code == 200
    payload = res.json()
    serialized = str(payload)
    for banned in [
        "strong_drift",
        "focus_duration_hours",
        "sleep_hours",
        "sleep_quality",
        "screen_time_hours",
        "work_session_duration_hours",
        "inactivity_duration_hours",
        "perceived_stress",
        "mood_score",
    ]:
        assert banned not in serialized
    assert "7.1h average sleep" in payload["answer"]
    assert "Noticeable change in your recent routine" in payload["answer"]
    assert "Sleep duration" in payload["answer"]
    assert "Deep focus time" in payload["answer"]

