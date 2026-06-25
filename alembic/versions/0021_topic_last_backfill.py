"""add last_backfill_* columns to topics

Revision ID: 0021
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "topics",
        sa.Column("last_backfill_start", sa.Date(), nullable=True),
    )
    op.add_column(
        "topics",
        sa.Column("last_backfill_end", sa.Date(), nullable=True),
    )
    op.add_column(
        "topics",
        sa.Column("last_backfill_cap", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("topics", "last_backfill_cap")
    op.drop_column("topics", "last_backfill_end")
    op.drop_column("topics", "last_backfill_start")
