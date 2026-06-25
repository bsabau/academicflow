import pandas as pd
import streamlit as st

from academicflow.dashboard.queries import PipelineRunRow, list_pipeline_runs
from academicflow.dashboard.state import (
    db_session,
    flush_pending_toasts,
    queue_toast,
    render_sidebar,
)
from academicflow.dashboard.step_progress import (
    TERMINAL_RUN_STATUSES,
    build_step_rows,
)
from academicflow.pipeline.launcher import (
    DagsterUnreachableError,
    fetch_run_step_progress,
    submit_manual_run,
)
from academicflow.storage.enums import PipelineSource, PipelineStatus
from academicflow.storage.repositories import PipelineRunRepository

DAGSTER_UI_HOST = "http://localhost:3000"

_STEP_GLYPHS = {"done": "✓", "running": "›", "failed": "✗", "skipped": "−"}


def _active_run(runs: list[PipelineRunRow]) -> PipelineRunRow | None:
    return next(
        (
            r
            for r in runs
            if r.status in (PipelineStatus.QUEUED, PipelineStatus.RUNNING)
            and r.dagster_run_id
        ),
        None,
    )


def _render_step_list(dagster_run_id: str) -> str | None:
    progress = fetch_run_step_progress(dagster_run_id)
    if progress is None:
        st.caption("Waiting for Dagster to report this run…")
        return None
    for row in build_step_rows(progress):
        num = f"{row.index:02d}"
        elapsed = f" · `{row.elapsed_s:.1f}s`" if row.elapsed_s is not None else ""
        if row.state == "pending":
            st.markdown(f":gray[○ **{num}**  {row.label}]")
        elif row.state == "running":
            st.markdown(f"› **{num}**  _{row.label}…_{elapsed}")
        else:
            glyph = _STEP_GLYPHS[row.state]
            st.markdown(f"{glyph} **{num}**  {row.label}{elapsed}")
    return progress.run_status


@st.fragment(run_every="2s")
def _live_progress(topic_id: int) -> None:
    with db_session() as s:
        runs = list_pipeline_runs(s, topic_id, limit=5)
    active = _active_run(runs)
    if active is None:
        st.rerun(scope="app")
    assert active is not None and active.dagster_run_id is not None
    st.markdown(f"**Live run** · `{active.dagster_run_id}` · {active.status}")
    try:
        run_status = _render_step_list(active.dagster_run_id)
    except DagsterUnreachableError as exc:
        st.warning(str(exc))
        return
    if run_status in TERMINAL_RUN_STATUSES:
        st.rerun(scope="app")


topic = render_sidebar()
flush_pending_toasts()

st.title("Pipeline Monitor")
if topic is None:
    st.info("Select or create a topic first.")
    st.stop()

assert topic is not None
st.caption(f"Topic: {topic.name}")


st.subheader("Trigger a run")
st.caption(
    "Submits `daily_pipeline_job` for the active topic through the "
    "Dagster webserver. Live logs are in the Dagster UI."
)
trigger_col, refresh_col, _ = st.columns([1, 1, 4])
if trigger_col.button("Trigger run now", type="primary"):
    try:
        result = submit_manual_run(
            topic_name=topic.name,
            topic_keywords=list(topic.keywords),
            topic_operator=topic.operator,
            topic_search_field=topic.search_field,
        )
    except DagsterUnreachableError as exc:
        st.error(str(exc))
    else:
        with db_session() as s:
            PipelineRunRepository(s).upsert_by_dagster_run_id(
                dagster_run_id=result.run_id,
                topic_id=topic.id,
                status=PipelineStatus.QUEUED,
                source=PipelineSource.MANUAL,
            )
        queue_toast(
            f"Submitted run {result.run_id}. Watch live at "
            f"{DAGSTER_UI_HOST}/runs/{result.run_id}",
            icon="🚀",
        )
        st.rerun()

if refresh_col.button("Refresh"):
    st.rerun()


st.divider()
with st.spinner("Loading run history..."), db_session() as s:
    runs = list_pipeline_runs(s, topic.id, limit=50)

latest_finished_at = runs[0].finished_at if runs else None
if _active_run(runs) is not None:
    st.subheader("Live run progress")
    _live_progress(topic.id)
    st.divider()
elif runs and latest_finished_at is not None:
    latest_done = runs[0]
    duration = int((latest_finished_at - latest_done.started_at).total_seconds())
    st.caption(
        f"Last run ({latest_done.status}): {latest_done.papers_scanned} scanned · "
        f"{latest_done.papers_added} added · {latest_done.papers_reused} reused · "
        f"{latest_done.papers_failed} failed · {duration}s total"
    )

st.subheader("Run history")

if not runs:
    st.info(
        "No runs recorded yet — trigger one above or wait for the daily "
        "schedule (09:00)."
    )
else:
    df = pd.DataFrame(
        [
            {
                "run_id": r.run_id,
                "status": r.status,
                "source": r.source,
                "scanned": r.papers_scanned,
                "added": r.papers_added,
                "reused": r.papers_reused,
                "failed": r.papers_failed,
                "started_at": r.started_at,
                "finished_at": r.finished_at,
                "duration_s": (
                    int((r.finished_at - r.started_at).total_seconds())
                    if r.finished_at
                    else None
                ),
                "dagster_run": (
                    f"{DAGSTER_UI_HOST}/runs/{r.dagster_run_id}"
                    if r.dagster_run_id
                    else None
                ),
            }
            for r in runs
        ]
    )
    st.dataframe(df, use_container_width=True, hide_index=True)

    latest = runs[0]
    a, b, c, d = st.columns(4)
    a.metric("last status", latest.status)
    b.metric("last scanned", latest.papers_scanned)
    c.metric("last added", latest.papers_added)
    d.metric(
        "last duration (s)",
        int((latest.finished_at - latest.started_at).total_seconds())
        if latest.finished_at
        else "running",
    )
