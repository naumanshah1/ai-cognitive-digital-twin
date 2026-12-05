"""Safe user-facing conversational AI ("Ask Your Twin") schemas."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class TwinChatMessage(BaseModel):
    """Single recent conversation message supplied for conversational continuity."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=1200)


class TwinAskRequest(BaseModel):
    """Sanitized user request for conversational interaction with Cognitive Twin."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(..., min_length=3, max_length=800)
    conversation_history: List[TwinChatMessage] = Field(default_factory=list, max_length=8)
    simulation_params: Optional[Dict[str, float]] = Field(default=None)
    source_filter: Literal["all", "user_reported", "synthetic_demo"] = "all"


class TwinPracticalStep(BaseModel):
    """User-friendly practical suggestion extracted from an AI Twin turn."""

    title: str
    action: str
    reason: Optional[str] = None


class TwinSimulationPreview(BaseModel):
    """Hypothetical model calculation summary when a question explores what-if changes."""

    baseline_score: Optional[float] = None
    projected_score: Optional[float] = None
    delta_points: Optional[float] = None
    disclaimer: str


class TwinAskResponse(BaseModel):
    """Clean, jargon-free AI response strictly for the authenticated owner."""

    request_id: str
    question: str
    answer: str
    highlights: List[str] = Field(default_factory=list)
    practical_next_steps: List[TwinPracticalStep] = Field(default_factory=list)
    simulation_preview: Optional[TwinSimulationPreview] = None
    response_mode: Literal["ai", "fallback", "insufficient_data", "clarification"]
    fallback_notice: Optional[str] = None
    data_provenance: Literal["user_reported", "synthetic_demo", "mixed", "unknown"]
    provenance_label: str
    provenance_note: str
    non_clinical_note: str
    created_at: datetime


class TwinConversationItem(BaseModel):
    """Previously executed Ask Your Twin conversation turn belonging strictly to the caller."""

    request_id: str
    question: str
    answer: str
    highlights: List[str] = Field(default_factory=list)
    response_mode: Literal["ai", "fallback", "insufficient_data", "clarification"]
    data_provenance: str
    created_at: datetime


class TwinConversationListResponse(BaseModel):
    """Recent Ask Your Twin conversation items for the caller."""

    items: List[TwinConversationItem] = Field(default_factory=list)
