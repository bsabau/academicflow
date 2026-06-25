from datetime import date, timedelta

import streamlit as st

from academicflow.dashboard.queries import list_all_topic_stats
from academicflow.dashboard.state import (
    db_session,
    flush_pending_toasts,
    load_topics,
    queue_toast,
    render_sidebar,
)
from academicflow.ingestion.categories import (
    ALL_CATEGORIES,
    CATEGORY_LABELS,
    PRESETS,
    InvalidCategoryError,
    normalize_categories,
)
from academicflow.ingestion.keywords import normalize_keywords
from academicflow.pipeline.launcher import (
    DagsterUnreachableError,
    submit_backfill,
    submit_topic_created_run,
)
from academicflow.processing.skills.gemini import (
    resolve_gemini_model,
    resolve_gemini_temperature,
)
from academicflow.processing.skills.topic_extraction_skill import TopicExtractionSkill
from academicflow.storage.enums import PipelineSource, PipelineStatus
from academicflow.storage.repositories import PipelineRunRepository, TopicRepository

render_sidebar()
flush_pending_toasts()

_SEARCH_FIELDS = ["all", "title", "abstract"]
_SEARCH_FIELD_LABELS = {
    "all": "All fields (broadest)",
    "title": "Title only (most precise)",
    "abstract": "Abstract only",
}
_SEARCH_FIELD_HELP = (
    "Which ArXiv field the keywords search. 'All fields' is broadest "
    "(matches title, abstract, and everything else); 'Title only' matches "
    "the precision of a manual arXiv title search; 'Abstract only' matches "
    "just the abstract."
)

st.title("Topics")
st.caption("Each topic drives one daily ArXiv search and one literature matrix.")


def _parse_extra(extra_raw: str) -> list[str]:
    return [c.strip() for c in extra_raw.split(",") if c.strip()]


with st.spinner("Loading topics..."):
    topics = load_topics()
if not topics:
    st.info("No topics yet — create the first one below to enable the daily pipeline.")
