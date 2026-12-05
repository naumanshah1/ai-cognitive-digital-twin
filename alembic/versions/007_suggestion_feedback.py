"""Add suggestion_feedback table for user completion/dismissal persistence.

Revision ID: 007_suggestion_feedback
Revises: 006_daily_checkin_provenance
Create Date: 2026-12-03
"""

from alembic import op
import sqlalchemy as sa

revision = "007_suggestion_feedback"
down_revision = "006_daily_checkin_provenance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create suggestion_feedback table with strict user ownership constraints."""
    op.create_table(
        "suggestion_feedback",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("recommendation_id", sa.String(length=96), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('active', 'completed', 'dismissed')",
            name="ck_suggestion_feedback_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "recommendation_id", name="uq_suggestion_feedback_user_rec"),
    )
    op.create_index("ix_suggestion_feedback_id", "suggestion_feedback", ["id"], unique=False)
    op.create_index("ix_suggestion_feedback_user_id", "suggestion_feedback", ["user_id"], unique=False)
    op.create_index(
        "ix_suggestion_feedback_user_status",
        "suggestion_feedback",
        ["user_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    """Drop suggestion_feedback table cleanly."""
    op.drop_index("ix_suggestion_feedback_user_status", table_name="suggestion_feedback")
    op.drop_index("ix_suggestion_feedback_user_id", table_name="suggestion_feedback")
    op.drop_index("ix_suggestion_feedback_id", table_name="suggestion_feedback")
    op.drop_table("suggestion_feedback")
