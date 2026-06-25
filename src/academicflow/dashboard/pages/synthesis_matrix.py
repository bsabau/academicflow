from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd
import streamlit as st
from pydantic import BaseModel

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

from academicflow.dashboard.orchestrators import synthesis_matrix as orchestrators
from academicflow.dashboard.queries import (
    SynthesisMatrixPaperRow,
    list_synthesis_matrix_papers,
    theme_staleness,
)
from academicflow.dashboard.state import db_session, render_sidebar, run_gemini_step
from academicflow.dashboard.synthesis_matrix_export import to_csv_bytes
from academicflow.storage.repositories import (
    PaperSynthesisRepository,
    SynthesisRepository,
    ThemeRepository,
    ThemeSynthesisRepository,
)

EMPTY_CELL = "—"
SYNTHESIS_ROW_LABEL = "Synthesis"


class _ThemeView(BaseModel):
    id: int
    name: str
    description: str | None = None
    is_human_verified: bool = False


def _short_source_label(p: SynthesisMatrixPaperRow) -> str:
    title = p.title if len(p.title) <= 60 else p.title[:57] + "…"
    return f"{p.arxiv_id} — {title}"


topic_dto = render_sidebar()
st.title("Synthesis Matrix")

with st.expander("How to read this matrix"):
    st.markdown(
        """
- **Rows** are the *approved* papers for the topic (flip Approved on the
  Literature Matrix to add a row).
- **Columns** are the AI-extracted themes. Verify each theme with the
  checkboxes below before the Review Builder can use it.
- **Inner cells** = each paper's specific contribution to that theme.
- **Last column · _Synthesis (per paper)_** = a 1–2 sentence summary of
  how that paper sits *across all themes* — the paper's overall voice.
- **Last row · _Synthesis_** = a 1–2 sentence summary of how the corpus
  speaks to that theme — the theme's overall state of the art.

Both syntheses come from a single Gemini call (**Generate syntheses**)
so the row-axis and column-axis narratives stay consistent.
        """
    )

if topic_dto is None:
    st.info("No topic selected — pick one in the sidebar.")
    st.stop()

assert topic_dto is not None
topic = topic_dto.id
topic_name = topic_dto.name


def _extract_themes(s: Session, model_name: str, temperature: float) -> str:
    result = orchestrators.extract_themes(
        s, topic_id=topic, model_name=model_name, temperature=temperature
    )
    return f"{len(result.themes)} themes ready"


def _generate_syntheses(s: Session, model_name: str, temperature: float) -> str:
    doc = orchestrators.generate_syntheses(
        s, topic_id=topic, model_name=model_name, temperature=temperature
    )
    return (
        f"Syntheses ready for {len(doc.theme_syntheses)} themes / "
        f"{len(doc.paper_syntheses)} papers"
    )


with db_session() as s:
    themes = [
        _ThemeView(
            id=t.id,
            name=t.name,
            description=t.description,
            is_human_verified=t.is_human_verified,
        )
        for t in ThemeRepository(s).get_by_topic(topic)
    ]
    papers = list_synthesis_matrix_papers(s, topic)
    cells = ThemeRepository(s).get_paper_themes(topic)
    contribution_by_cell: dict[tuple[int, int], str] = {
        (c.paper_id, c.theme_id): c.contribution for c in cells
    }
    theme_synth_by_id = {
        r.theme_id: r.content for r in ThemeSynthesisRepository(s).get_by_topic(topic)
    }
    paper_synth_by_id = {
        r.paper_id: r.content for r in PaperSynthesisRepository(s).get_by_topic(topic)
    }
    synthesis_entries_present = bool(
        SynthesisRepository(s).get_by_topic(topic, only_verified=True)
    )


st.caption(f"{topic_name} · {len(papers)} papers · {len(themes)} themes")


if not papers:
    st.warning(
        "No approved papers yet — approve papers on the **Literature Matrix** "
        "before generating themes."
    )
    st.page_link(
        "pages/literature_matrix.py",
        label="Go to the Literature Matrix →",
    )
    st.stop()

