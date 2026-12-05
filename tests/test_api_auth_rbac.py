"""Unit and integration tests for authentication, JWT lifecycle, RBAC, and admin endpoints."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.agent.agent import CognitiveTwinAgent
from app.agent.providers import MockLLMProvider
from app.api.dependencies import (
    login_rate_limiter,
    password_change_rate_limiter,
    rate_limiter,
    register_rate_limiter,
)
from app.core.config import get_settings
from app.core.security import get_password_hash
from app.db.base import Base
from app.db.models.user import User
from app.db.session import create_app_engine, get_db, reset_engine, set_engine
from app.main import app
from app.services.agent_service import agent_service

client = TestClient(app)


@pytest.fixture(autouse=True)
def setup_isolated_db():
    engine = create_app_engine("sqlite:///:memory:")
    set_engine(engine)
    Base.metadata.create_all(engine)
    rate_limiter.history.clear()
    login_rate_limiter.history.clear()
    register_rate_limiter.history.clear()
    password_change_rate_limiter.history.clear()
    rate_limiter.limit = get_settings().api_rate_limit_per_minute

    # Seed an admin user and a regular user
    with Session(engine) as session:
        admin_user = User(
            id="admin_01",
            username="admin_corp",
            display_name="Corporate Admin",
            email="admin@cognitivetwin.ai",
            hashed_password=get_password_hash("AdminPass123!"),
            role="admin",
            is_active=True,
        )
        reg_user = User(
            id="user_reg_01",
            username="jane_doe",
            display_name="Jane Doe",
            email="jane@example.com",
            hashed_password=get_password_hash("SecretPass123!"),
            role="user",
            is_active=True,
        )
        session.add(admin_user)
        session.add(reg_user)
        session.commit()

    mock_provider = MockLLMProvider()
    agent_service._agent = CognitiveTwinAgent(provider=mock_provider)
    yield
    agent_service._agent = None
    rate_limiter.limit = get_settings().api_rate_limit_per_minute
    rate_limiter.history.clear()
    reset_engine()


def test_user_registration_success():
    payload = {
        "email": "newuser@example.com",
        "username": "new_user_1",
        "display_name": "New User",
        "password": "Password123!",
    }
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert "token" in data
    assert data["token_type"] == "Bearer"
    assert data["user"]["email"] == "newuser@example.com"
    assert data["user"]["username"] == "new_user_1"
    assert data["user"]["role"] == "user"


def test_user_registration_duplicate_email_fails():
    payload = {
        "email": "jane@example.com",
        "username": "jane_duplicate",
        "display_name": "Jane Another",
        "password": "Password123!",
    }
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 409
    assert "already exists" in response.json()["message"]


def test_user_registration_duplicate_username_fails():
    payload = {
        "email": "other@example.com",
        "username": "jane_doe",
        "display_name": "Other Jane",
        "password": "Password123!",
    }
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 409
    assert "already taken" in response.json()["message"]


def test_user_registration_short_password_fails():
    payload = {
        "email": "short@example.com",
        "username": "short_pass",
        "display_name": "Short Pass",
        "password": "short",
    }
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 422


def test_user_login_success():
    payload = {
        "email_or_username": "jane@example.com",
        "password": "SecretPass123!",
    }
    response = client.post("/api/v1/auth/login", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "token" in data
    assert data["user"]["role"] == "user"
    assert data["user"]["username"] == "jane_doe"


def test_user_login_with_username_success():
    payload = {
        "email_or_username": "jane_doe",
        "password": "SecretPass123!",
    }
    response = client.post("/api/v1/auth/login", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["user"]["email"] == "jane@example.com"


def test_user_login_wrong_password_fails():
    payload = {
        "email_or_username": "jane@example.com",
        "password": "WrongPassword!",
    }
    response = client.post("/api/v1/auth/login", json=payload)
    assert response.status_code == 401
    assert "Invalid email or password" in response.json()["message"]


def test_user_login_nonexistent_user_fails():
    payload = {
        "email_or_username": "ghost@example.com",
        "password": "SecretPass123!",
    }
    response = client.post("/api/v1/auth/login", json=payload)
    assert response.status_code == 401
    assert "Invalid email or password" in response.json()["message"]


def test_auth_me_endpoint_with_jwt():
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "jane@example.com", "password": "SecretPass123!"},
    )
    token = login_res.json()["token"]

    me_res = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_res.status_code == 200
    user_data = me_res.json()
    assert user_data["username"] == "jane_doe"
    assert user_data["email"] == "jane@example.com"
    assert user_data["role"] == "user"


def test_regular_user_denied_from_admin_endpoints():
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "jane@example.com", "password": "SecretPass123!"},
    )
    user_token = login_res.json()["token"]
    user_headers = {"Authorization": f"Bearer {user_token}"}

    # Overview endpoint
    res_overview = client.get("/api/v1/admin/overview", headers=user_headers)
    assert res_overview.status_code == 403

    # Users list endpoint
    res_users = client.get("/api/v1/admin/users", headers=user_headers)
    assert res_users.status_code == 403

    # Audit endpoint
    res_audit = client.get("/api/v1/admin/audit", headers=user_headers)
    assert res_audit.status_code == 403

    # Diagnostics endpoint
    res_system = client.get("/api/v1/admin/system", headers=user_headers)
    assert res_system.status_code == 403


def test_admin_user_allowed_on_admin_endpoints():
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "admin@cognitivetwin.ai", "password": "AdminPass123!"},
    )
    assert login_res.status_code == 200
    admin_token = login_res.json()["token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # Overview endpoint
    res_overview = client.get("/api/v1/admin/overview", headers=admin_headers)
    assert res_overview.status_code == 200
    overview_data = res_overview.json()
    assert "total_users" in overview_data
    assert overview_data["total_users"] >= 2
    assert "database_status" in overview_data

    # Users list endpoint
    res_users = client.get("/api/v1/admin/users", headers=admin_headers)
    assert res_users.status_code == 200
    users_data = res_users.json()
    assert users_data["total"] >= 2

    # Audit endpoint
    res_audit = client.get("/api/v1/admin/audit", headers=admin_headers)
    assert res_audit.status_code == 200

    # Diagnostics endpoint
    res_system = client.get("/api/v1/admin/system", headers=admin_headers)
    assert res_system.status_code == 200
    assert "database" in res_system.json()

    # Analytics endpoint
    res_analytics = client.get("/api/v1/admin/analytics", headers=admin_headers)
    assert res_analytics.status_code == 200
    analytics_data = res_analytics.json()
    assert "total_executions" in analytics_data
    assert "tool_usage" in analytics_data
    assert "provider_distribution" in analytics_data

    # Security endpoint
    res_security = client.get("/api/v1/admin/security", headers=admin_headers)
    assert res_security.status_code == 200
    security_data = res_security.json()
    assert "security_posture" in security_data
    assert security_data["admin_accounts_count"] >= 1

    # Configuration endpoint
    res_config = client.get("/api/v1/admin/configuration", headers=admin_headers)
    assert res_config.status_code == 200
    config_data = res_config.json()
    assert "database" in config_data
    assert "llm" in config_data


def test_user_change_password_and_validation():
    # Login as registered test user
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "jane@example.com", "password": "SecretPass123!"},
    )
    assert login_res.status_code == 200
    user_token = login_res.json()["token"]
    user_headers = {"Authorization": f"Bearer {user_token}"}

    # Wrong current password fails
    fail_res = client.post(
        "/api/v1/auth/change-password",
        headers=user_headers,
        json={"current_password": "WrongPassword123!", "new_password": "NewSecretPass456!"},
    )
    assert fail_res.status_code == 400

    # Short new password fails validation
    short_res = client.post(
        "/api/v1/auth/change-password",
        headers=user_headers,
        json={"current_password": "SecretPass123!", "new_password": "short"},
    )
    assert short_res.status_code == 422


def test_regular_user_denied_from_all_new_admin_endpoints():
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "jane@example.com", "password": "SecretPass123!"},
    )
    assert login_res.status_code == 200
    user_token = login_res.json()["token"]
    user_headers = {"Authorization": f"Bearer {user_token}"}

    for path in ["/api/v1/admin/analytics", "/api/v1/admin/security", "/api/v1/admin/configuration"]:
        res = client.get(path, headers=user_headers)
        assert res.status_code == 403, f"Expected 403 on {path}, got {res.status_code}"


def test_admin_role_update_and_self_demotion_protection():
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "admin@cognitivetwin.ai", "password": "AdminPass123!"},
    )
    assert login_res.status_code == 200
    admin_token = login_res.json()["token"]
    admin_id = login_res.json()["user"]["id"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # Self-demotion must be rejected with 400
    self_demote = client.post(
        f"/api/v1/admin/users/{admin_id}/role",
        headers=admin_headers,
        json={"role": "user"},
    )
    assert self_demote.status_code == 400
    assert "Cannot demote your own administrator account" in self_demote.json().get("message", "")


def _login_admin_headers() -> dict:
    res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "admin@cognitivetwin.ai", "password": "AdminPass123!"},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['token']}"}


def test_admin_endpoints_reject_unauthenticated_requests():
    for method, path in [
        ("GET", "/api/v1/admin/overview"),
        ("GET", "/api/v1/admin/users"),
        ("GET", "/api/v1/admin/audit"),
        ("GET", "/api/v1/admin/system"),
        ("GET", "/api/v1/admin/analytics"),
        ("GET", "/api/v1/admin/security"),
        ("GET", "/api/v1/admin/configuration"),
        ("POST", "/api/v1/admin/users/user_reg_01/role"),
    ]:
        res = client.request(method, path, json={"role": "admin"} if method == "POST" else None)
        assert res.status_code == 401, f"Expected 401 on {method} {path}, got {res.status_code}"


def test_admin_overview_and_analytics_empty_db_report_truthful_nulls():
    from app.agent.tools import ToolExecutionContext

    original_instance = ToolExecutionContext._instance
    ToolExecutionContext._instance = None
    try:
        headers = _login_admin_headers()

        overview = client.get("/api/v1/admin/overview", headers=headers).json()
        assert overview["total_users"] == 2
        assert overview["active_users"] == 2
        assert overview["inactive_users"] == 0
        assert overview["total_executions"] == 0
        assert overview["success_rate_percent"] is None
        assert overview["ml_models_status"] == "ready"
        assert overview["ml_models_initialized"] is False

        analytics = client.get("/api/v1/admin/analytics", headers=headers).json()
        assert analytics["total_executions"] == 0
        assert analytics["success_rate_percent"] is None
        assert analytics["avg_latency_ms"] is None
        assert analytics["p50_latency_ms"] is None
        assert analytics["p95_latency_ms"] is None
        assert analytics["provider_distribution"] == {}
        assert analytics["tool_usage"] == {}
        assert analytics["execution_timeline"] == []
        assert analytics["benchmark_baseline_productivity"] is None
        assert analytics["benchmark_baseline_focus_hours"] is None
        assert analytics["telemetry_records_count"] == 0
    finally:
        ToolExecutionContext._instance = original_instance


def test_admin_analytics_ms_conversion_tools_telemetry_and_days_filter():
    from datetime import datetime, timedelta, timezone
    from app.db.models.history import AgentExecutionRecord
    from app.db.models.telemetry import BehavioralTelemetryRecord
    from app.db.session import get_engine

    now = datetime.now(timezone.utc)
    old = now - timedelta(days=45)
    engine = get_engine()

    with Session(engine) as session:
        session.add_all(
            [
                AgentExecutionRecord(
                    id="exec_1",
                    request_id="req_1",
                    user_id="user_reg_01",
                    status="COMPLETED",
                    user_goal="Analyze drift",
                    provider="mock",
                    model="mock-v1",
                    execution_mode="mock",
                    execution_latency=0.25,  # 250 ms
                    tools_called=[{"name": "detect_drift"}, {"name": "simulate_what_if"}],
                    findings_count=1,
                    recommendations_count=0,
                    simulation_performed=True,
                    verification_passed=True,
                    created_at=now - timedelta(days=1),
                ),
                AgentExecutionRecord(
                    id="exec_2",
                    request_id="req_2",
                    user_id="user_reg_01",
                    status="FAILED",
                    user_goal="Check recommendations",
                    provider="gemini",
                    model="gemini-2.5-flash",
                    execution_mode="llm",
                    execution_latency=0.75,  # 750 ms
                    tools_called=[{"name": "detect_drift"}],
                    findings_count=0,
                    recommendations_count=0,
                    simulation_performed=False,
                    verification_passed=False,
                    created_at=now - timedelta(days=2),
                ),
                AgentExecutionRecord(
                    id="exec_3",
                    request_id="req_3",
                    user_id="admin_01",
                    status="COMPLETED",
                    user_goal="Historical run",
                    provider="gemini",
                    model="gemini-2.5-flash",
                    execution_mode="llm",
                    execution_latency=2.0,  # 2000 ms
                    tools_called=[{"name": "generate_recommendations"}],
                    findings_count=0,
                    recommendations_count=2,
                    simulation_performed=False,
                    verification_passed=True,
                    created_at=old,
                ),
            ]
        )
        session.add_all(
            [
                BehavioralTelemetryRecord(
                    id="tel_recent",
                    user_id="user_reg_01",
                    event_id="evt_recent",
                    observed_at=now - timedelta(days=1),
                    record_date=(now - timedelta(days=1)).date(),
                    sleep_hours=7.5,
                    focus_duration_hours=6.0,
                    screen_time_hours=8.0,
                    tasks_planned=5,
                    tasks_completed=4,
                    task_difficulty_avg=3.0,
                    work_session_duration_hours=2.0,
                    inactivity_duration_hours=0.5,
                    interruption_count=2,
                    productivity_score=80.0,
                ),
                BehavioralTelemetryRecord(
                    id="tel_old",
                    user_id="user_reg_01",
                    event_id="evt_old",
                    observed_at=old,
                    record_date=old.date(),
                    sleep_hours=6.0,
                    focus_duration_hours=4.0,
                    screen_time_hours=10.0,
                    tasks_planned=5,
                    tasks_completed=2,
                    task_difficulty_avg=3.5,
                    work_session_duration_hours=1.5,
                    inactivity_duration_hours=1.0,
                    interruption_count=5,
                    productivity_score=60.0,
                ),
            ]
        )
        session.commit()

    headers = _login_admin_headers()

    all_time = client.get("/api/v1/admin/analytics", headers=headers).json()
    assert all_time["total_executions"] == 3
    assert all_time["completed_executions"] == 2
    assert all_time["failed_executions"] == 1
    assert all_time["success_rate_percent"] == 66.7
    assert all_time["avg_latency_ms"] == 1000.0
    assert all_time["p50_latency_ms"] == 750.0
    assert all_time["p95_latency_ms"] == 2000.0
    assert all_time["tool_usage"] == {
        "detect_drift": 2,
        "generate_recommendations": 1,
        "simulate_what_if": 1,
    }
    assert all_time["provider_distribution"] == {"mock": 1, "gemini": 2}
    assert all_time["telemetry_records_count"] == 2
    assert all_time["benchmark_baseline_productivity"] == 70.0
    assert all_time["benchmark_baseline_focus_hours"] == 5.0

    recent_only = client.get("/api/v1/admin/analytics?days=7", headers=headers).json()
    assert recent_only["days_filter"] == 7
    assert recent_only["total_executions"] == 2
    assert recent_only["avg_latency_ms"] == 500.0
    assert recent_only["tool_usage"] == {"detect_drift": 2, "simulate_what_if": 1}
    assert recent_only["telemetry_records_count"] == 1
    assert recent_only["benchmark_baseline_productivity"] == 80.0
    assert recent_only["benchmark_baseline_focus_hours"] == 6.0

    bad_dates = client.get(
        "/api/v1/admin/analytics?start_date=2026-05-10&end_date=2026-05-01",
        headers=headers,
    )
    assert bad_dates.status_code == 422


def test_admin_users_and_audit_filtering_pagination_and_counts():
    from datetime import datetime, timedelta, timezone
    from app.db.models.history import AgentExecutionRecord
    from app.db.session import get_engine

    now = datetime.now(timezone.utc)
    engine = get_engine()
    with Session(engine) as session:
        inactive_user = User(
            id="user_inactive_01",
            username="inactive_bob",
            display_name="Bob Inactive",
            email=None,
            hashed_password=get_password_hash("BobPass123!"),
            role="user",
            is_active=False,
        )
        session.add(inactive_user)
        session.add_all(
            [
                AgentExecutionRecord(
                    id="aud_1",
                    request_id="req_alpha",
                    user_id="user_reg_01",
                    status="PARTIAL",
                    user_goal="Investigate focus drop",
                    provider="mock",
                    model="mock-v1",
                    execution_mode="mock",
                    execution_latency=0.5,
                    verification_passed=False,
                    created_at=now - timedelta(days=1),
                ),
                AgentExecutionRecord(
                    id="aud_2",
                    request_id="req_beta",
                    user_id="admin_01",
                    status="COMPLETED",
                    user_goal="Review system drift",
                    provider="mock",
                    model="mock-v1",
                    execution_mode="mock",
                    execution_latency=0.4,
                    verification_passed=True,
                    created_at=now - timedelta(days=10),
                ),
            ]
        )
        session.commit()

    headers = _login_admin_headers()

    users_all = client.get("/api/v1/admin/users", headers=headers).json()
    assert users_all["total"] == 3
    by_id = {item["id"]: item for item in users_all["items"]}
    assert by_id["user_reg_01"]["execution_count"] == 1
    assert by_id["admin_01"]["execution_count"] == 1
    assert by_id["user_inactive_01"]["is_active"] is False

    admins_only = client.get("/api/v1/admin/users?role=admin", headers=headers).json()
    assert admins_only["total"] == 1
    assert admins_only["items"][0]["id"] == "admin_01"

    search_jane = client.get("/api/v1/admin/users?search=jane", headers=headers).json()
    assert search_jane["total"] == 1
    assert search_jane["items"][0]["username"] == "jane_doe"

    paged_users = client.get("/api/v1/admin/users?limit=1&offset=1", headers=headers).json()
    assert paged_users["total"] == 3
    assert len(paged_users["items"]) == 1

    audit_partial = client.get("/api/v1/admin/audit?status=PARTIAL&search=focus", headers=headers).json()
    assert audit_partial["total"] == 1
    assert audit_partial["items"][0]["request_id"] == "req_alpha"

    today_str = now.date().isoformat()
    yesterday_str = (now - timedelta(days=2)).date().isoformat()
    audit_window = client.get(
        f"/api/v1/admin/audit?start_date={yesterday_str}&end_date={today_str}",
        headers=headers,
    ).json()
    assert audit_window["total"] == 1
    assert audit_window["items"][0]["request_id"] == "req_alpha"


def test_admin_security_system_and_configuration_truthfulness():
    from datetime import datetime, timedelta, timezone
    from app.db.models.revoked_token import RevokedToken
    from app.db.session import get_engine

    engine = get_engine()
    with Session(engine) as session:
        session.add(
            User(
                id="user_disabled_02",
                username="disabled_eve",
                display_name="Eve Disabled",
                email="eve@example.com",
                hashed_password=get_password_hash("EvePass123!"),
                role="user",
                is_active=False,
            )
        )
        session.add(
            RevokedToken(
                jti="revoked_jti_1",
                user_id="user_reg_01",
                expires_at=datetime.now(timezone.utc) + timedelta(hours=2),
            )
        )
        session.commit()

    headers = _login_admin_headers()

    sec = client.get("/api/v1/admin/security", headers=headers).json()
    assert sec["total_registered_users"] == 3
    assert sec["active_accounts_count"] == 2
    assert sec["active_sessions_count"] is None
    assert sec["session_tracking_mode"] == "stateless_jwt"
    assert sec["revoked_tokens_count"] == 1
    statuses_by_actor = {evt["actor"]: evt["status"] for evt in sec["recent_access_events"]}
    assert statuses_by_actor["eve@example.com"] == "INACTIVE"
    assert statuses_by_actor["admin@cognitivetwin.ai"] == "ACTIVE"

    sys_diag = client.get("/api/v1/admin/system", headers=headers).json()
    assert sys_diag["status"] == "healthy"
    assert sys_diag["database"]["dialect"] == "SQLite"
    assert sys_diag["database"]["status"] == "ready"
    assert "cognitive_engine" in sys_diag
    assert sys_diag["cognitive_engine"]["status"] in {"ready", "standby"}
    assert isinstance(sys_diag["cognitive_engine"]["gemini_key_configured"], bool)

    cfg = client.get("/api/v1/admin/configuration", headers=headers).json()
    assert cfg["database"]["dialect"] == "SQLite"
    assert cfg["database"]["status"] == "connected"
    assert cfg["database_migrations"]["status"] == "not_stamped"
    assert cfg["database_migrations"]["current_revision"] is None
    serialized = str(cfg).lower()
    assert "secret" not in serialized
    assert "password" not in serialized


def test_admin_analytics_exposes_real_ml_evaluation_metrics():
    headers = _login_admin_headers()
    analytics = client.get("/api/v1/admin/analytics", headers=headers)
    assert analytics.status_code == 200, analytics.text
    payload = analytics.json()
    ml_eval = payload.get("ml_evaluation")
    assert ml_eval is not None and ml_eval["available"] is True
    assert ml_eval["dataset"]["total_rows"] == 4500
    assert ml_eval["dataset"]["n_users"] == 50
    assert ml_eval["dataset"]["n_days"] == 90
    assert ml_eval["dataset"]["date_overlap_detected"] is False
    assert ml_eval["regression"]["selected_model"] is not None
    assert "mae" in ml_eval["regression"]["test_metrics"]
    assert "rmse" in ml_eval["regression"]["test_metrics"]
    assert "r2" in ml_eval["regression"]["test_metrics"]
    assert ml_eval["temporal_lstm"]["selected_model"] is not None
    assert "rmse" in ml_eval["temporal_lstm"]["test_metrics"]
    assert ml_eval["clustering"]["user_level"]["primary_selected_k2"]["silhouette_score"] > 0
    assert ml_eval["drift"]["scenarios_evaluated"]["stress_spike"]["detection_rate_sensitivity"] > 0


