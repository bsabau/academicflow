"""initial schema

Revision ID: 0001
"""

from collections.abc import Sequence

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import ARRAY

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "topics",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False, unique=True),
        sa.Column("keywords", ARRAY(sa.String()), nullable=False, server_default="{}"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    op.create_table(
        "papers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "topic_id",
            sa.Integer(),
            sa.ForeignKey("topics.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("arxiv_id", sa.String(64), nullable=False, unique=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("authors", ARRAY(sa.String()), nullable=False, server_default="{}"),
        sa.Column("abstract", sa.Text()),
        sa.Column("pdf_url", sa.Text()),
        sa.Column("full_text", sa.Text()),
        sa.Column("processed_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_papers_topic_id", "papers", ["topic_id"])
    op.create_index("ix_papers_arxiv_id", "papers", ["arxiv_id"])

    op.create_table(
        "chunks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "paper_id",
            sa.Integer(),
            sa.ForeignKey("papers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("embedding", Vector(768)),
    )
    op.create_index("ix_chunks_paper_id", "chunks", ["paper_id"])

    op.create_table(
        "synthesis_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "paper_id",
            sa.Integer(),
            sa.ForeignKey("papers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "topic_id",
            sa.Integer(),
            sa.ForeignKey("topics.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("methodology", sa.Text()),
        sa.Column("findings", sa.Text()),
        sa.Column("limitations", sa.Text()),
        sa.Column("confidence_score", sa.Float()),
        sa.Column(
            "is_human_verified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_synthesis_entries_paper_id", "synthesis_entries", ["paper_id"])
    op.create_index("ix_synthesis_entries_topic_id", "synthesis_entries", ["topic_id"])

    op.create_table(
        "contradictions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "paper_a_id",
            sa.Integer(),
            sa.ForeignKey("papers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "paper_b_id",
            sa.Integer(),
            sa.ForeignKey("papers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "topic_id",
            sa.Integer(),
            sa.ForeignKey("topics.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("description", sa.Text()),
        sa.Column("similarity_score", sa.Float()),
        sa.Column("is_confirmed", sa.Boolean()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_contradictions_paper_a_id", "contradictions", ["paper_a_id"])
    op.create_index("ix_contradictions_paper_b_id", "contradictions", ["paper_b_id"])
    op.create_index("ix_contradictions_topic_id", "contradictions", ["topic_id"])

    op.create_table(
        "pipeline_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "topic_id",
            sa.Integer(),
            sa.ForeignKey("topics.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("papers_scanned", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("papers_added", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_pipeline_runs_topic_id", "pipeline_runs", ["topic_id"])


def downgrade() -> None:
    op.drop_table("pipeline_runs")
    op.drop_table("contradictions")
    op.drop_table("synthesis_entries")
    op.drop_table("chunks")
    op.drop_table("papers")
    op.drop_table("topics")
    op.execute("DROP EXTENSION IF EXISTS vector")
