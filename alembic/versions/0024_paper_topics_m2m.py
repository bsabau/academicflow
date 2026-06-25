"""many-to-many paper<->topic via paper_topics

Revision ID: 0024
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "paper_topics",
        sa.Column(
            "paper_id",
            sa.Integer(),
            sa.ForeignKey("papers.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "topic_id",
            sa.Integer(),
            sa.ForeignKey("topics.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "is_human_verified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "attached_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_paper_topics_topic_id", "paper_topics", ["topic_id"])

    op.drop_index("ix_synthesis_entries_topic_id", table_name="synthesis_entries")
    op.drop_constraint(
        "synthesis_entries_topic_id_fkey",
        "synthesis_entries",
        type_="foreignkey",
    )
    op.drop_column("synthesis_entries", "topic_id")
    op.drop_column("synthesis_entries", "is_human_verified")
    op.create_unique_constraint(
        "uq_synthesis_entries_paper_id",
        "synthesis_entries",
        ["paper_id"],
    )

    op.drop_index("ix_papers_topic_id", table_name="papers")
    op.drop_constraint("papers_topic_id_fkey", "papers", type_="foreignkey")
    op.drop_column("papers", "topic_id")


def downgrade() -> None:
    op.add_column(
        "papers",
        sa.Column("topic_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "papers_topic_id_fkey",
        "papers",
        "topics",
        ["topic_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_papers_topic_id", "papers", ["topic_id"])

    op.drop_constraint(
        "uq_synthesis_entries_paper_id",
        "synthesis_entries",
        type_="unique",
    )
    op.add_column(
        "synthesis_entries",
        sa.Column(
            "is_human_verified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "synthesis_entries",
        sa.Column("topic_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "synthesis_entries_topic_id_fkey",
        "synthesis_entries",
        "topics",
        ["topic_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index(
        "ix_synthesis_entries_topic_id",
        "synthesis_entries",
        ["topic_id"],
    )

    op.drop_index("ix_paper_topics_topic_id", table_name="paper_topics")
    op.drop_table("paper_topics")
