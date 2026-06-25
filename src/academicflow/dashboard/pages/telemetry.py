from __future__ import annotations

from datetime import UTC, datetime, timedelta

import altair as alt
import pandas as pd
import streamlit as st

from academicflow.dashboard.queries import (
    daily_gemini_calls,
    gemini_summary_by_skill,
    list_gemini_skill_classes,
    list_recent_gemini_calls,
)
from academicflow.dashboard.state import db_session, render_sidebar
from academicflow.storage.repositories import GeminiCallRepository

render_sidebar()
st.title("Gemini Telemetry")
st.caption(
    "Every Gemini call lands here. Writes are best-effort — a broken "
    "telemetry path never breaks a real extraction."
)

with db_session() as s:
    repo = GeminiCallRepository(s)
    day = repo.window_summary(hours=24)
    week = repo.window_summary(hours=24 * 7)
    summary = gemini_summary_by_skill(s, days=7)
    daily = daily_gemini_calls(s, days=7)
    available_skills = list_gemini_skill_classes(s, hours=24 * 7)

m1, m2, m3, m4 = st.columns(4)
m1.metric("Calls (24 h)", day.calls)
m2.metric("Tokens (24 h)", f"{day.total_tokens:,}")
m3.metric("Calls (7 d)", week.calls)
m4.metric(
    "Failures (7 d)",
    f"{week.failures} / {week.calls}" if week.calls else "0 / 0",
    delta=None,
)

st.divider()
st.subheader("By skill (7 d)")
if summary:
    df = pd.DataFrame(
        [
            {
                "Skill": r.skill_class,
                "Calls": r.calls,
                "Failures": r.failures,
                "Total tokens": r.total_tokens,
                "Avg latency (ms)": round(r.avg_latency_ms, 0),
            }
            for r in summary
        ]
    )
    st.dataframe(df, hide_index=True, use_container_width=True)
else:
    st.caption("No Gemini calls in the last 7 days.")

st.subheader("Calls per day (7 d)")
_today_utc = datetime.now(UTC).date()
_window_days = [_today_utc - timedelta(days=i) for i in range(6, -1, -1)]
_day_labels = [d.strftime("%b %d") for d in _window_days]
if daily:
    chart_skills = sorted({r.skill_class for r in daily})
    shown_skills = st.multiselect(
        "Show skills",
        options=chart_skills,
        default=chart_skills,
        help=(
            "Deselect high-volume skills (e.g. embed_text / embed_texts, one "
            "call per paragraph) to rescale the chart and read the rest."
        ),
    )
    chart_rows = [r for r in daily if r.skill_class in shown_skills]
else:
    chart_rows = []

if chart_rows:
    df = pd.DataFrame(
        [
            {
                "day_label": r.day.strftime("%b %d"),
                "skill": r.skill_class,
                "calls": r.calls,
            }
            for r in chart_rows
        ]
    )
    chart = (
        alt.Chart(df)
        .mark_bar()
        .encode(
            x=alt.X(
                "day_label:N",
                title=None,
                sort=_day_labels,
                scale=alt.Scale(domain=_day_labels),
                axis=alt.Axis(labelAngle=-45),
            ),
            y=alt.Y("calls:Q", title="Calls"),
            color=alt.Color("skill:N", title="Skill"),
            tooltip=["day_label:N", "skill:N", "calls:Q"],
        )
        .properties(height=280)
    )
    st.altair_chart(chart, use_container_width=True)
elif daily:
    st.caption("No skills selected — pick at least one above.")
else:
    st.caption("No activity to chart yet.")

st.divider()
st.subheader("Recent calls")
filter_cols = st.columns(4)
skill_filter = filter_cols[0].selectbox(
    "Skill",
    options=["All", *available_skills],
    index=0,
)
status_filter = filter_cols[1].selectbox(
    "Status",
    options=["All", "Success", "Failed"],
    index=0,
)
window_choice = filter_cols[2].selectbox(
    "Window",
    options=["1 h", "24 h", "7 d", "All"],
    index=1,
)
traced_only = filter_cols[3].checkbox(
    "Traced only",
    value=False,
    help="Only show rows with a captured prompt / response (GEMINI_TRACE_FULL).",
)
limit = st.slider("Max rows", min_value=50, max_value=2000, value=500, step=50)

_window_hours = {"1 h": 1, "24 h": 24, "7 d": 24 * 7, "All": None}[window_choice]

with db_session() as s:
    filtered = list_recent_gemini_calls(
        s,
        limit=limit,
        skill_class=None if skill_filter == "All" else skill_filter,
        success=(None if status_filter == "All" else status_filter == "Success"),
        hours=_window_hours,
        traced_only=traced_only,
    )

if not filtered:
    st.caption("No matching calls.")
else:
    df = pd.DataFrame(
        [
            {
                "When": r.created_at,
                "Skill": r.skill_class,
                "Model": r.model,
                "Topic": r.topic_name or "—",
                "Paper": r.arxiv_id or "—",
                "Latency (ms)": r.latency_ms,
                "Tokens": r.total_tokens if r.total_tokens is not None else "—",
                "OK": "✓" if r.success else "✗",
                "Error": r.error_message or "",
            }
            for r in filtered
        ]
    )
    st.dataframe(
        df,
        hide_index=True,
        use_container_width=True,
        column_config={
            "When": st.column_config.DatetimeColumn(format="distance"),
            "Error": st.column_config.TextColumn(width="medium"),
        },
    )

    traced = [r for r in filtered if r.prompt_text or r.response_text]
    if traced:
        st.subheader("Inspect a call (prompt + response)")
        traced_by_id = {r.id: r for r in traced}
        labels_by_id = {
            r.id: f"#{r.id} · {r.skill_class} · {r.created_at:%Y-%m-%d %H:%M}"
            for r in traced
        }
        chosen_id = st.selectbox(
            "Pick a row to inspect",
            options=list(traced_by_id.keys()),
            format_func=lambda rid: labels_by_id[rid],
            key="telemetry_inspect_id",
        )
        chosen = traced_by_id[chosen_id]
        if chosen.prompt_text:
            st.markdown("**Prompt**")
            st.code(chosen.prompt_text, language="markdown")
        if chosen.response_text:
            st.markdown("**Response**")
            st.code(chosen.response_text, language="json")
    else:
        st.caption(
            "No prompt / response traces in this window. Embeddings are not traced "
            "by design; widen the window or filter to a non-embedding skill. "
            "If no skill shows traces, set `GEMINI_TRACE_FULL=true` and re-run."
        )
