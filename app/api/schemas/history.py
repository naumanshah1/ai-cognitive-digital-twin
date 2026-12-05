"""Agent execution history schemas."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class HistoryItem(BaseModel):
    """Summarized execution history entry."""

    id: str = Field(..., description="Unique record identifier")
    request_id: str = Field(..., description="Correlated request identifier")
    user_id: str = Field(..., description="Target user identifier")
    status: str = Field(..., description="Execution status")
    user_goal: str = Field(..., description="Sanitized inquiry / goal")
    provider: str = Field(..., description="LLM provider name")
    model: str = Field(..., description="Model identifier")
    execution_mode: str = Field(..., description="Execution mode")
    execution_latency: float = Field(..., description="Duration in seconds")
    findings_count: int = Field(0, description="Number of evidence findings")
    recommendations_count: int = Field(0, description="Number of recommendations generated")
    simulation_performed: bool = Field(False, description="Whether simulation was evaluated")
    verification_passed: bool = Field(False, description="Verification outcome")
    error_category: Optional[str] = Field(None, description="Safe error category if failed")
    findings_summary: Optional[str] = Field(None, description="Summary of findings")
    created_at: datetime = Field(..., description="Timestamp of execution")


class HistoryListResponse(BaseModel):
    """Paginated response containing agent execution history."""

    total: int = Field(..., description="Total available records matching filter")
    limit: int = Field(..., description="Page limit applied")
    offset: int = Field(..., description="Page offset applied")
    items: List[HistoryItem] = Field(..., description="Execution history records")


class HistoryDetailResponse(HistoryItem):
    """Detailed execution history entry including complete persisted snapshot & tool trace."""

    snapshot_complete: bool = Field(
        False,
        description="True when full execution snapshot fields were persisted alongside summary columns",
    )
    provider_mode: Optional[str] = Field(
        None, description="Exact provider and fallback mode string recorded during execution"
    )
    fallback_used: Optional[bool] = Field(
        None, description="True if provider/synthesis deterministic fallback ran; null for legacy records"
    )
    tools_called: List[Dict[str, Any]] = Field(
        default_factory=list, description="Telemetry of tools executed"
    )
    findings: Optional[List[Any]] = Field(
        None, description="Structured findings list persisted from execution; null for legacy records"
    )
    recommendations: Optional[List[Dict[str, Any]]] = Field(
        None, description="Structured recommendations and supporting evidence; null for legacy records"
    )
    simulation_result: Optional[Dict[str, Any]] = Field(
        None, description="Counterfactual what-if simulation snapshot if performed"
    )
    verification: Optional[Dict[str, Any]] = Field(
        None, description="Persisted verification diagnostics and status; null for legacy records"
    )
    data_source: Optional[str] = Field(
        None, description="Recorded input observation provenance when captured in audit telemetry"
    )
    training_data_source: Optional[str] = Field(
        None, description="Recorded model training provenance when captured in audit telemetry"
    )
    personalization_scope: Optional[str] = Field(
        None, description="Recorded personalization scope when captured in audit telemetry"
    )
    disclaimer: Optional[str] = Field(
        None, description="Recorded non-clinical disclaimer & caveats; null for legacy records"
    )
    error_message: Optional[str] = Field(None, description="Safe error message if failed")
    error: Optional[Dict[str, Any]] = Field(
        None, description="Structured error category and diagnostic message if failed"
    )
