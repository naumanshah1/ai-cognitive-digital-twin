"""Regression tests for Milestone 2.3.2: Core Analytics Runtime Reliability."""

from datetime import date, timedelta
import json
from unittest.mock import patch

from fastapi.testclient import TestClient
import numpy as np
import pandas as pd
import pytest
from sqlalchemy.orm import Session

from app.agent.agent import CognitiveTwinAgent
from app.agent.providers import MockLLMProvider
from app.agent.tools import (
    ToolExecutionContext,
    _extract_user_forecasting_sequence,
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
from app.api.schemas.telemetry import TelemetryRecordInput
from app.core.config import get_settings
from app.core.security import hash_password
from app.data_pipeline.schema import COLUMN_RANGES
from app.db.base import Base
from app.db.models.user import User
from app.db.session import create_app_engine, reset_engine, set_engine
from app.main import app
from app.ml.simulation import SimulationScenario, SimulationTaskType, WhatIfSimulator
from app.ml.temporal import ProductivityLSTM, TemporalPreprocessor
from app.services.agent_service import agent_service
from app.services.telemetry_service import TelemetryService

client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def isolated_analytics_env(monkeypatch):
    """Configure isolated DB, rate limiters, and registered real users per test."""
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

    with Session(engine) as session:
        session.add_all(
            [
                User(
                    id="usr_m232_a",
                    username="m232_alpha",
                    display_name="M232 Alpha",
                    email="m232.alpha@example.com",
                    hashed_password=hash_password("AlphaPass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
                User(
                    id="usr_m232_b",
                    username="m232_beta",
                    display_name="M232 Beta",
                    email="m232.beta@example.com",
                    hashed_password=hash_password("BetaPass123!"),
                    role="user",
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


def _login(email: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email_or_username": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["token"]


def _seed_days(
    session: Session,
    user_id: str,
    days: list[str],
    *,
    sleep_hours: float = 7.5,
    sleep_quality: int | None = 4,
    focus_hours: float = 5.0,
    work_session_hours: float = 7.0,
    inactivity_hours: float = 1.0,
    tasks_planned: int = 6,
    tasks_completed: int = 5,
    interruption_count: int = 2,
    mood_score: int | None = 4,
    perceived_stress: int | None = 2,
    productivity_score: float = 80.0,
) -> None:
    payloads = [
        TelemetryRecordInput(
            event_id=f"m232-{user_id}-{d}",
            observed_at=f"{d}T18:00:00Z",
            record_date=d,
            sleep_hours=sleep_hours,
            sleep_quality=sleep_quality,
            focus_duration_hours=focus_hours,
            screen_time_hours=7.0,
            tasks_planned=tasks_planned,
            tasks_completed=tasks_completed,
            task_difficulty_avg=3.0,
            work_session_duration_hours=work_session_hours,
            inactivity_duration_hours=inactivity_hours,
            interruption_count=interruption_count,
            mood_score=mood_score,
            perceived_stress=perceived_stress,
            productivity_score=productivity_score,
        )
        for d in days
    ]
    TelemetryService.ingest_batch(session, user_id, payloads)


# ---------------------------------------------------------------------------
# 1. Recommendation Serialization Reliability
# ---------------------------------------------------------------------------


def test_recommendations_serialize_non_empty_insufficient_and_healthy(isolated_analytics_env):
    engine = isolated_analytics_env

    # A. Insufficient data (<4 days) serializes REC-DAT-001 cleanly using observed_evidence
    with Session(engine) as session:
        _seed_days(session, "usr_m232_a", ["2026-05-01", "2026-05-02"])
        with tool_execution_scope(authorized_user="usr_m232_a", db=session, allow_demo_mode=False):
            short_rec = generate_recommendations("usr_m232_a")
            assert short_rec["data_source"] == "real_user_telemetry"
            assert short_rec["evaluation_date"] == "2026-05-02"
            assert short_rec["insufficient_data"] is True
            assert short_rec["error_code"] == "INSUFFICIENT_DATA"
            assert isinstance(short_rec["error"], str) and short_rec["error"]
            assert short_rec["total_recommendations"] == 1
            item = short_rec["recommendations"][0]
            assert item["id"] == "REC-DAT-001"
            assert item["evidence"] == {"recorded_days": 2, "required_days": 4, "window_days": 7}
            json.dumps(short_rec, allow_nan=False)

    # B. Triggered real-user behavioral recommendations (high interruptions, low sleep, high stress)
    days_10 = [(date(2026, 5, 1) + timedelta(days=i)).isoformat() for i in range(10)]
    with Session(engine) as session:
        _seed_days(
            session,
            "usr_m232_b",
            days_10,
            sleep_hours=5.0,
            focus_hours=1.5,
            tasks_planned=8,
            tasks_completed=2,
            interruption_count=9,
            perceived_stress=4,
            productivity_score=48.0,
        )
        with tool_execution_scope(authorized_user="usr_m232_b", db=session, allow_demo_mode=False):
            rec_res = generate_recommendations("usr_m232_b")
            assert rec_res.get("error") is None
            assert rec_res["data_source"] == "real_user_telemetry"
            assert rec_res["evaluation_date"] == days_10[-1]
            assert rec_res["total_recommendations"] >= 1
            for rec in rec_res["recommendations"]:
                assert isinstance(rec["evidence"], dict)
                assert len(rec["evidence"]) >= 1
                assert rec["proposed_action"]
                assert rec["limitations"]
            json.dumps(rec_res, allow_nan=False)

    # End-to-end API /agent/run succeeds for triggered recommendations
    token_b = _login("m232.beta@example.com", "BetaPass123!")
    api_rec = client.post(
        "/api/v1/agent/run",
        json={"goal": "Generate personalized recommendations for me"},
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert api_rec.status_code == 200, api_rec.text
    assert api_rec.json()["status"] == "COMPLETED"
    assert len(api_rec.json()["recommendations"]) >= 1

    # C. Healthy user with zero triggered rules still succeeds cleanly with total_recommendations == 0
    with Session(engine) as session:
        # Clear A's short records via new dates? Seed 8 healthy days in June for new evaluation window
        june_days = [(date(2026, 6, 1) + timedelta(days=i)).isoformat() for i in range(8)]
        _seed_days(
            session,
            "usr_m232_a",
            june_days,
            sleep_hours=8.0,
            focus_hours=5.0,
            work_session_hours=6.5,
            tasks_planned=5,
            tasks_completed=5,
            interruption_count=1,
            perceived_stress=2,
            productivity_score=88.0,
        )
        with tool_execution_scope(authorized_user="usr_m232_a", db=session, allow_demo_mode=False):
            healthy_rec = generate_recommendations("usr_m232_a")
            assert healthy_rec.get("error") is None
            assert healthy_rec["total_recommendations"] == 0
            assert healthy_rec["recommendations"] == []
            assert healthy_rec["data_source"] == "real_user_telemetry"


# ---------------------------------------------------------------------------
# 2. NaN Elimination & Null/Zero Preservation in get_behavioral_summary
# ---------------------------------------------------------------------------


def test_behavioral_summary_handles_nulls_zeros_and_strict_json(isolated_analytics_env):
    engine = isolated_analytics_env

    # A. All-null ratings + zero-task days + legitimate zeros in focus/interruptions
    with Session(engine) as session:
        _seed_days(
            session,
            "usr_m232_a",
            ["2026-07-01", "2026-07-02", "2026-07-03"],
            sleep_quality=None,
            mood_score=None,
            perceived_stress=None,
            focus_hours=0.0,
            work_session_hours=0.0,
            inactivity_hours=0.0,
            tasks_planned=0,
            tasks_completed=0,
            interruption_count=0,
            productivity_score=50.0,
        )
        with tool_execution_scope(authorized_user="usr_m232_a", db=session, allow_demo_mode=False):
            summary_nulls = get_behavioral_summary("usr_m232_a", days=7)
            avgs = summary_nulls["averages"]
            assert avgs["perceived_stress"] is None
            assert avgs["mood_score"] is None
            assert avgs["task_completion_rate"] is None
            assert avgs["focus_duration_hours"] == 0.0
            assert avgs["interruption_count"] == 0.0
            assert avgs["work_session_duration_hours"] == 0.0
            assert avgs["actual_productivity_score"] == 50.0
            serialized = json.dumps(summary_nulls, allow_nan=False)
            assert "NaN" not in serialized and "Infinity" not in serialized

    # B. Partially populated ratings + mixed zero/completed tasks
    with Session(engine) as session:
        TelemetryService.ingest_batch(
            session,
            "usr_m232_b",
            [
                TelemetryRecordInput(
                    event_id="p-1",
                    observed_at="2026-07-01T18:00:00Z",
                    record_date="2026-07-01",
                    sleep_hours=7.0,
                    sleep_quality=None,
                    focus_duration_hours=4.0,
                    screen_time_hours=6.0,
                    tasks_planned=4,
                    tasks_completed=0,
                    task_difficulty_avg=3.0,
                    work_session_duration_hours=6.0,
                    inactivity_duration_hours=1.0,
                    interruption_count=0,
                    mood_score=3,
                    perceived_stress=None,
                    productivity_score=60.0,
                ),
                TelemetryRecordInput(
                    event_id="p-2",
                    observed_at="2026-07-02T18:00:00Z",
                    record_date="2026-07-02",
                    sleep_hours=8.0,
                    sleep_quality=5,
                    focus_duration_hours=6.0,
                    screen_time_hours=7.0,
                    tasks_planned=4,
                    tasks_completed=4,
                    task_difficulty_avg=3.0,
                    work_session_duration_hours=7.0,
                    inactivity_duration_hours=1.0,
                    interruption_count=2,
                    mood_score=5,
                    perceived_stress=2,
                    productivity_score=80.0,
                ),
            ],
        )
        with tool_execution_scope(authorized_user="usr_m232_b", db=session, allow_demo_mode=False):
            summary_partial = get_behavioral_summary("usr_m232_b", days=7)
            avgs_p = summary_partial["averages"]
            assert avgs_p["mood_score"] == pytest.approx(4.0, abs=1e-6)
            assert avgs_p["perceived_stress"] == pytest.approx(2.0, abs=1e-6)
            assert avgs_p["task_completion_rate"] == pytest.approx(0.5, abs=1e-6)
            assert avgs_p["interruption_count"] == pytest.approx(1.0, abs=1e-6)
            json.dumps(summary_partial, allow_nan=False)

    # C. API endpoint JSON compliance with all-null rating user
    token_a = _login("m232.alpha@example.com", "AlphaPass123!")
    api_sum = client.post(
        "/api/v1/agent/run",
        json={"goal": "Summarize my behavioral averages"},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert api_sum.status_code == 200
    json.dumps(api_sum.json(), allow_nan=False)


# ---------------------------------------------------------------------------
# 3. Latest-Anchored Forecasting Sequence Selection
# ---------------------------------------------------------------------------


def test_forecasting_sequence_anchors_strictly_to_latest_and_rejects_gaps(isolated_analytics_env):
    engine = isolated_analytics_env
    ctx = ToolExecutionContext.get_instance()

    # A. Older contiguous week (Jan 1..7) + recent gapped observations (May 1..3) -> MUST fail cleanly
    with Session(engine) as session:
        jan_days = [f"2026-01-0{i}" for i in range(1, 8)]
        may_days = ["2026-05-01", "2026-05-02", "2026-05-03"]
        # Seed out of chronological order (May before Jan) to verify chronological sorting
        _seed_days(session, "usr_m232_a", may_days + jan_days)

        with tool_execution_scope(authorized_user="usr_m232_a", db=session, allow_demo_mode=False):
            fc_stale = predict_productivity("usr_m232_a", task_type="forecasting")
            assert fc_stale["insufficient_data"] is True
            assert fc_stale["error_code"] == "INSUFFICIENT_DATA"
            assert fc_stale["latest_record_date"] == "2026-05-03"
            assert "gap" in fc_stale["error"].lower()

            sim_stale = run_what_if_simulation(
                "usr_m232_a", {"focus_duration_hours": 0.5}, task_type="forecasting"
            )
            assert sim_stale["insufficient_data"] is True
            assert sim_stale["latest_record_date"] == "2026-05-03"

    # B. Gap INSIDE the latest 7 observations (e.g., May 4..7, May 9..11; May 8 missing -> 7 latest have gap)
    with Session(engine) as session:
        _seed_days(
            session,
            "usr_m232_a",
            ["2026-05-04", "2026-05-05", "2026-05-06", "2026-05-07", "2026-05-09", "2026-05-10", "2026-05-11"],
        )
        with tool_execution_scope(authorized_user="usr_m232_a", db=session, allow_demo_mode=False):
            fc_gap = predict_productivity("usr_m232_a", task_type="forecasting")
            assert fc_gap["insufficient_data"] is True
            assert fc_gap["latest_record_date"] == "2026-05-11"
            assert "gap" in fc_gap["error"].lower()

    # C. Add May 08 -> latest 7 days (May 5..11) are now contiguous -> forecasting succeeds at May 11!
    with Session(engine) as session:
        _seed_days(session, "usr_m232_a", ["2026-05-08"])
        with tool_execution_scope(authorized_user="usr_m232_a", db=session, allow_demo_mode=False):
            fc_ok = predict_productivity("usr_m232_a", task_type="forecasting")
            assert fc_ok.get("error") is None
            assert fc_ok["origin_date"] == "2026-05-11"

    # D. Fewer than 7 observations on User B (who exists concurrently in same DB!)
    with Session(engine) as session:
        _seed_days(session, "usr_m232_b", ["2026-06-05", "2026-06-03", "2026-06-04"])
        with tool_execution_scope(authorized_user="usr_m232_b", db=session, allow_demo_mode=False):
            fc_short_b = predict_productivity("usr_m232_b", task_type="forecasting")
            assert fc_short_b["insufficient_data"] is True
            assert fc_short_b["latest_record_date"] == "2026-06-05"

    # E. Direct _extract_user_forecasting_sequence rejects multi-user DataFrames
    multi_user_df = pd.DataFrame(
        [
            {"user_id": "usr_m232_a", "record_date": f"2026-05-0{i}", **{c: 1.0 for c in ctx.seq_features if c != "record_date"}}
            for i in range(1, 5)
        ]
        + [
            {"user_id": "usr_m232_b", "record_date": f"2026-05-0{i}", **{c: 1.0 for c in ctx.seq_features if c != "record_date"}}
            for i in range(5, 9)
        ]
    )
    seq, _, err = _extract_user_forecasting_sequence(multi_user_df, ctx.seq_features, lookback=7)
    assert seq is None and "Cross-user" in (err or "")


# ---------------------------------------------------------------------------
# 4. Coupled Feature Recalculation in Forecasting Simulation
# ---------------------------------------------------------------------------


def test_forecasting_simulation_updates_coupled_ratios_in_sequence_and_model():
    feat_names = [
        "sleep_hours", "sleep_quality", "focus_duration_hours", "screen_time_hours",
        "tasks_planned", "tasks_completed", "task_difficulty_avg",
        "work_session_duration_hours", "inactivity_duration_hours", "interruption_count",
        "mood_score", "perceived_stress", "task_completion_rate",
        "work_session_utilization", "inactivity_ratio", "day_of_week", "is_weekend",
        "rolling_focus_std_7d", "work_session_frequency_7d", "productivity_score",
    ]
    sample_rows = []
    for _ in range(20):
        row = {f: float(COLUMN_RANGES.get(f, {"min": 1.0, "max": 5.0})["min"]) for f in feat_names}
        row.update(
            {
                "work_session_duration_hours": 8.0,
                "focus_duration_hours": 4.0,
                "inactivity_duration_hours": 2.0,
                "tasks_planned": 10.0,
                "tasks_completed": 5.0,
                "work_session_utilization": 0.5,
                "task_completion_rate": 0.5,
                "inactivity_ratio": 0.25,
                "productivity_score": 70.0,
            }
        )
        sample_rows.append(row)

    df = pd.DataFrame(sample_rows)
    t_prep = TemporalPreprocessor(scale_target=True).fit(df, feature_names=feat_names, target_col="productivity_score")
    lstm = ProductivityLSTM(input_dim=len(feat_names), hidden_dim=8)
    sim = WhatIfSimulator(forecasting_model=lstm, forecasting_preprocessor=t_prep)

    seq = np.zeros((1, 7, len(feat_names)), dtype=np.float32)
    for i, f in enumerate(feat_names):
        seq[0, :, i] = float(df[f].iloc[0])

    idx_map = {f: i for i, f in enumerate(feat_names)}
    captured_sequences = []
    orig_transform_x = t_prep.transform_X

    def spy_transform_x(arr):
        captured_sequences.append(arr.copy())
        return orig_transform_x(arr)

    scenario = SimulationScenario(
        scenario_id="SIM-COUPLED-FC",
        name="Coupled Feature Update",
        task_type=SimulationTaskType.FUTURE_FORECASTING,
        modifications={
            "focus_duration_hours": 2.0,      # 4.0 -> 6.0 / 8.0 => utilization 0.5 -> 0.75
            "tasks_completed": 3.0,           # 5.0 -> 8.0 / 10.0 => completion_rate 0.5 -> 0.80
            "inactivity_duration_hours": -1.0,  # 2.0 -> 1.0 / 8.0 => inactivity_ratio 0.25 -> 0.125
        },
        is_relative=True,
    )

    with patch.object(t_prep, "transform_X", side_effect=spy_transform_x):
        res = sim.simulate_forecasting(seq, scenario, feature_names=feat_names, origin_date="2026-05-10")

    # Verify reported baseline vs simulated dependent ratios
    assert res.baseline_input["work_session_utilization"] == pytest.approx(0.5, abs=1e-4)
    assert res.simulated_input["work_session_utilization"] == pytest.approx(0.75, abs=1e-4)
    assert res.baseline_input["task_completion_rate"] == pytest.approx(0.5, abs=1e-4)
    assert res.simulated_input["task_completion_rate"] == pytest.approx(0.80, abs=1e-4)
    assert res.baseline_input["inactivity_ratio"] == pytest.approx(0.25, abs=1e-4)
    assert res.simulated_input["inactivity_ratio"] == pytest.approx(0.125, abs=1e-4)

    # Verify the actual sequence tensor fed into TemporalPreprocessor & LSTM updated ONLY index -1 coupled ratios
    assert len(captured_sequences) == 2
    base_seq_in, sim_seq_in = captured_sequences
    assert sim_seq_in[0, -1, idx_map["work_session_utilization"]] == pytest.approx(0.75, abs=1e-4)
    assert sim_seq_in[0, -1, idx_map["task_completion_rate"]] == pytest.approx(0.80, abs=1e-4)
    assert sim_seq_in[0, -1, idx_map["inactivity_ratio"]] == pytest.approx(0.125, abs=1e-4)
    # Earlier timesteps (0..5) remain completely untouched
    np.testing.assert_array_equal(base_seq_in[:, :-1, :], sim_seq_in[:, :-1, :])
