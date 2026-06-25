"""topics.search_field — per-topic ArXiv search field (title/abstract/all)

Revision ID: 0028
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "topics",
        sa.Column(
            "search_field",
            sa.Text(),
            nullable=False,
            server_default="all",
        ),
    )
    op.create_check_constraint(
        "ck_topics_search_field",
        "topics",
        "search_field IN ('title', 'abstract', 'all')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_topics_search_field", "topics", type_="check")
    op.drop_column("topics", "search_field")
