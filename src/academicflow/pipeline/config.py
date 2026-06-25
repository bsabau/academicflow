from __future__ import annotations

from dagster import ConfigurableResource
from pydantic import Field

from academicflow.storage.enums import PipelineSource


class PipelineConfig(ConfigurableResource):
    topic_name: str = "LLM Evaluation"
    topic_keywords: list[str] = Field(
        default_factory=lambda: [
            "large language model",
            "evaluation",
            "benchmark",
        ]
    )
    max_papers_per_run: int | None = None

    start_date: str | None = None
    end_date: str | None = None

    source: str = PipelineSource.SCHEDULED.value

    topic_operator: str = "or"

    topic_search_field: str = "all"
