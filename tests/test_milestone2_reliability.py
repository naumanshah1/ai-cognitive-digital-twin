"""Regression tests for Milestone 2.1: Core Agent & ML Tool Execution Reliability."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import threading
from unittest.mock import patch

from fastapi.testclient import TestClient
import numpy as np
import pandas as pd
import pytest
from sqlalchemy.orm import Session

from app.agent.agent import CognitiveTwinAgent
from app.api.schemas.telemetry import TelemetryRecordInput
from app.services.telemetry_service import TelemetryService
from app.agent.executor import ToolExecutor
from app.agent.models import (
    AgentRequest,
    ExecutionStatus,
    ToolCallProposal,
    ToolExecutionStatus,
)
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
from app.api.dependencies import login_rate_limiter, rate_limiter
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.models.user import User
from app.db.session import create_app_engine, reset_engine, set_engine
from app.main import app
from app.ml.simulation import SimulationScenario, SimulationTaskType
from app.services.agent_service import agent_service

client = TestClient(app, raise_server_exceptions=False)


def _build_user_telemetry_df(
    user_id: str,
    n_days: int = 12,
    start_date: str = "2026-04-01",
    focus_hours: float = 4.5,
    sleep_hours: float = 7.5,
    productivity_score: float = 74.0,
    gap_after_day: int | None = None,
) -> pd.DataFrame:
    """Create deterministic historical daily telemetry strictly for a single user."""
    base = date.fromisoformat(start_date)
    rows = []
    for i in range(n_days):
        offset = i + (2 if gap_after_day is not None and i >= gap_after_day else 0)
        d = base + timedelta(days=offset)
        rows.append(
            {
                "user_id": user_id,
                "record_date": d.isoformat(),
                "sleep_hours": sleep_hours,
                "sleep_quality": 4,
                "focus_duration_hours": focus_hours,
                "screen_time_hours": 7.5,
                "tasks_planned": 6,
                "tasks_completed": 5,
                "task_difficulty_avg": 3.0,
                "work_session_duration_hours": max(focus_hours + 1.5, 6.0),
                "inactivity_duration_hours": 1.0,
                "interruption_count": 3,
                "mood_score": 4,
                "perceived_stress": 2,
                "productivity_score": productivity_score + (i * 0.2),
            }
        )
    return pd.DataFrame(rows)


def _seed_db_telemetry(session: Session, user_id: str, df: pd.DataFrame) -> None:
    """Persist deterministic daily telemetry directly into DB for database-authoritative tests."""
    payloads = [
        TelemetryRecordInput(
            event_id=f"seed-{user_id}-{row['record_date']}",
            observed_at=f"{row['record_date']}T18:00:00Z",
            record_date=str(row["record_date"]),
            sleep_hours=float(row["sleep_hours"]),
            sleep_quality=int(row["sleep_quality"]),
            focus_duration_hours=float(row["focus_duration_hours"]),
            screen_time_hours=float(row["screen_time_hours"]),
            tasks_planned=int(row["tasks_planned"]),
            tasks_completed=int(row["tasks_completed"]),
            task_difficulty_avg=float(row["task_difficulty_avg"]),
            work_session_duration_hours=float(row["work_session_duration_hours"]),
            inactivity_duration_hours=float(row["inactivity_duration_hours"]),
            interruption_count=int(row["interruption_count"]),
            mood_score=int(row["mood_score"]),
            perceived_stress=int(row["perceived_stress"]),
            productivity_score=float(row["productivity_score"]),
        )
        for _, row in df.iterrows()
    ]
    TelemetryService.ingest_batch(session, user_id, payloads)


@pytest.fixture(autouse=True)
def isolated_m2_env(monkeypatch):
    """Set isolated DB + production-safe defaults (`ALLOW_DEV_TOKENS=false`) per test."""
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ALLOW_DEV_TOKENS", "false")
    monkeypatch.setenv("API_AUTH_SECRET", "dev-secret-key-change-in-production")
    get_settings.cache_clear()

    engine = create_app_engine("sqlite:///:memory:")
    set_engine(engine)
    Base.metadata.create_all(engine)
    rate_limiter.history.clear()
    login_rate_limiter.history.clear()
    rate_limiter.limit = 100

    with Session(engine) as session:
        session.add_all(
            [
                User(
                    id="usr_a1b2c3d4",
                    username="alice_real",
                    display_name="Alice Real",
                    email="alice.real@example.com",
                    hashed_password=hash_password("AlicePass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
                User(
                    id="usr_0001",
                    username="digit_user_0001",
                    display_name="Digit Real User",
                    email="digit01@example.com",
                    hashed_password=hash_password("DigitPass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
                User(
                    id="usr_0002",
                    username="digit_user_0002",
                    display_name="Second Real User",
                    email="digit02@example.com",
                    hashed_password=hash_password("DigitPass456!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
                User(
                    id="usr_inactive_09",
                    username="inactive_real",
                    display_name="Inactive Real",
                    email="inactive@example.com",
                    hashed_password=hash_password("InactivePass123!"),
                    role="user",
                    is_active=False,
                    token_version=1,
                ),
                User(
                    id="admin_m2_01",
                    username="admin_m2",
                    display_name="Admin M2",
                    email="admin.m2@cognitivetwin.ai",
                    hashed_password=hash_password("AdminPass123!"),
                    role="admin",
                    is_active=True,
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


# ---------------------------------------------------------------------------
# 1 & 2. Forecasting Simulation Contract & User-Specific Historical Execution
# ---------------------------------------------------------------------------


def test_forecasting_simulation_uses_exact_contract_and_user_sequence():
    ctx = ToolExecutionContext.get_instance()
    df_real = _build_user_telemetry_df(
        "usr_a1b2c3d4", n_days=10, start_date="2026-04-01", focus_hours=5.0, productivity_score=80.0
    )
    ctx.register_user_telemetry("usr_a1b2c3d4", df_real)

    with patch.object(
        ctx.simulator, "simulate_forecasting", wraps=ctx.simulator.simulate_forecasting
    ) as spy_sim:
        res = run_what_if_simulation(
            user_id="usr_a1b2c3d4",
            modifications={"focus_duration_hours": 1.0},
            task_type="forecasting",
        )

    assert "error" not in res
    assert res["user_id"] == "usr_a1b2c3d4"
    assert res["task_type"] == "future_forecasting"
    assert res["origin_date"] == "2026-04-10"
    assert isinstance(res["baseline_prediction"], float)
    assert isinstance(res["simulated_prediction"], float)
    assert isinstance(res["prediction_delta"], float)
    assert res["features_modified"] == ["focus_duration_hours"]
    assert "hypothetical" in res["non_causal_disclaimer"].lower()

    # Assert exact simulate_forecasting parameter contract (never sequence= or target_col=)
    assert spy_sim.call_count == 1
    kwargs = spy_sim.call_args.kwargs
    assert set(kwargs.keys()) == {"baseline_sequence", "scenario", "feature_names", "origin_date"}
    assert isinstance(kwargs["baseline_sequence"], np.ndarray)
    assert kwargs["baseline_sequence"].shape == (1, 7, len(ctx.seq_features))
    assert isinstance(kwargs["scenario"], SimulationScenario)
    assert kwargs["scenario"].task_type == SimulationTaskType.FUTURE_FORECASTING
    assert list(kwargs["feature_names"]) == list(ctx.seq_features)
    assert kwargs["origin_date"] == "2026-04-10"

    # Also verify predict_productivity(task_type='forecasting') uses the user's own trailing 7-day sequence
    pred_res = predict_productivity(user_id="usr_a1b2c3d4", task_type="forecasting")
    assert pred_res["task_type"] == "prospective_forecasting"
    assert pred_res["origin_date"] == "2026-04-10"
    assert 0.0 <= pred_res["predicted_next_day_score"] <= 100.0


def test_forecasting_simulation_reflects_each_users_distinct_history():
    ctx = ToolExecutionContext.get_instance()
    df_low = _build_user_telemetry_df(
        "usr_0001", n_days=10, start_date="2026-05-01", focus_hours=1.5, sleep_hours=5.0, productivity_score=42.0
    )
    df_high = _build_user_telemetry_df(
        "usr_0002", n_days=10, start_date="2026-06-01", focus_hours=6.5, sleep_hours=8.5, productivity_score=91.0
    )
    ctx.register_user_telemetry("usr_0001", df_low)
    ctx.register_user_telemetry("usr_0002", df_high)

    res_low = run_what_if_simulation("usr_0001", {"focus_duration_hours": 0.5}, task_type="forecasting")
    res_high = run_what_if_simulation("usr_0002", {"focus_duration_hours": 0.5}, task_type="forecasting")

    assert res_low["origin_date"] == "2026-05-10"
    assert res_high["origin_date"] == "2026-06-10"
    assert res_low["baseline_prediction"] != res_high["baseline_prediction"]


# ---------------------------------------------------------------------------
# 3. Invalid Scenario, Invalid Feature, & Insufficient Data Handling
# ---------------------------------------------------------------------------


def test_invalid_simulation_inputs_and_insufficient_forecasting_history():
    ctx = ToolExecutionContext.get_instance()
    # Register 5 days (< 7 required for forecasting lookback, valid for retrospective)
    short_df = _build_user_telemetry_df("usr_a1b2c3d4", n_days=5, start_date="2026-04-01")
    ctx.register_user_telemetry("usr_a1b2c3d4", short_df)

    # Retrospective succeeds with 5 days
    retro_ok = run_what_if_simulation("usr_a1b2c3d4", {"focus_duration_hours": 0.5}, task_type="retrospective")
    assert "error" not in retro_ok

    # Forecasting returns graceful insufficient-data response
    fore_short = run_what_if_simulation("usr_a1b2c3d4", {"focus_duration_hours": 0.5}, task_type="forecasting")
    assert fore_short["insufficient_data"] is True
    assert "error" in fore_short

    # Discontinuous daily gap inside 7 days also rejected cleanly for forecasting
    gapped_df = _build_user_telemetry_df("usr_0002", n_days=8, start_date="2026-04-01", gap_after_day=4)
    ctx.register_user_telemetry("usr_0002", gapped_df)
    fore_gap = run_what_if_simulation("usr_0002", {"focus_duration_hours": 0.5}, task_type="forecasting")
    assert fore_gap["insufficient_data"] is True
    assert "error" in fore_gap

    # Invalid modifications (empty, unknown feature, target column, bool, NaN, out-of-range)
    for bad_mods in [
        {},
        {"caffeine_mg": 100.0},
        {"productivity_score": 5.0},
        {"focus_duration_hours": True},
        {"focus_duration_hours": float("nan")},
        {"focus_duration_hours": 35.0},
    ]:
        bad_res = run_what_if_simulation("usr_a1b2c3d4", bad_mods, task_type="retrospective")
        assert "error" in bad_res

    bad_task = run_what_if_simulation("usr_a1b2c3d4", {"focus_duration_hours": 0.5}, task_type="invalid_mode")
    assert "error" in bad_task


# ---------------------------------------------------------------------------
# 4, 5, 6. Real-User Resolution, Synthetic Demo Gating, & Digit ID Safety
# ---------------------------------------------------------------------------


def test_synthetic_personas_rejected_unless_demo_mode_explicitly_enabled(monkeypatch):
    # Default ALLOW_DEV_TOKENS=false -> synthetic persona must fail cleanly
    res_off = get_behavioral_summary(user_id="synthetic_0001", days=14)
    assert res_off["record_count"] == 0
    assert res_off["error_code"] == "DEMO_MODE_DISABLED"

    alias_off = get_behavioral_summary(user_id="synthetic_user_00", days=14)
    assert alias_off["record_count"] == 0
    assert alias_off["error_code"] == "DEMO_MODE_DISABLED"

    # Even in production with ALLOW_DEV_TOKENS=true -> remains disabled
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ALLOW_DEV_TOKENS", "true")
    get_settings.cache_clear()
    prod_off = get_behavioral_summary(user_id="synthetic_0001", days=14)
    assert prod_off["error_code"] == "DEMO_MODE_DISABLED"

    # Explicitly enabled in dev/test -> works deterministically
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ALLOW_DEV_TOKENS", "true")
    get_settings.cache_clear()
    res_on = get_behavioral_summary(user_id="synthetic_0001", days=14)
    assert res_on["records_analyzed"] == 14
    assert res_on["data_source"] == "synthetic_demo_telemetry"

    alias_on = get_behavioral_summary(user_id="synthetic_user_00", days=14)
    assert alias_on["records_analyzed"] == 14
    assert alias_on["data_source"] == "synthetic_demo_telemetry"


def test_digit_bearing_registered_user_id_never_maps_to_synthetic(monkeypatch):
    # Enable demo mode to prove usr_0001 STILL never falls back to synthetic_0001 / synthetic_0002!
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ALLOW_DEV_TOKENS", "true")
    get_settings.cache_clear()

    # Before telemetry is registered for usr_0001 -> must NOT return synthetic_0001's data or infer real telemetry
    missing_summary = get_behavioral_summary(user_id="usr_0001", days=14)
    assert missing_summary["record_count"] == 0
    assert missing_summary["insufficient_data"] is True
    assert missing_summary["data_source"] == "unknown"
    assert missing_summary["error_code"] == "INSUFFICIENT_DATA"

    missing_drift = detect_behavioral_drift(user_id="usr_0001")
    assert missing_drift["insufficient_data"] is True

    missing_rec = generate_recommendations(user_id="usr_0001")
    assert missing_rec["insufficient_data"] is True

    missing_sim = run_what_if_simulation("usr_0001", {"focus_duration_hours": 1.0}, task_type="retrospective")
    assert missing_sim["insufficient_data"] is True


# ---------------------------------------------------------------------------
# 7, 8, 9. Unknown/Inactive User Rejection & Cross-User Isolation
# ---------------------------------------------------------------------------


def test_unknown_and_inactive_users_rejected_across_tools_agent_and_api(isolated_m2_env):
    ctx = ToolExecutionContext.get_instance()
    # Even if stale telemetry existed for an inactive/deleted user, DB status must reject it!
    ctx.register_user_telemetry("usr_inactive_09", _build_user_telemetry_df("usr_inactive_09", n_days=10))

    with Session(isolated_m2_env) as db:
        with tool_execution_scope(authorized_user="usr_missing_999", db=db, allow_demo_mode=False):
            unknown_tool_res = get_behavioral_summary("usr_missing_999", days=7)
            assert unknown_tool_res["error_code"] == "USER_NOT_FOUND"

        with tool_execution_scope(authorized_user="usr_inactive_09", db=db, allow_demo_mode=False):
            inactive_tool_res = get_behavioral_summary("usr_inactive_09", days=7)
            assert inactive_tool_res["error_code"] == "USER_INACTIVE"

        # Agent-level validation rejects empty, unknown, and inactive users
        agent = CognitiveTwinAgent(mode="mock")
        resp_missing = agent.run(
            AgentRequest(request_id="r-missing", query="Summarize my behavior", user_id="usr_missing_999"),
            db=db,
            allow_demo_mode=False,
        )
        assert resp_missing.status == ExecutionStatus.REJECTED

        resp_inactive = agent.run(
            AgentRequest(request_id="r-inact", query="Summarize my behavior", user_id="usr_inactive_09"),
            db=db,
            allow_demo_mode=False,
        )
        assert resp_inactive.status == ExecutionStatus.REJECTED

        resp_none = agent.run(
            AgentRequest(request_id="r-none", query="Summarize my behavior", user_id=None),
            db=db,
            allow_demo_mode=False,
        )
        assert resp_none.status == ExecutionStatus.REJECTED

    # API-level admin targeting nonexistent or inactive user -> rejected 404 / 403
    admin_login = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "admin.m2@cognitivetwin.ai", "password": "AdminPass123!"},
    )
    assert admin_login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['token']}"}

    assert (
        client.post(
            "/api/v1/agent/run",
            headers=admin_headers,
            json={"goal": "Summarize behavior", "target_user_id": "usr_does_not_exist"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/agent/run",
            headers=admin_headers,
            json={"goal": "Summarize behavior", "target_user_id": "usr_inactive_09"},
        ).status_code
        == 403
    )


def test_cross_user_isolation_and_spoofed_tool_argument_prevention():
    ctx = ToolExecutionContext.get_instance()
    ctx.register_user_telemetry("usr_0001", _build_user_telemetry_df("usr_0001", n_days=10, focus_hours=2.0))
    ctx.register_user_telemetry("usr_0002", _build_user_telemetry_df("usr_0002", n_days=10, focus_hours=6.0))

    # register_user_telemetry refuses cross-user records in DataFrame
    with pytest.raises(ValueError, match="Cross-user telemetry isolation"):
        ctx.register_user_telemetry("usr_0001", _build_user_telemetry_df("usr_0002", n_days=3))

    # ToolExecutor blocks a tool proposal attempting to read another user's telemetry
    executor = ToolExecutor()
    spoofed = ToolCallProposal(
        tool_name="get_behavioral_summary",
        arguments={"user_id": "usr_0002", "days": 7},
        reason="Spoofed cross-user target",
        expected_output="Leaked data",
    )
    rejected = executor.execute(spoofed, authorized_user="usr_0001")
    assert rejected.status == ToolExecutionStatus.REJECTED
    assert "Unauthorized cross-user access" in rejected.error_message

    # And HTTP endpoint blocks cross-user access for registered digit-ID user
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "digit01@example.com", "password": "DigitPass123!"},
    )
    assert login_res.status_code == 200
    headers_01 = {"Authorization": f"Bearer {login_res.json()['token']}"}

    cross_res = client.post(
        "/api/v1/agent/run",
        headers=headers_01,
        json={"goal": "Summarize behavioral patterns", "target_user_id": "usr_0002"},
    )
    assert cross_res.status_code == 403


# ---------------------------------------------------------------------------
# 10 & 11. End-to-End Authenticated User Agent Execution (Missing vs Valid Data)
# ---------------------------------------------------------------------------


def test_authenticated_real_user_missing_telemetry_does_not_fabricate_metrics():
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "digit01@example.com", "password": "DigitPass123!"},
    )
    assert login_res.status_code == 200
    token = login_res.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Summary without real telemetry -> insufficient data reported cleanly, no synthetic data
    res = client.post(
        "/api/v1/agent/run",
        headers=headers,
        json={"goal": "Summarize my recent behavioral focus"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["user_id"] == "usr_0001"
    assert data["simulation_result"] is None
    assert any("Insufficient telemetry data for user usr_0001" in f for f in data["findings"])

    # 2. Forecasting simulation without real telemetry -> simulation_result remains None, insufficient data disclosed
    sim_res = client.post(
        "/api/v1/agent/run",
        headers=headers,
        json={
            "goal": "Simulate next-day forecasting if focus improves",
            "simulation_params": {"focus_duration_hours": 1.0},
        },
    )
    assert sim_res.status_code == 200
    sim_data = sim_res.json()
    assert sim_data["user_id"] == "usr_0001"
    assert sim_data["simulation_result"] is None
    assert any("Insufficient" in f for f in sim_data["findings"])


def test_authenticated_real_user_executes_agent_forecasting_and_summary_end_to_end(isolated_m2_env):
    with Session(isolated_m2_env) as session:
        _seed_db_telemetry(
            session,
            "usr_a1b2c3d4",
            _build_user_telemetry_df("usr_a1b2c3d4", n_days=14, start_date="2026-04-01", focus_hours=5.2),
        )

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "alice.real@example.com", "password": "AlicePass123!"},
    )
    assert login_res.status_code == 200
    headers = {"Authorization": f"Bearer {login_res.json()['token']}"}

    # Summary bound implicitly to authenticated user (target_user_id omitted)
    sum_res = client.post(
        "/api/v1/agent/run",
        headers=headers,
        json={"goal": "Summarize my recent behavioral metrics"},
    )
    assert sum_res.status_code == 200
    sum_data = sum_res.json()
    assert sum_data["user_id"] == "usr_a1b2c3d4"
    assert sum_data["status"] == "COMPLETED"
    assert any("Analyzed 14 days for user usr_a1b2c3d4" in f for f in sum_data["findings"])

    # Next-day forecasting simulation via agent endpoint
    fc_res = client.post(
        "/api/v1/agent/run",
        headers=headers,
        json={
            "goal": "Simulate next-day forecasting if focus_duration_hours increases",
            "simulation_params": {"focus_duration_hours": 1.0},
        },
    )
    assert fc_res.status_code == 200
    fc_data = fc_res.json()
    assert fc_data["user_id"] == "usr_a1b2c3d4"
    assert fc_data["status"] == "COMPLETED"
    assert fc_data["simulation_result"] is not None
    assert fc_data["simulation_result"]["task_type"] == "future_forecasting"
    assert fc_data["simulation_result"]["origin_date"] == "2026-04-14"


# ---------------------------------------------------------------------------
# 12. Concurrency & ContextVar Isolation Verification (Milestone 2.1.1)
# ---------------------------------------------------------------------------


def test_concurrent_agent_executions_isolate_user_db_demo_and_telemetry(tmp_path):
    from app.agent.agent import _AGENT_RUN_SCOPE
    from app.agent.tools import _EXECUTION_SCOPE

    # Two completely separate SQLite DBs proving neither execution touches the other's DB session
    eng_alpha = create_app_engine(f"sqlite:///{(tmp_path / 'alpha.db').as_posix()}")
    eng_beta = create_app_engine(f"sqlite:///{(tmp_path / 'beta.db').as_posix()}")
    try:
        Base.metadata.create_all(eng_alpha)
        Base.metadata.create_all(eng_beta)

        with Session(eng_alpha) as s_a:
            s_a.add(
                User(
                    id="usr_alpha_01",
                    username="alpha",
                    display_name="Alpha Real",
                    email="alpha@example.com",
                    hashed_password=hash_password("AlphaPass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                )
            )
            s_a.commit()
            _seed_db_telemetry(
                s_a,
                "usr_alpha_01",
                _build_user_telemetry_df("usr_alpha_01", n_days=10, focus_hours=2.0),
            )

        with Session(eng_beta) as s_b:
            s_b.add(
                User(
                    id="usr_beta_02",
                    username="beta",
                    display_name="Beta Real",
                    email="beta@example.com",
                    hashed_password=hash_password("BetaPass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                )
            )
            s_b.commit()
            _seed_db_telemetry(
                s_b,
                "usr_beta_02",
                _build_user_telemetry_df("usr_beta_02", n_days=10, focus_hours=6.5),
            )

        # Shared agent instance (same executor + ContextVar mechanism)
        shared_agent = CognitiveTwinAgent(provider=MockLLMProvider())
        barrier = threading.Barrier(2, timeout=10)
        original_exec = shared_agent.executor.execute
        observed_contexts = {}

        def synced_execute(proposal, authorized_user=None, db=None, allow_demo_mode=None):
            # Hold both threads inside execution simultaneously to verify zero cross-thread state exchange
            barrier.wait()
            res = original_exec(
                proposal,
                authorized_user=authorized_user,
                db=db,
                allow_demo_mode=allow_demo_mode,
            )
            # Also verify active scopes right inside the synchronized region
            with tool_execution_scope(
                authorized_user=authorized_user,
                db=db,
                allow_demo_mode=allow_demo_mode,
            ):
                agent_scope = _AGENT_RUN_SCOPE.get()
                tool_scope = _EXECUTION_SCOPE.get()
                other_id = "synthetic_0001" if authorized_user == "usr_alpha_01" else "usr_alpha_01"
                cross_attempt = get_behavioral_summary(other_id, days=7)
                observed_contexts[authorized_user] = {
                    "agent_db_id": id(agent_scope.db),
                    "tool_db_id": id(tool_scope.db),
                    "agent_demo": agent_scope.allow_demo_mode,
                    "tool_demo": tool_scope.allow_demo_mode,
                    "tool_user": tool_scope.authorized_user,
                    "cross_error_code": cross_attempt.get("error_code"),
                }
            return res

        shared_agent.executor.execute = synced_execute

        def run_alpha():
            with Session(eng_alpha) as session_a:
                req = AgentRequest(
                    request_id="conc-alpha",
                    query="Summarize my recent focus hours",
                    user_id="usr_alpha_01",
                )
                resp = shared_agent.run(req, db=session_a, allow_demo_mode=False)
                return resp, id(session_a)

        def run_beta_demo():
            with Session(eng_beta) as session_b:
                req = AgentRequest(
                    request_id="conc-beta-demo",
                    query="Summarize recent telemetry",
                    user_id="synthetic_0001",
                )
                resp = shared_agent.run(req, db=session_b, allow_demo_mode=True)
                return resp, id(session_b)

        with ThreadPoolExecutor(max_workers=2) as pool:
            fut_a = pool.submit(run_alpha)
            fut_b = pool.submit(run_beta_demo)
            resp_a, expected_db_a = fut_a.result()
            resp_b, expected_db_b = fut_b.result()

        assert resp_a.status == ExecutionStatus.COMPLETED
        assert resp_b.status == ExecutionStatus.COMPLETED
        assert any("usr_alpha_01" in f and "Avg Focus: 2.0h" in f for f in resp_a.findings)
        assert any("synthetic_0001" in f for f in resp_b.findings)
        assert "2.0h" not in resp_b.summary

        assert observed_contexts["usr_alpha_01"] == {
            "agent_db_id": expected_db_a,
            "tool_db_id": expected_db_a,
            "agent_demo": False,
            "tool_demo": False,
            "tool_user": "usr_alpha_01",
            "cross_error_code": "UNAUTHORIZED_CROSS_USER",
        }
        assert observed_contexts["synthetic_0001"] == {
            "agent_db_id": expected_db_b,
            "tool_db_id": expected_db_b,
            "agent_demo": True,
            "tool_demo": True,
            "tool_user": "synthetic_0001",
            "cross_error_code": "UNAUTHORIZED_CROSS_USER",
        }
    finally:
        reset_engine()
        eng_alpha.dispose()
        eng_beta.dispose()


def test_concurrent_http_agent_requests_retain_distinct_identities_and_telemetry(tmp_path):
    # Use file-backed SQLite so concurrent HTTP TestClient requests execute safely in parallel threads
    db_file = tmp_path / "concurrent_http_agent.db"
    http_engine = create_app_engine(f"sqlite:///{db_file.as_posix()}")
    set_engine(http_engine)
    Base.metadata.create_all(http_engine)

    with Session(http_engine) as s:
        s.add_all(
            [
                User(
                    id="usr_0001",
                    username="digit_user_0001",
                    display_name="Digit Real 1",
                    email="digit01@example.com",
                    hashed_password=hash_password("DigitPass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
                User(
                    id="usr_0002",
                    username="digit_user_0002",
                    display_name="Digit Real 2",
                    email="digit02@example.com",
                    hashed_password=hash_password("DigitPass456!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
            ]
        )
        s.commit()
        _seed_db_telemetry(s, "usr_0001", _build_user_telemetry_df("usr_0001", n_days=10, focus_hours=1.8))
        _seed_db_telemetry(s, "usr_0002", _build_user_telemetry_df("usr_0002", n_days=10, focus_hours=6.4))

    ToolExecutionContext.get_instance()

    t1 = client.post("/api/v1/auth/login", json={"email_or_username": "digit01@example.com", "password": "DigitPass123!"}).json()["token"]
    t2 = client.post("/api/v1/auth/login", json={"email_or_username": "digit02@example.com", "password": "DigitPass456!"}).json()["token"]

    barrier = threading.Barrier(2, timeout=10)
    shared_agent = agent_service.get_agent()
    orig_exec = shared_agent.executor.execute

    def synced_http_execute(proposal, authorized_user=None, db=None, allow_demo_mode=None):
        barrier.wait()
        return orig_exec(proposal, authorized_user=authorized_user, db=db, allow_demo_mode=allow_demo_mode)

    try:
        with patch.object(shared_agent.executor, "execute", side_effect=synced_http_execute):
            with ThreadPoolExecutor(max_workers=2) as pool:
                f1 = pool.submit(
                    client.post,
                    "/api/v1/agent/run",
                    headers={"Authorization": f"Bearer {t1}"},
                    json={"goal": "Summarize my recent focus hours"},
                )
                f2 = pool.submit(
                    client.post,
                    "/api/v1/agent/run",
                    headers={"Authorization": f"Bearer {t2}"},
                    json={"goal": "Summarize my recent focus hours"},
                )
                r1 = f1.result()
                r2 = f2.result()

        assert r1.status_code == 200
        assert r2.status_code == 200
        d1, d2 = r1.json(), r2.json()
        assert d1["user_id"] == "usr_0001"
        assert d2["user_id"] == "usr_0002"
        assert any("usr_0001" in f and "Avg Focus: 1.8h" in f for f in d1["findings"])
        assert any("usr_0002" in f and "Avg Focus: 6.4h" in f for f in d2["findings"])
    finally:
        reset_engine()
        http_engine.dispose()


def test_agent_and_tool_scope_reset_after_exceptions(isolated_m2_env):
    from app.agent import policies
    from app.agent.agent import _AGENT_RUN_SCOPE
    from app.agent.tools import _EXECUTION_SCOPE

    baseline_agent_scope = _AGENT_RUN_SCOPE.get()
    baseline_tool_scope = _EXECUTION_SCOPE.get()
    assert baseline_agent_scope.db is None and baseline_agent_scope.allow_demo_mode is None
    assert baseline_tool_scope.db is None and baseline_tool_scope.authorized_user is None

    # 1. Exception inside a tool call resets _EXECUTION_SCOPE cleanly
    def failing_tool(**kwargs):
        raise RuntimeError("Boom inside tool")

    executor = ToolExecutor(registry={"failing_tool": failing_tool})
    policies.ALLOWED_TOOLS.add("failing_tool")
    try:
        with Session(isolated_m2_env) as db:
            res = executor.execute(
                ToolCallProposal(
                    tool_name="failing_tool",
                    arguments={"user_id": "synthetic_0001"},
                    reason="Exception cleanup test",
                    expected_output="Error",
                ),
                authorized_user="synthetic_0001",
                db=db,
                allow_demo_mode=True,
            )
            assert res.status == ToolExecutionStatus.ERROR
            after_tool_scope = _EXECUTION_SCOPE.get()
            assert after_tool_scope.authorized_user is None
            assert after_tool_scope.db is None
            assert after_tool_scope.allow_demo_mode is None
    finally:
        policies.ALLOWED_TOOLS.discard("failing_tool")

    # 2. Unhandled exception inside LangGraph graph.invoke resets _AGENT_RUN_SCOPE cleanly
    agent = CognitiveTwinAgent(provider=MockLLMProvider())
    with Session(isolated_m2_env) as db:
        with patch.object(agent.graph, "invoke", side_effect=RuntimeError("Graph invocation failure")):
            with pytest.raises(RuntimeError, match="Graph invocation failure"):
                agent.run(
                    AgentRequest(request_id="err-1", query="Summarize", user_id="synthetic_0001"),
                    db=db,
                    allow_demo_mode=True,
                )

        after_agent_scope = _AGENT_RUN_SCOPE.get()
        assert after_agent_scope.db is None
        assert after_agent_scope.allow_demo_mode is None

        # 3. Subsequent execution with allow_demo_mode=False does NOT inherit leaked demo permission
        rejected = agent.run(
            AgentRequest(request_id="after-err-2", query="Summarize", user_id="synthetic_0001"),
            db=db,
            allow_demo_mode=False,
        )
        assert rejected.status == ExecutionStatus.REJECTED
