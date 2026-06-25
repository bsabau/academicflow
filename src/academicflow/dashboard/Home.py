from datetime import UTC, datetime, timedelta
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from academicflow.dashboard.queries import (
    daily_landings_by_topic,
    list_topic_summaries,
    pipeline_run_outcomes,
)
from academicflow.dashboard.state import db_session, render_sidebar

st.set_page_config(
    page_title="AcademicFlow",
    page_icon=":books:",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.logo(
    str(Path(__file__).parent / "assets" / "logomark.svg"),
    size="large",
)

st.markdown(
    """
    <style>
      [data-testid="stSidebarHeader"] img,
      [data-testid="stLogo"],
      [data-testid="stSidebarHeader"] [data-testid="stLogo"] {
        height: 64px !important;
        max-height: 64px !important;
        width: auto !important;
        max-width: 100% !important;
      }
      [data-testid="stSidebarHeader"] {
        padding-top: 0.75rem !important;
        padding-bottom: 0.5rem !important;
      }

      /* belt-and-suspenders against a narrow main column.
         `layout="wide"` above already removes Streamlit's default
         max-width, but some upgrades have shipped a stricter default on
         the inner `.block-container` (or its newer testid wrapper). Pin
         the main column to the full viewport width on every page so the
         Literature Matrix / Review Builder tables can't get clipped
         again. */
      [data-testid="stMainBlockContainer"],
      [data-testid="stAppViewBlockContainer"],
      .main .block-container,
      section.main > div.block-container {
        max-width: 100% !important;
        padding-left: 2.5rem !important;
        padding-right: 2.5rem !important;
      }
    </style>
    """,
    unsafe_allow_html=True,
)


def _render_overview() -> None:
    with db_session() as s:
        summaries = list_topic_summaries(s)
        landings = daily_landings_by_topic(s, days=30)
        outcomes = pipeline_run_outcomes(s, days=30)

    if not summaries:
        st.info(
            "No topics found in the database yet. Visit the **Topics** page in "
            "the sidebar to create one, then trigger the daily pipeline."
        )
        return

    total_papers = sum(t.paper_count for t in summaries)
    total_contradictions = sum(t.contradiction_count for t in summaries)
    m1, m2, m3 = st.columns(3)
    m1.metric("Topics", len(summaries))
    m2.metric("Papers indexed", total_papers)
    m3.metric("Contradictions flagged", total_contradictions)

    st.subheader("Topic activity")
    table_rows = [
        {
            "Topic": t.name,
            "Papers": t.paper_count,
            "Last 30 d": t.papers_last_30d,
            "Last paper": t.last_paper_at,
            "Last run": (
                f"{t.last_run_status} · "
                f"{t.last_run_at.date().isoformat() if t.last_run_at else 'n/a'}"
                if t.last_run_status
                else "—"
            ),
            "Approved": (
                f"{t.synthesis_approved}/{t.synthesis_total}"
                if t.synthesis_total
                else "0/0"
            ),
            "Themes": f"{t.themes_verified}/{t.themes_total}",
            "Contradictions": t.contradiction_count,
            "28 d activity": t.sparkline_28d,
        }
        for t in summaries
    ]
    st.dataframe(
        pd.DataFrame(table_rows),
        hide_index=True,
        use_container_width=True,
        column_config={
            "Last paper": st.column_config.DatetimeColumn(format="distance"),
            "28 d activity": st.column_config.BarChartColumn(width="small"),
        },
    )

    left, right = st.columns(2)
    with left:
        st.subheader("Daily landings (30 d)")
        today_utc = datetime.now(UTC).date()
        window_days = [today_utc - timedelta(days=i) for i in range(29, -1, -1)]
        day_labels = [d.strftime("%b %d") for d in window_days]
        if landings:
            df = pd.DataFrame(
                [
                    {
                        "day_label": r.day.strftime("%b %d"),
                        "topic": r.topic_name,
                        "papers": r.paper_count,
                    }
                    for r in landings
                ]
            )
            chart = (
                alt.Chart(df)
                .mark_bar()
                .encode(
                    x=alt.X(
                        "day_label:N",
                        title=None,
                        sort=day_labels,
                        scale=alt.Scale(domain=day_labels),
                        axis=alt.Axis(labelAngle=-45),
                    ),
                    y=alt.Y("papers:Q", title="Papers"),
                    color=alt.Color("topic:N", title="Topic"),
                    tooltip=["day_label:N", "topic:N", "papers:Q"],
                )
                .properties(height=260)
            )
            st.altair_chart(chart, use_container_width=True)
        else:
            st.caption("No papers landed in the last 30 days.")

    with right:
        st.subheader("Pipeline runs (30 d)")
        if outcomes.total:
            df = pd.DataFrame(
                [
                    {"outcome": "Success", "count": outcomes.success},
                    {"outcome": "Failed", "count": outcomes.failed},
                    {"outcome": "Canceled", "count": outcomes.canceled},
                    {"outcome": "In flight", "count": outcomes.in_flight},
                ]
            )
            chart = (
                alt.Chart(df)
                .mark_arc(innerRadius=70)
                .encode(
                    theta=alt.Theta("count:Q"),
                    color=alt.Color(
                        "outcome:N",
                        scale=alt.Scale(
                            domain=["Success", "Failed", "Canceled", "In flight"],
                            range=["#3d8b58", "#7a1e1e", "#64748b", "#c0a45a"],
                        ),
                        title=None,
                    ),
                    tooltip=["outcome:N", "count:Q"],
                )
                .properties(height=260)
            )
            st.altair_chart(chart, use_container_width=True)
        else:
            st.caption("No pipeline runs in the last 30 days.")


def home() -> None:
    render_sidebar()
    st.title("AcademicFlow")
    st.caption(
        "Local research assistant — ingests papers, extracts structured "
        "findings with Gemini, and flags contradictions across the corpus."
    )

    _render_overview()

    st.divider()
    st.subheader("Where to go next")
    st.markdown(
        """
- **Literature Matrix** — methodology / findings / limitations per paper.
- **Synthesis Matrix** — theme-centric pivot with cross-paper + cross-theme synthesis.
- **Evidence Inspector** — evidence chunks behind any synthesis cell.
- **Topics** — create new topics; edit keywords for the daily ArXiv query.
- **Pipeline Monitor** — run history and manual triggers.
- **Review Builder** — draft a literature review from the topic's findings.
- **Settings** — runtime Gemini model selection.
"""
    )


pg = st.navigation(
    {
        "Workspace": [
            st.Page(home, title="Home", icon="🏠", default=True),
            st.Page("pages/topics.py", title="Topics", icon="🗂️"),
            st.Page(
                "pages/literature_matrix.py",
                title="Literature Matrix",
                icon="📋",
            ),
            st.Page(
                "pages/synthesis_matrix.py",
                title="Synthesis Matrix",
                icon="🧬",
            ),
            st.Page("pages/review_builder.py", title="Review Builder", icon="📄"),
            st.Page(
                "pages/evidence_inspector.py",
                title="Evidence Inspector",
                icon="🔬",
            ),
            st.Page("pages/settings.py", title="Settings", icon="⚙️"),
        ],
        "Ops": [
            st.Page(
                "pages/pipeline_monitor.py",
                title="Pipeline Monitor",
                icon="⚡",
            ),
            st.Page("pages/telemetry.py", title="Telemetry", icon="📈"),
        ],
    }
)
pg.run()
