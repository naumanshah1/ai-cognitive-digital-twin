"""Service layer for persisting and retrieving agent execution audit history."""

from datetime import date, datetime
from enum import Enum
import logging
import math
import uuid
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.db.models.history import AgentExecutionRecord
from app.db.models.user import User

logger = logging.getLogger(__name__)


def _sanitize_json_value(value: Any) -> Any:
    """Convert scientific / Pydantic / Enum values into strictly valid JSON structures."""
    if value is None or isinstance(value, (bool, str, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Enum):
        return _sanitize_json_value(value.value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if hasattr(value, "item") and callable(getattr(value, "item")):
        try:
            return _sanitize_json_value(value.item())
        except Exception:
            pass
    if isinstance(value, dict):
        return {str(k): _sanitize_json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_sanitize_json_value(item) for item in value]
    if hasattr(value, "model_dump") and callable(getattr(value, "model_dump")):
        return _sanitize_json_value(value.model_dump())
    return str(value)


class HistoryService:
    """Manages database persistence and retrieval of agent audit trails."""

    @staticmethod
    def create_record(
        db: Session,
        request_id: str,
        user_id: str,
        status: str,
        user_goal: str,
        provider: str,
        model: str,
        execution_mode: str,
        execution_latency: float,
        tools_called: List[Dict[str, Any]],
        findings_count: int,
        recommendations_count: int,
        simulation_performed: bool,
        verification_passed: bool,
        findings_summary: Optional[str] = None,
        error_category: Optional[str] = None,
        error_message: Optional[str] = None,
        provider_mode: Optional[str] = None,
        fallback_used: Optional[bool] = None,
        findings: Optional[List[Any]] = None,
        recommendations: Optional[List[Dict[str, Any]]] = None,
        simulation_result: Optional[Dict[str, Any]] = None,
        verification_details: Optional[Dict[str, Any]] = None,
        data_source: Optional[str] = None,
        training_data_source: Optional[str] = None,
        personalization_scope: Optional[str] = None,
        disclaimer: Optional[str] = None,
        error_detail: Optional[Dict[str, Any]] = None,
    ) -> Optional[AgentExecutionRecord]:
        """Safely creates and commits an agent execution record."""
        # Sanitize and bound fields to prevent DB column overflow
        bounded_goal = user_goal[:495] if user_goal else "No goal provided"
        bounded_error = error_message[:250] if error_message else None
        bounded_provider_mode = provider_mode[:95] if provider_mode else None
        record_id = f"exec_{uuid.uuid4().hex[:16]}"

        try:
            # Ensure referenced user exists to satisfy foreign key constraint
            user = db.get(User, user_id)
            if user is None:
                user = User(
                    id=user_id,
                    username=user_id,
                    display_name=user_id.replace("_", " ").title(),
                    is_active=True,
                )
                db.add(user)
                db.flush()

            record = AgentExecutionRecord(
                id=record_id,
                request_id=request_id,
                user_id=user_id,
                status=status,
                user_goal=bounded_goal,
                provider=provider,
                model=model,
                execution_mode=execution_mode,
                execution_latency=round(execution_latency, 4),
                tools_called=_sanitize_json_value(tools_called),
                findings_count=findings_count,
                recommendations_count=recommendations_count,
                simulation_performed=simulation_performed,
                verification_passed=verification_passed,
                findings_summary=findings_summary,
                error_category=error_category,
                error_message=bounded_error,
                provider_mode=bounded_provider_mode,
                fallback_used=fallback_used,
                findings=_sanitize_json_value(findings) if findings is not None else None,
                recommendations=(
                    _sanitize_json_value(recommendations)
                    if recommendations is not None
                    else None
                ),
                simulation_result=(
                    _sanitize_json_value(simulation_result)
                    if simulation_result is not None
                    else None
                ),
                verification_details=(
                    _sanitize_json_value(verification_details)
                    if verification_details is not None
                    else None
                ),
                data_source=data_source,
                training_data_source=training_data_source,
                personalization_scope=personalization_scope,
                disclaimer=disclaimer,
                error_detail=(
                    _sanitize_json_value(error_detail)
                    if error_detail is not None
                    else None
                ),
            )

            db.add(record)
            db.commit()
            db.refresh(record)
            return record
        except Exception as exc:
            db.rollback()
            logger.warning(
                "Failed to persist agent execution record (request_id=%s): %s",
                request_id,
                type(exc).__name__,
            )
            return None

    @staticmethod
    def get_user_history(
        db: Session,
        user_id: str,
        limit: int = 20,
        offset: int = 0,
    ) -> Tuple[List[AgentExecutionRecord], int]:
        """Retrieve paginated execution records belonging strictly to user_id."""
        # Bound limit to protect against oversized query loads
        safe_limit = max(1, min(limit, 100))
        safe_offset = max(0, offset)

        try:
            # Total count query
            count_stmt = (
                select(func.count())
                .select_from(AgentExecutionRecord)
                .where(AgentExecutionRecord.user_id == user_id)
            )
            total = db.scalar(count_stmt) or 0

            # Paginated items query
            items_stmt = (
                select(AgentExecutionRecord)
                .where(AgentExecutionRecord.user_id == user_id)
                .order_by(desc(AgentExecutionRecord.created_at))
                .limit(safe_limit)
                .offset(safe_offset)
            )
            records = list(db.scalars(items_stmt).all())
            return records, total
        except Exception as exc:
            logger.error("Error retrieving user history: %s", type(exc).__name__)
            return [], 0

    @staticmethod
    def get_record_by_request_id_admin(
        db: Session,
        request_id: str,
    ) -> Optional[AgentExecutionRecord]:
        """Retrieve any execution record by request_id for authorized admin inspection."""
        try:
            stmt = select(AgentExecutionRecord).where(
                AgentExecutionRecord.request_id == request_id,
            )
            return db.execute(stmt).scalar_one_or_none()
        except Exception as exc:
            logger.error("Error querying admin execution record by request_id: %s", type(exc).__name__)
            return None

    @staticmethod
    def get_record_by_request_id(
        db: Session,
        request_id: str,
        user_id: str,
    ) -> Optional[AgentExecutionRecord]:
        """Retrieve a specific record ensuring strict ownership enforcement."""
        try:
            stmt = select(AgentExecutionRecord).where(
                AgentExecutionRecord.request_id == request_id,
                AgentExecutionRecord.user_id == user_id,
            )
            return db.execute(stmt).scalar_one_or_none()
        except Exception as exc:
            logger.error("Error querying execution record by request_id: %s", type(exc).__name__)
            return None
