from unittest.mock import MagicMock, patch

import pytest

from academicflow.pipeline.launcher import (
    DagsterUnreachableError,
    submit_backfill,
)
from academicflow.storage.enums import PipelineSource


@pytest.fixture
def dagster_client():
    with patch("academicflow.pipeline.launcher._client") as factory:
        client = MagicMock()
        factory.return_value = client
        yield client


def test_submit_backfill_passes_expected_run_config(dagster_client) -> None:
    client = dagster_client
    client.submit_job_execution.return_value = "run-abc-123"

    result = submit_backfill(
        topic_name="Text-to-SQL",
        topic_keywords=["text to sql", "nl2sql"],
        start_date="2026-01-01",
        end_date="2026-05-13",
        max_papers=150,
        topic_operator="and",
        topic_search_field="title",
    )

    assert result.run_id == "run-abc-123"
    assert result.job_name == "backfill_topic_job"

    args, kwargs = client.submit_job_execution.call_args
    assert kwargs["job_name"] == "backfill_topic_job"
    cfg = kwargs["run_config"]["resources"]["pipeline_config"]["config"]
    assert cfg["topic_name"] == "Text-to-SQL"
    assert cfg["topic_keywords"] == ["text to sql", "nl2sql"]
    assert cfg["start_date"] == "2026-01-01"
    assert cfg["end_date"] == "2026-05-13"
    assert cfg["max_papers_per_run"] == 150
    assert cfg["topic_operator"] == "and"
    assert cfg["topic_search_field"] == "title"
    assert cfg["source"] == PipelineSource.BACKFILL.value
    assert kwargs["tags"] == {
        "topic": "Text-to-SQL",
        "source": PipelineSource.BACKFILL.value,
    }


def test_submit_backfill_translates_unreachable_dagster(dagster_client) -> None:
    dagster_client.submit_job_execution.side_effect = ConnectionError(
        "Connection refused"
    )

    with pytest.raises(DagsterUnreachableError):
        submit_backfill(topic_name="x", topic_keywords=["x"], start_date="2026-01-01")


def test_submit_backfill_translates_graphql_error(dagster_client) -> None:
    from dagster_graphql import DagsterGraphQLClientError

    dagster_client.submit_job_execution.side_effect = DagsterGraphQLClientError("nope")

    with pytest.raises(DagsterUnreachableError):
        submit_backfill(topic_name="x", topic_keywords=["x"], start_date="2026-01-01")
