"""Create persistent behavioral_telemetry table for registered users.

Revision ID: 004_behavioral_telemetry
Revises: 003_security_hardening
Create Date: 2026-11-29 09:38:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "004_behavioral_telemetry"
down_revision: Union[str, None] = "003_security_hardening"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "behavioral_telemetry",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("event_id", sa.String(length=128), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("record_date", sa.Date(), nullable=False),
        sa.Column("sleep_hours", sa.Float(), nullable=False),
        sa.Column("sleep_quality", sa.Integer(), nullable=True),
        sa.Column("focus_duration_hours", sa.Float(), nullable=False),
        sa.Column("screen_time_hours", sa.Float(), nullable=False),
        sa.Column("tasks_planned", sa.Integer(), nullable=False),
        sa.Column("tasks_completed", sa.Integer(), nullable=False),
        sa.Column("task_difficulty_avg", sa.Float(), nullable=False),
        sa.Column("work_session_duration_hours", sa.Float(), nullable=False),
        sa.Column("inactivity_duration_hours", sa.Float(), nullable=False),
        sa.Column("interruption_count", sa.Integer(), nullable=False),
        sa.Column("mood_score", sa.Integer(), nullable=True),
        sa.Column("perceived_stress", sa.Integer(), nullable=True),
        sa.Column("productivity_score", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("sleep_hours >= 0.0 AND sleep_hours <= 24.0", name="ck_telemetry_sleep_hours"),
        sa.CheckConstraint(
            "sleep_quality IS NULL OR (sleep_quality >= 1 AND sleep_quality <= 5)",
            name="ck_telemetry_sleep_quality",
        ),
        sa.CheckConstraint(
            "focus_duration_hours >= 0.0 AND focus_duration_hours <= 16.0",
            name="ck_telemetry_focus_duration",
        ),
        sa.CheckConstraint(
            "screen_time_hours >= 0.0 AND screen_time_hours <= 24.0",
            name="ck_telemetry_screen_time",
        ),
        sa.CheckConstraint("tasks_planned >= 0 AND tasks_planned <= 100", name="ck_telemetry_tasks_planned"),
        sa.CheckConstraint(
            "tasks_completed >= 0 AND tasks_completed <= tasks_planned",
            name="ck_telemetry_tasks_completed",
        ),
        sa.CheckConstraint(
            "task_difficulty_avg >= 1.0 AND task_difficulty_avg <= 5.0",
            name="ck_telemetry_task_difficulty",
        ),
        sa.CheckConstraint(
            "work_session_duration_hours >= 0.0 AND work_session_duration_hours <= 16.0",
            name="ck_telemetry_work_session",
        ),
        sa.CheckConstraint(
            "inactivity_duration_hours >= 0.0 AND inactivity_duration_hours <= work_session_duration_hours",
            name="ck_telemetry_inactivity",
        ),
        sa.CheckConstraint(
            "interruption_count >= 0 AND interruption_count <= 200",
            name="ck_telemetry_interruptions",
        ),
        sa.CheckConstraint(
            "mood_score IS NULL OR (mood_score >= 1 AND mood_score <= 5)",
            name="ck_telemetry_mood_score",
        ),
        sa.CheckConstraint(
            "perceived_stress IS NULL OR (perceived_stress >= 1 AND perceived_stress <= 5)",
            name="ck_telemetry_perceived_stress",
        ),
        sa.CheckConstraint(
            "productivity_score >= 0.0 AND productivity_score <= 100.0",
            name="ck_telemetry_productivity_score",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "event_id", name="uq_telemetry_user_event"),
        sa.UniqueConstraint("user_id", "record_date", name="uq_telemetry_user_record_date"),
    )
    op.create_index("ix_behavioral_telemetry_id", "behavioral_telemetry", ["id"], unique=False)
    op.create_index("ix_behavioral_telemetry_user_id", "behavioral_telemetry", ["user_id"], unique=False)
    op.create_index("ix_behavioral_telemetry_observed_at", "behavioral_telemetry", ["observed_at"], unique=False)
    op.create_index("ix_telemetry_user_observed_at", "behavioral_telemetry", ["user_id", "observed_at"], unique=False)
    op.create_index("ix_telemetry_user_record_date", "behavioral_telemetry", ["user_id", "record_date"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_telemetry_user_record_date", table_name="behavioral_telemetry")
    op.drop_index("ix_telemetry_user_observed_at", table_name="behavioral_telemetry")
    op.drop_index("ix_behavioral_telemetry_observed_at", table_name="behavioral_telemetry")
    op.drop_index("ix_behavioral_telemetry_user_id", table_name="behavioral_telemetry")
    op.drop_index("ix_behavioral_telemetry_id", table_name="behavioral_telemetry")
    op.drop_table("behavioral_telemetry")
