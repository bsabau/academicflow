from datetime import UTC, datetime, timedelta, timezone

from dagster import build_schedule_context

from academicflow.pipeline import definitions as pipeline_definitions
from academicflow.pipeline import defs
from academicflow.storage.enums import PipelineSource

EXPECTED_ASSETS = {
    "fetch_new_papers",
    "filter_processed",
    "ensure_paper_rows",
    "run_extraction_agent",
    "generate_embeddings",
    "run_contradiction_agent",
    "log_pipeline_run",
}


def test_all_seven_assets_registered() -> None:
    graph = defs.resolve_asset_graph()
    actual = {k.to_user_string() for k in graph.get_all_asset_keys()}
    assert actual == EXPECTED_ASSETS


def test_asset_dependency_chain() -> None:
    graph = defs.resolve_asset_graph()
    log_node = next(
        n
        for n in graph.get_all_asset_keys()
        if n.to_user_string() == "log_pipeline_run"
    )
    parents = {k.to_user_string() for k in graph.get(log_node).parent_keys}
    assert {
        "fetch_new_papers",
        "ensure_paper_rows",
        "run_extraction_agent",
        "generate_embeddings",
        "run_contradiction_agent",
    }.issubset(parents)


def test_daily_job_selects_all_assets() -> None:
    job = next(j for j in defs.jobs if j.name == "daily_pipeline_job")
    selected = {
        k.to_user_string() for k in job.selection.resolve(defs.resolve_asset_graph())
    }
    assert selected == EXPECTED_ASSETS


def test_backfill_job_registered_and_selects_all_assets() -> None:
    job = next(j for j in defs.jobs if j.name == "backfill_topic_job")
    selected = {
        k.to_user_string() for k in job.selection.resolve(defs.resolve_asset_graph())
    }
    assert selected == EXPECTED_ASSETS


def test_daily_schedule_runs_at_0900() -> None:
    schedule = next(s for s in defs.schedules if s.name == "daily_schedule")
    assert schedule.cron_schedule == "0 9 * * *"
    assert schedule.job_name == "daily_pipeline_job"


def test_required_resources_are_bound() -> None:
    assert {"db", "pipeline_config"}.issubset(set(defs.resources.keys()))


def test_run_failure_sensor_registered_for_both_jobs() -> None:
    sensor = next(s for s in defs.sensors if s.name == "mark_pipeline_run_failed")
    monitored = {j.name for j in sensor._monitored_jobs}
    assert {"daily_pipeline_job", "backfill_topic_job"}.issubset(monitored)


def test_run_canceled_sensor_registered_for_both_jobs() -> None:
    sensor = next(s for s in defs.sensors if s.name == "mark_pipeline_run_canceled")
    monitored = {j.name for j in sensor._monitored_jobs}
    assert {"daily_pipeline_job", "backfill_topic_job"}.issubset(monitored)


def test_daily_schedule_yields_one_run_per_topic(monkeypatch) -> None:
    monkeypatch.setattr(
        pipeline_definitions,
        "_list_topics_for_scheduling",
        lambda: [
            (1, "Topic A", ["alpha", "beta"], "or", "all", None),
            (2, "Topic B", ["gamma"], "and", "all", None),
        ],
    )
    ctx = build_schedule_context(
        scheduled_execution_time=datetime(2026, 5, 14, 9, 0, tzinfo=UTC)
    )
    schedule_def = next(s for s in defs.schedules if s.name == "daily_schedule")
    result = schedule_def.evaluate_tick(ctx)

    requests = list(result.run_requests or [])
    assert len(requests) == 2
    topic_names = [
        r.run_config["resources"]["pipeline_config"]["config"]["topic_name"]
        for r in requests
    ]
    assert topic_names == ["Topic A", "Topic B"]
    run_keys = {r.run_key for r in requests}
    assert len(run_keys) == 2
    for r in requests:
        assert "2026-05-14T09:00:00+00:00" in (r.run_key or "")


