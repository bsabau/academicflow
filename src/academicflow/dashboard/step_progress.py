from __future__ import annotations

import time
from typing import Literal

from pydantic import BaseModel

from academicflow.pipeline.launcher import RunStepProgress

StepState = Literal["done", "running", "failed", "skipped", "pending"]

_STATUS_TO_STATE: dict[str, StepState] = {
    "SUCCESS": "done",
    "FAILURE": "failed",
    "SKIPPED": "skipped",
    "IN_PROGRESS": "running",
}

TERMINAL_RUN_STATUSES = {"SUCCESS", "FAILURE", "CANCELED"}


class StepRow(BaseModel):
    index: int
    label: str
    state: StepState
    elapsed_s: float | None = None


def humanize_step_key(key: str) -> str:
    return key.replace("_", " ").capitalize()


def build_step_rows(
    progress: RunStepProgress, now: float | None = None
) -> list[StepRow]:
    now = time.time() if now is None else now
    stats_by_key = {s.step_key: s for s in progress.step_stats}

    def _sort_key(item: tuple[int, str]) -> tuple[float, int]:
        plan_index, key = item
        stat = stats_by_key.get(key)
        started = stat.start_time if stat and stat.start_time else float("inf")
        return (started, plan_index)

    ordered = sorted(enumerate(progress.planned_step_keys), key=_sort_key)

    rows: list[StepRow] = []
    for display_index, (_, key) in enumerate(ordered, start=1):
        stat = stats_by_key.get(key)
        state: StepState = (
            _STATUS_TO_STATE.get(stat.status, "pending") if stat else "pending"
        )
        elapsed: float | None = None
        if stat and stat.start_time:
            end = stat.end_time if stat.end_time else now
            elapsed = max(0.0, end - stat.start_time)
        if state == "pending":
            elapsed = None
        rows.append(
            StepRow(
                index=display_index,
                label=humanize_step_key(key),
                state=state,
                elapsed_s=elapsed,
            )
        )
    return rows
