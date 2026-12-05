"""Regression tests for Milestone 2.3.4: Real Telemetry Provenance & Provider Truthfulness."""

from datetime import date, datetime, timedelta, timezone
import json
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
import pandas as pd
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.agent import CognitiveTwinAgent
from app.agent.executor import ToolExecutor
from app.agent.models import (
    AgentMode,
    AgentRequest,
    DataProvenance,
    PersonalizationScope,
    ToolCallProposal,
    ToolExecutionResult,
    ToolExecutionStatus,
    TrainingDataProvenance,
    aggregate_provenance_from_results,
)
from app.agent.providers import MockLLMProvider
from app.agent.providers.gemini import GeminiProvider
from app.agent.tools import (
    ToolExecutionContext,
    detect_behavioral_drift,
    generate_recommendations,
    get_behavioral_summary,
    predict_productivity,
    run_what_if_simulation,
    tool_execution_scope,
)
from app.agent.verification import EvidenceVerifier
from app.api.dependencies import login_rate_limiter, rate_limiter
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.models.history import AgentExecutionRecord
from app.db.models.telemetry import BehavioralTelemetryRecord
from app.db.models.user import User
from app.db.session import create_app_engine, reset_engine, set_engine
from app.main import app
from app.ml.recommendations import generate_recommendations as run_rec_engine
from app.services.agent_service import agent_service

client = TestClient(app, raise_server_exceptions=False)


def _seed_user_telemetry(
    session: Session,
    user_id: str,
    n_days: int = 12,
    start_date: str = "2026-06-01",
    *,
    focus_hours: float = 4.5,
    sleep_hours: float = 7.2,
    interruptions: int = 3,
    perceived_stress: int = 2,
) -> list[str]:
    base_dt = date.fromisoformat(start_date)
    dates: list[str] = []
    for i in range(n_days):
        d = base_dt + timedelta(days=i)
        dates.append(d.isoformat())
        obs_at = datetime(d.year, d.month, d.day, 20, 0, tzinfo=timezone.utc)
        session.add(
            BehavioralTelemetryRecord(
                id=f"tel_{user_id}_{i:03d}",
                user_id=user_id,
                event_id=f"evt_{user_id}_{i:03d}",
                record_date=d,
                observed_at=obs_at,
                sleep_hours=sleep_hours,
                sleep_quality=4,
                focus_duration_hours=focus_hours,
                screen_time_hours=8.0,
                tasks_planned=6,
                tasks_completed=5,
                task_difficulty_avg=3.0,
                work_session_duration_hours=6.5,
                inactivity_duration_hours=1.5,
                interruption_count=interruptions,
                mood_score=4,
                perceived_stress=perceived_stress,
                productivity_score=78.0 + (i % 4),
                created_at=obs_at,
                updated_at=obs_at,
            )
        )
    session.commit()
    return dates


