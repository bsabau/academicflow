"""add dagster_run_id to pipeline_runs

Revision ID: 0006
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "pipeline_runs",
        sa.Column("dagster_run_id", sa.String(length=64), nullable=True),
    )
    op.create_unique_constraint(
        "uq_pipeline_runs_dagster_run_id", "pipeline_runs", ["dagster_run_id"]
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_pipeline_runs_dagster_run_id", "pipeline_runs", type_="unique"
    )
    op.drop_column("pipeline_runs", "dagster_run_id")
