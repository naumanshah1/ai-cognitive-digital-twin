"""Persistent behavioural telemetry database model scoped strictly to registered users."""

from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Optional
from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.user import User


class BehavioralTelemetryRecord(Base):
    """Stores raw daily behavioural measurements owned by a registered user."""

    __tablename__ = "behavioral_telemetry"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    user_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
        nullable=False,
    )
    record_date: Mapped[date] = mapped_column(Date, nullable=False)

    # Raw behavioural measurements aligning with app.data_pipeline.schema.RAW_COLUMNS
    sleep_hours: Mapped[float] = mapped_column(Float, nullable=False)
    sleep_quality: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    focus_duration_hours: Mapped[float] = mapped_column(Float, nullable=False)
    screen_time_hours: Mapped[float] = mapped_column(Float, nullable=False)
    tasks_planned: Mapped[int] = mapped_column(Integer, nullable=False)
    tasks_completed: Mapped[int] = mapped_column(Integer, nullable=False)
    task_difficulty_avg: Mapped[float] = mapped_column(Float, nullable=False)
    work_session_duration_hours: Mapped[float] = mapped_column(Float, nullable=False)
    inactivity_duration_hours: Mapped[float] = mapped_column(Float, nullable=False)
    interruption_count: Mapped[int] = mapped_column(Integer, nullable=False)
    mood_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    perceived_stress: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    productivity_score: Mapped[float] = mapped_column(Float, nullable=False)

    # Human-friendly daily check-in & provenance metadata (Migration 006)
    data_source: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="user_reported",
        server_default="user_reported",
    )
    energy_level: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    stress_level_10: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    mood_label: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    breaks_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    distractions: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(String(2000), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    user: Mapped["User"] = relationship(
        "User", back_populates="telemetry_records"
    )

    __table_args__ = (
        UniqueConstraint("user_id", "event_id", name="uq_telemetry_user_event"),
        UniqueConstraint("user_id", "record_date", name="uq_telemetry_user_record_date"),
        Index("ix_telemetry_user_observed_at", "user_id", "observed_at"),
        Index("ix_telemetry_user_record_date", "user_id", "record_date"),
        Index("ix_telemetry_user_source_date", "user_id", "data_source", "record_date"),
        CheckConstraint(
            "data_source IN ('user_reported', 'synthetic_demo')",
            name="ck_telemetry_data_source",
        ),
        CheckConstraint(
            "energy_level IS NULL OR (energy_level >= 1 AND energy_level <= 10)",
            name="ck_telemetry_energy_level",
        ),
        CheckConstraint(
            "stress_level_10 IS NULL OR (stress_level_10 >= 1 AND stress_level_10 <= 10)",
            name="ck_telemetry_stress_level_10",
        ),
        CheckConstraint(
            "breaks_count IS NULL OR (breaks_count >= 0 AND breaks_count <= 30)",
            name="ck_telemetry_breaks_count",
        ),
        CheckConstraint("sleep_hours >= 0.0 AND sleep_hours <= 24.0", name="ck_telemetry_sleep_hours"),
        CheckConstraint(
            "sleep_quality IS NULL OR (sleep_quality >= 1 AND sleep_quality <= 5)",
            name="ck_telemetry_sleep_quality",
        ),
        CheckConstraint(
            "focus_duration_hours >= 0.0 AND focus_duration_hours <= 16.0",
            name="ck_telemetry_focus_duration",
        ),
        CheckConstraint(
            "screen_time_hours >= 0.0 AND screen_time_hours <= 24.0",
            name="ck_telemetry_screen_time",
        ),
        CheckConstraint("tasks_planned >= 0 AND tasks_planned <= 100", name="ck_telemetry_tasks_planned"),
        CheckConstraint(
            "tasks_completed >= 0 AND tasks_completed <= tasks_planned",
            name="ck_telemetry_tasks_completed",
        ),
        CheckConstraint(
            "task_difficulty_avg >= 1.0 AND task_difficulty_avg <= 5.0",
            name="ck_telemetry_task_difficulty",
        ),
        CheckConstraint(
            "work_session_duration_hours >= 0.0 AND work_session_duration_hours <= 16.0",
            name="ck_telemetry_work_session",
        ),
        CheckConstraint(
            "inactivity_duration_hours >= 0.0 AND inactivity_duration_hours <= work_session_duration_hours",
            name="ck_telemetry_inactivity",
        ),
        CheckConstraint(
            "interruption_count >= 0 AND interruption_count <= 200",
            name="ck_telemetry_interruptions",
        ),
        CheckConstraint(
            "mood_score IS NULL OR (mood_score >= 1 AND mood_score <= 5)",
            name="ck_telemetry_mood_score",
        ),
        CheckConstraint(
            "perceived_stress IS NULL OR (perceived_stress >= 1 AND perceived_stress <= 5)",
            name="ck_telemetry_perceived_stress",
        ),
        CheckConstraint(
            "productivity_score >= 0.0 AND productivity_score <= 100.0",
            name="ck_telemetry_productivity_score",
        ),
    )
