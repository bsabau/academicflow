from __future__ import annotations

from datetime import UTC, datetime

import pytest

from academicflow.pipeline import launcher
from academicflow.pipeline.launcher import (
    LaunchResult,
    submit_manual_run,
    submit_topic_created_run,
)


@pytest.fixture
def captured(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    box: dict[str, object] = {}

    def _fake_submit(
        job_name: str, run_config: dict, tags: dict[str, str] | None = None
    ) -> LaunchResult:
        box["job_name"] = job_name
        box["config"] = run_config["resources"]["pipeline_config"]["config"]
        box["tags"] = tags
        return LaunchResult(run_id="r1", job_name=job_name)

    monkeypatch.setattr(launcher, "_submit", _fake_submit)
    return box


def _config(box: dict[str, object]) -> dict[str, object]:
    config = box["config"]
    assert isinstance(config, dict)
    return config


def test_manual_run_uses_watermark_window(
    captured: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        launcher,
        "_last_successful_finished_at",
        lambda _name: datetime(2026, 6, 8, 12, 0, tzinfo=UTC),
    )

    submit_manual_run(topic_name="T", topic_keywords=["k"])

    cfg = _config(captured)
    assert cfg["start_date"] == "2026-06-07"
    assert cfg["end_date"] == datetime.now(UTC).date().isoformat()
    tags = captured["tags"]
    assert isinstance(tags, dict)
    assert tags["window_start"] == "2026-06-07"


def test_manual_run_without_watermark_falls_back_to_seven_days(
    captured: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(launcher, "_last_successful_finished_at", lambda _name: None)

    submit_manual_run(topic_name="T", topic_keywords=["k"])

    cfg = _config(captured)
    today = datetime.now(UTC).date()
    assert cfg["start_date"] is not None
    start = datetime.strptime(str(cfg["start_date"]), "%Y-%m-%d").date()
    assert (today - start).days == 7
    assert cfg["end_date"] == today.isoformat()


def test_topic_created_run_is_bounded_and_keeps_max_papers(
    captured: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(launcher, "_last_successful_finished_at", lambda _name: None)

    submit_topic_created_run(topic_name="T", topic_keywords=["k"], max_papers=25)

    cfg = _config(captured)
    assert cfg["max_papers_per_run"] == 25
    assert cfg["start_date"] is not None
    assert cfg["end_date"] == datetime.now(UTC).date().isoformat()
