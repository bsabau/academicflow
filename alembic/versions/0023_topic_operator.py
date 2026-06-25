"""add operator column to topics

Revision ID: 0023
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "topics",
        sa.Column(
            "operator",
            sa.Text(),
            nullable=False,
            server_default="or",
        ),
    )
    op.create_check_constraint(
        "ck_topics_operator",
        "topics",
        "operator IN ('and', 'or')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_topics_operator", "topics", type_="check")
    op.drop_column("topics", "operator")
