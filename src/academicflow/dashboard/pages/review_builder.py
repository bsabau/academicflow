from __future__ import annotations

import time

import streamlit as st

from academicflow.dashboard.lit_review_export import (
    to_docx_bytes,
    to_md_bytes,
    to_pdf_bytes,
)
from academicflow.dashboard.queries import (
    list_review_picker_papers,
    paper_ids_in_verified_themes,
    review_contributors,
    theme_staleness,
)
from academicflow.dashboard.state import db_session, render_sidebar
from academicflow.processing.agents.literature_review_agent import (
    LiteratureReviewAgent,
    LiteratureReviewDocument,
)
from academicflow.processing.gemini_observability import gemini_context
from academicflow.processing.skills.gemini import (
    resolve_gemini_model,
    resolve_gemini_temperature,
)
from academicflow.processing.skills.literature_review_skill import (
    LiteratureReviewSkill,
)
from academicflow.storage.repositories import (
    LiteratureReviewRepository,
    PaperRepository,
    SynthesisRepository,
    ThemeRepository,
    TopicRepository,
)


def _to_document(row) -> LiteratureReviewDocument:
    return LiteratureReviewDocument(
        id=row.id,
        topic_id=row.topic_id,
        title=row.title,
        content_md=row.content_md,
        paper_count=row.paper_count,
        theme_count=row.theme_count,
        model_used=row.model_used,
        generated_at_iso=row.generated_at.isoformat() if row.generated_at else "",
        paper_ids=[rp.paper_id for rp in row.review_papers],
        theme_ids=[rt.theme_id for rt in row.review_themes],
    )


topic_dto = render_sidebar()
st.title("Review Builder")
st.caption(
    "Compose a literature review from the topic's verified themes. The "
    "Synthesis Matrix is the upstream step: approve themes there before "
    "drafting here."
)

if topic_dto is None:
    st.info("No topic selected — pick one in the sidebar.")
    st.stop()

assert topic_dto is not None
topic = topic_dto.id
topic_name = topic_dto.name

with db_session() as s:
    entries = SynthesisRepository(s).get_by_topic(topic)
    synthesis_count = len(entries)
    lm_approved_paper_ids = {
        p.id for p in PaperRepository(s).get_by_topic_verified(topic)
    }
    theme_repo = ThemeRepository(s)
    all_themes = theme_repo.get_by_topic(topic)
    verified_themes = [t for t in all_themes if t.is_human_verified]
    verified_theme_ids = {t.id for t in verified_themes}
    theme_paper_ids = paper_ids_in_verified_themes(
        theme_repo.get_paper_themes(topic), verified_theme_ids
    )
    picks = list_review_picker_papers(s, topic, theme_paper_ids, lm_approved_paper_ids)
    revisions = [
        _to_document(r)
        for r in LiteratureReviewRepository(s).list_for_topic(topic, limit=10)
    ]

if not picks:
    st.warning(
        "This topic has no papers yet — run the pipeline (Pipeline Monitor) first."
    )
    st.stop()
if synthesis_count == 0:
    st.warning(
        "No synthesis entries for this topic yet — let the pipeline finish extraction "
        "before drafting a review."
    )
    st.stop()

if not all_themes:
    st.warning(
        "No themes for this topic yet — generate them on the **Synthesis Matrix** "
        "before drafting a review."
    )
    st.page_link(
        "pages/synthesis_matrix.py",
        label="Go to the Synthesis Matrix →",
    )
    st.stop()
if not verified_themes:
    st.info(
        f"{len(all_themes)} themes exist but none are verified yet. Verify at "
        "least one on the **Synthesis Matrix** before drafting a review."
    )
    st.page_link(
        "pages/synthesis_matrix.py",
        label="Verify themes →",
    )
    st.stop()

st.subheader("1 · Frame the review")
default_title = f"Literature Review: {topic_name}"
title = st.text_input("Working title", value=default_title, key="lit_title")

all_ids = [p.id for p in picks]
default_ids = {p.id for p in picks if p.is_in_verified_theme}

default_signature = ",".join(str(i) for i in sorted(default_ids))
init_flag_key = f"lit_pick_init_{topic}_{default_signature}"
if not st.session_state.get(init_flag_key):
    for p in picks:
        st.session_state[f"lit_pick_{topic}_{p.id}"] = p.id in default_ids
    st.session_state[init_flag_key] = True

st.markdown("**Papers to include** *(default: papers contributing to verified themes)*")

cols = st.columns([1, 1, 6])
if cols[0].button("Select all"):
    for p in picks:
        st.session_state[f"lit_pick_{topic}_{p.id}"] = True
    st.rerun()
if cols[1].button("Clear"):
    for p in picks:
        st.session_state[f"lit_pick_{topic}_{p.id}"] = False
    st.rerun()

