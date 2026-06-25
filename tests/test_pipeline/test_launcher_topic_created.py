from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest

from academicflow.pipeline import launcher
from academicflow.pipeline.launcher import (
    DagsterUnreachableError,
    submit_topic_created_run,
)
from academicflow.storage.enums import PipelineSource


@pytest.fixture
def no_watermark(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(launcher, "_last_successful_finished_at", lambda _name: None)


@patch("academicflow.pipeline.launcher._client")
def test_submit_topic_created_run_passes_expected_run_config(
    mock_client_factory, no_watermark: None
) -> None:
    client = MagicMock()
    client.submit_job_execution.return_value = "run-xyz-9"
    mock_client_factory.return_value = client

    result = submit_topic_created_run(
        topic_name="Text-to-SQL",
        topic_keywords=["text to sql", "nl2sql"],
        topic_operator="or",
    )

    assert result.run_id == "run-xyz-9"
    assert result.job_name == "daily_pipeline_job"

    args, kwargs = client.submit_job_execution.call_args
    assert kwargs["job_name"] == "daily_pipeline_job"
    cfg = kwargs["run_config"]["resources"]["pipeline_config"]["config"]
    assert cfg["topic_name"] == "Text-to-SQL"
    assert cfg["topic_keywords"] == ["text to sql", "nl2sql"]
    assert cfg["source"] == PipelineSource.TOPIC_CREATED.value
    assert cfg["topic_operator"] == "or"
    assert cfg["topic_search_field"] == "all"
    today = datetime.now(UTC).date()
    week_ago = (today - timedelta(days=7)).isoformat()
    assert kwargs["tags"] == {
        "topic": "Text-to-SQL",
        "source": PipelineSource.TOPIC_CREATED.value,
        "window_start": week_ago,
        "window_end": today.isoformat(),
    }
    assert cfg["start_date"] == week_ago
    assert cfg["end_date"] == today.isoformat()
    assert "max_papers_per_run" not in cfg


@patch("academicflow.pipeline.launcher._client")
def test_submit_topic_created_run_forwards_max_papers_cap(
    mock_client_factory, no_watermark: None
) -> None:
    client = MagicMock()
    client.submit_job_execution.return_value = "run-xyz-10"
    mock_client_factory.return_value = client

    submit_topic_created_run(topic_name="x", topic_keywords=["k"], max_papers=150)

    cfg = client.submit_job_execution.call_args.kwargs["run_config"]["resources"][
        "pipeline_config"
    ]["config"]
    assert cfg["max_papers_per_run"] == 150


@patch("academicflow.pipeline.launcher._client")
def test_submit_topic_created_run_handles_unreachable(
    mock_client_factory, no_watermark: None
) -> None:
    client = MagicMock()
    client.submit_job_execution.side_effect = ConnectionError("nope")
    mock_client_factory.return_value = client

    with pytest.raises(DagsterUnreachableError):
        submit_topic_created_run(topic_name="x", topic_keywords=["k"])
