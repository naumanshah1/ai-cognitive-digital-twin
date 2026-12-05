"""Regression tests for Milestone 1: Security & Authentication Hardening."""

import base64
from concurrent.futures import ThreadPoolExecutor
import compileall
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import secrets
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.agent.agent import CognitiveTwinAgent
from app.agent.providers import MockLLMProvider
from app.api.dependencies import (
    get_rate_limit_client_id,
    hash_api_key,
    login_rate_limiter,
    password_change_rate_limiter,
    rate_limiter,
    register_rate_limiter,
)
from app.core.config import Settings, get_settings
from app.core.security import (
    DEFAULT_PBKDF2_ITERATIONS,
    create_access_token,
    hash_password,
    needs_rehash,
    verify_password,
)
from app.db.base import Base
from app.db.models.revoked_token import RevokedToken
from app.db.models.user import User
from app.db.session import create_app_engine, reset_engine, set_engine
from app.main import app, create_application
from app.services.agent_service import agent_service

STRONG_TEST_SECRET = "prod-9f8e7d6c5b4a3210-strong-random-signing-key-2026"
client = TestClient(app, raise_server_exceptions=False)


def _clear_all_limiters(settings: Settings) -> None:
    rate_limiter.history.clear()
    rate_limiter.limit = settings.api_rate_limit_per_minute
    login_rate_limiter.history.clear()
    login_rate_limiter.limit = settings.auth_login_rate_limit_per_minute
    register_rate_limiter.history.clear()
    register_rate_limiter.limit = settings.auth_register_rate_limit_per_minute
    password_change_rate_limiter.history.clear()
    password_change_rate_limiter.limit = settings.auth_password_change_rate_limit_per_minute


@pytest.fixture(autouse=True)
def isolated_security_db(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ALLOW_DEV_TOKENS", "false")
    monkeypatch.setenv("API_AUTH_SECRET", "dev-secret-key-change-in-production")
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "false")
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "")
    monkeypatch.setenv("RATE_LIMIT_BACKEND", "memory")
    monkeypatch.setenv("AUTH_LOGIN_RATE_LIMIT_PER_MINUTE", "15")
    get_settings.cache_clear()

    engine = create_app_engine("sqlite:///:memory:")
    set_engine(engine)
    Base.metadata.create_all(engine)

    settings = get_settings()
    _clear_all_limiters(settings)

    with Session(engine) as session:
        session.add(
            User(
                id="admin_sec_01",
                username="sec_admin",
                display_name="Security Admin",
                email="secadmin@cognitivetwin.ai",
                hashed_password=hash_password("AdminPass123!"),
                role="admin",
                is_active=True,
                token_version=1,
            )
        )
        session.add(
            User(
                id="user_sec_01",
                username="alice_sec",
                display_name="Alice Sec",
                email="alice@example.com",
                hashed_password=hash_password("AlicePass123!"),
                role="user",
                is_active=True,
                token_version=1,
            )
        )
        session.add(
            User(
                id="user_sec_02",
                username="bob_sec",
                display_name="Bob Sec",
                email="bob@example.com",
                hashed_password=hash_password("BobPass123!"),
                role="user",
                is_active=True,
                token_version=1,
            )
        )
        session.commit()

    agent_service._agent = CognitiveTwinAgent(provider=MockLLMProvider())
    yield engine
    agent_service._agent = None
    _clear_all_limiters(get_settings())
    reset_engine()
    get_settings.cache_clear()


# ---------------------------------------------------------------------------
# PRIORITY 1: Authentication Vulnerabilities & Startup Validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "dev_token",
    [
        "dev-synthetic-00",
        "dev-token-synthetic_user_00",
        "user:synthetic_user_00",
        "test_token_user_0",
        "dev-admin-token",
        "admin-secret-dev",
    ],
)
def test_dev_and_hardcoded_admin_tokens_rejected_in_production(monkeypatch, dev_token):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ALLOW_DEV_TOKENS", "true")  # Must be ignored in production
    monkeypatch.setenv("API_AUTH_SECRET", STRONG_TEST_SECRET)
    get_settings.cache_clear()

    res = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {dev_token}"})
    assert res.status_code == 401


