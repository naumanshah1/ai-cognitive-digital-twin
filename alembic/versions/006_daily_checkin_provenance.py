"""Add daily check-in questionnaire fields and sample-data provenance tracking.

Revision ID: 006_daily_checkin_provenance
Revises: 005_execution_snapshots
Create Date: 2026-12-03
"""

from alembic import op
import sqlalchemy as sa

revision = "006_daily_checkin_provenance"
down_revision = "005_execution_snapshots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Extend behavioral_telemetry with check-in reflection fields and data_source provenance."""
    with op.batch_alter_table("behavioral_telemetry") as batch_op:
        batch_op.add_column(
            sa.Column(
                "data_source",
                sa.String(length=32),
                nullable=False,
                server_default="user_reported",
            )
        )
        batch_op.add_column(sa.Column("energy_level", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("stress_level_10", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("mood_label", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("breaks_count", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("distractions", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("notes", sa.String(length=2000), nullable=True))
        batch_op.create_check_constraint(
            "ck_telemetry_data_source",
            "data_source IN ('user_reported', 'synthetic_demo')",
        )
        batch_op.create_check_constraint(
            "ck_telemetry_energy_level",
            "energy_level IS NULL OR (energy_level >= 1 AND energy_level <= 10)",
        )
        batch_op.create_check_constraint(
            "ck_telemetry_stress_level_10",
            "stress_level_10 IS NULL OR (stress_level_10 >= 1 AND stress_level_10 <= 10)",
        )
        batch_op.create_check_constraint(
            "ck_telemetry_breaks_count",
            "breaks_count IS NULL OR (breaks_count >= 0 AND breaks_count <= 30)",
        )
        batch_op.create_index(
            "ix_telemetry_user_source_date",
            ["user_id", "data_source", "record_date"],
            unique=False,
        )

    op.execute(
        "UPDATE behavioral_telemetry SET data_source = 'synthetic_demo' "
        "WHERE event_id LIKE 'synth_demo_%'"
    )


def downgrade() -> None:
    """Remove daily check-in metadata and provenance columns."""
    with op.batch_alter_table("behavioral_telemetry") as batch_op:
        batch_op.drop_index("ix_telemetry_user_source_date")
        batch_op.drop_constraint("ck_telemetry_breaks_count", type_="check")
        batch_op.drop_constraint("ck_telemetry_stress_level_10", type_="check")
        batch_op.drop_constraint("ck_telemetry_energy_level", type_="check")
        batch_op.drop_constraint("ck_telemetry_data_source", type_="check")
        batch_op.drop_column("notes")
        batch_op.drop_column("distractions")
        batch_op.drop_column("breaks_count")
        batch_op.drop_column("mood_label")
        batch_op.drop_column("stress_level_10")
        batch_op.drop_column("energy_level")
        batch_op.drop_column("data_source")
