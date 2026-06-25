"""add literature_review_papers + literature_review_themes join tables

Revision ID: 0020
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "literature_review_papers",
        sa.Column(
            "review_id",
            sa.Integer(),
            sa.ForeignKey("literature_reviews.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "paper_id",
            sa.Integer(),
            sa.ForeignKey("papers.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_index(
        "ix_literature_review_papers_review_id",
        "literature_review_papers",
        ["review_id"],
    )

    op.create_table(
        "literature_review_themes",
        sa.Column(
            "review_id",
            sa.Integer(),
            sa.ForeignKey("literature_reviews.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "theme_id",
            sa.Integer(),
            sa.ForeignKey("themes.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_index(
        "ix_literature_review_themes_review_id",
        "literature_review_themes",
        ["review_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_literature_review_themes_review_id",
        table_name="literature_review_themes",
    )
    op.drop_table("literature_review_themes")
    op.drop_index(
        "ix_literature_review_papers_review_id",
        table_name="literature_review_papers",
    )
    op.drop_table("literature_review_papers")
