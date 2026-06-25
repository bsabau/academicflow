"""add gemini_file_uri + gemini_file_uploaded_at to papers

Revision ID: 0010
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("papers", sa.Column("gemini_file_uri", sa.Text(), nullable=True))
    op.add_column(
        "papers",
        sa.Column("gemini_file_uploaded_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("papers", "gemini_file_uploaded_at")
    op.drop_column("papers", "gemini_file_uri")