selected_ids: list[int] = []
with st.container(height=260):
    for p in picks:
        key = f"lit_pick_{topic}_{p.id}"
        label = f"{p.arxiv_id} — {p.title}"
        if p.is_in_verified_theme:
            label += "  ·  ✓ in verified theme"
        elif p.is_lm_approved:
            label += "  ·  approved (no verified theme yet)"
        if st.checkbox(label, key=key):
            selected_ids.append(p.id)
selected_ids.sort()
st.caption(f"{len(selected_ids)} of {len(picks)} papers selected")

generate_label = (
    "Regenerate literature review" if revisions else "Generate literature review"
)
generate = st.button(
    generate_label,
    type="primary",
    disabled=len(selected_ids) == 0,
)


def _run_pipeline(
    topic_id: int, paper_ids: list[int], title_override: str
) -> LiteratureReviewDocument:
    overall = st.status("Drafting the literature review…", expanded=True)

    with overall:
        t0 = time.perf_counter()
        st.write(f"01 · Loading {len(paper_ids)} selected papers")

        t2 = time.perf_counter()
        st.write("02 · Drafting sections + references")
        with db_session() as s:
            model_name = resolve_gemini_model(s)
            temperature = resolve_gemini_temperature(s)
            review_agent = LiteratureReviewAgent(
                skill=LiteratureReviewSkill(model=model_name, temperature=temperature),
                topic_repo=TopicRepository(s),
                theme_repo=ThemeRepository(s),
                paper_repo=PaperRepository(s),
                review_repo=LiteratureReviewRepository(s),
                model_name=model_name,
            )
            with gemini_context(topic_id=topic_id):
                doc = review_agent.generate_for_topic(topic_id, paper_ids=paper_ids)
        st.write(f"   ✓ review drafted ({time.perf_counter() - t2:.1f}s)")

        if title_override and title_override != doc.title:
            with db_session() as s:
                row = LiteratureReviewRepository(s).get_by_id(doc.id)
                if row is not None:
                    row.title = title_override
                    s.flush()
            doc = doc.model_copy(update={"title": title_override})

        overall.update(
            label=f"Done in {time.perf_counter() - t0:.1f}s",
            state="complete",
        )
    return doc


if generate:
    try:
        _run_pipeline(topic, selected_ids, title)
    except Exception as exc:
        st.error(f"Generation failed: {exc}")
    else:
        st.rerun()


if not revisions:
    st.info("No literature review generated yet for this topic.")
    st.stop()

st.divider()
st.subheader("Last generated review")

with db_session() as s:
    _staleness = theme_staleness(s, topic)
if _staleness.lit_review_stale:
    st.warning(
        "Draft is stale relative to current themes — a theme was edited "
        "after this review was generated. Regenerate to refresh."
    )

if len(revisions) > 1:
    version_key = f"lit_version_{topic}"
    revisions_by_id = {r.id: r for r in revisions}
    labels_by_id = {
        r.id: f"{r.generated_at_iso} · {r.theme_count} themes · {r.paper_count} sources"
        for r in revisions
    }
    chosen_id = st.selectbox(
        "Version",
        options=list(revisions_by_id.keys()),
        index=0,
        format_func=lambda rid: labels_by_id[rid],
        key=version_key,
    )
    doc = revisions_by_id[chosen_id]
else:
    doc = revisions[0]

st.caption(
    f"generated {doc.generated_at_iso} · {doc.paper_count} sources · "
    f"{doc.theme_count} themes · {doc.model_used}"
)

with st.expander(
    f"Contributors ({len(doc.paper_ids)} papers · {len(doc.theme_ids)} themes)"
):
    if not doc.paper_ids and not doc.theme_ids:
        st.caption(
            "Contributors weren't recorded for this draft. Re-generate to "
            "capture the paper + theme selection going forward."
        )
    else:
        with db_session() as s:
            contributors = review_contributors(
                s, doc.topic_id, doc.paper_ids, doc.theme_ids
            )
        if contributors.theme_names:
            st.markdown("**Themes**")
            st.dataframe(
                [{"name": n} for n in contributors.theme_names],
                hide_index=True,
                use_container_width=True,
            )
        if contributors.papers:
            st.markdown("**Papers**")
            st.dataframe(
                [p.model_dump() for p in contributors.papers],
                hide_index=True,
                use_container_width=True,
            )

st.markdown(doc.content_md)

st.divider()
st.subheader("Export")
safe_name = doc.title.replace(" ", "_").replace(":", "")
cols = st.columns(3)
cols[0].download_button(
    "Download .md",
    data=to_md_bytes(doc.content_md),
    file_name=f"{safe_name}.md",
    mime="text/markdown",
)
try:
    cols[1].download_button(
        "Download .docx",
        data=to_docx_bytes(doc.content_md),
        file_name=f"{safe_name}.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
except Exception as exc:
    cols[1].error(f".docx export failed: {exc}")
try:
    cols[2].download_button(
        "Download .pdf",
        data=to_pdf_bytes(doc.content_md),
        file_name=f"{safe_name}.pdf",
        mime="application/pdf",
    )
except Exception as exc:
    cols[2].error(f".pdf export failed: {exc}")
