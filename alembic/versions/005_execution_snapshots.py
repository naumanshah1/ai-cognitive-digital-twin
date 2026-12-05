"""Add complete execution snapshot columns to agent_execution_records.

Revision ID: 005_execution_snapshots
Revises: 004_behavioral_telemetry
Create Date: 2026-11-29 23:26:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "005_execution_snapshots"
down_revision: Union[str, None] = "004_behavioral_telemetry"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_SNAPSHOT_COLUMNS = (
    ("provider_mode", sa.String(length=96)),
    ("fallback_used", sa.Boolean()),
    ("findings", sa.JSON()),
    ("recommendations", sa.JSON()),
    ("simulation_result", sa.JSON()),
    ("verification_details", sa.JSON()),
    ("data_source", sa.String(length=64)),
    ("training_data_source", sa.String(length=64)),
    ("personalization_scope", sa.String(length=64)),
    ("disclaimer", sa.Text()),
    ("error_detail", sa.JSON()),
)


def upgrade() -> None:
    for col_name, col_type in _SNAPSHOT_COLUMNS:
        op.add_column(
            "agent_execution_records",
            sa.Column(col_name, col_type, nullable=True),
        )


def downgrade() -> None:
    with op.batch_alter_table("agent_execution_records") as batch_op:
        for col_name, _ in reversed(_SNAPSHOT_COLUMNS):
            batch_op.drop_column(col_name)
