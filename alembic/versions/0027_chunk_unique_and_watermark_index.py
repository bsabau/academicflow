"""chunk (paper_id, chunk_index) uniqueness + watermark composite index

Revision ID: 0027
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_chunks_paper_chunk_index", "chunks", ["paper_id", "chunk_index"]
    )
    op.create_index(
        "ix_pipeline_runs_topic_status_finished",
        "pipeline_runs",
        ["topic_id", "status", "finished_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_pipeline_runs_topic_status_finished", table_name="pipeline_runs")
    op.drop_constraint("uq_chunks_paper_chunk_index", "chunks", type_="unique")