def test_dev_tokens_rejected_by_default_and_accepted_only_when_explicitly_enabled_in_dev(monkeypatch):
    # Default ALLOW_DEV_TOKENS=false in development -> rejected
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ALLOW_DEV_TOKENS", "false")
    get_settings.cache_clear()

    res_denied = client.get("/api/v1/users/me", headers={"Authorization": "Bearer dev-synthetic-00"})
    assert res_denied.status_code == 401

    res_admin_denied = client.get("/api/v1/admin/overview", headers={"Authorization": "Bearer dev-admin-token"})
    assert res_admin_denied.status_code == 401

    # Explicitly enabled in development -> accepted
    monkeypatch.setenv("ALLOW_DEV_TOKENS", "true")
    get_settings.cache_clear()

    res_allowed = client.get("/api/v1/users/me", headers={"Authorization": "Bearer dev-synthetic-00"})
    assert res_allowed.status_code == 200
    assert res_allowed.json()["id"] == "synthetic_user_00"

    res_admin_allowed = client.get("/api/v1/admin/overview", headers={"Authorization": "Bearer dev-admin-token"})
    assert res_admin_allowed.status_code == 200


def test_api_auth_secret_cannot_be_used_as_admin_bearer_token(monkeypatch):
    for env_name, secret in [("development", "dev-secret-key-change-in-production"), ("production", STRONG_TEST_SECRET)]:
        monkeypatch.setenv("APP_ENV", env_name)
        monkeypatch.setenv("ALLOW_DEV_TOKENS", "true")
        monkeypatch.setenv("API_AUTH_SECRET", secret)
        get_settings.cache_clear()

        res = client.get("/api/v1/admin/overview", headers={"Authorization": f"Bearer {secret}"})
        assert res.status_code == 401


@pytest.mark.parametrize("env_name", ["staging", "production"])
@pytest.mark.parametrize(
    "bad_secret",
    [
        "",
        "dev-secret-key-change-in-production",
        "too-short-secret",
        "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",  # low entropy
    ],
)
def test_startup_fails_clearly_with_insecure_secret_in_staging_and_production(monkeypatch, env_name, bad_secret):
    monkeypatch.setenv("APP_ENV", env_name)
    monkeypatch.setenv("API_AUTH_SECRET", bad_secret)
    get_settings.cache_clear()

    with pytest.raises(RuntimeError, match="API_AUTH_SECRET"):
        create_application()


def test_startup_succeeds_with_strong_secret_in_production(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("API_AUTH_SECRET", STRONG_TEST_SECRET)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://cognitive_twin_app:StrongPgPass123!@127.0.0.1:5432/cognitive_twin")
    get_settings.cache_clear()

    prod_app = create_application()
    assert prod_app.title == "AI Cognitive Digital Twin"


@pytest.mark.parametrize("env_name", ["staging", "production"])
@pytest.mark.parametrize(
    "bad_db_url",
    [
        "",
        "sqlite:///./fallback.db",
        "sqlite:///:memory:",
        "not_a_valid_db_url",
        "postgresql+psycopg://postgres:change_me@127.0.0.1:5432/cognitive_twin",
    ],
)
def test_startup_fails_without_valid_postgres_in_staging_and_production(monkeypatch, env_name, bad_db_url):
    monkeypatch.setenv("APP_ENV", env_name)
    monkeypatch.setenv("API_AUTH_SECRET", STRONG_TEST_SECRET)
    monkeypatch.setenv("DATABASE_URL", bad_db_url)
    get_settings.cache_clear()

    with pytest.raises(RuntimeError):
        create_application()


def test_expired_and_invalid_jwts_rejected():
    expired = create_access_token({"sub": "user_sec_01", "tv": 1}, expires_delta=-10)
    res_exp = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {expired}"})
    assert res_exp.status_code == 401

    res_tampered = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {expired}tampered"})
    assert res_tampered.status_code == 401

    res_garbage = client.get("/api/v1/users/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert res_garbage.status_code == 401


def test_deleted_account_jwt_rejected(isolated_security_db):
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "alice@example.com", "password": "AlicePass123!"},
    )
    assert login_res.status_code == 200
    token = login_res.json()["token"]

    with Session(isolated_security_db) as session:
        user = session.get(User, "user_sec_01")
        session.delete(user)
        session.commit()

    res = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 401


def test_deactivated_account_jwt_and_api_key_rejected(isolated_security_db):
    raw_api_key = "ct_live_test_api_key_123456"
    with Session(isolated_security_db) as session:
        user = session.get(User, "user_sec_01")
        user.api_key_hash = hash_api_key(raw_api_key)
        session.commit()

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "alice@example.com", "password": "AlicePass123!"},
    )
    jwt_token = login_res.json()["token"]

    # Confirm both work while active
    assert client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {jwt_token}"}).status_code == 200
    assert client.get("/api/v1/users/me", headers={"X-API-Key": raw_api_key}).status_code == 200

    # Deactivate account
    with Session(isolated_security_db) as session:
        user = session.get(User, "user_sec_01")
        user.is_active = False
        session.commit()

    # Both JWT and API key must now be rejected (never trust JWT claims)
    assert client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {jwt_token}"}).status_code == 401
    assert client.get("/api/v1/users/me", headers={"X-API-Key": raw_api_key}).status_code == 401


