"""Regression tests for daily check-in, personal patterns, and sample-data governance."""

from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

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

client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def isolated_checkin_env(monkeypatch):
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
                    id="usr_checkin_01",
                    username="checkin_user",
                    display_name="Checkin User",
                    email="checkin@example.com",
                    hashed_password=hash_password("CheckinPass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                ),
                User(
                    id="usr_checkin_02",
                    username="other_user",
                    display_name="Other User",
                    email="other@example.com",
                    hashed_password=hash_password("OtherPass123!"),
                    role="user",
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


def _auth_header(
    user_id: str, username: str, role: str = "user", password: str = "CheckinPass123!"
) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": username, "password": password},
    )
    assert res.status_code == 200, res.text
    tok = res.json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def _checkin_body(
    day: date,
    sleep_hours: float = 7.5,
    sleep_quality: int = 4,
    energy_level: int = 8,
    focus_hours: float = 4.5,
    screen_time_hours: float = 6.5,
    tasks_planned: int = 5,
    tasks_completed: int = 4,
    stress_level: int = 3,
    mood_label: str = "Calm",
    breaks_count: int = 3,
    distractions: str | None = "Messages",
    notes: str | None = "Steady morning session",
) -> dict:
    return {
        "record_date": day.isoformat(),
        "sleep_hours": sleep_hours,
        "sleep_quality": sleep_quality,
        "energy_level": energy_level,
        "focus_hours": focus_hours,
        "screen_time_hours": screen_time_hours,
        "tasks_planned": tasks_planned,
        "tasks_completed": tasks_completed,
        "stress_level": stress_level,
        "mood_label": mood_label,
        "breaks_count": breaks_count,
        "distractions": distractions,
        "notes": notes,
    }


def test_empty_user_checkin_status_and_patterns_are_honest():
    headers = _auth_header("usr_checkin_01", "checkin_user")
    today_res = client.get("/api/v1/telemetry/checkin/today", headers=headers)
    assert today_res.status_code == 200
    today_data = today_res.json()
    assert today_data["checked_in"] is False
    assert today_data["entry"] is None
    assert today_data["user_reported_count"] == 0
    assert today_data["synthetic_demo_count"] == 0

    pat_res = client.get("/api/v1/telemetry/patterns", headers=headers)
    assert pat_res.status_code == 200
    pat_data = pat_res.json()
    assert pat_data["has_data"] is False
    assert pat_data["has_sufficient_data"] is False
    assert pat_data["patterns"] == []


def test_daily_checkin_create_duplicate_guard_edit_and_insights_flow():
    headers = _auth_header("usr_checkin_01", "checkin_user")
    target = date.today()

    create_res = client.post(
        "/api/v1/telemetry/checkin",
        json=_checkin_body(target),
        headers=headers,
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["data_source"] == "user_reported"
    assert created["energy_level"] == 8
    assert created["stress_level_10"] == 3
    assert created["mood_label"] == "Calm"
    assert created["breaks_count"] == 3
    assert created["distractions"] == "Messages"
    assert created["notes"] == "Steady morning session"
    assert 0.0 <= created["productivity_score"] <= 100.0

    # Duplicate check-in on same date must return 409 Conflict
    dup_res = client.post(
        "/api/v1/telemetry/checkin",
        json=_checkin_body(target, focus_hours=5.0),
        headers=headers,
    )
    assert dup_res.status_code == 409

    # Today status reflects created entry
    status_res = client.get(
        f"/api/v1/telemetry/checkin/today?target_date={target.isoformat()}",
        headers=headers,
    )
    assert status_res.status_code == 200
    assert status_res.json()["checked_in"] is True
    assert status_res.json()["entry"]["mood_label"] == "Calm"
    assert status_res.json()["user_reported_count"] == 1

    # Edit today's check-in
    edit_res = client.put(
        f"/api/v1/telemetry/checkin/{target.isoformat()}",
        json=_checkin_body(
            target,
            focus_hours=5.5,
            energy_level=9,
            mood_label="Energized",
            tasks_completed=5,
            notes="Updated after evening wrap-up",
        ),
        headers=headers,
    )
    assert edit_res.status_code == 200
    edited = edit_res.json()
    assert edited["focus_duration_hours"] == 5.5
    assert edited["energy_level"] == 9
    assert edited["mood_label"] == "Energized"
    assert edited["notes"] == "Updated after evening wrap-up"
    assert edited["data_source"] == "user_reported"

    # Editing missing day fails with 404
    missing_edit = client.put(
        f"/api/v1/telemetry/checkin/{(target - timedelta(days=5)).isoformat()}",
        json=_checkin_body(target - timedelta(days=5)),
        headers=headers,
    )
    assert missing_edit.status_code == 404

    # Insights reflect user-reported provenance immediately
    ins_res = client.get("/api/v1/telemetry/insights?days=7", headers=headers)
    assert ins_res.status_code == 200
    ins = ins_res.json()
    assert ins["has_data"] is True
    assert ins["data_source"] == "real_user_telemetry"
    assert ins["user_reported_count"] == 1
    assert ins["synthetic_demo_count"] == 0


def test_daily_checkin_validation_and_insufficient_patterns_guard():
    headers = _auth_header("usr_checkin_01", "checkin_user")
    bad = _checkin_body(date(2026, 6, 1), tasks_planned=3, tasks_completed=5)
    bad_res = client.post("/api/v1/telemetry/checkin", json=bad, headers=headers)
    assert bad_res.status_code == 422

    # Log 3 days -> still insufficient for pattern generation (< 5)
    for offset in range(3):
        r = client.post(
            "/api/v1/telemetry/checkin",
            json=_checkin_body(date(2026, 6, 1) + timedelta(days=offset)),
            headers=headers,
        )
        assert r.status_code == 201

    pat_res = client.get("/api/v1/telemetry/patterns", headers=headers)
    assert pat_res.status_code == 200
    pat = pat_res.json()
    assert pat["has_data"] is True
    assert pat["has_sufficient_data"] is False
    assert pat["records_analyzed"] == 3
    assert pat["patterns"] == []


def test_personal_patterns_plain_language_and_sample_data_isolation():
    headers = _auth_header("usr_checkin_01", "checkin_user")
    start = date(2026, 5, 1)

    # Seed 8 synthetic demo days via raw ingest with explicit synthetic_demo source
    synth_records = []
    for i in range(8):
        d = start + timedelta(days=i)
        synth_records.append(
            {
                "event_id": f"synth_demo_test_{i:02d}",
                "observed_at": f"{d.isoformat()}T18:00:00Z",
                "record_date": d.isoformat(),
                "sleep_hours": 6.2 if i % 2 == 0 else 7.9,
                "sleep_quality": 3 if i % 2 == 0 else 5,
                "focus_duration_hours": 3.0 if i % 2 == 0 else 5.4,
                "screen_time_hours": 9.0 if i % 2 == 0 else 5.5,
                "tasks_planned": 6,
                "tasks_completed": 3 if i % 2 == 0 else 5,
                "task_difficulty_avg": 3.0,
                "work_session_duration_hours": 6.5,
                "inactivity_duration_hours": 0.75,
                "interruption_count": 5 if i % 2 == 0 else 2,
                "mood_score": 3 if i % 2 == 0 else 5,
                "perceived_stress": 4 if i % 2 == 0 else 2,
                "productivity_score": 58.0 if i % 2 == 0 else 86.0,
                "data_source": "synthetic_demo",
                "energy_level": 4 if i % 2 == 0 else 8,
                "stress_level_10": 7 if i % 2 == 0 else 3,
                "mood_label": "Tired" if i % 2 == 0 else "Focused",
                "breaks_count": 1 if i % 2 == 0 else 3,
            }
        )
    batch_res = client.post("/api/v1/telemetry/batch", json={"records": synth_records}, headers=headers)
    assert batch_res.status_code == 201
    assert batch_res.json()["ingested_count"] == 8

    # Add 2 real user-reported check-ins on later dates
    for extra in range(2):
        d = start + timedelta(days=10 + extra)
        res = client.post(
            "/api/v1/telemetry/checkin",
            json=_checkin_body(d, focus_hours=5.0, sleep_hours=7.6),
            headers=headers,
        )
        assert res.status_code == 201

    # Combined view shows mixed provenance and plain-language patterns
    all_pat = client.get("/api/v1/telemetry/patterns?source_filter=all", headers=headers).json()
    assert all_pat["has_sufficient_data"] is True
    assert all_pat["data_source"] == "mixed"
    assert all_pat["user_reported_count"] == 2
    assert all_pat["synthetic_demo_count"] == 8
    assert len(all_pat["patterns"]) >= 3
    joined_text = " ".join(p["title"] + " " + p["summary"] + " " + p["detail"] for p in all_pat["patterns"]).lower()
    for jargon in ["mann-whitney", "psi", "rmse", "benjamini", "clustering"]:
        assert jargon not in joined_text

    # User-only filter excludes sample rows cleanly
    live_list = client.get("/api/v1/telemetry?source_filter=user_reported", headers=headers).json()
    assert live_list["total"] == 2
    assert all(item["data_source"] == "user_reported" for item in live_list["items"])

    live_ins = client.get("/api/v1/telemetry/insights?source_filter=user_reported", headers=headers).json()
    assert live_ins["data_source"] == "real_user_telemetry"
    assert live_ins["total_available_records"] == 2

    # Deleting sample data preserves all user-reported check-ins
    del_res = client.delete("/api/v1/telemetry/sample-data", headers=headers)
    assert del_res.status_code == 200
    del_data = del_res.json()
    assert del_data["deleted_count"] == 8
    assert del_data["remaining_user_reported_count"] == 2

    after_list = client.get("/api/v1/telemetry", headers=headers).json()
    assert after_list["total"] == 2
    assert all(item["data_source"] == "user_reported" for item in after_list["items"])

    after_status = client.get("/api/v1/telemetry/checkin/today", headers=headers).json()
    assert after_status["user_reported_count"] == 2
    assert after_status["synthetic_demo_count"] == 0


def test_new_registered_user_starts_with_zero_synthetic_records():
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "fresh_user@example.com",
            "username": "fresh_genuine",
            "password": "FreshUserPass123!",
            "display_name": "Fresh Genuine",
        },
    )
    assert reg.status_code == 201, reg.text
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    status = client.get("/api/v1/telemetry/checkin/today", headers=headers).json()
    assert status["checked_in"] is False
    assert status["user_reported_count"] == 0
    assert status["synthetic_demo_count"] == 0
    assert status["has_sample_data"] is False

    list_res = client.get("/api/v1/telemetry", headers=headers).json()
    assert list_res["total"] == 0
    assert list_res["items"] == []

    ins_res = client.get("/api/v1/telemetry/insights", headers=headers).json()
    assert ins_res["has_data"] is False
    assert ins_res["total_available_records"] == 0

    pat_res = client.get("/api/v1/telemetry/patterns", headers=headers).json()
    assert pat_res["has_data"] is False
    assert pat_res["has_sufficient_data"] is False

    base_res = client.get("/api/v1/telemetry/simulation/baseline", headers=headers).json()
    assert base_res["has_data"] is False

    twin_res = client.post(
        "/api/v1/twin/ask",
        json={"question": "How has my focus been this week?"},
        headers=headers,
    )
    assert twin_res.status_code == 200, twin_res.text
    twin_body = twin_res.json()
    assert twin_body["response_mode"] == "insufficient_data"
    assert "Start with your first daily check-in" in twin_body["answer"]


