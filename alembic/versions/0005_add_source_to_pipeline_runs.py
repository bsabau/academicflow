"""add source to pipeline_runs

Revision ID: 0005
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "pipeline_runs",
        sa.Column(
            "source",
            sa.String(length=32),
            nullable=False,
            server_default="scheduled",
        ),
    )


def downgrade() -> None:
    op.drop_column("pipeline_runs", "source")