if not themes:
    if synthesis_entries_present:
        st.info(
            "No themes for this topic yet. Click **Regenerate themes** below to "
            "extract them from the approved findings."
        )
    else:
        st.warning(
            "This topic has no approved findings yet — approve entries on the "
            "Literature Matrix before generating themes."
        )

    if synthesis_entries_present and st.button("Regenerate themes", type="primary"):
        run_gemini_step("Extracting themes…", _extract_themes)
        st.rerun()
    st.stop()


verified_count = sum(1 for t in themes if t.is_human_verified)
st.subheader(f"Themes · {verified_count}/{len(themes)} verified")
st.caption(
    "Check a theme once you're happy with its name, description, and the "
    "contributions below. The Review Builder only drafts from verified themes."
)
for t in themes:
    label = f"**{t.name}**"
    if t.description:
        label += f" — {t.description}"
    verify_key = f"theme_verify_{t.id}"
    new_value = st.checkbox(
        label,
        value=t.is_human_verified,
        key=verify_key,
    )
    if new_value != t.is_human_verified:
        with db_session() as s:
            ThemeRepository(s).set_human_verified(t.id, is_verified=new_value)
        st.rerun()
    with st.expander("✏️ Edit name / description", expanded=False):
        with st.form(f"theme_edit_{t.id}", clear_on_submit=False):
            edited_name = st.text_input(
                "Name",
                value=t.name,
                max_chars=200,
                key=f"theme_edit_name_{t.id}",
            )
            edited_description = st.text_area(
                "Description",
                value=t.description or "",
                max_chars=600,
                height=80,
                key=f"theme_edit_desc_{t.id}",
            )
            save_edit = st.form_submit_button("Save changes", type="primary")
        if save_edit:
            if not edited_name.strip():
                st.error("Name is required.")
            elif (
                edited_name.strip() == t.name
                and (edited_description.strip() or None) == t.description
            ):
                st.info("No changes to save.")
            else:
                with db_session() as s:
                    ThemeRepository(s).update_name_and_description(
                        t.id,
                        name=edited_name,
                        description=edited_description,
                    )
                st.rerun()

with st.expander("➕ Add a custom theme"):
    st.caption(
        "Add a researcher-defined lens (ethics, energy cost, clinical "
        "applicability, …). Gemini drafts a contribution per approved paper, "
        "or marks the paper as not addressing the theme. The new column needs "
        "verifying before the Review Builder uses it, exactly like AI themes."
    )
    with st.form("custom_theme_form", clear_on_submit=True):
        custom_name = st.text_input(
            "Theme name",
            max_chars=60,
            placeholder="e.g. Clinical applicability",
        )
        custom_description = st.text_area(
            "Theme description",
            max_chars=600,
            height=80,
            placeholder=(
                "One or two sentences telling Gemini what counts as a "
                "contribution to this theme."
            ),
        )
        submitted = st.form_submit_button("Add theme", type="primary")
    if submitted:
        if not custom_name.strip() or not custom_description.strip():
            st.error("Both name and description are required.")
        else:

            def _add_custom_theme(
                s: Session, model_name: str, temperature: float
            ) -> str:
                added = orchestrators.add_custom_theme(
                    s,
                    topic_id=topic,
                    name=custom_name,
                    description=custom_description,
                    model_name=model_name,
                    temperature=temperature,
                )
                return (
                    f"{added.non_stub_contributions}/{added.total_papers} "
                    "papers addressed"
                )

            run_gemini_step(
                f"Drafting contributions for *{custom_name.strip()}*…",
                _add_custom_theme,
            )
            run_gemini_step("Regenerating synthesis cells…", _generate_syntheses)
            st.rerun()

st.divider()

with db_session() as s:
    _staleness = theme_staleness(s, topic)
if _staleness.matrix_synth_stale:
    st.warning(
        "Synthesis cells are stale — a theme name or description was edited "
        "after they were generated. Regenerate to refresh."
    )


theme_columns = [t.name for t in themes]
display_columns = ["ArXiv", "Source", *theme_columns, "Synthesis"]

