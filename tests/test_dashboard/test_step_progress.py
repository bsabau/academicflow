from __future__ import annotations

from academicflow.dashboard.step_progress import (
    build_step_rows,
    humanize_step_key,
)
from academicflow.pipeline.launcher import RunStepProgress, StepStat

PLAN = [
    "fetch_new_papers",
    "filter_processed",
    "ensure_paper_rows",
    "run_extraction_agent",
    "generate_embeddings",
    "run_contradiction_agent",
    "log_pipeline_run",
]


def _progress(stats: list[StepStat], run_status: str = "STARTED") -> RunStepProgress:
    return RunStepProgress(
        run_status=run_status, planned_step_keys=PLAN, step_stats=stats
    )


def test_humanize_step_key() -> None:
    assert humanize_step_key("ensure_paper_rows") == "Ensure paper rows"


def test_all_pending_before_first_step() -> None:
    rows = build_step_rows(_progress([], run_status="QUEUED"), now=100.0)
    assert [r.state for r in rows] == ["pending"] * len(PLAN)
    assert all(r.elapsed_s is None for r in rows)
    assert rows[0].index == 1 and rows[-1].index == len(PLAN)


def test_mixed_states_and_elapsed_times() -> None:
    stats = [
        StepStat(
            step_key="fetch_new_papers",
            status="SUCCESS",
            start_time=10.0,
            end_time=12.1,
        ),
        StepStat(
            step_key="filter_processed",
            status="SUCCESS",
            start_time=12.1,
            end_time=12.4,
        ),
        StepStat(step_key="ensure_paper_rows", status="IN_PROGRESS", start_time=12.4),
    ]
    rows = build_step_rows(_progress(stats), now=20.0)

    assert [r.state for r in rows[:3]] == ["done", "done", "running"]
    assert rows[0].elapsed_s is not None and abs(rows[0].elapsed_s - 2.1) < 1e-6
    assert rows[2].elapsed_s is not None and abs(rows[2].elapsed_s - 7.6) < 1e-6
    assert [r.state for r in rows[3:]] == ["pending"] * 4


def test_failed_step_renders_failed_not_stuck() -> None:
    stats = [
        StepStat(
            step_key="fetch_new_papers",
            status="FAILURE",
            start_time=10.0,
            end_time=13.2,
        ),
    ]
    rows = build_step_rows(_progress(stats, run_status="FAILURE"), now=20.0)
    assert rows[0].state == "failed"
    assert rows[0].elapsed_s is not None and abs(rows[0].elapsed_s - 3.2) < 1e-6


def test_started_steps_order_by_start_time_not_plan_order() -> None:
    progress = RunStepProgress(
        run_status="STARTED",
        planned_step_keys=["b_step", "a_step"],
        step_stats=[
            StepStat(step_key="a_step", status="SUCCESS", start_time=1.0, end_time=2.0)
        ],
    )
    rows = build_step_rows(progress, now=5.0)
    assert [r.label for r in rows] == ["A step", "B step"]
