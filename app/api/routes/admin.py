"""Administrative operations, user management, and operational diagnostics endpoints."""

from collections import Counter
from datetime import date, datetime, time as dt_time, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, func, inspect, or_, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.api.dependencies import AuthenticatedPrincipal, require_admin
from app.api.routes.health import check_ml_runtime_readiness
from app.api.routes.history import build_history_detail_response
from app.api.schemas.admin import (
    AdminAnalyticsResponse,
    AdminConfigurationResponse,
    AdminOverviewMetrics,
    AdminRoleUpdateRequest,
    AdminSecurityResponse,
    AdminSystemDiagnostics,
    AdminUserItem,
    AdminUserListResponse,
)
from app.services.ml_evaluation_service import load_ml_evaluation_summary
from app.api.schemas.history import HistoryDetailResponse, HistoryItem, HistoryListResponse
from app.core.config import get_settings
from app.db.models.history import AgentExecutionRecord
from app.db.models.revoked_token import RevokedToken
from app.db.models.telemetry import BehavioralTelemetryRecord
from app.db.models.user import User
from app.db.session import check_db_readiness, get_db, get_engine
from app.services.history_service import HistoryService

router = APIRouter(prefix="/api/v1/admin", tags=["Administration"])


def _resolve_session_engine(db: Session) -> Engine:
    """Resolve the active SQLAlchemy Engine backing the injected DB session."""
    bind = db.get_bind()
    if bind is None:
        return get_engine()
    return getattr(bind, "engine", bind)


def _format_dialect_label(dialect_name: str) -> str:
    """Return a clean human-readable dialect label derived strictly from the active engine."""
    normalized = (dialect_name or "").lower()
    if normalized == "postgresql":
        return "PostgreSQL (psycopg)"
    if normalized == "sqlite":
        return "SQLite"
    return dialect_name or "unknown"


def _safe_database_name(engine: Engine) -> Optional[str]:
    """Extract only the sanitized database name without host, path layout, or credentials."""
    raw_name = engine.url.database
    if not raw_name:
        return None
    if raw_name == ":memory:":
        return ":memory:"
    if "/" in raw_name or "\\" in raw_name:
        return Path(raw_name).name or raw_name
    return raw_name


def _collect_database_runtime(engine: Engine) -> Dict[str, Any]:
    """Probe database readiness and collect safe runtime dialect/pool metadata."""
    settings = get_settings()
    db_ok, db_msg, db_latency = check_db_readiness(engine=engine)
    pool = getattr(engine, "pool", None)

    def _safe_pool_metric(method_name: str) -> Optional[int]:
        fn = getattr(pool, method_name, None) if pool is not None else None
        if not callable(fn):
            return None
        try:
            val = fn()
            return int(val) if val is not None else None
        except Exception:
            return None

    ssl_mode = None
    query_params = getattr(engine.url, "query", None)
    if query_params:
        raw_ssl = query_params.get("sslmode")
        if isinstance(raw_ssl, (tuple, list)):
            ssl_mode = raw_ssl[0] if raw_ssl else None
        elif raw_ssl:
            ssl_mode = str(raw_ssl)

    return {
        "ok": db_ok,
        "status": "ready" if db_ok else "unreachable",
        "message": db_msg,
        "latency_ms": db_latency,
        "dialect": _format_dialect_label(engine.dialect.name),
        "database_name": _safe_database_name(engine),
        "pool_size": _safe_pool_metric("size") or (
            settings.database_pool_size if engine.dialect.name == "postgresql" else None
        ),
        "max_overflow": settings.database_max_overflow if engine.dialect.name == "postgresql" else None,
        "pool_timeout": settings.database_pool_timeout if engine.dialect.name == "postgresql" else None,
        "checked_in": _safe_pool_metric("checkedin"),
        "checked_out": _safe_pool_metric("checkedout"),
        "overflow": _safe_pool_metric("overflow"),
        "ssl_mode": ssl_mode,
    }