data_rows: list[dict[str, str]] = []
for p in papers:
    row: dict[str, str] = {
        "ArXiv": f"https://arxiv.org/abs/{p.arxiv_id}",
        "Source": _short_source_label(p),
    }
    for t in themes:
        row[t.name] = contribution_by_cell.get((p.id, t.id), EMPTY_CELL)
    row["Synthesis"] = paper_synth_by_id.get(p.id, EMPTY_CELL)
    data_rows.append(row)

synth_row: dict[str, str] = {"ArXiv": "", "Source": SYNTHESIS_ROW_LABEL}
for t in themes:
    synth_row[t.name] = theme_synth_by_id.get(t.id, EMPTY_CELL)
synth_row["Synthesis"] = ""
data_rows.append(synth_row)

df = pd.DataFrame(data_rows, columns=display_columns)

column_config: dict[str, object] = {
    "ArXiv": st.column_config.LinkColumn(
        "ArXiv",
        width="small",
        help="Open the paper on arxiv.org",
        display_text=r"https://arxiv\.org/abs/(.+)",
    ),
    "Source": st.column_config.TextColumn("Source", width="medium"),
    "Synthesis": st.column_config.TextColumn("Synthesis (per paper)", width="large"),
}
for name in theme_columns:
    column_config[name] = st.column_config.TextColumn(name, width="medium")

grid_event = st.dataframe(  # type: ignore[call-overload]
    df,
    use_container_width=True,
    hide_index=True,
    column_config=column_config,
    on_select="rerun",
    selection_mode="single-row",
    key="synthesis_matrix_grid",
)

selected_rows = list(getattr(getattr(grid_event, "selection", None), "rows", []) or [])
if selected_rows and selected_rows[0] < len(papers):
    p = papers[selected_rows[0]]
    st.markdown(f"#### {p.arxiv_id} — {p.title}")
    st.markdown("**Methodology**")
    st.markdown(p.methodology or "_No methodology recorded._")
    st.markdown("**Findings**")
    st.markdown(p.findings or "_No findings recorded._")
    st.markdown("**Limitations**")
    st.markdown(p.limitations or "_No limitations recorded._")

if any(paper_synth_by_id) or any(theme_synth_by_id):
    st.caption(
        f"Syntheses generated for {len(theme_synth_by_id)}/{len(themes)} themes "
        f"and {len(paper_synth_by_id)}/{len(papers)} papers."
    )
else:
    st.caption(
        "Contributions only — click **Generate syntheses** below to draft the "
        "per-theme and per-paper synthesis cells."
    )


st.divider()
col_a, col_b, col_c, col_d = st.columns([1, 1, 1, 1])

with col_a:
    if st.button("Regenerate themes"):
        run_gemini_step("Re-extracting themes…", _extract_themes)
        st.rerun()

with col_b:
    synth_button_label = (
        "Regenerate syntheses"
        if theme_synth_by_id or paper_synth_by_id
        else "Generate syntheses"
    )
    if st.button(synth_button_label, type="primary"):
        run_gemini_step("Drafting synthesis cells…", _generate_syntheses)
        st.rerun()

source_labels = [_short_source_label(p) for p in papers]
csv_header = ["Theme", *source_labels, "Synthesis"]
csv_rows: list[list[str]] = []
for t in themes:
    row_vals = [t.name]
    for p in papers:
        row_vals.append(contribution_by_cell.get((p.id, t.id), EMPTY_CELL))
    row_vals.append(theme_synth_by_id.get(t.id, EMPTY_CELL))
    csv_rows.append(row_vals)
csv_rows.append(
    [SYNTHESIS_ROW_LABEL]
    + [paper_synth_by_id.get(p.id, EMPTY_CELL) for p in papers]
    + [""]
)
safe_topic = topic_name.replace(" ", "_").replace("/", "_")

with col_c:
    st.download_button(
        "Export CSV",
        data=to_csv_bytes(csv_header, csv_rows),
        file_name=f"{safe_topic}-synthesis-matrix.csv",
        mime="text/csv",
    )

with col_d:
    if st.button("Open in Literature Review"):
        st.switch_page("pages/review_builder.py")
