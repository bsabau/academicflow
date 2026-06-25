from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest

from academicflow.pipeline import launcher
from academicflow.pipeline.launcher import (
    DagsterUnreachableError,
    submit_manual_run,
)
from academicflow.storage.enums import PipelineSource


@patch("academicflow.pipeline.launcher._client")
def test_submit_manual_run_passes_expected_run_config(
    mock_client_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = MagicMock()
    client.submit_job_execution.return_value = "run-manual-42"
    mock_client_factory.return_value = client
    monkeypatch.setattr(
        launcher,
        "_last_successful_finished_at",
        lambda _name: datetime(2026, 6, 8, 12, 0, tzinfo=UTC),
    )

    result = submit_manual_run(
        topic_name="Text-to-SQL",
        topic_keywords=["text to sql", "nl2sql"],
        topic_operator="and",
    )

    assert result.run_id == "run-manual-42"
    assert result.job_name == "daily_pipeline_job"

    kwargs = client.submit_job_execution.call_args.kwargs
    assert kwargs["job_name"] == "daily_pipeline_job"
    cfg = kwargs["run_config"]["resources"]["pipeline_config"]["config"]
    assert cfg["topic_name"] == "Text-to-SQL"
    assert cfg["topic_keywords"] == ["text to sql", "nl2sql"]
    assert cfg["source"] == PipelineSource.MANUAL.value
    assert cfg["topic_operator"] == "and"
    assert cfg["topic_search_field"] == "all"
    assert kwargs["tags"] == {
        "topic": "Text-to-SQL",
        "source": PipelineSource.MANUAL.value,
        "window_start": "2026-06-07",
        "window_end": datetime.now(UTC).date().isoformat(),
    }
    assert cfg["start_date"] == "2026-06-07"
    assert cfg["end_date"] == datetime.now(UTC).date().isoformat()
    assert "max_papers_per_run" not in cfg


@patch("academicflow.pipeline.launcher._client")
def test_submit_manual_run_handles_unreachable(
    mock_client_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = MagicMock()
    client.submit_job_execution.side_effect = ConnectionError("nope")
    mock_client_factory.return_value = client
    monkeypatch.setattr(launcher, "_last_successful_finished_at", lambda _name: None)

    with pytest.raises(DagsterUnreachableError):
        submit_manual_run(topic_name="x", topic_keywords=["k"])