def _inspect_alembic_migrations(engine: Engine) -> Dict[str, Any]:
    """Read the current Alembic revision directly from the database if stamped."""
    try:
        with engine.connect() as conn:
            has_alembic = inspect(conn).has_table("alembic_version")
            if not has_alembic:
                return {"current_revision": None, "status": "not_stamped"}
            rows = conn.execute(text("SELECT version_num FROM alembic_version")).fetchall()
            revisions = [str(row[0]) for row in rows if row and row[0]]
            if not revisions:
                return {"current_revision": None, "status": "not_stamped"}
            return {
                "current_revision": revisions[0] if len(revisions) == 1 else ", ".join(revisions),
                "status": "applied",
            }
    except Exception:
        return {"current_revision": None, "status": "unavailable"}


def _parse_date_range(
    days: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Tuple[Optional[datetime], Optional[datetime]]:
    """Validate and convert optional day-window / date-range filters to UTC bounds."""
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_date cannot be after end_date.",
        )

    start_dt = (
        datetime.combine(start_date, dt_time.min, tzinfo=timezone.utc)
        if start_date is not None
        else None
    )
    end_dt = (
        datetime.combine(end_date, dt_time.max, tzinfo=timezone.utc)
        if end_date is not None
        else None
    )
    if days is not None and start_dt is None:
        start_dt = datetime.now(timezone.utc) - timedelta(days=days)
    return start_dt, end_dt


def _history_item_from_record(record: AgentExecutionRecord) -> HistoryItem:
    """Map an AgentExecutionRecord ORM row to a serialized HistoryItem."""
    return HistoryItem(
        id=record.id,
        request_id=record.request_id,
        user_id=record.user_id,
        status=record.status,
        user_goal=record.user_goal,
        provider=record.provider,
        model=record.model,
        execution_mode=record.execution_mode,
        execution_latency=record.execution_latency,
        findings_count=record.findings_count,
        recommendations_count=record.recommendations_count,
        simulation_performed=record.simulation_performed,
        verification_passed=record.verification_passed,
        error_category=record.error_category,
        findings_summary=record.findings_summary,
        created_at=record.created_at,
    )