def test_database_authentication_failure_fails_closed():
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "alice@example.com", "password": "AlicePass123!"},
    )
    token = login_res.json()["token"]

    with patch("sqlalchemy.orm.Session.get", side_effect=OperationalError("SELECT 1", {}, Exception("db down"))):
        res = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 503


# ---------------------------------------------------------------------------
# PRIORITY 2: Session Security & Password Hashing Migration
# ---------------------------------------------------------------------------


def test_jwt_expiration_consistent_across_auth_and_admin(monkeypatch):
    monkeypatch.setenv("AUTH_TOKEN_EXPIRE_HOURS", "12")
    get_settings.cache_clear()

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "secadmin@cognitivetwin.ai", "password": "AdminPass123!"},
    )
    assert login_res.status_code == 200
    data = login_res.json()
    assert data["expires_in_hours"] == 12

    admin_headers = {"Authorization": f"Bearer {data['token']}"}
    cfg_res = client.get("/api/v1/admin/configuration", headers=admin_headers)
    assert cfg_res.status_code == 200
    assert cfg_res.json()["security_policies"]["token_expiration_hours"] == 12

    sec_res = client.get("/api/v1/admin/security", headers=admin_headers)
    assert sec_res.status_code == 200
    assert "12-hour expiration" in sec_res.json()["security_posture"]["token_signing"]


def test_logout_invalidates_token():
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "alice@example.com", "password": "AlicePass123!"},
    )
    token = login_res.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200

    logout_res = client.post("/api/v1/auth/logout", headers=headers)
    assert logout_res.status_code == 200

    # Same token must now be rejected everywhere
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert client.get("/api/v1/users/me", headers=headers).status_code == 401


def test_password_change_invalidates_existing_sessions():
    # Two concurrent sessions for Alice
    res_a = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "alice@example.com", "password": "AlicePass123!"},
    )
    res_b = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "alice@example.com", "password": "AlicePass123!"},
    )
    token_a = res_a.json()["token"]
    token_b = res_b.json()["token"]

    cp_res = client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"current_password": "AlicePass123!", "new_password": "NewAlicePass456!"},
    )
    assert cp_res.status_code == 200

    # Both pre-existing tokens must now be rejected
    assert client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token_a}"}).status_code == 401
    assert client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token_b}"}).status_code == 401

    # Fresh login with new password works
    new_login = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "alice@example.com", "password": "NewAlicePass456!"},
    )
    assert new_login.status_code == 200
    assert client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {new_login.json()['token']}"},
    ).status_code == 200


def test_legacy_password_hash_verifies_and_upgrades_on_login(isolated_security_db):
    salt = secrets.token_bytes(16)
    legacy_key = hashlib.pbkdf2_hmac("sha256", b"LegacyPass123!", salt, 100_000)
    legacy_hash = f"pbkdf2_sha256$100000${salt.hex()}${legacy_key.hex()}"
    assert needs_rehash(legacy_hash) is True
    assert verify_password("LegacyPass123!", legacy_hash) is True

    with Session(isolated_security_db) as session:
        session.add(
            User(
                id="user_legacy_01",
                username="legacy_user",
                display_name="Legacy User",
                email="legacy@example.com",
                hashed_password=legacy_hash,
                role="user",
                is_active=True,
                token_version=1,
            )
        )
        session.commit()

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "legacy@example.com", "password": "LegacyPass123!"},
    )
    assert login_res.status_code == 200

    with Session(isolated_security_db) as session:
        refreshed = session.get(User, "user_legacy_01")
        assert refreshed.hashed_password.startswith(f"pbkdf2_sha256${DEFAULT_PBKDF2_ITERATIONS}$")
        assert needs_rehash(refreshed.hashed_password) is False


# ---------------------------------------------------------------------------
# PRIORITY 3: Account Normalization & Duplicate Prevention
# ---------------------------------------------------------------------------


def test_mixed_case_username_registration_login_and_duplicate_prevention():
    reg_res = client.post(
        "/api/v1/auth/register",
        json={
            "email": "MixedUser@Example.COM",
            "username": "Mixed_Case_User",
            "display_name": "Mixed User",
            "password": "Password123!",
        },
    )
    assert reg_res.status_code == 201
    user_data = reg_res.json()["user"]
    assert user_data["email"] == "mixeduser@example.com"
    assert user_data["username"] == "mixed_case_user"

    # Login succeeds with original mixed-case username or lowercase username
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email_or_username": "Mixed_Case_User", "password": "Password123!"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email_or_username": "mixed_case_user", "password": "Password123!"},
        ).status_code
        == 200
    )

    # Duplicate email with different case -> 409
    dup_email = client.post(
        "/api/v1/auth/register",
        json={
            "email": "MIXEDUSER@example.com",
            "username": "another_user",
            "display_name": "Dup Email",
            "password": "Password123!",
        },
    )
    assert dup_email.status_code == 409

    # Duplicate username with different case -> 409
    dup_username = client.post(
        "/api/v1/auth/register",
        json={
            "email": "unique_other@example.com",
            "username": "MIXED_CASE_USER",
            "display_name": "Dup User",
            "password": "Password123!",
        },
    )
    assert dup_username.status_code == 409


