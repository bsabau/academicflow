"""add gemini_calls telemetry table

Revision ID: 0018
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "gemini_calls",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("skill_class", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column(
            "topic_id",
            sa.Integer(),
            sa.ForeignKey("topics.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "paper_id",
            sa.Integer(),
            sa.ForeignKey("papers.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_gemini_calls_skill_class", "gemini_calls", ["skill_class"])
    op.create_index("ix_gemini_calls_topic_id", "gemini_calls", ["topic_id"])
    op.create_index("ix_gemini_calls_paper_id", "gemini_calls", ["paper_id"])
    op.create_index("ix_gemini_calls_created_at", "gemini_calls", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_gemini_calls_created_at", table_name="gemini_calls")
    op.drop_index("ix_gemini_calls_paper_id", table_name="gemini_calls")
    op.drop_index("ix_gemini_calls_topic_id", table_name="gemini_calls")
    op.drop_index("ix_gemini_calls_skill_class", table_name="gemini_calls")
    op.drop_table("gemini_calls")
