"""Administrative API schemas."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from app.api.schemas.history import HistoryItem
from app.api.schemas.users import UserResponse


class AdminUserItem(UserResponse):
    """User account item in admin user management."""

    email: Optional[str] = Field(None, description="Account email")
    role: str = Field("user", description="Account role (user, admin)")
    execution_count: int = Field(0, description="Total agent executions run by user")


class AdminUserListResponse(BaseModel):
    """Paginated response for user management."""

    total: int = Field(..., description="Total registered accounts")
    limit: int = Field(..., description="Page size")
    offset: int = Field(..., description="Page offset")
    items: List[AdminUserItem] = Field(..., description="User accounts")


class AdminOverviewMetrics(BaseModel):
    """Aggregated operational metrics for administrator dashboard."""

    total_users: int = Field(..., description="Total registered user accounts")
    active_users: int = Field(..., description="Active user accounts")
    inactive_users: int = Field(0, description="Inactive user accounts")
    total_executions: int = Field(..., description="Total agent inquiries executed")
    completed_executions: int = Field(..., description="Total successful executions")
    failed_executions: int = Field(..., description="Total failed or rejected executions")
    success_rate_percent: Optional[float] = Field(None, description="Observed completion percentage, null when zero executions")
    database_status: str = Field(..., description="Database connectivity state (ready or unreachable)")
    database_latency_ms: Optional[float] = Field(None, description="Database ping latency in ms")
    ml_models_status: str = Field(..., description="Cognitive models runtime state (ready, standby, degraded, unavailable)")
    ml_models_initialized: bool = Field(False, description="Whether in-process ML runtime models are initialized")
    recent_executions: List[HistoryItem] = Field(default_factory=list, description="Latest system-wide audit records")


class AdminSystemDiagnostics(BaseModel):
    """Internal technical infrastructure diagnostics."""

    status: str = "healthy"
    app_name: str
    environment: str
    version: str
    database: Dict[str, Any]
    models: Dict[str, Any]
    cognitive_engine: Dict[str, Any] = Field(default_factory=dict)
    rate_limiting: Dict[str, Any]
    security: Dict[str, Any]


class AdminAnalyticsResponse(BaseModel):
    """Analytics and model performance operational data."""

    total_executions: int
    completed_executions: int
    partial_executions: int = 0
    failed_executions: int
    success_rate_percent: Optional[float] = None
    avg_latency_ms: Optional[float] = None
    p50_latency_ms: Optional[float] = None
    p95_latency_ms: Optional[float] = None
    provider_distribution: Dict[str, int]
    tool_usage: Dict[str, int]
    execution_timeline: List[Dict[str, Any]]
    telemetry_records_count: int = 0
    user_reported_records_count: int = 0
    synthetic_demo_records_count: int = 0
    active_checkin_users_count: int = 0
    simulation_executions_count: int = 0
    fallback_executions_count: int = 0
    recent_checkins_by_day: List[Dict[str, Any]] = Field(default_factory=list)
    benchmark_baseline_productivity: Optional[float] = None
    benchmark_baseline_focus_hours: Optional[float] = None
    days_filter: Optional[int] = None
    ml_evaluation: Optional[Dict[str, Any]] = None


class AdminSecurityResponse(BaseModel):
    """Security posture and access event data."""

    total_registered_users: int
    admin_accounts_count: int
    regular_accounts_count: int
    active_accounts_count: Optional[int] = None
    active_sessions_count: Optional[int] = None
    session_tracking_mode: str = "stateless_jwt"
    revoked_tokens_count: int = 0
    security_posture: Dict[str, Any]
    recent_access_events: List[Dict[str, Any]]


class AdminConfigurationResponse(BaseModel):
    """Sanitized system and integration configuration."""

    app_name: str
    app_env: str
    app_version: str
    database: Dict[str, Any]
    llm: Dict[str, Any]
    frameworks: Dict[str, Any]
    security_policies: Dict[str, Any]
    database_migrations: Dict[str, Any]


class AdminRoleUpdateRequest(BaseModel):
    """Payload to promote or demote a user's role."""

    role: str = Field(..., pattern="^(user|admin)$", description="Role: 'user' or 'admin'")