# ---------------------------------------------------------------------------
# PRIORITY 4: Rate Limiting, Brute-Force Lockout, & RBAC Isolation
# ---------------------------------------------------------------------------


def test_login_rate_limiting_and_account_brute_force_lockout():
    # 1. Per-IP login rate limit
    login_rate_limiter.limit = 3
    for _ in range(3):
        r = client.post(
            "/api/v1/auth/login",
            json={"email_or_username": "nonexistent@example.com", "password": "bad"},
        )
        assert r.status_code == 401

    limited = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "nonexistent@example.com", "password": "bad"},
    )
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers

    # 2. Account-level brute-force lockout even when IP limiter has high threshold
    login_rate_limiter.history.clear()
    login_rate_limiter.limit = 50
    for _ in range(get_settings().auth_max_failed_login_attempts):
        r = client.post(
            "/api/v1/auth/login",
            json={"email_or_username": "alice@example.com", "password": "WrongPassword!"},
        )
        assert r.status_code == 401

    # Next attempt (even with correct password!) is locked with 429
    locked = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "alice@example.com", "password": "AlicePass123!"},
    )
    assert locked.status_code == 429
    assert "Retry-After" in locked.headers


def test_registration_and_password_change_rate_limiting():
    register_rate_limiter.limit = 2
    for idx in range(2):
        r = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"rl{idx}@example.com",
                "username": f"rl_user_{idx}",
                "password": "Password123!",
            },
        )
        assert r.status_code == 201

    reg_429 = client.post(
        "/api/v1/auth/register",
        json={
            "email": "rl2@example.com",
            "username": "rl_user_2",
            "password": "Password123!",
        },
    )
    assert reg_429.status_code == 429

    # Password change rate limiting
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "bob@example.com", "password": "BobPass123!"},
    )
    bob_headers = {"Authorization": f"Bearer {login_res.json()['token']}"}

    password_change_rate_limiter.limit = 2
    for _ in range(2):
        r = client.post(
            "/api/v1/auth/change-password",
            headers=bob_headers,
            json={"current_password": "WrongPassword!", "new_password": "NewBobPass456!"},
        )
        assert r.status_code == 400

    cp_429 = client.post(
        "/api/v1/auth/change-password",
        headers=bob_headers,
        json={"current_password": "BobPass123!", "new_password": "NewBobPass456!"},
    )
    assert cp_429.status_code == 429


def test_cross_user_isolation_and_admin_only_protection():
    alice_token = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "alice@example.com", "password": "AlicePass123!"},
    ).json()["token"]
    alice_headers = {"Authorization": f"Bearer {alice_token}"}

    # Cross-user profile & agent access denied
    assert client.get("/api/v1/users/user_sec_02", headers=alice_headers).status_code == 403
    assert (
        client.post(
            "/api/v1/agent/run",
            headers=alice_headers,
            json={"goal": "Summarize behavior", "target_user_id": "user_sec_02"},
        ).status_code
        == 403
    )

    # Admin-only endpoints reject regular user with 403
    for path in [
        "/api/v1/admin/overview",
        "/api/v1/admin/users",
        "/api/v1/admin/audit",
        "/api/v1/admin/system",
        "/api/v1/admin/analytics",
        "/api/v1/admin/security",
        "/api/v1/admin/configuration",
    ]:
        assert client.get(path, headers=alice_headers).status_code == 403

    # Admin succeeds
    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "secadmin@cognitivetwin.ai", "password": "AdminPass123!"},
    ).json()["token"]
    assert client.get("/api/v1/admin/overview", headers={"Authorization": f"Bearer {admin_token}"}).status_code == 200


# ---------------------------------------------------------------------------
# MILESTONE 1.2 REMEDIATION REGRESSION TESTS
# ---------------------------------------------------------------------------


