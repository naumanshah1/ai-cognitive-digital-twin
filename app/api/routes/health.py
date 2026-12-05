"""Health and readiness monitoring endpoints."""

import time
from typing import Any, Dict, Tuple
from fastapi import APIRouter, Response, status

from app.api.schemas.health import HealthResponse, ReadinessComponent, ReadinessResponse
from app.core.config import get_settings
from app.db.session import check_db_readiness, get_engine

router = APIRouter(tags=["System"])


def check_ml_runtime_readiness() -> Dict[str, Any]:
    """Inspect real ML pipeline importability and ToolExecutionContext initialization state."""
    start_time = time.perf_counter()
    try:
        from app.agent.tools import ToolExecutionContext
        from app.ml.drift import detect_user_drift  # noqa: F401
        from app.ml.recommendations import generate_recommendations  # noqa: F401
        from app.ml.simulation import WhatIfSimulator  # noqa: F401
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
        return {
            "importable": False,
            "initialized": False,
            "status": "unavailable",
            "latency_ms": elapsed_ms,
            "message": f"ML runtime import failure ({type(exc).__name__})",
        }

    instance = getattr(ToolExecutionContext, "_instance", None)
    elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
    if instance is not None:
        has_sim = getattr(instance, "simulator", None) is not None
        has_retro = getattr(instance, "retro_model", None) is not None
        has_fc = getattr(instance, "forecasting_lstm", None) is not None
        if has_sim and has_retro and has_fc:
            return {
                "importable": True,
                "initialized": True,
                "status": "ready",
                "latency_ms": elapsed_ms,
                "message": "ML pipeline and runtime models initialized",
            }
        return {
            "importable": True,
            "initialized": False,
            "status": "degraded",
            "latency_ms": elapsed_ms,
            "message": "ToolExecutionContext present but runtime estimators incomplete",
        }

    return {
        "importable": True,
        "initialized": False,
        "status": "ready",
        "latency_ms": elapsed_ms,
        "message": "ML modules available (lazy runtime initializes on first inference)",
    }


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Liveness check",
    description="Returns the immediate liveness status and running version of the service.",
)
def liveness() -> HealthResponse:
    """Liveness probe indicating application process is active."""
    settings = get_settings()
    return HealthResponse(
        status="ok",
        environment=settings.app_env,
        version=settings.app_version,
    )


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    summary="Readiness check",
    description="Validates subsystem readiness (database connection, ML components). Returns HTTP 503 if any required subsystem is degraded.",
)
def readiness(response: Response) -> ReadinessResponse:
    """Readiness probe validating database and component health without leaking secrets."""
    settings = get_settings()

    # 1. Probe real database readiness
    db_ok, db_msg, db_latency = check_db_readiness()
    db_status = "ready" if db_ok else "unreachable"
    db_dialect = get_engine().dialect.name if db_ok else None

    # 2. Probe real ML runtime readiness
    ml_probe = check_ml_runtime_readiness()
    ml_ok = ml_probe["status"] != "unavailable"

    components = {
        "database": ReadinessComponent(
            status=db_status,
            latency_ms=db_latency,
            message=db_msg,
            dialect=db_dialect,
        ),
        "ml_pipeline": ReadinessComponent(
            status=ml_probe["status"],
            latency_ms=ml_probe["latency_ms"],
            message=ml_probe["message"],
        ),
        "models": ReadinessComponent(
            status="ready" if ml_probe["initialized"] else ("standby" if ml_probe["importable"] else "unavailable"),
            latency_ms=ml_probe["latency_ms"],
            message=ml_probe["message"],
        ),
    }

    is_overall_ready = db_ok and ml_ok
    if not is_overall_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status="ready" if is_overall_ready else "unready",
        environment=settings.app_env,
        version=settings.app_version,
        components=components,
    )