else:
    cols = st.columns(min(3, len(topics)))
    with db_session() as s:
        stats_by_id = {ts.topic_id: ts for ts in list_all_topic_stats(s)}
        repeated_cols = cols * (len(topics) // len(cols) + 1)
        for col, (tid, _name) in zip(repeated_cols, topics, strict=False):
            stats = stats_by_id.get(tid)
            if stats is None:
                continue
            with col.container(border=True):
                header_cols = st.columns([4, 1])
                header_cols[0].subheader(stats.name)
                if stats.is_paused:
                    header_cols[1].markdown(
                        ":orange-badge[⏸ Paused]",
                        help=(
                            "The daily schedule skips this topic. Manual "
                            "trigger and backfill still work."
                        ),
                    )
                st.caption(", ".join(stats.keywords) or "no keywords")
                st.caption(
                    "Categories: "
                    + (", ".join(stats.categories) or "any (all of ArXiv)")
                )
                m1, m2, m3 = st.columns(3)
                m1.metric("papers", stats.paper_count)
                m2.metric("findings", stats.synthesis_count)
                m3.metric("contradictions", stats.contradiction_count)

                pause_label = (
                    "Resume daily ingestion"
                    if stats.is_paused
                    else "Pause daily ingestion"
                )
                if st.button(pause_label, key=f"pause_toggle_{tid}"):
                    with db_session() as pause_s:
                        TopicRepository(pause_s).set_paused(tid, not stats.is_paused)
                    st.cache_data.clear()
                    queue_toast(
                        f"{'Resumed' if stats.is_paused else 'Paused'} {stats.name!r}.",
                        icon="⏸️" if not stats.is_paused else "▶️",
                    )
                    st.rerun()

                op_choice = st.radio(
                    "Keyword combinator",
                    options=["or", "and"],
                    index=0 if stats.operator == "or" else 1,
                    format_func=lambda v: (
                        "OR (broad — any keyword)"
                        if v == "or"
                        else "AND (strict — every keyword)"
                    ),
                    horizontal=True,
                    key=f"op_{tid}",
                    help=(
                        "OR matches papers containing any keyword — broad recall, "
                        "Gemini triage filters relevance. AND requires every "
                        "keyword to appear; use it only for very precise topics."
                    ),
                )
                if op_choice != stats.operator:
                    with db_session() as op_s:
                        TopicRepository(op_s).set_operator(tid, op_choice)
                    st.cache_data.clear()
                    queue_toast(
                        f"Set combinator for {stats.name!r} to {op_choice.upper()}.",
                        icon="🔁",
                    )
                    st.rerun()

                field_choice = st.selectbox(
                    "Search field",
                    options=_SEARCH_FIELDS,
                    index=_SEARCH_FIELDS.index(stats.search_field),
                    format_func=lambda v: _SEARCH_FIELD_LABELS[v],
                    key=f"field_{tid}",
                    help=_SEARCH_FIELD_HELP,
                )
                if field_choice != stats.search_field:
                    with db_session() as field_s:
                        TopicRepository(field_s).set_search_field(tid, field_choice)
                    st.cache_data.clear()
                    queue_toast(
                        f"Set search field for {stats.name!r} to "
                        f"{_SEARCH_FIELD_LABELS[field_choice]}.",
                        icon="🔁",
                    )
                    st.rerun()

                with st.expander("Edit keywords & categories"):
                    edit_keywords_default = ", ".join(stats.keywords)
                    edit_keywords_raw = st.text_input(
                        "Keywords (comma-separated)",
                        value=edit_keywords_default,
                        key=f"edit_kw_{tid}",
                        help=(
                            "ArXiv treats each keyword as a literal token. "
                            "Use space-separated phrases (e.g. `large language "
                            "models`), not hyphenated forms."
                        ),
                    )
                    edit_default = [c for c in stats.categories if c in ALL_CATEGORIES]
                    edit_extra_default = ", ".join(
                        c for c in stats.categories if c not in ALL_CATEGORIES
                    )
                    picked = st.multiselect(
                        "Categories",
                        options=list(ALL_CATEGORIES),
                        default=edit_default,
                        format_func=lambda c: CATEGORY_LABELS.get(c, c),
                        key=f"edit_cats_{tid}",
                    )
                    extra_raw = st.text_input(
                        "Other (comma-separated; rarely needed now)",
                        value=edit_extra_default,
                        key=f"edit_extra_{tid}",
                    )
                    st.caption(
                        "Changes apply to the next daily run. Use the Pipeline "
                        "Monitor (or the backfill expander below) to re-scan "
                        "history against the new keywords."
                    )
                    save_cats_clicked = st.button(
                        "Save changes", key=f"save_cats_{tid}"
                    )

                with st.expander("Backfill from a start date"):
                    st.caption(
                        "Launches an on-demand Dagster run that ingests papers "
                        "submitted on/after the chosen date. Requires the local "
                        "Dagster webserver to be running."
                    )
                    bf_start = st.date_input(
                        "Start date",
                        value=stats.last_backfill_start
                        or (date.today() - timedelta(days=30)),
                        max_value=date.today(),
                        key=f"bf_start_{tid}",
                    )
                    bf_end = st.date_input(
                        "End date (optional)",
                        value=stats.last_backfill_end or date.today(),
                        max_value=date.today(),
                        key=f"bf_end_{tid}",
                    )
                    bf_cap = st.number_input(
                        "Max papers (hard cap)",
                        min_value=10,
                        max_value=2_000,
                        value=stats.last_backfill_cap or 200,
                        step=10,
                        key=f"bf_cap_{tid}",
                    )
                    if st.button("Start backfill", key=f"bf_go_{tid}"):
                        try:
                            result = submit_backfill(
                                topic_name=stats.name,
                                topic_keywords=list(stats.keywords),
                                start_date=bf_start.isoformat(),
                                end_date=bf_end.isoformat() if bf_end else None,
                                max_papers=int(bf_cap),
                                topic_operator=stats.operator,
                                topic_search_field=stats.search_field,
                            )
                        except DagsterUnreachableError as exc:
                            st.error(str(exc))
                        else:
                            with db_session() as bf_s:
                                TopicRepository(bf_s).set_last_backfill(
                                    tid,
                                    start=bf_start,
                                    end=bf_end,
                                    cap=int(bf_cap),
                                )
                                PipelineRunRepository(bf_s).upsert_by_dagster_run_id(
                                    dagster_run_id=result.run_id,
                                    topic_id=tid,
                                    status=PipelineStatus.QUEUED,
                                    source=PipelineSource.BACKFILL,
                                )
                            st.cache_data.clear()
                            queue_toast(
                                f"Backfill launched — run `{result.run_id}`.",
                                icon="🚀",
                            )
                            st.rerun()

                if save_cats_clicked:
                    new_keywords = normalize_keywords(
                        [k for k in edit_keywords_raw.split(",")]
                    )
                    if not new_keywords:
                        st.error("At least one keyword is required.")
                    else:
                        try:
                            merged = normalize_categories(
                                picked + _parse_extra(extra_raw)
                            )
                        except InvalidCategoryError as exc:
                            st.error(str(exc))
                        else:
                            with db_session() as edit_s:
                                repo = TopicRepository(edit_s)
                                repo.set_keywords(tid, new_keywords)
                                repo.set_categories(tid, merged)
                            st.cache_data.clear()
                            queue_toast("Keywords and categories updated.", icon="✅")
                            st.rerun()

                with st.expander("Danger zone — delete topic"):
                    st.caption(
                        f"Permanently deletes the topic **{stats.name}** and "
                        f"all related papers ({stats.paper_count}), findings "
                        f"({stats.synthesis_count}), contradictions "
                        f"({stats.contradiction_count}), and pipeline run "
                        "history. Stops the daily ingestion for this topic. "
                        "Cannot be undone."
                    )
                    confirm = st.text_input(
                        f"Type the topic name (`{stats.name}`) to confirm:",
                        key=f"del_confirm_{tid}",
                    )
                    if st.button(
                        "Delete topic",
                        key=f"del_go_{tid}",
                        type="primary",
                        disabled=confirm.strip() != stats.name,
                    ):
                        with db_session() as del_s:
                            TopicRepository(del_s).delete(tid)
                        if st.session_state.get("selected_topic_id") == tid:
                            st.session_state.pop("selected_topic_id", None)
                        st.cache_data.clear()
                        queue_toast(f"Deleted topic {stats.name!r}.", icon="🗑️")
                        st.rerun()

st.divider()
st.subheader("Add a new topic")

with st.expander(
    "Describe what you want to research (AI suggests fields)", expanded=False
):
    st.caption(
        "Type a sentence or paragraph about your research interest. "
        "Gemini will suggest a topic name, ArXiv keywords, and categories — "
        "you review and edit them in the form below before saving."
    )
    description = st.text_area(
        "Description",
        placeholder=(
            "e.g. I want to track recent advances in retrieval-augmented "
            "generation for clinical question answering, especially papers "
            "that evaluate hallucination rates on medical benchmarks."
        ),
        key="new_topic_description",
        height=140,
    )
    if st.button("Suggest with AI ✨", key="new_topic_suggest"):
        if not description.strip():
            st.error("Add a description before requesting a suggestion.")
        else:
            try:
                with db_session() as s:
                    skill = TopicExtractionSkill(
                        model=resolve_gemini_model(s),
                        temperature=resolve_gemini_temperature(s),
                    )
                with st.spinner("Asking Gemini for a topic skeleton…"):
                    suggestion = skill.extract(description)
            except Exception as exc:  # noqa: BLE001 — surface any Gemini/IO error in-page
                st.error(f"Could not generate a suggestion: {exc}")
            else:
                st.session_state["new_topic_name"] = suggestion.name
                st.session_state["new_topic_keywords_raw"] = ", ".join(
                    suggestion.keywords
                )
                st.session_state["new_topic_categories"] = list(suggestion.categories)
                st.session_state["new_topic_suggestion_confidence"] = (
                    suggestion.confidence_score
                )
                st.rerun()

if "new_topic_suggestion_confidence" in st.session_state:
    st.info(
        f"AI suggestion applied (confidence "
        f"{st.session_state['new_topic_suggestion_confidence']:.2f}). "
        "Edit any field below before creating the topic."
    )

preset_label = st.selectbox(
    "Preset (optional — fills the category picker below)",
    options=["— none —", *PRESETS.keys()],
    index=0,
    key="new_topic_preset",
)
if st.button("Apply preset", disabled=preset_label == "— none —"):
    st.session_state["new_topic_categories"] = list(PRESETS[preset_label])
    st.rerun()

default_cats = st.session_state.get("new_topic_categories", [])
curated_default = [c for c in default_cats if c in ALL_CATEGORIES]
extra_default = ", ".join(c for c in default_cats if c not in ALL_CATEGORIES)

with st.form("new_topic", clear_on_submit=True):
    name = st.text_input(
        "Name",
        value=st.session_state.get("new_topic_name", ""),
        placeholder="LLM Evaluation",
    )
    keywords_raw = st.text_input(
        "Keywords (comma-separated)",
        value=st.session_state.get("new_topic_keywords_raw", ""),
        placeholder="large language model, evaluation, benchmark",
    )
    categories_picked = st.multiselect(
        "ArXiv categories (OR; empty = all of ArXiv)",
        options=list(ALL_CATEGORIES),
        default=curated_default,
        format_func=lambda c: CATEGORY_LABELS.get(c, c),
        help=(
            "Type to filter the full ArXiv taxonomy (Physics, Math, "
            "Biology, Chemistry, …). Multiple categories are combined "
            "with OR (any match)."
        ),
    )
    extra_raw = st.text_input(
        "Other categories (comma-separated; rarely needed now)",
        value=extra_default,
    )
    new_topic_operator = st.radio(
        "Keyword combinator",
        options=["or", "and"],
        index=0,
        format_func=lambda v: (
            "OR (broad — any keyword)" if v == "or" else "AND (strict — every keyword)"
        ),
        horizontal=True,
        help=(
            "OR matches papers containing any keyword — broad recall, "
            "Gemini triage filters relevance. AND requires every "
            "keyword to appear; use it only for very precise topics."
        ),
    )
    new_topic_search_field = st.selectbox(
        "Search field",
        options=_SEARCH_FIELDS,
        index=0,
        format_func=lambda v: _SEARCH_FIELD_LABELS[v],
        help=_SEARCH_FIELD_HELP,
    )
    new_topic_start = st.date_input(
        "Backfill from (optional — leave blank to ingest only the latest papers)",
        value=None,
        max_value=date.today(),
        help=(
            "If set, the auto-launched Dagster run backfills the topic from "
            "this date instead of running the standard latest-N ingestion."
        ),
    )
    new_topic_cap = st.number_input(
        "Cap for the initial ingestion (max papers)",
        min_value=10,
        max_value=2_000,
        value=25,
        step=5,
        help=(
            "Bounds the first auto-launched run for this topic — applies on "
            "both branches (backfill if a start date is set, otherwise the "
            "topic_created ingestion). Subsequent scheduled / manual runs "
            "stay uncapped and rely on filter_processed for deduping."
        ),
    )
    submitted = st.form_submit_button("Create topic")
    if submitted:
        keywords = [k.strip() for k in keywords_raw.split(",") if k.strip()]
        if not name.strip():
            st.error("Topic name is required.")
        elif not keywords:
            st.error("At least one keyword is required.")
        else:
            try:
                cats = normalize_categories(categories_picked + _parse_extra(extra_raw))
            except InvalidCategoryError as exc:
                st.error(str(exc))
            else:
                with db_session() as s:
                    new_topic = TopicRepository(s).create(
                        name.strip(),
                        keywords,
                        cats,
                        operator=new_topic_operator,
                        search_field=new_topic_search_field,
                    )
                    new_topic_id = new_topic.id
                st.cache_data.clear()
                for k in (
                    "new_topic_categories",
                    "new_topic_name",
                    "new_topic_keywords_raw",
                    "new_topic_description",
                    "new_topic_suggestion_confidence",
                ):
                    st.session_state.pop(k, None)
                queue_toast(f"Created topic {name.strip()!r}.", icon="✅")
                try:
                    if new_topic_start:
                        result = submit_backfill(
                            topic_name=name.strip(),
                            topic_keywords=keywords,
                            start_date=new_topic_start.isoformat(),
                            max_papers=int(new_topic_cap),
                            topic_operator=new_topic_operator,
                            topic_search_field=new_topic_search_field,
                        )
                        launch_kind = "backfill"
                    else:
                        result = submit_topic_created_run(
                            topic_name=name.strip(),
                            topic_keywords=keywords,
                            topic_operator=new_topic_operator,
                            topic_search_field=new_topic_search_field,
                            max_papers=int(new_topic_cap),
                        )
                        launch_kind = "ingestion"
                except DagsterUnreachableError as exc:
                    queue_toast(
                        f"Topic saved, but no Dagster run was started — {exc}",
                        icon="⚠️",
                    )
                else:
                    with db_session() as nt_s:
                        PipelineRunRepository(nt_s).upsert_by_dagster_run_id(
                            dagster_run_id=result.run_id,
                            topic_id=new_topic_id,
                            status=PipelineStatus.QUEUED,
                            source=(
                                PipelineSource.BACKFILL
                                if launch_kind == "backfill"
                                else PipelineSource.TOPIC_CREATED
                            ),
                        )
                        nt_topic_repo = TopicRepository(nt_s)
                        if launch_kind == "backfill":
                            assert new_topic_start is not None
                            nt_topic_repo.set_last_backfill(
                                new_topic_id,
                                start=new_topic_start,
                                end=None,
                                cap=int(new_topic_cap),
                            )
                        else:
                            nt_topic_repo.set_last_backfill_cap(
                                new_topic_id, int(new_topic_cap)
                            )
                    queue_toast(
                        f"{launch_kind.capitalize()} run launched — {result.run_id}",
                        icon="🚀",
                    )
                st.rerun()