def _craft_raw_jwt(header: dict, claims: dict, secret: str) -> str:
    def _enc(obj: dict) -> str:
        raw = json.dumps(obj, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("utf-8").rstrip("=")

    h_b64 = _enc(header)
    p_b64 = _enc(claims)
    signing_input = f"{h_b64}.{p_b64}".encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    s_b64 = base64.urlsafe_b64encode(sig).decode("utf-8").rstrip("=")
    return f"{h_b64}.{p_b64}.{s_b64}"


def test_all_python_modules_compile_cleanly():
    assert compileall.compile_dir("app", quiet=1, force=False)
    assert compileall.compile_dir("tests", quiet=1, force=False)


def test_proxy_header_spoofing_protection_and_validation(monkeypatch):
    # 1. Enabling TRUST_PROXY_HEADERS without TRUSTED_PROXY_IPS must fail validation
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "")
    get_settings.cache_clear()

    with pytest.raises(RuntimeError, match="TRUSTED_PROXY_IPS"):
        create_application()

    # And at request time, empty allowlist fails closed (ignores X-Forwarded-For)
    req_spoof = SimpleNamespace(
        client=SimpleNamespace(host="198.51.100.25"),
        headers={"X-Forwarded-For": "1.2.3.4"},
    )
    assert get_rate_limit_client_id(req_spoof) == "198.51.100.25"

    # 2. TRUST_PROXY_HEADERS=false always ignores X-Forwarded-For
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "false")
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.0/8")
    get_settings.cache_clear()
    assert get_rate_limit_client_id(req_spoof) == "198.51.100.25"

    # 3. TRUST_PROXY_HEADERS=true with explicit TRUSTED_PROXY_IPS:
    #    - direct connection from untrusted peer cannot spoof header
    #    - trusted proxy peer strips trusted proxy hops right-to-left and ignores spoofed leftmost hop
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.0/8, 127.0.0.1/32")
    get_settings.cache_clear()

    assert get_rate_limit_client_id(req_spoof) == "198.51.100.25"

    req_via_trusted_proxy = SimpleNamespace(
        client=SimpleNamespace(host="10.0.0.10"),
        headers={"X-Forwarded-For": "8.8.8.8, 203.0.113.7, 10.0.0.2"},
    )
    assert get_rate_limit_client_id(req_via_trusted_proxy) == "203.0.113.7"

    req_malformed_xff = SimpleNamespace(
        client=SimpleNamespace(host="10.0.0.10"),
        headers={"X-Forwarded-For": "not-an-ip"},
    )
    assert get_rate_limit_client_id(req_malformed_xff) == "10.0.0.10"


def test_users_me_and_auth_me_fail_closed_on_db_error():
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "alice@example.com", "password": "AlicePass123!"},
    )
    assert login_res.status_code == 200
    headers = {"Authorization": f"Bearer {login_res.json()['token']}"}

    # /api/v1/users/me queries Session.execute after get_current_user -> must fail closed (503)
    with patch("sqlalchemy.orm.Session.execute", side_effect=OperationalError("SELECT", {}, Exception("db down"))):
        res_users_me = client.get("/api/v1/users/me", headers=headers)
        assert res_users_me.status_code == 503

    # /api/v1/auth/me queries Session.get -> must fail closed (503)
    with patch("sqlalchemy.orm.Session.get", side_effect=OperationalError("SELECT", {}, Exception("db down"))):
        res_auth_me = client.get("/api/v1/auth/me", headers=headers)
        assert res_auth_me.status_code == 503


def test_legacy_case_duplicate_usernames_handled_without_500_or_deletion(isolated_security_db):
    with Session(isolated_security_db) as session:
        session.add(
            User(
                id="legacy_dup_1",
                username="LegacyDup",
                display_name="Legacy Dup 1",
                email="dup1@example.com",
                hashed_password=hash_password("DupPass123!"),
                role="user",
                is_active=True,
                token_version=1,
            )
        )
        session.add(
            User(
                id="legacy_dup_2",
                username="legacydup",
                display_name="Legacy Dup 2",
                email="dup2@example.com",
                hashed_password=hash_password("DupPass456!"),
                role="user",
                is_active=True,
                token_version=1,
            )
        )
        session.commit()

    # Registering another case variant rejects cleanly with 409 (no MultipleResultsFound 500)
    reg_dup = client.post(
        "/api/v1/auth/register",
        json={
            "email": "newdup@example.com",
            "username": "LEGACYDUP",
            "display_name": "New Dup",
            "password": "Password123!",
        },
    )
    assert reg_dup.status_code == 409

    # Exact case username or unique email disambiguates cleanly
    exact_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "LegacyDup", "password": "DupPass123!"},
    )
    assert exact_res.status_code == 200
    assert exact_res.json()["user"]["id"] == "legacy_dup_1"

    email_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "dup2@example.com", "password": "DupPass456!"},
    )
    assert email_res.status_code == 200
    assert email_res.json()["user"]["id"] == "legacy_dup_2"

    # Ambiguous case returns safe 409 instead of 500 and preserves both legacy rows
    ambig_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "LEGACYDUP", "password": "DupPass123!"},
    )
    assert ambig_res.status_code == 409

    with Session(isolated_security_db) as session:
        assert session.get(User, "legacy_dup_1") is not None
        assert session.get(User, "legacy_dup_2") is not None


