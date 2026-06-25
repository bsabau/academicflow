import pandas as pd
import streamlit as st

from academicflow.dashboard.queries import list_matrix_rows
from academicflow.dashboard.state import (
    db_session,
    flush_pending_toasts,
    queue_toast,
    render_sidebar,
)
from academicflow.storage.repositories import (
    PaperTopicRepository,
    SynthesisRepository,
)

LOW_CONFIDENCE = 0.7


def _format_authors(authors: list[str]) -> str:
    if not authors:
        return "—"
    first = authors[0].strip()
    if "," in first:
        surname = first.split(",", 1)[0].strip()
    else:
        surname = first.split()[-1] if first.split() else first
    return f"{surname} et al." if len(authors) > 1 else surname


topic = render_sidebar()
flush_pending_toasts()

st.title("Literature Matrix")
if topic is None:
    st.info("Select or create a topic first.")
    st.stop()

assert topic is not None
st.caption(f"Topic: {topic.name}")

with st.spinner("Loading literature matrix..."), db_session() as s:
    rows = list_matrix_rows(s, topic.id)

if not rows:
    st.info("No synthesis entries for this topic yet. Run the daily pipeline.")
    st.stop()


df = pd.DataFrame(
    [
        {
            "entry_id": r.entry_id,
            "paper_id": r.paper_id,
            "arxiv_id": f"https://arxiv.org/abs/{r.arxiv_id}",
            "title": r.title,
            "author": _format_authors(r.authors),
            "date": r.published_at.date() if r.published_at else None,
            "methodology": r.methodology or "",
            "findings": r.findings or "",
            "limitations": r.limitations or "",
            "confidence": r.confidence_score,
            "contradictions": int(r.contradiction_count or 0),
            "approved": bool(r.is_human_verified),
        }
        for r in rows
    ]
)

df = df.sort_values("date", ascending=False, na_position="last").reset_index(drop=True)

bulk_cols = st.columns([1, 1, 8])
visible_paper_ids = [int(pid) for pid in df["paper_id"].tolist()]
if bulk_cols[0].button("Approve all", use_container_width=True):
    with db_session() as s:
        n = PaperTopicRepository(s).bulk_set_verified(
            topic.id, visible_paper_ids, verified=True
        )
    queue_toast(f"Approved {n} entries.")
    st.rerun()
if bulk_cols[1].button("Deselect all", use_container_width=True):
    with db_session() as s:
        n = PaperTopicRepository(s).bulk_set_verified(
            topic.id, visible_paper_ids, verified=False
        )
    queue_toast(f"Deselected {n} entries.")
    st.rerun()

edited = st.data_editor(
    df,
    use_container_width=True,
    hide_index=True,
    disabled=[
        "entry_id",
        "paper_id",
        "arxiv_id",
        "title",
        "author",
        "date",
        "confidence",
        "contradictions",
    ],
    column_order=[
        "arxiv_id",
        "title",
        "author",
        "date",
        "methodology",
        "findings",
        "limitations",
        "confidence",
        "contradictions",
        "approved",
    ],
    column_config={
        "entry_id": None,
        "paper_id": None,
        "arxiv_id": st.column_config.LinkColumn(
            "ArXiv",
            width="small",
            help="Open the paper on arxiv.org",
            display_text=r"https://arxiv\.org/abs/(.+)",
        ),
        "title": st.column_config.TextColumn("Title", width="medium"),
        "author": st.column_config.TextColumn("Author", width="small"),
        "date": st.column_config.DateColumn("Date", format="YYYY-MM-DD", width="small"),
        "methodology": st.column_config.TextColumn("Methodology", width="large"),
        "findings": st.column_config.TextColumn("Findings", width="large"),
        "limitations": st.column_config.TextColumn("Limitations", width="medium"),
        "confidence": st.column_config.ProgressColumn(
            "Conf", min_value=0.0, max_value=1.0, format="%.2f", width="small"
        ),
        "contradictions": st.column_config.NumberColumn(
            "Contras",
            help="Flagged contradiction pairs involving this paper. "
            "Pick the row in *Inspect a row* below to see the detail "
            "panel — when the count is non-zero, an *Open in Evidence "
            "Inspector* button appears there.",
            format="%d",
            width="small",
        ),
        "approved": st.column_config.CheckboxColumn(
            "Approved",
            help="Mark this entry as human-verified.",
            default=False,
            width="small",
        ),
    },
    key="matrix_editor",
)

