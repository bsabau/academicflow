"""add detection_method to contradictions

Revision ID: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "contradictions",
        sa.Column("detection_method", sa.String(length=32), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("contradictions", "detection_method")