def test_invalid_jwt_claims_rejected():
    settings = get_settings()
    secret = settings.api_auth_secret
    now = int(datetime.now(timezone.utc).timestamp())

    invalid_tokens = [
        # alg=none
        _craft_raw_jwt(
            {"alg": "none", "typ": "JWT"},
            {"sub": "user_sec_01", "jti": "j1", "tv": 1, "iss": settings.jwt_issuer, "aud": settings.jwt_audience, "exp": now + 3600},
            secret,
        ),
        # Wrong issuer
        _craft_raw_jwt(
            {"alg": "HS256", "typ": "JWT"},
            {"sub": "user_sec_01", "jti": "j2", "tv": 1, "iss": "untrusted-issuer", "aud": settings.jwt_audience, "exp": now + 3600},
            secret,
        ),
        # Wrong audience
        _craft_raw_jwt(
            {"alg": "HS256", "typ": "JWT"},
            {"sub": "user_sec_01", "jti": "j3", "tv": 1, "iss": settings.jwt_issuer, "aud": "wrong-audience", "exp": now + 3600},
            secret,
        ),
        # Non-finite string / bool exp
        _craft_raw_jwt(
            {"alg": "HS256", "typ": "JWT"},
            {"sub": "user_sec_01", "jti": "j4", "tv": 1, "iss": settings.jwt_issuer, "aud": settings.jwt_audience, "exp": "inf"},
            secret,
        ),
        _craft_raw_jwt(
            {"alg": "HS256", "typ": "JWT"},
            {"sub": "user_sec_01", "jti": "j5", "tv": 1, "iss": settings.jwt_issuer, "aud": settings.jwt_audience, "exp": True},
            secret,
        ),
        # Future nbf
        _craft_raw_jwt(
            {"alg": "HS256", "typ": "JWT"},
            {"sub": "user_sec_01", "jti": "j6", "tv": 1, "iss": settings.jwt_issuer, "aud": settings.jwt_audience, "nbf": now + 600, "exp": now + 3600},
            secret,
        ),
        # Boolean tv (True == 1 in Python) must be rejected
        _craft_raw_jwt(
            {"alg": "HS256", "typ": "JWT"},
            {"sub": "user_sec_01", "jti": "j7", "tv": True, "iss": settings.jwt_issuer, "aud": settings.jwt_audience, "exp": now + 3600},
            secret,
        ),
    ]

    for bad_token in invalid_tokens:
        res = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {bad_token}"})
        assert res.status_code == 401


def test_expired_lockout_resets_counter_and_concurrent_failed_logins_atomic(tmp_path):
    # Use file-backed SQLite so concurrent requests execute across independent sessions
    db_file = tmp_path / "concurrent_lockout.db"
    file_engine = create_app_engine(f"sqlite:///{db_file.as_posix()}")
    try:
        set_engine(file_engine)
        Base.metadata.create_all(file_engine)

        with Session(file_engine) as session:
            session.add(
                User(
                    id="user_conc_01",
                    username="conc_user",
                    display_name="Concurrent User",
                    email="conc@example.com",
                    hashed_password=hash_password("ConcPass123!"),
                    role="user",
                    is_active=True,
                    token_version=1,
                    failed_login_attempts=5,
                    # Expired 10 seconds ago
                    locked_until=datetime.now(timezone.utc) - timedelta(seconds=10),
                )
            )
            session.commit()

        login_rate_limiter.history.clear()
        login_rate_limiter.limit = 100

        # 1. First failure after expired lockout must reset failed_login_attempts to 1 (NOT immediately re-lock)
        res_first = client.post(
            "/api/v1/auth/login",
            json={"email_or_username": "conc@example.com", "password": "WrongPassword!"},
        )
        assert res_first.status_code == 401

        with Session(file_engine) as session:
            u = session.get(User, "user_conc_01")
            assert u.failed_login_attempts == 1
            assert u.locked_until is None

        # 2. 4 concurrent wrong-password attempts -> counter advances atomically to 5 and triggers lockout
        def _attempt_wrong_login(_idx: int) -> int:
            r = client.post(
                "/api/v1/auth/login",
                json={"email_or_username": "conc@example.com", "password": "WrongPassword!"},
            )
            return r.status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(_attempt_wrong_login, range(4)))

        assert all(code == 401 for code in statuses)

        with Session(file_engine) as session:
            u = session.get(User, "user_conc_01")
            assert u.failed_login_attempts == 5
            assert u.locked_until is not None

        # Subsequent login (even with valid password) is locked with 429
        locked_res = client.post(
            "/api/v1/auth/login",
            json={"email_or_username": "conc@example.com", "password": "ConcPass123!"},
        )
        assert locked_res.status_code == 429
    finally:
        reset_engine()
        file_engine.dispose()


