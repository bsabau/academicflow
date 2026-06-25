"""add finding_embedding to synthesis_entries

Revision ID: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "synthesis_entries",
        sa.Column("finding_embedding", Vector(768), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("synthesis_entries", "finding_embedding")
