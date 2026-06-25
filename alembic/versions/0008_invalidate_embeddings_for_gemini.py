"""invalidate embeddings for Gemini Embedding 2 migration

Revision ID: 0008
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("TRUNCATE TABLE chunks RESTART IDENTITY")
    op.execute("UPDATE synthesis_entries SET finding_embedding = NULL")


def downgrade() -> None:
    pass
