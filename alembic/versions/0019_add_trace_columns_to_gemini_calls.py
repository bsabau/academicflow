"""add prompt_text + response_text columns to gemini_calls

Revision ID: 0019
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "gemini_calls",
        sa.Column("prompt_text", sa.Text(), nullable=True),
    )
    op.add_column(
        "gemini_calls",
        sa.Column("response_text", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("gemini_calls", "response_text")
    op.drop_column("gemini_calls", "prompt_text")