def test_dynamic_rate_limiter_syncs_with_settings_and_rejects_unsupported_backend(monkeypatch):
    # Updating AUTH_LOGIN_RATE_LIMIT_PER_MINUTE and clearing settings cache applies consistently
    monkeypatch.setenv("AUTH_LOGIN_RATE_LIMIT_PER_MINUTE", "2")
    get_settings.cache_clear()

    for _ in range(2):
        r = client.post(
            "/api/v1/auth/login",
            json={"email_or_username": "nonexistent@example.com", "password": "bad"},
        )
        assert r.status_code == 401

    limited = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "nonexistent@example.com", "password": "bad"},
    )
    assert limited.status_code == 429

    # Unsupported distributed rate-limit backend fails clearly at startup
    monkeypatch.setenv("RATE_LIMIT_BACKEND", "redis")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="RATE_LIMIT_BACKEND"):
        create_application()


def test_production_rejects_wildcard_cors_placeholder_password_and_mock_mode(monkeypatch):
    valid_db = "postgresql+psycopg://cognitive_twin_app:StrongPgPass123!@127.0.0.1:5432/cognitive_twin"
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("API_AUTH_SECRET", STRONG_TEST_SECRET)
    monkeypatch.setenv("DATABASE_URL", valid_db)

    # Wildcard CORS rejected
    monkeypatch.setenv("API_ALLOWED_ORIGINS", "*")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="API_ALLOWED_ORIGINS"):
        create_application()

    # Empty CORS origins rejected
    monkeypatch.setenv("API_ALLOWED_ORIGINS", "[]")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="API_ALLOWED_ORIGINS"):
        create_application()

    monkeypatch.setenv("API_ALLOWED_ORIGINS", "https://app.cognitivetwin.example")

    # AGENT_MODE=mock rejected outside dev/test
    monkeypatch.setenv("AGENT_MODE", "mock")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="AGENT_MODE"):
        create_application()

    # Placeholder DB password from .env.example / docs rejected
    monkeypatch.setenv("AGENT_MODE", "deterministic")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://postgres:your_password@127.0.0.1:5432/cognitive_twin")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        create_application()


def test_production_disables_openapi_docs_and_sets_security_headers(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("API_AUTH_SECRET", STRONG_TEST_SECRET)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://cognitive_twin_app:StrongPgPass123!@127.0.0.1:5432/cognitive_twin")
    monkeypatch.setenv("API_ALLOWED_ORIGINS", "https://app.cognitivetwin.example")
    monkeypatch.setenv("AGENT_MODE", "deterministic")
    get_settings.cache_clear()

    prod_app = create_application()
    prod_client = TestClient(prod_app, raise_server_exceptions=False)

    assert prod_client.get("/openapi.json").status_code == 404
    assert prod_client.get("/docs").status_code == 404
    assert prod_client.get("/redoc").status_code == 404

    health_res = prod_client.get("/health")
    assert health_res.status_code == 200
    assert health_res.headers.get("x-content-type-options") == "nosniff"
    assert health_res.headers.get("x-frame-options") == "DENY"
    assert health_res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"

    api_res = prod_client.get("/api/v1/users/me")
    assert api_res.status_code == 401
    assert api_res.headers.get("cache-control") == "no-store"


def test_rate_limiter_concurrent_burst_and_simulation_throttle(monkeypatch):
    from app.api.dependencies import SimpleRateLimiter

    limiter = SimpleRateLimiter(limit_per_minute=5)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: limiter.check("concurrent-client"), range(12)))

    allowed_count = sum(1 for allowed, _ in results if allowed)
    denied_retries = [retry for allowed, retry in results if not allowed]
    assert allowed_count == 5
    assert len(denied_retries) == 7
    assert all(r >= 1 for r in denied_retries)

    # Verify /api/v1/telemetry/simulate enforces check_rate_limit cleanly with Retry-After
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email_or_username": "alice@example.com", "password": "AlicePass123!"},
    )
    assert login_res.status_code == 200
    headers = {"Authorization": f"Bearer {login_res.json()['token']}"}

    monkeypatch.setenv("API_RATE_LIMIT_PER_MINUTE", "1")
    get_settings.cache_clear()
    rate_limiter.history.clear()

    payload = {"task_type": "retrospective", "parameter_mode": "relative", "modifications": {"focus_duration_hours": 1.0}}
    first = client.post("/api/v1/telemetry/simulate", json=payload, headers=headers)
    # No telemetry for user_sec_01 yet -> domain 422/400/200 after passing rate limiter once
    assert first.status_code != 429

    second = client.post("/api/v1/telemetry/simulate", json=payload, headers=headers)
    assert second.status_code == 429
    assert int(second.headers.get("retry-after", "0")) >= 1