@router.get(
    "/overview",
    response_model=AdminOverviewMetrics,
    summary="Get administrative operational metrics",
    description="Returns real aggregated metrics across registered users, agent inquiries, database readiness, and recent audit records. Strictly admin-only.",
)
def get_admin_overview(
    admin: AuthenticatedPrincipal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminOverviewMetrics:
    """Retrieve operational metrics aggregated strictly from live database records."""
    # 1. User counts
    total_users = db.scalar(select(func.count()).select_from(User)) or 0
    active_users = db.scalar(select(func.count()).select_from(User).where(User.is_active == True)) or 0
    inactive_users = max(total_users - active_users, 0)

    # 2. Execution counts
    total_execs = db.scalar(select(func.count()).select_from(AgentExecutionRecord)) or 0
    completed_execs = db.scalar(
        select(func.count())
        .select_from(AgentExecutionRecord)
        .where(AgentExecutionRecord.status == "COMPLETED")
    ) or 0
    failed_execs = db.scalar(
        select(func.count())
        .select_from(AgentExecutionRecord)
        .where(AgentExecutionRecord.status.in_(["FAILED", "REJECTED"]))
    ) or 0
    success_rate = (
        round((completed_execs / total_execs) * 100.0, 1)
        if total_execs > 0
        else None
    )

    # 3. Database & ML readiness probes
    engine = _resolve_session_engine(db)
    db_runtime = _collect_database_runtime(engine)
    ml_probe = check_ml_runtime_readiness()

    # 4. Recent executions (latest 5 across the system)
    recent_stmt = (
        select(AgentExecutionRecord)
        .order_by(desc(AgentExecutionRecord.created_at))
        .limit(5)
    )
    recent_records = list(db.scalars(recent_stmt).all())
    recent_items = [_history_item_from_record(r) for r in recent_records]

    return AdminOverviewMetrics(
        total_users=total_users,
        active_users=active_users,
        inactive_users=inactive_users,
        total_executions=total_execs,
        completed_executions=completed_execs,
        failed_executions=failed_execs,
        success_rate_percent=success_rate,
        database_status=db_runtime["status"],
        database_latency_ms=db_runtime["latency_ms"],
        ml_models_status=ml_probe["status"],
        ml_models_initialized=bool(ml_probe["initialized"]),
        recent_executions=recent_items,
    )


@router.get(
    "/users",
    response_model=AdminUserListResponse,
    summary="List registered users",
    description="Returns a paginated list of registered user accounts with roles and execution counts. Strictly admin-only.",
)
def list_admin_users(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    search: Optional[str] = Query(None, max_length=100),
    role: Optional[str] = Query(None),
    admin: AuthenticatedPrincipal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminUserListResponse:
    """List registered users with batched execution counts and optional filters."""
    count_stmt = select(func.count()).select_from(User)
    stmt = select(User).order_by(desc(User.created_at))

    if role and role.strip():
        normalized_role = role.strip().lower()
        count_stmt = count_stmt.where(User.role == normalized_role)
        stmt = stmt.where(User.role == normalized_role)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        search_filter = or_(
            User.username.ilike(pattern),
            User.display_name.ilike(pattern),
            User.email.ilike(pattern),
        )
        count_stmt = count_stmt.where(search_filter)
        stmt = stmt.where(search_filter)

    total = db.scalar(count_stmt) or 0
    users = list(db.scalars(stmt.limit(limit).offset(offset)).all())

    exec_counts: Dict[str, int] = {}
    if users:
        user_ids = [u.id for u in users]
        count_rows = db.execute(
            select(AgentExecutionRecord.user_id, func.count())
            .where(AgentExecutionRecord.user_id.in_(user_ids))
            .group_by(AgentExecutionRecord.user_id)
        ).all()
        exec_counts = {str(uid): int(cnt) for uid, cnt in count_rows}

    items = [
        AdminUserItem(
            id=u.id,
            username=u.username,
            email=u.email,
            display_name=u.display_name or u.username,
            role=u.role or "user",
            is_active=u.is_active,
            created_at=u.created_at,
            execution_count=exec_counts.get(u.id, 0),
        )
        for u in users
    ]

    return AdminUserListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=items,
    )


@router.get(
    "/audit",
    response_model=HistoryListResponse,
    summary="System-wide audit history",
    description="Returns all agent execution records across all users with pagination and filtering. Strictly admin-only.",
)
def get_system_audit_history(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    status_filter: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = Query(None, max_length=100),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    admin: AuthenticatedPrincipal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> HistoryListResponse:
    """Retrieve full audit trails across all users with status, search, and date filters."""
    start_dt, end_dt = _parse_date_range(start_date=start_date, end_date=end_date)

    count_stmt = select(func.count()).select_from(AgentExecutionRecord)
    items_stmt = select(AgentExecutionRecord).order_by(desc(AgentExecutionRecord.created_at))

    if status_filter and status_filter.strip():
        norm_status = status_filter.strip().upper()
        count_stmt = count_stmt.where(AgentExecutionRecord.status == norm_status)
        items_stmt = items_stmt.where(AgentExecutionRecord.status == norm_status)

    if start_dt is not None:
        count_stmt = count_stmt.where(AgentExecutionRecord.created_at >= start_dt)
        items_stmt = items_stmt.where(AgentExecutionRecord.created_at >= start_dt)

    if end_dt is not None:
        count_stmt = count_stmt.where(AgentExecutionRecord.created_at <= end_dt)
        items_stmt = items_stmt.where(AgentExecutionRecord.created_at <= end_dt)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        search_filter = or_(
            AgentExecutionRecord.request_id.ilike(pattern),
            AgentExecutionRecord.user_id.ilike(pattern),
            AgentExecutionRecord.user_goal.ilike(pattern),
            AgentExecutionRecord.error_category.ilike(pattern),
        )
        count_stmt = count_stmt.where(search_filter)
        items_stmt = items_stmt.where(search_filter)

    total = db.scalar(count_stmt) or 0
    records = list(db.scalars(items_stmt.limit(limit).offset(offset)).all())
    items = [_history_item_from_record(r) for r in records]

    return HistoryListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=items,
    )


@router.get(
    "/audit/{request_id}",
    response_model=HistoryDetailResponse,
    summary="Inspect single system audit execution snapshot",
    description="Returns the complete persisted snapshot for any execution record by request_id. Strictly admin-only.",
)
def get_system_audit_detail(
    request_id: str,
    admin: AuthenticatedPrincipal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> HistoryDetailResponse:
    """Retrieve complete execution snapshot across tenants for authorized administrators."""
    record = HistoryService.get_record_by_request_id_admin(db=db, request_id=request_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Execution record '{request_id}' not found.",
        )
    return build_history_detail_response(record)


@router.get(
    "/system",
    response_model=AdminSystemDiagnostics,
    summary="Internal system and infrastructure diagnostics",
    description="Returns infrastructure health, database connection pool metrics, model operational states, and security configuration. Strictly admin-only.",
)
def get_system_diagnostics(
    admin: AuthenticatedPrincipal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminSystemDiagnostics:
    """Retrieve deep system diagnostics for operational monitoring."""
    settings = get_settings()
    engine = _resolve_session_engine(db)
    db_runtime = _collect_database_runtime(engine)
    ml_probe = check_ml_runtime_readiness()

    if not db_runtime["ok"] or ml_probe["status"] == "unavailable":
        overall_status = "unhealthy"
    elif ml_probe["status"] == "degraded":
        overall_status = "degraded"
    else:
        overall_status = "healthy"

    return AdminSystemDiagnostics(
        status=overall_status,
        app_name=settings.app_name,
        environment=settings.app_env,
        version=settings.app_version,
        database={
            "status": db_runtime["status"],
            "message": db_runtime["message"],
            "dialect": db_runtime["dialect"],
            "database_name": db_runtime["database_name"],
            "latency_ms": db_runtime["latency_ms"],
            "pool_size": db_runtime["pool_size"],
            "max_overflow": db_runtime["max_overflow"],
            "pool_timeout": db_runtime["pool_timeout"],
            "checked_in": db_runtime["checked_in"],
            "checked_out": db_runtime["checked_out"],
            "overflow": db_runtime["overflow"],
        },
        cognitive_engine={
            "status": ml_probe["status"],
            "default_mode": settings.agent_mode,
            "gemini_key_configured": bool(settings.effective_gemini_api_key),
            "gemini_model_name": settings.llm_model,
            "models_initialized": ml_probe["initialized"],
        },
        models={
            "provider": settings.llm_provider,
            "model": settings.llm_model,
            "agent_mode": settings.agent_mode,
            "status": ml_probe["status"],
            "models_initialized": ml_probe["initialized"],
            "max_steps": settings.agent_max_steps,
            "max_tool_calls": settings.agent_max_tool_calls,
        },
        rate_limiting={
            "rate_limit_per_minute": settings.api_rate_limit_per_minute,
            "auth_login_rate_limit_per_minute": settings.auth_login_rate_limit_per_minute,
            "auth_register_rate_limit_per_minute": settings.auth_register_rate_limit_per_minute,
            "enforcement": f"{settings.rate_limit_backend}-sliding-window (per-process)",
            "distributed": False,
        },
        security={
            "cors_origins_count": len(settings.api_allowed_origins),
            "auth_scheme": "Bearer JWT (HS256) & PBKDF2-HMAC-SHA256",
            "rbac_enforced": True,
            "dev_tokens_enabled": settings.dev_tokens_enabled,
        },
    )


@router.get(
    "/analytics",
    response_model=AdminAnalyticsResponse,
    summary="Model performance and execution analytics",
    description="Returns aggregate operational model metrics, latency percentiles, tool usage breakdown, and provider distribution. Strictly admin-only.",
)
def get_admin_analytics(
    days: Optional[int] = Query(None, ge=1, le=365),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    admin: AuthenticatedPrincipal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminAnalyticsResponse:
    """Retrieve operational model metrics, latency distributions, and tool usages."""
    start_dt, end_dt = _parse_date_range(days=days, start_date=start_date, end_date=end_date)

    exec_filters = []
    telemetry_filters = []
    if start_dt is not None:
        exec_filters.append(AgentExecutionRecord.created_at >= start_dt)
        telemetry_filters.append(BehavioralTelemetryRecord.observed_at >= start_dt)
    if end_dt is not None:
        exec_filters.append(AgentExecutionRecord.created_at <= end_dt)
        telemetry_filters.append(BehavioralTelemetryRecord.observed_at <= end_dt)

    total_execs = db.scalar(
        select(func.count()).select_from(AgentExecutionRecord).where(*exec_filters)
    ) or 0
    completed = db.scalar(
        select(func.count())
        .select_from(AgentExecutionRecord)
        .where(*exec_filters, AgentExecutionRecord.status == "COMPLETED")
    ) or 0
    partial = db.scalar(
        select(func.count())
        .select_from(AgentExecutionRecord)
        .where(*exec_filters, AgentExecutionRecord.status == "PARTIAL")
    ) or 0
    failed = db.scalar(
        select(func.count())
        .select_from(AgentExecutionRecord)
        .where(*exec_filters, AgentExecutionRecord.status.in_(["FAILED", "REJECTED"]))
    ) or 0

    success_rate = (
        round((completed / total_execs) * 100.0, 1)
        if total_execs > 0
        else None
    )

    # AgentExecutionRecord.execution_latency is recorded in seconds; convert to milliseconds
    raw_latencies = list(
        db.scalars(
            select(AgentExecutionRecord.execution_latency)
            .where(*exec_filters, AgentExecutionRecord.execution_latency.isnot(None))
            .order_by(AgentExecutionRecord.execution_latency)
        ).all()
    )
    latencies_ms = [float(lat) * 1000.0 for lat in raw_latencies if lat is not None and lat >= 0]

    if latencies_ms:
        avg_lat: Optional[float] = round(sum(latencies_ms) / len(latencies_ms), 1)
        p50_idx = int(len(latencies_ms) * 0.50)
        p95_idx = min(int(len(latencies_ms) * 0.95), len(latencies_ms) - 1)
        p50_lat: Optional[float] = round(latencies_ms[p50_idx], 1)
        p95_lat: Optional[float] = round(latencies_ms[p95_idx], 1)
    else:
        avg_lat, p50_lat, p95_lat = None, None, None

    # Provider distribution (empty dict if no records match filter)
    providers = db.execute(
        select(AgentExecutionRecord.provider, func.count())
        .where(*exec_filters)
        .group_by(AgentExecutionRecord.provider)
    ).all()
    provider_dist = {p or "unknown": int(c) for p, c in providers} if providers else {}

    # Real tool usage counts aggregated from persisted tools_called payloads
    tool_counter: Counter[str] = Counter()
    tools_payloads = db.scalars(
        select(AgentExecutionRecord.tools_called).where(*exec_filters)
    ).all()
    for payload in tools_payloads:
        if not isinstance(payload, list):
            continue
        for entry in payload:
            tool_name: Optional[str] = None
            if isinstance(entry, dict):
                raw_name = entry.get("name") or entry.get("tool") or entry.get("tool_name")
                if raw_name:
                    tool_name = str(raw_name)
            elif isinstance(entry, str) and entry.strip():
                tool_name = entry.strip()
            if tool_name:
                tool_counter[tool_name] += 1

    tool_usage = dict(sorted(tool_counter.items(), key=lambda item: (-item[1], item[0])))

    # Timeline grouped by UTC date
    timeline_limit = min(days, 90) if days else 14
    timeline_records = db.execute(
        select(
            func.date(AgentExecutionRecord.created_at).label("day"),
            func.count().label("count"),
        )
        .where(*exec_filters)
        .group_by(func.date(AgentExecutionRecord.created_at))
        .order_by(desc("day"))
        .limit(timeline_limit)
    ).all()

    execution_timeline = [
        {"date": str(row.day), "executions": int(row.count)}
        for row in reversed(timeline_records)
        if row.day is not None
    ]

    # Real persisted telemetry aggregates (null when zero telemetry rows exist)
    telemetry_stats = db.execute(
        select(
            func.count(),
            func.avg(BehavioralTelemetryRecord.productivity_score),
            func.avg(BehavioralTelemetryRecord.focus_duration_hours),
        ).where(*telemetry_filters)
    ).one()
    telemetry_count = int(telemetry_stats[0] or 0)
    baseline_prod = (
        round(float(telemetry_stats[1]), 1)
        if telemetry_count > 0 and telemetry_stats[1] is not None
        else None
    )
    baseline_focus = (
        round(float(telemetry_stats[2]), 2)
        if telemetry_count > 0 and telemetry_stats[2] is not None
        else None
    )

    user_rep_cnt = db.scalar(
        select(func.count())
        .select_from(BehavioralTelemetryRecord)
        .where(*telemetry_filters, BehavioralTelemetryRecord.data_source == "user_reported")
    ) or 0
    synth_demo_cnt = db.scalar(
        select(func.count())
        .select_from(BehavioralTelemetryRecord)
        .where(*telemetry_filters, BehavioralTelemetryRecord.data_source == "synthetic_demo")
    ) or 0
    active_checkin_users = db.scalar(
        select(func.count(func.distinct(BehavioralTelemetryRecord.user_id)))
        .where(*telemetry_filters, BehavioralTelemetryRecord.data_source == "user_reported")
    ) or 0
    sim_exec_cnt = db.scalar(
        select(func.count())
        .select_from(AgentExecutionRecord)
        .where(*exec_filters, AgentExecutionRecord.simulation_performed.is_(True))
    ) or 0
    fb_exec_cnt = db.scalar(
        select(func.count())
        .select_from(AgentExecutionRecord)
        .where(*exec_filters, AgentExecutionRecord.fallback_used.is_(True))
    ) or 0

    checkin_daily_rows = db.execute(
        select(
            BehavioralTelemetryRecord.record_date.label("day"),
            func.count().label("total_count"),
        )
        .where(*telemetry_filters)
        .group_by(BehavioralTelemetryRecord.record_date)
        .order_by(desc(BehavioralTelemetryRecord.record_date))
        .limit(14)
    ).all()
    recent_checkins_by_day = [
        {"date": row.day.isoformat() if hasattr(row.day, "isoformat") else str(row.day), "entries": int(row.total_count)}
        for row in reversed(checkin_daily_rows)
        if row.day is not None
    ]

    return AdminAnalyticsResponse(
        total_executions=total_execs,
        completed_executions=completed,
        partial_executions=partial,
        failed_executions=failed,
        success_rate_percent=success_rate,
        avg_latency_ms=avg_lat,
        p50_latency_ms=p50_lat,
        p95_latency_ms=p95_lat,
        provider_distribution=provider_dist,
        tool_usage=tool_usage,
        execution_timeline=execution_timeline,
        benchmark_baseline_productivity=baseline_prod,
        benchmark_baseline_focus_hours=baseline_focus,
        telemetry_records_count=telemetry_count,
        user_reported_records_count=int(user_rep_cnt),
        synthetic_demo_records_count=int(synth_demo_cnt),
        active_checkin_users_count=int(active_checkin_users),
        simulation_executions_count=int(sim_exec_cnt),
        fallback_executions_count=int(fb_exec_cnt),
        recent_checkins_by_day=recent_checkins_by_day,
        days_filter=days,
        ml_evaluation=load_ml_evaluation_summary(),
    )


@router.get(
    "/security",
    response_model=AdminSecurityResponse,
    summary="Security posture and access audit",
    description="Returns user role distribution, security controls status, and access events. Strictly admin-only.",
)
def get_admin_security(
    admin: AuthenticatedPrincipal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminSecurityResponse:
    """Retrieve security posture and authentication event records."""
    settings = get_settings()
    now_utc = datetime.now(timezone.utc)
    total_users = db.scalar(select(func.count()).select_from(User)) or 0
    admin_users = db.scalar(select(func.count()).select_from(User).where(User.role == "admin")) or 0
    regular_users = db.scalar(select(func.count()).select_from(User).where(User.role == "user")) or 0
    active_users = db.scalar(select(func.count()).select_from(User).where(User.is_active == True)) or 0
    revoked_tokens_count = (
        db.scalar(
            select(func.count())
            .select_from(RevokedToken)
            .where(RevokedToken.expires_at >= now_utc)
        )
        or 0
    )

    # Build recent access event list from persisted user creation records
    recent_users = list(
        db.scalars(select(User).order_by(desc(User.created_at)).limit(5)).all()
    )
    events = [
        {
            "event_type": "ACCOUNT_CREATED",
            "actor": u.email or u.username,
            "role": u.role or "user",
            "status": "ACTIVE" if u.is_active else "INACTIVE",
            "timestamp": u.created_at.isoformat() if u.created_at else None,
            "description": f"User account created with role '{u.role or 'user'}'",
        }
        for u in recent_users
    ]

    return AdminSecurityResponse(
        total_registered_users=total_users,
        admin_accounts_count=admin_users,
        regular_accounts_count=regular_users,
        active_accounts_count=active_users,
        active_sessions_count=None,
        session_tracking_mode="stateless_jwt",
        revoked_tokens_count=revoked_tokens_count,
        security_posture={
            "password_hashing": "PBKDF2-HMAC-SHA256 (600,000 iterations, 16-byte cryptographically secure salt, transparent legacy rehash)",
            "token_signing": f"HMAC-SHA256 (HS256) JWT bearer with {settings.auth_token_expire_hours}-hour expiration and DB-backed jti/token_version revocation",
            "rbac_enforcement": "Server-side FastAPI dependency injection (strictly verified per endpoint)",
            "rate_limiting": f"Per-process sliding window ({settings.api_rate_limit_per_minute} agent req/min, {settings.auth_login_rate_limit_per_minute} login req/min) + DB-backed account lockout",
            "sql_injection_defense": "SQLAlchemy 2.0 type-safe parameterized expressions",
            "cors_origin_control": f"Strict origin whitelist ({len(settings.api_allowed_origins)} allowed origins)",
            "data_isolation": "Strict user-ownership verification (cross-tenant access rejected with 403 Forbidden)",
        },
        recent_access_events=events,
    )


@router.get(
    "/configuration",
    response_model=AdminConfigurationResponse,
    summary="System and integration configuration",
    description="Returns sanitized configuration parameters for database, models, and integrations. Secret credentials are never exposed.",
)
def get_admin_configuration(
    admin: AuthenticatedPrincipal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminConfigurationResponse:
    """Retrieve sanitized environment and integration settings."""
    settings = get_settings()
    engine = _resolve_session_engine(db)
    db_runtime = _collect_database_runtime(engine)
    migrations = _inspect_alembic_migrations(engine)

    return AdminConfigurationResponse(
        app_name=settings.app_name,
        app_env=settings.app_env,
        app_version=settings.app_version,
        database={
            "dialect": db_runtime["dialect"],
            "database_name": db_runtime["database_name"],
            "status": "connected" if db_runtime["ok"] else "unreachable",
            "latency_ms": db_runtime["latency_ms"],
            "pool_size": db_runtime["pool_size"],
            "max_overflow": db_runtime["max_overflow"],
            "pool_timeout": db_runtime["pool_timeout"],
            "ssl_mode": db_runtime["ssl_mode"],
        },
        llm={
            "provider": settings.llm_provider,
            "model_name": settings.llm_model,
            "agent_mode": settings.agent_mode,
            "api_key_configured": bool(settings.effective_gemini_api_key),
            "max_steps": settings.agent_max_steps,
            "max_tool_calls": settings.agent_max_tool_calls,
        },
        frameworks={
            "backend": "FastAPI (Python / Starlette)",
            "orm": "SQLAlchemy 2.0 & Alembic",
            "agentic_ai": "LangGraph StateGraph & LangChain Core",
            "frontend": "React 19, TypeScript, Vite, Tailwind CSS v4, Recharts",
        },
        security_policies={
            "cors_allowed_origins": settings.api_allowed_origins,
            "token_expiration_hours": settings.auth_token_expire_hours,
            "rate_limit_per_minute": settings.api_rate_limit_per_minute,
            "rate_limit_backend": f"{settings.rate_limit_backend} (per-process only)",
            "trust_proxy_headers": settings.trust_proxy_headers,
            "trusted_proxy_ips_configured": len(settings.trusted_proxy_ips),
            "dev_tokens_enabled": settings.dev_tokens_enabled,
            "credential_logging": "disabled",
        },
        database_migrations=migrations,
    )


@router.post(
    "/users/{user_id}/role",
    response_model=AdminUserItem,
    summary="Update user role (promote / demote)",
    description="Allows administrator to change an account's role between 'user' and 'admin'. Prevents self-demotion.",
)
def update_user_role(
    user_id: str,
    payload: AdminRoleUpdateRequest,
    admin: AuthenticatedPrincipal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminUserItem:
    """Update user role with safety checks against self-demotion."""
    if admin.user_id == user_id and payload.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot demote your own administrator account.",
        )

    user = db.get(User, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User account not found.",
        )

    user.role = payload.role
    db.commit()
    db.refresh(user)

    exec_count = db.scalar(
        select(func.count())
        .select_from(AgentExecutionRecord)
        .where(AgentExecutionRecord.user_id == user.id)
    ) or 0

    return AdminUserItem(
        id=user.id,
        username=user.username,
        email=user.email,
        display_name=user.display_name or user.username,
        role=user.role or "user",
        is_active=user.is_active,
        created_at=user.created_at,
        execution_count=exec_count,
    )