def _login_headers(email_or_username: str, password: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": email_or_username, "password": password},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


@pytest.fixture(autouse=True)
def isolated_prov_env(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ALLOW_DEV_TOKENS", "true")
    monkeypatch.setenv("API_AUTH_SECRET", "dev-secret-key-change-in-production")
    get_settings.cache_clear()

    engine = create_app_engine("sqlite:///:memory:")
    set_engine(engine)
    Base.metadata.create_all(engine)
    rate_limiter.history.clear()
    login_rate_limiter.history.clear()

    with Session(engine) as s:
        s.add_all(
            [
                User(
                    id="usr_prov_real",
                    username="prov_real",
                    display_name="Real Provenance User",
                    email="prov.real@example.com",
                    hashed_password=hash_password("RealPass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
                User(
                    id="usr_prov_empty",
                    username="prov_empty",
                    display_name="Empty Telemetry User",
                    email="prov.empty@example.com",
                    hashed_password=hash_password("EmptyPass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
            ]
        )
        s.commit()

    ctx = ToolExecutionContext.get_instance()
    ctx.clear_user_telemetry()
    ctx.training_data_source = TrainingDataProvenance.SYNTHETIC_COHORT.value
    agent_service._agent = CognitiveTwinAgent(provider=MockLLMProvider())

    yield engine

    ctx.training_data_source = TrainingDataProvenance.SYNTHETIC_COHORT.value
    ctx.clear_user_telemetry()
    agent_service._agent = None
    reset_engine()
    get_settings.cache_clear()


# ---------------------------------------------------------------------------
# 1 & 2. Real Persisted Telemetry vs Authorized Synthetic Demo Telemetry
# ---------------------------------------------------------------------------


def test_real_persisted_and_synthetic_demo_telemetry_provenance(isolated_prov_env):
    engine = isolated_prov_env
    with Session(engine) as session:
        _seed_user_telemetry(session, "usr_prov_real", n_days=14)

        with tool_execution_scope(authorized_user="usr_prov_real", db=session, allow_demo_mode=False):
            s_real = get_behavioral_summary("usr_prov_real", days=7)
            d_real = detect_behavioral_drift("usr_prov_real")
            r_real = generate_recommendations("usr_prov_real")
            assert s_real["data_source"] == DataProvenance.REAL_USER_TELEMETRY.value
            assert d_real["data_source"] == DataProvenance.REAL_USER_TELEMETRY.value
            assert r_real["data_source"] == DataProvenance.REAL_USER_TELEMETRY.value

        with tool_execution_scope(authorized_user="synthetic_0001", db=session, allow_demo_mode=True):
            s_demo = get_behavioral_summary("synthetic_0001", days=7)
            d_demo = detect_behavioral_drift("synthetic_0001")
            r_demo = generate_recommendations("synthetic_0001")
            p_demo = predict_productivity("synthetic_0001", task_type="retrospective")
            assert s_demo["data_source"] == DataProvenance.SYNTHETIC_DEMO_TELEMETRY.value
            assert d_demo["data_source"] == DataProvenance.SYNTHETIC_DEMO_TELEMETRY.value
            assert r_demo["data_source"] == DataProvenance.SYNTHETIC_DEMO_TELEMETRY.value
            assert p_demo["data_source"] == DataProvenance.SYNTHETIC_DEMO_TELEMETRY.value


# ---------------------------------------------------------------------------
# 3. Missing or Ambiguous Provenance Becomes 'unknown'
# ---------------------------------------------------------------------------


def test_missing_or_ambiguous_provenance_becomes_unknown(isolated_prov_env):
    engine = isolated_prov_env

    # Authenticated user with ZERO persisted records must never infer real telemetry
    with Session(engine) as session:
        with tool_execution_scope(authorized_user="usr_prov_empty", db=session, allow_demo_mode=False):
            empty_sum = get_behavioral_summary("usr_prov_empty", days=7)
            assert empty_sum["insufficient_data"] is True
            assert empty_sum["data_source"] == DataProvenance.UNKNOWN.value

    headers_empty = _login_headers("prov.empty@example.com", "EmptyPass123!")
    run_empty = client.post(
        "/api/v1/agent/run",
        headers=headers_empty,
        json={"goal": "Summarize my telemetry patterns"},
    )
    assert run_empty.status_code == 200
    body_empty = run_empty.json()
    assert body_empty["data_source"] == DataProvenance.UNKNOWN.value
    assert body_empty["training_data_source"] == TrainingDataProvenance.UNKNOWN.value
    assert body_empty["personalization_scope"] == PersonalizationScope.UNKNOWN.value

    # Custom/ambiguous tool dict missing valid provenance -> normalized strictly to 'unknown'
    executor = ToolExecutor(
        registry={
            "custom_missing_source": lambda user_id: {"user_id": user_id, "records": 5},
            "custom_ambiguous_source": lambda user_id: {"user_id": user_id, "data_source": "mystery_cache"},
        }
    )
    res_missing = executor.execute(
        ToolCallProposal(
            tool_name="custom_missing_source",
            arguments={"user_id": "usr_prov_real"},
            reason="Test missing",
            expected_output="Dict",
        ),
        authorized_user="usr_prov_real",
    )
    res_ambig = executor.execute(
        ToolCallProposal(
            tool_name="custom_ambiguous_source",
            arguments={"user_id": "usr_prov_real"},
            reason="Test ambiguous",
            expected_output="Dict",
        ),
        authorized_user="usr_prov_real",
    )
    assert res_missing.data_source == DataProvenance.UNKNOWN.value
    assert res_missing.training_data_source == TrainingDataProvenance.UNKNOWN.value
    assert res_missing.personalization_scope == PersonalizationScope.UNKNOWN.value
    assert res_ambig.data_source == DataProvenance.UNKNOWN.value


# ---------------------------------------------------------------------------
# 4. Multi-Tool Provenance Aggregation
# ---------------------------------------------------------------------------


def test_multiple_tool_results_aggregate_provenance_accurately():
    t_real_stat = ToolExecutionResult(
        tool_name="get_behavioral_summary",
        status=ToolExecutionStatus.SUCCESS,
        data={"records_analyzed": 14},
        evidence_summary="Summary 14 days.",
        data_source=DataProvenance.REAL_USER_TELEMETRY.value,
        training_data_source=TrainingDataProvenance.NOT_APPLICABLE.value,
        personalization_scope=PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
    )
    t_real_ml = ToolExecutionResult(
        tool_name="predict_productivity",
        status=ToolExecutionStatus.SUCCESS,
        data={"predicted_productivity_score": 80.5},
        evidence_summary="Predicted 80.5 pts.",
        data_source=DataProvenance.REAL_USER_TELEMETRY.value,
        training_data_source=TrainingDataProvenance.SYNTHETIC_COHORT.value,
        personalization_scope=PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value,
    )
    t_demo = ToolExecutionResult(
        tool_name="detect_behavioral_drift",
        status=ToolExecutionStatus.SUCCESS,
        data={"overall_status": "no_drift"},
        evidence_summary="Drift no_drift.",
        data_source=DataProvenance.SYNTHETIC_DEMO_TELEMETRY.value,
        training_data_source=TrainingDataProvenance.NOT_APPLICABLE.value,
        personalization_scope=PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
    )
    t_unknown_ok = ToolExecutionResult(
        tool_name="custom_tool",
        status=ToolExecutionStatus.SUCCESS,
        data={"ok": True},
        evidence_summary="Custom ok.",
        data_source=DataProvenance.UNKNOWN.value,
        training_data_source=TrainingDataProvenance.UNKNOWN.value,
        personalization_scope=PersonalizationScope.UNKNOWN.value,
    )
    t_rejected = ToolExecutionResult(
        tool_name="unauthorized_tool",
        status=ToolExecutionStatus.REJECTED,
        data=None,
        evidence_summary="Rejected.",
        data_source=DataProvenance.UNKNOWN.value,
        training_data_source=TrainingDataProvenance.UNKNOWN.value,
        personalization_scope=PersonalizationScope.UNKNOWN.value,
    )

    # Real stats + real ML -> real_user_telemetry + synthetic_cohort + user_observations_and_global_model
    assert aggregate_provenance_from_results([t_real_stat, t_real_ml]) == (
        DataProvenance.REAL_USER_TELEMETRY.value,
        TrainingDataProvenance.SYNTHETIC_COHORT.value,
        PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value,
    )
    # Real + synthetic -> mixed
    assert aggregate_provenance_from_results([t_real_stat, t_demo])[0] == DataProvenance.MIXED.value
    # Real + unknown contributing tool -> unknown (never claims pure real or synthetic mixed)
    assert aggregate_provenance_from_results([t_real_stat, t_unknown_ok])[0] == DataProvenance.UNKNOWN.value
    # Real + rejected unexecuted tool -> still real_user_telemetry
    assert aggregate_provenance_from_results([t_real_stat, t_rejected])[0] == DataProvenance.REAL_USER_TELEMETRY.value
    # Empty -> unknown
    assert aggregate_provenance_from_results([]) == (
        DataProvenance.UNKNOWN.value,
        TrainingDataProvenance.UNKNOWN.value,
        PersonalizationScope.UNKNOWN.value,
    )


# ---------------------------------------------------------------------------
# 5 & 6. Gemini Synthesis & Deterministic Fallback Truthfulness
# ---------------------------------------------------------------------------


def test_gemini_synthesis_and_verifier_respect_real_telemetry_provenance(isolated_prov_env):
    engine = isolated_prov_env
    with Session(engine) as session:
        _seed_user_telemetry(session, "usr_prov_real", n_days=14)

    headers_real = _login_headers("prov.real@example.com", "RealPass123!")

    with patch("app.agent.providers.gemini.ChatGoogleGenerativeAI") as mock_chat_cls:
        mock_llm = mock_chat_cls.return_value
        plan_json = json.dumps(
            {
                "intent": "behavioral_summary",
                "rationale": "Summarize recent patterns",
                "planned_tools": [
                    {
                        "tool_name": "get_behavioral_summary",
                        "arguments": {"user_id": "usr_prov_real", "days": 7},
                        "reason": "Summary",
                        "expected_output": "Averages",
                    }
                ],
                "requires_clarification": False,
            }
        )
        synth_json = json.dumps(
            {
                "summary": "Summary over 7 days of recorded user behavioral telemetry for usr_prov_real.",
                "findings": ["Analyzed 7 days for user usr_prov_real."],
            }
        )
        mock_llm.invoke.side_effect = [
            SimpleNamespace(content=plan_json),
            SimpleNamespace(content=synth_json),
        ]

        gemini_provider = GeminiProvider(api_key="test-fake-key-only")
        agent_service._agent = CognitiveTwinAgent(provider=gemini_provider, mode=AgentMode.LLM.value)

        res = client.post(
            "/api/v1/agent/run",
            headers=headers_real,
            json={"goal": "Summarize my telemetry"},
        )

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["data_source"] == DataProvenance.REAL_USER_TELEMETRY.value
    assert body["training_data_source"] == TrainingDataProvenance.NOT_APPLICABLE.value
    assert body["personalization_scope"] == PersonalizationScope.USER_OBSERVATIONS_ONLY.value
    assert body["verification"]["is_verified"] is True

    # Confirm the actual Gemini synthesis prompt never hardcoded "all observations stem from synthetic telemetry"
    synth_messages = mock_llm.invoke.call_args_list[1].args[0]
    system_text = synth_messages[0].content
    user_text = synth_messages[1].content
    assert "stem from synthetic telemetry" not in system_text.lower()
    assert "recorded user behavioral telemetry" in system_text.lower()
    assert "real_user_telemetry" in user_text

    # If an LLM response falsely asserts synthetic telemetry on real data, Verifier rejects & sanitizes it
    verifier = EvidenceVerifier()
    real_tool = ToolExecutionResult(
        tool_name="get_behavioral_summary",
        status=ToolExecutionStatus.SUCCESS,
        data={"records_analyzed": 7, "data_source": DataProvenance.REAL_USER_TELEMETRY.value},
        evidence_summary="Analyzed 7 days for user usr_prov_real.",
        data_source=DataProvenance.REAL_USER_TELEMETRY.value,
        training_data_source=TrainingDataProvenance.NOT_APPLICABLE.value,
        personalization_scope=PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
    )
    verif_false = verifier.verify(
        summary="All observations stem from synthetic telemetry for usr_prov_real.",
        findings=[],
        tool_results=[real_tool],
    )
    assert verif_false.is_verified is False
    assert any("real_user_telemetry" in c for c in verif_false.unsupported_claims)


def test_deterministic_fallback_uses_truthful_provenance_wording(isolated_prov_env):
    engine = isolated_prov_env
    with Session(engine) as session:
        _seed_user_telemetry(session, "usr_prov_real", n_days=14)

    headers_real = _login_headers("prov.real@example.com", "RealPass123!")

    with patch("app.agent.providers.gemini.ChatGoogleGenerativeAI") as mock_chat_cls:
        mock_llm = mock_chat_cls.return_value
        plan_json = json.dumps(
            {
                "intent": "behavioral_summary",
                "rationale": "Summarize recent patterns",
                "planned_tools": [
                    {
                        "tool_name": "get_behavioral_summary",
                        "arguments": {"user_id": "usr_prov_real", "days": 7},
                        "reason": "Summary",
                        "expected_output": "Averages",
                    }
                ],
                "requires_clarification": False,
            }
        )
        mock_llm.invoke.side_effect = [
            SimpleNamespace(content=plan_json),
            RuntimeError("Upstream synthesis failure with secret sk-prov-secret"),
        ]

        gemini_provider = GeminiProvider(api_key="test-fake-key-only")
        agent_service._agent = CognitiveTwinAgent(provider=gemini_provider, mode=AgentMode.LLM.value)

        res = client.post(
            "/api/v1/agent/run",
            headers=headers_real,
            json={"goal": "Summarize my telemetry"},
        )

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["provider"] == "deterministic_fallback"
    assert body["execution_mode"] == "deterministic_fallback"
    assert body["data_source"] == DataProvenance.REAL_USER_TELEMETRY.value
    assert body["verification"]["is_verified"] is True
    assert "recorded user behavioral telemetry" in body["summary"].lower()
    assert "synthetic" not in body["summary"].lower()
    assert "sk-prov-secret" not in json.dumps(body)

    # Also verify fallback with UNKNOWN provenance does not confidently claim real or synthetic observations
    gemini = GeminiProvider(api_key="test-fake-key-only")
    with patch.object(gemini, "_llm") as patched_llm:
        patched_llm.invoke.side_effect = RuntimeError("timeout")
        out_unknown = gemini.synthesize_findings(
            AgentRequest(request_id="req-unk", query="Check status", user_id="usr_prov_empty"),
            [
                ToolExecutionResult(
                    tool_name="custom_tool",
                    status=ToolExecutionStatus.SUCCESS,
                    data={"value": 5},
                    evidence_summary="Observed 5 sessions.",
                    data_source=DataProvenance.UNKNOWN.value,
                    training_data_source=TrainingDataProvenance.UNKNOWN.value,
                    personalization_scope=PersonalizationScope.UNKNOWN.value,
                )
            ],
        )
    assert out_unknown["fallback_used"] is True
    assert "unverified origin" in out_unknown["summary"].lower()
    assert "from synthetic" not in out_unknown["summary"].lower()
    assert "from real user" not in out_unknown["summary"].lower()


# ---------------------------------------------------------------------------
# 7 & 8. Input Provenance vs Model Training Provenance & Unknown Training Data
# ---------------------------------------------------------------------------


def test_real_input_telemetry_separated_from_synthetic_model_training_and_unknown_not_invented(
    isolated_prov_env,
):
    engine = isolated_prov_env
    with Session(engine) as session:
        _seed_user_telemetry(session, "usr_prov_real", n_days=14)

    headers_real = _login_headers("prov.real@example.com", "RealPass123!")
    run_res = client.post(
        "/api/v1/agent/run",
        headers=headers_real,
        json={
            "goal": "Predict next-day productivity score and simulate focus increase",
            "simulation_params": {"focus_duration_hours": 1.0},
        },
    )
    assert run_res.status_code == 200, run_res.text
    body = run_res.json()
    assert body["status"] == "COMPLETED"
    assert body["data_source"] == DataProvenance.REAL_USER_TELEMETRY.value
    assert body["training_data_source"] == TrainingDataProvenance.SYNTHETIC_COHORT.value
    assert body["personalization_scope"] == PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value
    assert body["verification"]["is_verified"] is True
    assert "synthetic behavioral cohort" in body["disclaimer"].lower()
    assert "not individually trained" in body["disclaimer"].lower() or "rather than individually trained" in body["disclaimer"].lower()

    # Unknown training provenance MUST NOT be invented if context lacks valid training metadata
    ctx = ToolExecutionContext.get_instance()
    ctx.training_data_source = "unverified_legacy_blob"
    with Session(engine) as session:
        with tool_execution_scope(authorized_user="usr_prov_real", db=session, allow_demo_mode=False):
            pred = predict_productivity("usr_prov_real", task_type="retrospective")
            sim = run_what_if_simulation("usr_prov_real", {"focus_duration_hours": 1.0}, task_type="retrospective")
            assert pred["data_source"] == DataProvenance.REAL_USER_TELEMETRY.value
            assert pred["training_data_source"] == TrainingDataProvenance.UNKNOWN.value
            assert pred["personalization_scope"] == PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value
            assert sim["data_source"] == DataProvenance.REAL_USER_TELEMETRY.value
            assert sim["training_data_source"] == TrainingDataProvenance.UNKNOWN.value


# ---------------------------------------------------------------------------
# 9 & 10. Recommendation Disclaimers & History Compatibility
# ---------------------------------------------------------------------------


def test_recommendation_disclaimers_and_history_compatibility(isolated_prov_env):
    engine = isolated_prov_env
    with Session(engine) as session:
        _seed_user_telemetry(
            session,
            "usr_prov_real",
            n_days=10,
            focus_hours=1.5,
            sleep_hours=5.0,
            interruptions=9,
            perceived_stress=5,
        )
        with tool_execution_scope(authorized_user="usr_prov_real", db=session, allow_demo_mode=False):
            rec_real = generate_recommendations("usr_prov_real")
            assert rec_real["data_source"] == DataProvenance.REAL_USER_TELEMETRY.value
            assert "recorded behavioral telemetry" in rec_real["safeguard_notice"].lower()
            assert "synthetic" not in rec_real["safeguard_notice"].lower()
            assert rec_real["total_recommendations"] >= 1
            for item in rec_real["recommendations"]:
                assert "recorded behavioral telemetry" in item["disclaimer"].lower()
                assert "synthetic" not in item["disclaimer"].lower()
                assert "does not constitute a clinical" in item["disclaimer"].lower()

        with tool_execution_scope(authorized_user="synthetic_0001", db=session, allow_demo_mode=True):
            # Force REC trigger with synthetic-labeled df directly
            pass

    # Demo recommendation run & unknown standalone recommendation call
    with Session(engine) as session:
        df_trigger = pd.DataFrame(
            [
                {
                    "user_id": "synthetic_demo_x",
                    "record_date": (date(2026, 6, 1) + timedelta(days=i)).isoformat(),
                    "sleep_hours": 5.0,
                    "sleep_quality": 2.0,
                    "focus_duration_hours": 1.4,
                    "screen_time_hours": 9.0,
                    "tasks_planned": 8,
                    "tasks_completed": 2,
                    "task_difficulty_avg": 4.0,
                    "work_session_duration_hours": 7.0,
                    "inactivity_duration_hours": 3.0,
                    "interruption_count": 9,
                    "mood_score": 2.0,
                    "perceived_stress": 5.0,
                    "productivity_score": 45.0,
                }
                for i in range(7)
            ]
        )
        rep_demo = run_rec_engine(df_trigger, "2026-06-07", data_source=DataProvenance.SYNTHETIC_DEMO_TELEMETRY.value)
        assert len(rep_demo.recommendations) >= 1
        assert "synthetic demo telemetry" in rep_demo.recommendations[0].disclaimer.lower()

        rep_unk = run_rec_engine(df_trigger, "2026-06-07")
        assert len(rep_unk.recommendations) >= 1
        assert "available behavioral telemetry" in rep_unk.recommendations[0].disclaimer.lower()
        assert "synthetic" not in rep_unk.recommendations[0].disclaimer.lower()

        # Legacy history record without provenance fields remains valid & returns None without fabrication
        session.add(
            AgentExecutionRecord(
                id="exec_legacy_01",
                request_id="req_legacy_01",
                user_id="usr_prov_real",
                status="COMPLETED",
                user_goal="Legacy run",
                provider="mock",
                model="mock",
                execution_mode="mock",
                execution_latency=0.1,
                tools_called=[{"tool_name": "get_behavioral_summary", "status": "SUCCESS", "duration_ms": 5.0}],
            )
        )
        session.commit()

    headers_real = _login_headers("prov.real@example.com", "RealPass123!")

    # New API run persists provenance in tools_called cleanly
    run_new = client.post(
        "/api/v1/agent/run",
        headers=headers_real,
        json={"goal": "Generate recommendations for my routine"},
    )
    assert run_new.status_code == 200
    new_req_id = run_new.json()["request_id"]
    assert run_new.json()["data_source"] == DataProvenance.REAL_USER_TELEMETRY.value

    hist_new = client.get(f"/api/v1/agent/history/{new_req_id}", headers=headers_real)
    assert hist_new.status_code == 200
    assert hist_new.json()["data_source"] == DataProvenance.REAL_USER_TELEMETRY.value
    assert hist_new.json()["tools_called"][0]["data_source"] == DataProvenance.REAL_USER_TELEMETRY.value

    hist_legacy = client.get("/api/v1/agent/history/req_legacy_01", headers=headers_real)
    assert hist_legacy.status_code == 200
    assert hist_legacy.json()["data_source"] is None
    assert hist_legacy.json()["training_data_source"] is None
    assert hist_legacy.json()["personalization_scope"] is None


# ---------------------------------------------------------------------------
# 11. Milestone 2.3.4.2 – Insufficient-Data Provenance Gating & Mixed Results
# ---------------------------------------------------------------------------


def test_insufficient_forecasting_and_simulation_gate_model_provenance(isolated_prov_env):
    engine = isolated_prov_env
    # Seed 4 persisted real DB days: enough for recommendations (>=4), insufficient for 7-day LSTM lookback
    with Session(engine) as session:
        _seed_user_telemetry(
            session,
            "usr_prov_real",
            n_days=4,
            focus_hours=1.5,
            sleep_hours=5.0,
            interruptions=9,
            perceived_stress=5,
        )
        with tool_execution_scope(authorized_user="usr_prov_real", db=session, allow_demo_mode=False):
            rec_ok = generate_recommendations("usr_prov_real")
            fc_insuff = predict_productivity("usr_prov_real", task_type="forecasting")
            sim_insuff = run_what_if_simulation(
                "usr_prov_real", {"focus_duration_hours": 1.0}, task_type="forecasting"
            )

            assert rec_ok["data_source"] == DataProvenance.REAL_USER_TELEMETRY.value
            assert fc_insuff["insufficient_data"] is True
            assert fc_insuff["data_source"] == DataProvenance.REAL_USER_TELEMETRY.value
            assert fc_insuff["training_data_source"] == TrainingDataProvenance.NOT_APPLICABLE.value
            assert fc_insuff["personalization_scope"] == PersonalizationScope.USER_OBSERVATIONS_ONLY.value

            assert sim_insuff["insufficient_data"] is True
            assert sim_insuff["data_source"] == DataProvenance.REAL_USER_TELEMETRY.value
            assert sim_insuff["training_data_source"] == TrainingDataProvenance.NOT_APPLICABLE.value
            assert sim_insuff["personalization_scope"] == PersonalizationScope.USER_OBSERVATIONS_ONLY.value

    # End-to-end API: recommendation (SUCCESS) + insufficient forecasting (INSUFFICIENT_DATA) on 4 real DB days
    headers_real = _login_headers("prov.real@example.com", "RealPass123!")
    with patch("app.agent.providers.gemini.ChatGoogleGenerativeAI") as mock_chat_cls:
        mock_llm = mock_chat_cls.return_value
        plan_json = json.dumps(
            {
                "intent": "recommendations_and_forecast",
                "rationale": "Provide recommendations and attempt next-day forecast",
                "planned_tools": [
                    {
                        "tool_name": "generate_recommendations",
                        "arguments": {"user_id": "usr_prov_real"},
                        "reason": "Generate recommendations",
                        "expected_output": "Recommendations",
                    },
                    {
                        "tool_name": "predict_productivity",
                        "arguments": {"user_id": "usr_prov_real", "task_type": "forecasting"},
                        "reason": "Attempt forecast",
                        "expected_output": "Next-day prediction",
                    },
                ],
                "requires_clarification": False,
            }
        )
        synth_json = json.dumps(
            {
                "summary": "Generated recommendations from recorded user behavioral telemetry for usr_prov_real.",
                "findings": [
                    "Generated 3 prioritized recommendation(s) for user usr_prov_real.",
                    "Insufficient telemetry data for user usr_prov_real: requires 7 consecutive daily records.",
                ],
            }
        )
        mock_llm.invoke.side_effect = [
            SimpleNamespace(content=plan_json),
            SimpleNamespace(content=synth_json),
        ]

        gemini_provider = GeminiProvider(api_key="test-fake-key-only")
        agent_service._agent = CognitiveTwinAgent(provider=gemini_provider, mode=AgentMode.LLM.value)

        res = client.post(
            "/api/v1/agent/run",
            headers=headers_real,
            json={"goal": "Give me recommendations and forecast tomorrow"},
        )

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "PARTIAL"
    assert body["data_source"] == DataProvenance.REAL_USER_TELEMETRY.value
    assert body["training_data_source"] == TrainingDataProvenance.NOT_APPLICABLE.value
    assert body["personalization_scope"] == PersonalizationScope.USER_OBSERVATIONS_ONLY.value
    assert "synthetic behavioral cohort" not in body["disclaimer"].lower()

    hist_res = client.get(f"/api/v1/agent/history/{body['request_id']}", headers=headers_real)
    assert hist_res.status_code == 200
    hist_body = hist_res.json()
    assert hist_body["data_source"] == DataProvenance.REAL_USER_TELEMETRY.value
    assert hist_body["training_data_source"] == TrainingDataProvenance.NOT_APPLICABLE.value
    assert hist_body["personalization_scope"] == PersonalizationScope.USER_OBSERVATIONS_ONLY.value


def test_mixed_result_and_insufficient_data_aggregation_matrix():
    from app.agent.models import aggregate_provenance_from_tool_dicts

    t_real_rec = ToolExecutionResult(
        tool_name="generate_recommendations",
        status=ToolExecutionStatus.SUCCESS,
        data={"total_recommendations": 1},
        evidence_summary="Recs.",
        data_source=DataProvenance.REAL_USER_TELEMETRY.value,
        training_data_source=TrainingDataProvenance.NOT_APPLICABLE.value,
        personalization_scope=PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
    )
    t_real_summary = ToolExecutionResult(
        tool_name="get_behavioral_summary",
        status=ToolExecutionStatus.SUCCESS,
        data={"records_analyzed": 4},
        evidence_summary="Summary.",
        data_source=DataProvenance.REAL_USER_TELEMETRY.value,
        training_data_source=TrainingDataProvenance.NOT_APPLICABLE.value,
        personalization_scope=PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
    )
    t_real_retro_ml_ok = ToolExecutionResult(
        tool_name="predict_productivity",
        status=ToolExecutionStatus.SUCCESS,
        data={"predicted_productivity_score": 76.4},
        evidence_summary="Predicted 76.4.",
        data_source=DataProvenance.REAL_USER_TELEMETRY.value,
        training_data_source=TrainingDataProvenance.SYNTHETIC_COHORT.value,
        personalization_scope=PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value,
    )
    t_synth_summary = ToolExecutionResult(
        tool_name="get_behavioral_summary",
        status=ToolExecutionStatus.SUCCESS,
        data={"records_analyzed": 14},
        evidence_summary="Synthetic summary.",
        data_source=DataProvenance.SYNTHETIC_DEMO_TELEMETRY.value,
        training_data_source=TrainingDataProvenance.NOT_APPLICABLE.value,
        personalization_scope=PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
    )
    # Explicitly test gating even when an insufficient-data result carries lingering ML training tags
    t_insuff_real_forecast = ToolExecutionResult(
        tool_name="predict_productivity",
        status=ToolExecutionStatus.INSUFFICIENT_DATA,
        data={"insufficient_data": True},
        evidence_summary="Insufficient.",
        data_source=DataProvenance.REAL_USER_TELEMETRY.value,
        training_data_source=TrainingDataProvenance.SYNTHETIC_COHORT.value,
        personalization_scope=PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value,
    )
    t_insuff_real_sim = ToolExecutionResult(
        tool_name="run_what_if_simulation",
        status=ToolExecutionStatus.INSUFFICIENT_DATA,
        data={"insufficient_data": True},
        evidence_summary="Insufficient.",
        data_source=DataProvenance.REAL_USER_TELEMETRY.value,
        training_data_source=TrainingDataProvenance.UNKNOWN.value,
        personalization_scope=PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value,
    )
    t_insuff_synth_ml = ToolExecutionResult(
        tool_name="run_what_if_simulation",
        status=ToolExecutionStatus.INSUFFICIENT_DATA,
        data={"insufficient_data": True},
        evidence_summary="Insufficient.",
        data_source=DataProvenance.SYNTHETIC_DEMO_TELEMETRY.value,
        training_data_source=TrainingDataProvenance.SYNTHETIC_COHORT.value,
        personalization_scope=PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value,
    )
    t_insuff_empty_unknown = ToolExecutionResult(
        tool_name="predict_productivity",
        status=ToolExecutionStatus.INSUFFICIENT_DATA,
        data={"insufficient_data": True},
        evidence_summary="No records.",
        data_source=DataProvenance.UNKNOWN.value,
        training_data_source=TrainingDataProvenance.UNKNOWN.value,
        personalization_scope=PersonalizationScope.UNKNOWN.value,
    )

    # 1. Successful real-data recommendation + insufficient-data forecasting
    assert aggregate_provenance_from_results([t_real_rec, t_insuff_real_forecast]) == (
        DataProvenance.REAL_USER_TELEMETRY.value,
        TrainingDataProvenance.NOT_APPLICABLE.value,
        PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
    )

    # 2. Successful real-data analysis + insufficient-data simulation
    assert aggregate_provenance_from_results([t_real_summary, t_insuff_real_sim]) == (
        DataProvenance.REAL_USER_TELEMETRY.value,
        TrainingDataProvenance.NOT_APPLICABLE.value,
        PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
    )

    # 3. Successful ML inference + insufficient-data ML tool (succeeded ML wins, insufficient does not corrupt)
    assert aggregate_provenance_from_results([t_real_retro_ml_ok, t_insuff_real_sim]) == (
        DataProvenance.REAL_USER_TELEMETRY.value,
        TrainingDataProvenance.SYNTHETIC_COHORT.value,
        PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value,
    )

    # 4. All tools insufficient:
    # 4a. With inspected real observations -> real_user_telemetry preserved, no model training/global-model claim
    assert aggregate_provenance_from_results([t_insuff_real_forecast, t_insuff_real_sim]) == (
        DataProvenance.REAL_USER_TELEMETRY.value,
        TrainingDataProvenance.NOT_APPLICABLE.value,
        PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
    )
    # 4b. With zero telemetry (unknown) -> unknown across all dimensions
    assert aggregate_provenance_from_results([t_insuff_empty_unknown]) == (
        DataProvenance.UNKNOWN.value,
        TrainingDataProvenance.UNKNOWN.value,
        PersonalizationScope.UNKNOWN.value,
    )

    # 5. Successful synthetic-data tool + insufficient-data ML tool
    assert aggregate_provenance_from_results([t_synth_summary, t_insuff_synth_ml]) == (
        DataProvenance.SYNTHETIC_DEMO_TELEMETRY.value,
        TrainingDataProvenance.NOT_APPLICABLE.value,
        PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
    )
    assert aggregate_provenance_from_results([t_synth_summary, t_insuff_real_forecast]) == (
        DataProvenance.MIXED.value,
        TrainingDataProvenance.NOT_APPLICABLE.value,
        PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
    )

    # 6. Successful real and synthetic contributors -> mixed
    assert aggregate_provenance_from_results([t_real_rec, t_synth_summary]) == (
        DataProvenance.MIXED.value,
        TrainingDataProvenance.NOT_APPLICABLE.value,
        PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
    )
    assert aggregate_provenance_from_results([t_real_retro_ml_ok, t_synth_summary]) == (
        DataProvenance.MIXED.value,
        TrainingDataProvenance.SYNTHETIC_COHORT.value,
        PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value,
    )

    # History tool_dicts aggregation matches the same gating rules
    assert aggregate_provenance_from_tool_dicts(
        [
            {
                "tool_name": "generate_recommendations",
                "status": "SUCCESS",
                "data_source": DataProvenance.REAL_USER_TELEMETRY.value,
                "training_data_source": TrainingDataProvenance.NOT_APPLICABLE.value,
                "personalization_scope": PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
            },
            {
                "tool_name": "run_what_if_simulation",
                "status": "INSUFFICIENT_DATA",
                "data_source": DataProvenance.REAL_USER_TELEMETRY.value,
                "training_data_source": TrainingDataProvenance.SYNTHETIC_COHORT.value,
                "personalization_scope": PersonalizationScope.USER_OBSERVATIONS_AND_GLOBAL_MODEL.value,
            },
        ]
    ) == (
        DataProvenance.REAL_USER_TELEMETRY.value,
        TrainingDataProvenance.NOT_APPLICABLE.value,
        PersonalizationScope.USER_OBSERVATIONS_ONLY.value,
    )

