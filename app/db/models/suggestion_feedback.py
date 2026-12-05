"""Persistent recommendation feedback status scoped strictly to registered users."""

from datetime import datetime, timezone
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SuggestionFeedbackRecord(Base):
    """Stores user completion or dismissal status for a recommendation rule/item."""

    __tablename__ = "suggestion_feedback"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    user_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    recommendation_id: Mapped[str] = mapped_column(String(96), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("user_id", "recommendation_id", name="uq_suggestion_feedback_user_rec"),
        Index("ix_suggestion_feedback_user_status", "user_id", "status"),
        CheckConstraint(
            "status IN ('active', 'completed', 'dismissed')",
            name="ck_suggestion_feedback_status",
        ),
    )