def test_concurrent_multi_user_agent_executions_never_cross_contaminate(tmp_path):
    from app.db.models.telemetry import BehavioralTelemetryRecord

    db_file = tmp_path / "concurrent_agent.db"
    file_engine = create_app_engine(f"sqlite:///{db_file.as_posix()}")
    try:
        set_engine(file_engine)
        Base.metadata.create_all(file_engine)

        with Session(file_engine) as session:
            for uid, uname, email, pw in [
                ("conc_alice", "conc_alice", "conc_alice@example.com", "AlicePass123!"),
                ("conc_bob", "conc_bob", "conc_bob@example.com", "BobPass123!"),
            ]:
                session.add(
                    User(
                        id=uid,
                        username=uname,
                        display_name=uname,
                        email=email,
                        hashed_password=hash_password(pw),
                        role="user",
                        is_active=True,
                        token_version=1,
                    )
                )
                for idx in range(7):
                    d = datetime.now(timezone.utc).date() - timedelta(days=6 - idx)
                    session.add(
                        BehavioralTelemetryRecord(
                            id=f"tel_{uid}_{idx}",
                            user_id=uid,
                            event_id=f"evt_{uid}_{idx}",
                            observed_at=datetime.combine(d, datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=18),
                            record_date=d,
                            sleep_hours=7.5 if uid == "conc_alice" else 5.2,
                            sleep_quality=4 if uid == "conc_alice" else 2,
                            focus_duration_hours=5.5 if uid == "conc_alice" else 2.1,
                            screen_time_hours=6.0 if uid == "conc_alice" else 11.0,
                            tasks_planned=6,
                            tasks_completed=5 if uid == "conc_alice" else 2,
                            task_difficulty_avg=3.0,
                            work_session_duration_hours=7.0,
                            inactivity_duration_hours=0.5,
                            interruption_count=2 if uid == "conc_alice" else 10,
                            mood_score=4 if uid == "conc_alice" else 2,
                            perceived_stress=2 if uid == "conc_alice" else 5,
                            productivity_score=85.0 if uid == "conc_alice" else 48.0,
                        )
                    )
            session.commit()

        rate_limiter.history.clear()
        rate_limiter.limit = 200
        alice_tok = client.post(
            "/api/v1/auth/login",
            json={"email_or_username": "conc_alice@example.com", "password": "AlicePass123!"},
        ).json()["token"]
        bob_tok = client.post(
            "/api/v1/auth/login",
            json={"email_or_username": "conc_bob@example.com", "password": "BobPass123!"},
        ).json()["token"]

        def _invoke(task):
            expected_uid, tok, idx = task
            res = client.post(
                "/api/v1/agent/run",
                headers={"Authorization": f"Bearer {tok}"},
                json={"goal": f"Summarize my recent productivity patterns run {idx}"},
            )
            return expected_uid, res.status_code, res.json()

        tasks = [
            ("conc_alice", alice_tok, 1),
            ("conc_bob", bob_tok, 1),
            ("conc_alice", alice_tok, 2),
            ("conc_bob", bob_tok, 2),
            ("conc_alice", alice_tok, 3),
            ("conc_bob", bob_tok, 3),
        ]
        with ThreadPoolExecutor(max_workers=6) as pool:
            outputs = list(pool.map(_invoke, tasks))

        alice_reqs = set()
        bob_reqs = set()
        for expected_uid, code, body in outputs:
            assert code == 200
            assert body["user_id"] == expected_uid
            assert expected_uid in body["summary"]
            other_uid = "conc_bob" if expected_uid == "conc_alice" else "conc_alice"
            assert other_uid not in body["summary"]
            if expected_uid == "conc_alice":
                alice_reqs.add(body["request_id"])
            else:
                bob_reqs.add(body["request_id"])

        assert len(alice_reqs) == 3 and len(bob_reqs) == 3
        assert alice_reqs.isdisjoint(bob_reqs)

        alice_hist = {
            item["request_id"]
            for item in client.get("/api/v1/agent/history", headers={"Authorization": f"Bearer {alice_tok}"}).json()["items"]
        }
        assert alice_reqs == alice_hist
        assert bob_reqs.isdisjoint(alice_hist)
    finally:
        reset_engine()
        file_engine.dispose()
