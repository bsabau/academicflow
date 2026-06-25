"""order-independent unique index on contradiction pairs

Revision ID: 0025
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "uq_contradiction_pair",
        "contradictions",
        [
            sa.text("least(paper_a_id, paper_b_id)"),
            sa.text("greatest(paper_a_id, paper_b_id)"),
            "topic_id",
        ],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_contradiction_pair", table_name="contradictions")