def test_daily_schedule_skips_when_no_topics(monkeypatch) -> None:
    monkeypatch.setattr(pipeline_definitions, "_list_topics_for_scheduling", lambda: [])
    ctx = build_schedule_context(
        scheduled_execution_time=datetime(2026, 5, 14, 9, 0, tzinfo=UTC)
    )
    schedule_def = next(s for s in defs.schedules if s.name == "daily_schedule")
    result = schedule_def.evaluate_tick(ctx)

    assert not result.run_requests
    assert result.skip_message and "No active topics" in result.skip_message


_LAST_FINISHED = datetime(2026, 5, 12, 8, 30, tzinfo=UTC)


class _FakeTopic:
    def __init__(
        self, tid: int, name: str, keywords: list[str], is_paused: bool
    ) -> None:
        self.id = tid
        self.name = name
        self.keywords = keywords
        self.is_paused = is_paused
        self.operator = "or"
        self.search_field = "all"


class _FakeTopicRepo:
    def __init__(self, _session: object) -> None:
        pass

    def get_all(self) -> list[_FakeTopic]:
        return [
            _FakeTopic(1, "Active", ["a"], False),
            _FakeTopic(2, "Paused", ["p"], True),
            _FakeTopic(3, "Also Active", ["b"], False),
        ]


class _FakeRunRepo:
    def __init__(self, _session: object) -> None:
        pass

    def get_last_successful_for_topic(self, topic_id: int):
        if topic_id == 1:
            return type("R", (), {"finished_at": _LAST_FINISHED})()
        return None


class _FakeSession:
    def __init__(self, _engine: object) -> None:
        pass

    def __enter__(self) -> "_FakeSession":
        return self

    def __exit__(self, *exc: object) -> None:
        pass


def test_list_topics_for_scheduling_drops_paused(monkeypatch) -> None:
    monkeypatch.setattr(pipeline_definitions, "create_engine", lambda _url: object())
    monkeypatch.setattr(pipeline_definitions, "Session", _FakeSession)
    monkeypatch.setattr(pipeline_definitions, "TopicRepository", _FakeTopicRepo)
    monkeypatch.setattr(pipeline_definitions, "PipelineRunRepository", _FakeRunRepo)
    monkeypatch.setenv("DATABASE_URL", "postgresql://stub")

    result = pipeline_definitions._list_topics_for_scheduling()
    assert result == [
        (1, "Active", ["a"], "or", "all", _LAST_FINISHED),
        (3, "Also Active", ["b"], "or", "all", None),
    ]


def test_daily_schedule_skips_when_all_paused(monkeypatch) -> None:
    monkeypatch.setattr(pipeline_definitions, "_list_topics_for_scheduling", lambda: [])
    ctx = build_schedule_context(
        scheduled_execution_time=datetime(2026, 5, 14, 9, 0, tzinfo=UTC)
    )
    schedule_def = next(s for s in defs.schedules if s.name == "daily_schedule")
    result = schedule_def.evaluate_tick(ctx)

    assert not result.run_requests
    assert result.skip_message and "paused" in result.skip_message.lower()


def test_daily_schedule_run_config_shape(monkeypatch) -> None:
    monkeypatch.setattr(
        pipeline_definitions,
        "_list_topics_for_scheduling",
        lambda: [(7, "Text-to-SQL", ["text to sql", "nl2sql"], "and", "title", None)],
    )
    ctx = build_schedule_context(
        scheduled_execution_time=datetime(2026, 5, 14, 9, 0, tzinfo=UTC)
    )
    schedule_def = next(s for s in defs.schedules if s.name == "daily_schedule")
    result = schedule_def.evaluate_tick(ctx)
    request = list(result.run_requests)[0]

    cfg = request.run_config["resources"]["pipeline_config"]["config"]
    assert cfg["topic_name"] == "Text-to-SQL"
    assert cfg["topic_keywords"] == ["text to sql", "nl2sql"]
    assert cfg["topic_operator"] == "and"
    assert cfg["topic_search_field"] == "title"
    assert cfg["source"] == PipelineSource.SCHEDULED.value
    assert request.tags["topic"] == "Text-to-SQL"
    assert request.tags["source"] == PipelineSource.SCHEDULED.value