def test_daily_checkin_optional_fields_skipped_without_fabrication_and_updated():
    headers = _auth_header("usr_checkin_01", "checkin_user")
    day = date(2026, 6, 1)

    res = client.post(
        "/api/v1/telemetry/checkin",
        json={
            "record_date": day.isoformat(),
            "sleep_hours": 7.0,
            "focus_hours": 4.0,
            "screen_time_hours": 6.0,
            "tasks_planned": 4,
            "tasks_completed": 3,
            "sleep_quality": None,
            "energy_level": None,
            "stress_level": None,
            "mood_label": None,
            "breaks_count": None,
            "distractions": None,
            "notes": "Skipped optional fields intentionally",
        },
        headers=headers,
    )
    assert res.status_code == 201, res.text
    created = res.json()
    assert created["data_source"] == "user_reported"
    assert created["sleep_quality"] is None
    assert created["energy_level"] is None
    assert created["stress_level_10"] is None
    assert created["mood_label"] is None
    assert created["mood_score"] is None
    assert created["perceived_stress"] is None
    assert created["breaks_count"] is None
    assert created["productivity_score"] > 0

    # Updating another field on the same date preserves None optionals and prevents duplicates
    upd = client.put(
        f"/api/v1/telemetry/checkin/{day.isoformat()}",
        json={
            "record_date": day.isoformat(),
            "sleep_hours": 8.0,
            "focus_hours": 5.0,
            "screen_time_hours": 5.5,
            "tasks_planned": 4,
            "tasks_completed": 4,
            "sleep_quality": None,
            "energy_level": None,
            "stress_level": None,
            "mood_label": None,
            "breaks_count": None,
            "notes": "Updated core hours while keeping optionals skipped",
        },
        headers=headers,
    )
    assert upd.status_code == 200, upd.text
    updated = upd.json()
    assert updated["sleep_hours"] == 8.0
    assert updated["sleep_quality"] is None
    assert updated["energy_level"] is None
    assert updated["mood_label"] is None

    # Confirm insights works cleanly when optional columns are null and no duplicate row exists
    all_rows = client.get("/api/v1/telemetry", headers=headers).json()
    assert all_rows["total"] == 1
    ins = client.get("/api/v1/telemetry/insights", headers=headers).json()
    assert ins["has_data"] is True
    assert ins["total_available_records"] == 1
