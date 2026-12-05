
import ipaddress
import json
import os
from functools import lru_cache
from typing import Annotated, Any, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url

DEVELOPMENT_ENVIRONMENTS = frozenset({"development", "dev", "local", "test", "testing"})
INSECURE_AUTH_SECRETS = frozenset({
    "",
    "dev-secret-key-change-in-production",
    "change_me",
    "changeme",
    "secret",
    "default",
    "dev",
    "test",
    "your_secret_here",
})
MIN_PRODUCTION_SECRET_LENGTH = 32
MIN_PRODUCTION_SECRET_UNIQUE_CHARS = 8


class Settings(BaseSettings):
    app_name: str = "AI Cognitive Digital Twin"
    app_env: str = "development"
    app_version: str = "0.1.0"
    database_url: str = (
        "postgresql+psycopg://postgres:change_me"
        "@localhost:5432/cognitive_twin"
    )
    database_pool_size: int = 5
    database_pool_timeout: int = 10
    database_max_overflow: int = 10

    # API & Security Configuration
    api_auth_secret: str = "dev-secret-key-change-in-production"
    allow_dev_tokens: bool = False
    auth_token_expire_hours: int = Field(24, ge=1, le=720)
    api_allowed_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
    api_rate_limit_per_minute: int = Field(60, ge=1)
    auth_login_rate_limit_per_minute: int = Field(15, ge=1)
    auth_register_rate_limit_per_minute: int = Field(10, ge=1)
    auth_password_change_rate_limit_per_minute: int = Field(10, ge=1)
    telemetry_ingest_rate_limit_per_minute: int = Field(60, ge=1)
    telemetry_max_batch_size: int = Field(100, ge=1, le=500)
    telemetry_max_payload_bytes: int = Field(262144, ge=1024, le=1048576)
    auth_max_failed_login_attempts: int = Field(5, ge=1)
    auth_lockout_minutes: int = Field(15, ge=1)
    trust_proxy_headers: bool = False
    trusted_proxy_ips: Annotated[list[str], NoDecode] = []
    # Single-process in-memory limiter; use external reverse-proxy/gateway for multi-worker limits
    rate_limit_backend: str = "memory"
    jwt_issuer: str = "cognitive-twin-api"
    jwt_audience: str = "cognitive-twin-users"

    @property
    def is_development_env(self) -> bool:
        """Return True only for explicit local development or test environments."""
        return (self.app_env or "").strip().lower() in DEVELOPMENT_ENVIRONMENTS

    @property
    def dev_tokens_enabled(self) -> bool:
        """Development/synthetic auth shortcuts require both dev/test env and explicit opt-in."""
        return bool(self.allow_dev_tokens) and self.is_development_env

    def validate_security_configuration(self) -> None:
        """Validate security-critical settings at application startup.

        Enforces strict proxy allowlists, rate-limiter configuration, and strong
        API_AUTH_SECRET requirements in staging/production.
        """
        for entry in self.trusted_proxy_ips:
            candidate = (entry or "").strip()
            if not candidate:
                continue
            try:
                ipaddress.ip_network(candidate, strict=False)
            except ValueError as exc:
                raise RuntimeError(
                    f"Invalid CIDR or IP address '{entry}' in TRUSTED_PROXY_IPS."
                ) from exc

        if self.trust_proxy_headers and not [e for e in self.trusted_proxy_ips if (e or "").strip()]:
            raise RuntimeError(
                "TRUST_PROXY_HEADERS=true requires explicit CIDR/IP entries in TRUSTED_PROXY_IPS. "
                "Refusing to trust arbitrary client-supplied X-Forwarded-For headers."
            )

        if (self.rate_limit_backend or "memory").strip().lower() != "memory":
            raise RuntimeError(
                f"Unsupported RATE_LIMIT_BACKEND='{self.rate_limit_backend}'. Only single-process "
                "'memory' limiting is built in; enforce distributed limits at your reverse proxy or API gateway."
            )

        selected_agent_mode = (self.agent_mode or "llm").strip().lower()
        if selected_agent_mode not in {"llm", "mock", "deterministic"}:
            raise RuntimeError(
                f"Invalid AGENT_MODE='{self.agent_mode}'. Valid options: 'llm', 'mock', 'deterministic'."
            )

        if self.is_development_env:
            return

        if selected_agent_mode == "mock":
            raise RuntimeError(
                f"AGENT_MODE='mock' is prohibited when APP_ENV='{self.app_env}'. "
                "Use 'llm' or 'deterministic' in staging/production."
            )

        normalized_origins = [o.strip() for o in (self.api_allowed_origins or []) if (o or "").strip()]
        if not normalized_origins or "*" in normalized_origins:
            raise RuntimeError(
                f"API_ALLOWED_ORIGINS must specify explicit non-wildcard origin(s) for APP_ENV='{self.app_env}'."
            )

        secret = (self.api_auth_secret or "").strip()
        if not secret or secret.lower() in INSECURE_AUTH_SECRETS:
            raise RuntimeError(
                f"Insecure or missing API_AUTH_SECRET for APP_ENV='{self.app_env}'. "
                "Set a strong random secret (>= 32 characters) before starting in staging/production."
            )
        if len(secret) < MIN_PRODUCTION_SECRET_LENGTH:
            raise RuntimeError(
                f"API_AUTH_SECRET is too short ({len(secret)} chars) for APP_ENV='{self.app_env}'. "
                f"Minimum required length is {MIN_PRODUCTION_SECRET_LENGTH} characters."
            )
        if len(set(secret)) < MIN_PRODUCTION_SECRET_UNIQUE_CHARS:
            raise RuntimeError(
                f"API_AUTH_SECRET lacks sufficient character diversity for APP_ENV='{self.app_env}'. "
                "Provide a high-entropy random secret."
            )

        raw_db_url = (self.database_url or "").strip()
        if not raw_db_url:
            raise RuntimeError(
                f"Missing DATABASE_URL for APP_ENV='{self.app_env}'. "
                "PostgreSQL must be explicitly configured outside development/test."
            )
        try:
            parsed_db = make_url(raw_db_url)
        except Exception as exc:
            raise RuntimeError(
                f"Invalid DATABASE_URL configuration for APP_ENV='{self.app_env}'."
            ) from exc

        driver = (parsed_db.drivername or "").lower()
        if driver.startswith("sqlite") or not driver.startswith("postgresql"):
            raise RuntimeError(
                f"Unsupported database dialect '{parsed_db.drivername}' for APP_ENV='{self.app_env}'. "
                "PostgreSQL is required and SQLite fallback is prohibited in staging/production."
            )
        if not parsed_db.host or not (parsed_db.database or "").strip("/"):
            raise RuntimeError(
                f"Incomplete PostgreSQL DATABASE_URL for APP_ENV='{self.app_env}' (host and database name are required)."
            )
        if (parsed_db.password or "").strip() in {
            "",
            "change_me",
            "changeme",
            "postgres",
            "your_password",
            "password",
            "secret",
        }:
            raise RuntimeError(
                f"Insecure or placeholder database password in DATABASE_URL for APP_ENV='{self.app_env}'."
            )

    @field_validator("api_allowed_origins", "trusted_proxy_ips", mode="before")
    @classmethod
    def parse_allowed_origins(cls, v: Any) -> list[str]:
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("[") and v.endswith("]"):
                try:
                    return json.loads(v)
                except Exception:
                    pass
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        return v

    # LLM & Agentic AI Configuration
    llm_provider: str = "gemini"
    llm_model: str = "gemini-3.5-flash-lite"
    llm_timeout_seconds: float = Field(30.0, ge=1.0, le=120.0)
    llm_max_retries: int = Field(2, ge=0, le=5)
    gemini_api_key: Optional[str] = None
    google_api_key: Optional[str] = None
    agent_mode: str = "llm"  # "llm" or "deterministic"
    agent_max_steps: int = 8
    agent_max_tool_calls: int = 5

    @property
    def effective_gemini_api_key(self) -> Optional[str]:
        """Securely resolve Gemini/Google API key without logging or exposing."""
        return (
            self.gemini_api_key
            or self.google_api_key
            or os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")
        )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