def test_daily_schedule_window_uses_last_success_minus_one_day(monkeypatch) -> None:
    last_finished = datetime(2026, 5, 12, 14, 3, tzinfo=UTC)
    monkeypatch.setattr(
        pipeline_definitions,
        "_list_topics_for_scheduling",
        lambda: [(1, "Topic A", ["alpha"], "or", "all", last_finished)],
    )
    ctx = build_schedule_context(
        scheduled_execution_time=datetime(2026, 5, 14, 9, 0, tzinfo=UTC)
    )
    schedule_def = next(s for s in defs.schedules if s.name == "daily_schedule")
    request = list(schedule_def.evaluate_tick(ctx).run_requests)[0]

    cfg = request.run_config["resources"]["pipeline_config"]["config"]
    assert cfg["start_date"] == "2026-05-11"
    assert cfg["end_date"] == "2026-05-14"
    assert request.tags["window_start"] == "2026-05-11"
    assert request.tags["window_end"] == "2026-05-14"
    assert "2026-05-11" in (request.run_key or "")


def test_daily_schedule_window_brand_new_topic_uses_yesterday(monkeypatch) -> None:
    monkeypatch.setattr(
        pipeline_definitions,
        "_list_topics_for_scheduling",
        lambda: [(9, "Fresh", ["k"], "or", "all", None)],
    )
    ctx = build_schedule_context(
        scheduled_execution_time=datetime(2026, 5, 14, 9, 0, tzinfo=UTC)
    )
    schedule_def = next(s for s in defs.schedules if s.name == "daily_schedule")
    request = list(schedule_def.evaluate_tick(ctx).run_requests)[0]

    cfg = request.run_config["resources"]["pipeline_config"]["config"]
    assert cfg["start_date"] == "2026-05-13"
    assert cfg["end_date"] == "2026-05-14"


def test_daily_schedule_window_dates_are_utc(monkeypatch) -> None:
    monkeypatch.setattr(
        pipeline_definitions,
        "_list_topics_for_scheduling",
        lambda: [(9, "Fresh", ["k"], "or", "all", None)],
    )
    pacific = timezone(timedelta(hours=-7))
    ctx = build_schedule_context(
        scheduled_execution_time=datetime(2026, 5, 14, 20, 0, tzinfo=pacific)
    )
    schedule_def = next(s for s in defs.schedules if s.name == "daily_schedule")
    request = list(schedule_def.evaluate_tick(ctx).run_requests)[0]

    cfg = request.run_config["resources"]["pipeline_config"]["config"]
    assert cfg["start_date"] == "2026-05-14"
    assert cfg["end_date"] == "2026-05-15"


def test_daily_schedule_catch_up_after_long_pause(monkeypatch) -> None:
    last_finished = datetime(2025, 12, 31, 9, 5, tzinfo=UTC)
    monkeypatch.setattr(
        pipeline_definitions,
        "_list_topics_for_scheduling",
        lambda: [(1, "Stale", ["k"], "or", "all", last_finished)],
    )
    ctx = build_schedule_context(
        scheduled_execution_time=datetime(2026, 1, 11, 9, 0, tzinfo=UTC)
    )
    schedule_def = next(s for s in defs.schedules if s.name == "daily_schedule")
    requests = list(schedule_def.evaluate_tick(ctx).run_requests)
    assert len(requests) == 1
    cfg = requests[0].run_config["resources"]["pipeline_config"]["config"]
    assert cfg["start_date"] == "2025-12-30"
    assert cfg["end_date"] == "2026-01-11"
