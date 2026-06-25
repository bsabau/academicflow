"""add section_name to chunks

Revision ID: 0016
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "chunks",
        sa.Column("section_name", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("chunks", "section_name")
