import streamlit as st

from academicflow.dashboard.queries import (
    contradictions_for_paper,
    get_paper_detail,
    list_matrix_rows,
    top_evidence_chunks,
)
from academicflow.dashboard.state import db_session, render_sidebar
from academicflow.processing.embeddings import embed_text
from academicflow.storage.repositories import ContradictionRepository

topic = render_sidebar()

st.title("Evidence Inspector")

with st.expander("How to read this page"):
    st.markdown(
        """
- **Pick an entry** — one row per synthesis entry for the active topic.
  Labels are `arxiv_id — title`; the Literature Matrix's *Open in Evidence
  Inspector* button pre-seeds this picker so you land on the same row.
- **Header** shows the paper (title, authors, ArXiv link) plus the
  extraction's **confidence** score and a **VERIFIED** tag when the
  researcher has approved it on the Literature Matrix.
- **Extracted finding** = the exact text from `synthesis_entries.findings`
  that drives the rest of the page (it's the query vector for the chunk
  search and the seed for contradiction detection).
- **Top 3 supporting chunks** = nearest paragraphs from this topic's
  embedded chunks (cosine similarity, pgvector). Each chunk shows its
  section (e.g. `§Methods`) or `chunk #N` for legacy rows, plus the
  similarity score.
- **Contradictions** = pairs flagged by the ContradictionAgent for this
  paper within the current topic. Use **Confirm** / **Dismiss** to settle
  each one — the decision is stored on the `contradictions` row.

Read-only otherwise — text edits, approval toggles, and theme
verification all live on the Literature Matrix and Synthesis Matrix
pages.
        """
    )

if topic is None:
    st.info("Select or create a topic first.")
    st.stop()

assert topic is not None
st.caption(f"Topic: {topic.name}")

with st.spinner("Loading entries..."), db_session() as s:
    rows = list_matrix_rows(s, topic.id)

if not rows:
    st.info("No synthesis entries for this topic yet. Run the daily pipeline first.")
    st.stop()


rows_by_id = {r.entry_id: r for r in rows}
label_for = {f"{r.arxiv_id} — {r.title[:80]}": r.entry_id for r in rows}
choice = st.selectbox(
    "Inspect entry",
    options=list(label_for.keys()),
    key=f"inspector_choice_{topic.id}",
)
entry_id = label_for[choice]
selected = rows_by_id[entry_id]

with db_session() as s:
    paper = get_paper_detail(s, selected.paper_id)

if paper is None:
    st.error("Paper row missing — DB inconsistency.")
    st.stop()

assert paper is not None
meta_l, meta_r = st.columns([3, 1])
with meta_l:
    st.subheader(paper.title)
    st.caption(", ".join(paper.authors) if paper.authors else "no authors recorded")
    st.markdown(
        f"**ArXiv:** [{paper.arxiv_id}](https://arxiv.org/abs/{paper.arxiv_id})"
    )
with meta_r:
    st.metric(
        "confidence",
        f"{selected.confidence_score:.2f}" if selected.confidence_score else "n/a",
    )
    if selected.is_human_verified:
        st.caption("VERIFIED")

if selected.findings:
    st.markdown("**Extracted finding**")
    st.write(selected.findings)

st.divider()
st.subheader("Top 3 supporting chunks")
if not selected.findings:
    st.info("Selected entry has no findings text — nothing to embed.")
else:
    with st.spinner("Embedding finding and searching chunks..."):
        query_vec = embed_text(selected.findings)
        with db_session() as s:
            hits = top_evidence_chunks(s, topic.id, query_vec, limit=3)
    if not hits:
        st.info(
            "No chunks indexed for this topic yet. "
            "Run `generate_embeddings` in Dagster."
        )
    else:
        for hit in hits:
            with st.container(border=True):
                head, score = st.columns([4, 1])
                locator = (
                    f"§{hit.section_name}"
                    if hit.section_name
                    else f"chunk #{hit.chunk_index}"
                )
                head.markdown(f"**{hit.arxiv_id}** · *{hit.paper_title}* · {locator}")
                score.metric("similarity", f"{hit.similarity:.3f}")
                st.write(hit.content)

st.divider()
st.subheader("Contradictions")
with db_session() as s:
    contras = contradictions_for_paper(s, topic.id, paper.id)

if not contras:
    st.caption("No contradictions involve this paper.")
else:
    st.caption(f"{len(contras)} flagged pair(s).")
    for c in contras:
        status = (
            "confirmed"
            if c.is_confirmed is True
            else "dismissed"
            if c.is_confirmed is False
            else "pending review"
        )
        with st.container(border=True):
            head, score = st.columns([4, 1])
            head.markdown(
                f"**vs {c.other_arxiv_id}** · *{c.other_title}* · "
                f"`{c.detection_method or 'embedding+llm'}` · **{status}**"
            )
            if c.similarity_score is not None:
                score.metric("similarity", f"{c.similarity_score:.3f}")
            if c.description:
                st.write(c.description)
            confirm_col, dismiss_col, _ = st.columns([1, 1, 4])
            if confirm_col.button("Confirm", key=f"confirm-{c.contradiction_id}"):
                with db_session() as s:
                    ContradictionRepository(s).confirm(c.contradiction_id)
                st.rerun()
            if dismiss_col.button("Dismiss", key=f"dismiss-{c.contradiction_id}"):
                with db_session() as s:
                    ContradictionRepository(s).dismiss(c.contradiction_id)
                st.rerun()
