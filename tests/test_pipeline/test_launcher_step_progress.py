from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from dagster_graphql import DagsterGraphQLClientError

from academicflow.pipeline import launcher


def _mock_client(monkeypatch: pytest.MonkeyPatch, payload: dict) -> MagicMock:
    client = MagicMock()
    client._execute.return_value = payload
    monkeypatch.setattr(launcher, "_client", lambda: client)
    return client


def test_parses_run_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_client(
        monkeypatch,
        {
            "runOrError": {
                "__typename": "Run",
                "status": "STARTED",
                "startTime": 100.0,
                "endTime": None,
                "executionPlan": {
                    "steps": [{"key": "fetch_new_papers"}, {"key": "log_pipeline_run"}]
                },
                "stepStats": [
                    {
                        "stepKey": "fetch_new_papers",
                        "status": "SUCCESS",
                        "startTime": 100.0,
                        "endTime": 102.5,
                    }
                ],
            }
        },
    )

    progress = launcher.fetch_run_step_progress("run-123")

    assert progress is not None
    assert progress.run_status == "STARTED"
    assert progress.planned_step_keys == ["fetch_new_papers", "log_pipeline_run"]
    assert progress.step_stats[0].step_key == "fetch_new_papers"
    assert progress.step_stats[0].end_time == 102.5


def test_unknown_run_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_client(
        monkeypatch,
        {"runOrError": {"__typename": "RunNotFoundError"}},
    )
    assert launcher.fetch_run_step_progress("gone") is None


def test_queued_run_without_plan_returns_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_client(
        monkeypatch,
        {
            "runOrError": {
                "__typename": "Run",
                "status": "QUEUED",
                "startTime": None,
                "endTime": None,
                "executionPlan": None,
                "stepStats": [],
            }
        },
    )
    assert launcher.fetch_run_step_progress("queued-run") is None


def test_graphql_error_maps_to_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    client = MagicMock()
    client._execute.side_effect = DagsterGraphQLClientError("boom")
    monkeypatch.setattr(launcher, "_client", lambda: client)

    with pytest.raises(launcher.DagsterUnreachableError):
        launcher.fetch_run_step_progress("run-123")
