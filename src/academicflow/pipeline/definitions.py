import os
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from dagster import (
    AssetSelection,
    DagsterRunStatus,
    DefaultScheduleStatus,
    Definitions,
    EnvVar,
    RunFailureSensorContext,
    RunRequest,
    RunStatusSensorContext,
    ScheduleEvaluationContext,
    SkipReason,
    define_asset_job,
    load_assets_from_modules,
    run_failure_sensor,
    run_status_sensor,
    schedule,
)
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from academicflow.config import require_database_url
from academicflow.pipeline import assets as assets_module
from academicflow.pipeline.config import PipelineConfig
from academicflow.pipeline.resources import DbResource
from academicflow.storage.enums import PipelineSource, PipelineStatus
from academicflow.storage.repositories import (
    PipelineRunRepository,
    TopicRepository,
)

all_assets = load_assets_from_modules([assets_module])

daily_pipeline_job = define_asset_job(
    name="daily_pipeline_job",
    selection=AssetSelection.all(),
    description="Full AcademicFlow daily run: ArXiv → extract → embed → contradict.",
)

backfill_topic_job = define_asset_job(
    name="backfill_topic_job",
    selection=AssetSelection.all(),
    description=(
        "On-demand backfill for a single topic. Same asset graph as the daily "
        "job, but launched from the dashboard with a `start_date` and a larger "
        "`max_papers_per_run` cap. Tagged via pipeline_config.source='backfill'."
    ),
)


def _list_topics_for_scheduling() -> list[
    tuple[int, str, list[str], str, str, datetime | None]
]:
    engine = create_engine(require_database_url())
    with Session(engine) as s:
        topics = TopicRepository(s).get_all()
        runs_repo = PipelineRunRepository(s)
        slots: list[tuple[int, str, list[str], str, str, datetime | None]] = []
        for t in topics:
            if t.is_paused:
                continue
            last = runs_repo.get_last_successful_for_topic(t.id)
            slots.append(
                (
                    t.id,
                    t.name,
                    list(t.keywords),
                    t.operator,
                    t.search_field,
                    last.finished_at if last else None,
                )
            )
        return slots


@schedule(
    name="daily_schedule",
    cron_schedule="0 9 * * *",
    job=daily_pipeline_job,
    execution_timezone=os.getenv("PIPELINE_TIMEZONE", "UTC"),
    default_status=DefaultScheduleStatus.RUNNING,
)
def daily_schedule(context: ScheduleEvaluationContext):
    topic_data = _list_topics_for_scheduling()

    if not topic_data:
        yield SkipReason("No active topics — every topic is either missing or paused.")
        return

    tick = context.scheduled_execution_time
    tick_iso = tick.isoformat()
    today = tick.astimezone(UTC).date()
    for _topic_id, name, keywords, operator, search_field, last_finished in topic_data:
        if last_finished is not None:
            start = (last_finished.astimezone(UTC) - timedelta(days=1)).date()
        else:
            start = today - timedelta(days=1)
        end = today
        start_iso = start.isoformat()
        end_iso = end.isoformat()
        yield RunRequest(
            run_key=f"daily-{name}-{start_iso}-{tick_iso}",
            run_config={
                "resources": {
                    "pipeline_config": {
                        "config": {
                            "topic_name": name,
                            "topic_keywords": keywords,
                            "topic_operator": operator,
                            "topic_search_field": search_field,
                            "source": PipelineSource.SCHEDULED.value,
                            "start_date": start_iso,
                            "end_date": end_iso,
                        }
                    }
                }
            },
            tags={
                "topic": name,
                "source": PipelineSource.SCHEDULED.value,
                "window_start": start_iso,
                "window_end": end_iso,
            },
        )


def _stamp_terminal_status(
    context: RunFailureSensorContext | RunStatusSensorContext,
    *,
    status: PipelineStatus,
) -> None:
    run = context.dagster_run
    cfg = cast("dict[str, Any]", run.run_config or {})
    pc = cfg.get("resources", {}).get("pipeline_config", {}).get("config", {})
    topic_name = pc.get("topic_name") or PipelineConfig().topic_name
    source = PipelineSource(pc.get("source") or PipelineSource.SCHEDULED)

    db = DbResource(database_url=require_database_url())
    with db.session() as s:
        topic = TopicRepository(s).get_by_name(topic_name)
        if topic is None:
            context.log.warning(
                f"Could not find topic {topic_name!r} for run {run.run_id} "
                f"({status}) — skipping pipeline_runs row."
            )
            return
        PipelineRunRepository(s).upsert_by_dagster_run_id(
            dagster_run_id=run.run_id,
            topic_id=topic.id,
            status=status,
            source=source,
            finished_at=datetime.now(UTC),
        )


@run_failure_sensor(
    monitored_jobs=[daily_pipeline_job, backfill_topic_job],
)
def mark_pipeline_run_failed(context: RunFailureSensorContext) -> None:
    _stamp_terminal_status(context, status=PipelineStatus.FAILED)


@run_status_sensor(
    run_status=DagsterRunStatus.CANCELED,
    monitored_jobs=[daily_pipeline_job, backfill_topic_job],
)
def mark_pipeline_run_canceled(context: RunStatusSensorContext) -> None:
    """Mark the pipeline run canceled."""
    _stamp_terminal_status(context, status=PipelineStatus.CANCELED)


defs = Definitions(
    assets=all_assets,
    jobs=[daily_pipeline_job, backfill_topic_job],
    schedules=[daily_schedule],
    sensors=[mark_pipeline_run_failed, mark_pipeline_run_canceled],
    resources={
        "db": DbResource(database_url=EnvVar("DATABASE_URL")),
        "pipeline_config": PipelineConfig(),
    },
)
