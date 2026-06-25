from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from dagster_graphql import DagsterGraphQLClient, DagsterGraphQLClientError
from pydantic import BaseModel
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from academicflow.config import require_database_url
from academicflow.storage.enums import PipelineSource
from academicflow.storage.repositories import PipelineRunRepository, TopicRepository


class DagsterUnreachableError(RuntimeError):
    pass


@dataclass(frozen=True)
class LaunchResult:
    run_id: str
    job_name: str


def _client() -> DagsterGraphQLClient:
    host = os.getenv("DAGSTER_HOST", "localhost")
    port = int(os.getenv("DAGSTER_PORT", "3000"))
    return DagsterGraphQLClient(hostname=host, port_number=port)


def submit_backfill(
    *,
    topic_name: str,
    topic_keywords: list[str],
    start_date: str,
    end_date: str | None = None,
    max_papers: int = 200,
    topic_operator: str = "or",
    topic_search_field: str = "all",
) -> LaunchResult:
    run_config = {
        "resources": {
            "pipeline_config": {
                "config": {
                    "topic_name": topic_name,
                    "topic_keywords": topic_keywords,
                    "topic_operator": topic_operator,
                    "topic_search_field": topic_search_field,
                    "max_papers_per_run": max_papers,
                    "start_date": start_date,
                    "end_date": end_date,
                    "source": PipelineSource.BACKFILL.value,
                }
            }
        }
    }
    return _submit(
        "backfill_topic_job",
        run_config,
        tags=_topic_tags(topic_name, PipelineSource.BACKFILL.value),
    )


def submit_manual_run(
    *,
    topic_name: str,
    topic_keywords: list[str],
    topic_operator: str = "or",
    topic_search_field: str = "all",
) -> LaunchResult:
    start_iso, end_iso = _incremental_window(topic_name)
    run_config = {
        "resources": {
            "pipeline_config": {
                "config": {
                    "topic_name": topic_name,
                    "topic_keywords": topic_keywords,
                    "topic_operator": topic_operator,
                    "topic_search_field": topic_search_field,
                    "source": PipelineSource.MANUAL.value,
                    "start_date": start_iso,
                    "end_date": end_iso,
                }
            }
        }
    }
    return _submit(
        "daily_pipeline_job",
        run_config,
        tags={
            **_topic_tags(topic_name, PipelineSource.MANUAL.value),
            "window_start": start_iso,
            "window_end": end_iso,
        },
    )


def submit_topic_created_run(
    *,
    topic_name: str,
    topic_keywords: list[str],
    topic_operator: str = "or",
    topic_search_field: str = "all",
    max_papers: int | None = None,
) -> LaunchResult:
    start_iso, end_iso = _incremental_window(topic_name)
    cfg: dict[str, object] = {
        "topic_name": topic_name,
        "topic_keywords": topic_keywords,
        "topic_operator": topic_operator,
        "topic_search_field": topic_search_field,
        "source": PipelineSource.TOPIC_CREATED.value,
        "start_date": start_iso,
        "end_date": end_iso,
    }
    if max_papers is not None:
        cfg["max_papers_per_run"] = max_papers
    run_config = {"resources": {"pipeline_config": {"config": cfg}}}
    return _submit(
        "daily_pipeline_job",
        run_config,
        tags={
            **_topic_tags(topic_name, PipelineSource.TOPIC_CREATED.value),
            "window_start": start_iso,
            "window_end": end_iso,
        },
    )


def _last_successful_finished_at(topic_name: str) -> datetime | None:
    engine = create_engine(require_database_url())
    try:
        with Session(engine) as s:
            topic = TopicRepository(s).get_by_name(topic_name)
            if topic is None:
                return None
            last = PipelineRunRepository(s).get_last_successful_for_topic(topic.id)
            return last.finished_at if last else None
    finally:
        engine.dispose()


def _incremental_window(topic_name: str) -> tuple[str, str]:
    today = datetime.now(UTC).date()
    last_finished = _last_successful_finished_at(topic_name)
    if last_finished is not None:
        start = (last_finished - timedelta(days=1)).date()
    else:
        start = today - timedelta(days=7)
    return start.isoformat(), today.isoformat()


def _topic_tags(topic_name: str, source: str) -> dict[str, str]:
    return {"topic": topic_name, "source": source}


class StepStat(BaseModel):
    step_key: str
    status: str
    start_time: float | None = None
    end_time: float | None = None


class RunStepProgress(BaseModel):
    run_status: str
    planned_step_keys: list[str]
    step_stats: list[StepStat]
    start_time: float | None = None
    end_time: float | None = None


_RUN_STEP_PROGRESS_QUERY = """
query RunStepProgress($runId: ID!) {
  runOrError(runId: $runId) {
    __typename
    ... on Run {
      status
      startTime
      endTime
      executionPlan { steps { key } }
      stepStats { stepKey status startTime endTime }
    }
  }
}
"""


def fetch_run_step_progress(dagster_run_id: str) -> RunStepProgress | None:
    try:
        result = _client()._execute(_RUN_STEP_PROGRESS_QUERY, {"runId": dagster_run_id})
    except DagsterGraphQLClientError as exc:
        raise DagsterUnreachableError(
            "Could not reach the Dagster webserver for run progress."
        ) from exc
    except (ConnectionError, OSError) as exc:
        host = os.getenv("DAGSTER_HOST", "localhost")
        port = os.getenv("DAGSTER_PORT", "3000")
        raise DagsterUnreachableError(
            f"Could not reach the Dagster webserver at {host}:{port}."
        ) from exc

    payload = result["runOrError"]
    if payload.get("__typename") != "Run":
        return None
    plan = payload.get("executionPlan")
    if not plan:
        return None
    return RunStepProgress(
        run_status=payload.get("status", "UNKNOWN"),
        planned_step_keys=[s["key"] for s in plan.get("steps", [])],
        step_stats=[
            StepStat(
                step_key=s["stepKey"],
                status=s["status"],
                start_time=s.get("startTime"),
                end_time=s.get("endTime"),
            )
            for s in payload.get("stepStats") or []
        ],
        start_time=payload.get("startTime"),
        end_time=payload.get("endTime"),
    )


def _submit(
    job_name: str,
    run_config: dict,
    tags: dict[str, str] | None = None,
) -> LaunchResult:
    try:
        run_id = _client().submit_job_execution(
            job_name=job_name,
            run_config=run_config,
            tags=tags or {},
        )
    except DagsterGraphQLClientError as exc:
        raise DagsterUnreachableError(
            "Could not reach the Dagster webserver. Start it with "
            "`uv run dagster dev -m academicflow.pipeline` and retry."
        ) from exc
    except (ConnectionError, OSError) as exc:
        host = os.getenv("DAGSTER_HOST", "localhost")
        port = os.getenv("DAGSTER_PORT", "3000")
        raise DagsterUnreachableError(
            f"Could not reach the Dagster webserver at {host}:{port}. "
            "Start it with `uv run dagster dev -m academicflow.pipeline` and retry."
        ) from exc
    return LaunchResult(run_id=run_id, job_name=job_name)