edit_cols = ["methodology", "findings", "limitations"]
text_diff_mask = (df[edit_cols] != edited[edit_cols]).any(axis=1)
approved_diff_mask = df["approved"] != edited["approved"]
any_diff_mask = text_diff_mask | approved_diff_mask

if any_diff_mask.any():
    n_text = int(text_diff_mask.sum())
    n_appr = int(approved_diff_mask.sum())
    parts: list[str] = []
    if n_text:
        parts.append(f"{n_text} text edit(s)")
    if n_appr:
        parts.append(f"{n_appr} approval toggle(s)")
    st.caption(" · ".join(parts) + " — review then save.")
    if st.button("Save changes"):
        with db_session() as s:
            syn_repo = SynthesisRepository(s)
            pt_repo = PaperTopicRepository(s)
            for idx, row in edited[any_diff_mask].iterrows():
                entry_id = int(row["entry_id"])
                paper_id = int(row["paper_id"])
                if text_diff_mask.loc[idx]:  # type: ignore[call-overload]
                    syn_repo.update_fields(
                        entry_id=entry_id,
                        methodology=row["methodology"] or None,
                        findings=row["findings"] or None,
                        limitations=row["limitations"] or None,
                    )
                pt_repo.set_verified(paper_id, topic.id, bool(row["approved"]))
        st.success("Saved.")
        st.rerun()

st.divider()
detail_options = [int(eid) for eid in edited["entry_id"].tolist()]
detail_labels = {
    int(row["entry_id"]): f"{row['arxiv_id'].rsplit('/', 1)[-1]} — {row['title']}"
    for _, row in edited.iterrows()
}
choice = st.selectbox(
    "Inspect a row",
    options=[None, *detail_options],
    format_func=lambda eid: (
        "— pick a row to see full text —" if eid is None else detail_labels[eid]
    ),
    key=f"matrix_detail_pick_{topic.id}",
)
if choice is not None:
    detail_row = edited.loc[edited["entry_id"] == choice].iloc[0]
    st.markdown(f"#### {detail_labels[choice]}")
    st.markdown("**Methodology**")
    st.markdown(detail_row["methodology"] or "_No methodology recorded._")
    st.markdown("**Findings**")
    st.markdown(detail_row["findings"] or "_No findings recorded._")
    st.markdown("**Limitations**")
    st.markdown(detail_row["limitations"] or "_No limitations recorded._")

    contra_n = int(detail_row.get("contradictions", 0) or 0)
    if contra_n:
        raw_arxiv = detail_row["arxiv_id"].rsplit("/", 1)[-1]
        inspector_label = f"{raw_arxiv} — {detail_row['title'][:80]}"
        if st.button(
            f"Open in Evidence Inspector → ({contra_n} contradiction"
            f"{'s' if contra_n != 1 else ''})",
            key=f"open_inspector_{int(detail_row['entry_id'])}",
            type="primary",
        ):
            st.session_state[f"inspector_choice_{topic.id}"] = inspector_label
            st.switch_page("pages/evidence_inspector.py")

approved = sum(1 for r in rows if r.is_human_verified)
low_conf = sum(
    1
    for r in rows
    if r.confidence_score is not None and r.confidence_score < LOW_CONFIDENCE
)
contras = sum(1 for r in rows if r.contradiction_count)
st.caption(
    f"{len(rows)} entries · {approved} approved · "
    f"{low_conf} below {LOW_CONFIDENCE} confidence · "
    f"{contras} flagged in a contradiction"
)
