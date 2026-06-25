from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import streamlit as st
from dotenv import load_dotenv
from pydantic import BaseModel
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from academicflow.config import require_database_url
from academicflow.processing.skills.gemini import (
    resolve_gemini_model,
    resolve_gemini_temperature,
)
from academicflow.storage.models import Paper
from academicflow.storage.repositories import TopicRepository

load_dotenv()


class PendingToast(BaseModel):
    message: str
    icon: str | None = None


def queue_toast(message: str, *, icon: str | None = None) -> None:
    st.session_state.setdefault("_pending_toasts", []).append(
        PendingToast(message=message, icon=icon)
    )


def flush_pending_toasts() -> None:
    for toast in st.session_state.pop("_pending_toasts", []):
        if toast.icon:
            st.toast(toast.message, icon=toast.icon)
        else:
            st.toast(toast.message)


class TopicDTO(BaseModel):
    id: int
    name: str
    keywords: list[str]
    categories: list[str] = []
    is_paused: bool = False
    operator: str = "or"
    search_field: str = "all"


@st.cache_resource
def get_engine() -> Engine:
    return create_engine(require_database_url())


@contextmanager
def db_session() -> Iterator[Session]:
    s = Session(get_engine())
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def run_gemini_step(
    start_label: str, action: Callable[[Session, str, float], str]
) -> None:
    with st.status(start_label, expanded=True) as status:
        t0 = time.perf_counter()
        try:
            with db_session() as s:
                model_name = resolve_gemini_model(s)
                temperature = resolve_gemini_temperature(s)
                done_label = action(s, model_name, temperature)
        except ValueError as exc:
            status.update(label="Cannot proceed", state="error")
            st.error(str(exc))
            st.stop()
        status.update(
            label=f"{done_label} in {time.perf_counter() - t0:.1f}s",
            state="complete",
        )


@st.cache_data(ttl=60)
def load_topics() -> list[tuple[int, str]]:
    with db_session() as s:
        return [(t.id, t.name) for t in TopicRepository(s).get_all()]


def init_session_state() -> None:
    st.session_state.setdefault("selected_topic_id", None)


def _topic_id_from_query_params(valid_ids: list[int]) -> int | None:
    raw = st.query_params.get("topic")
    if raw is None:
        return None
    try:
        candidate = int(raw)
    except (TypeError, ValueError):
        return None
    return candidate if candidate in valid_ids else None


def render_sidebar() -> TopicDTO | None:
    init_session_state()
    topics = load_topics()
    if not topics:
        st.sidebar.info("No topics yet — add one in the Topics page.")
        _render_sidebar_status()
        return None

    ids = [tid for tid, _ in topics]
    labels = {tid: name for tid, name in topics}

    from_url = _topic_id_from_query_params(ids)
    if st.session_state.get("selected_topic_id") is None and from_url is not None:
        st.session_state.selected_topic_id = from_url

    current = st.session_state.get("selected_topic_id")
    default_index = ids.index(current) if current in ids else 0

    chosen = st.sidebar.selectbox(
        "Active topic",
        options=ids,
        index=default_index,
        format_func=lambda tid: labels[tid],
        key="topic_selector",
    )
    st.session_state.selected_topic_id = chosen
    if str(st.query_params.get("topic")) != str(chosen):
        st.query_params["topic"] = str(chosen)

    with db_session() as s:
        topic = TopicRepository(s).get_by_id(chosen)
        dto = None
        if topic is not None:
            dto = TopicDTO(
                id=topic.id,
                name=topic.name,
                keywords=list(topic.keywords),
                categories=list(topic.categories),
                is_paused=topic.is_paused,
                operator=topic.operator,
                search_field=topic.search_field,
            )

    _render_sidebar_status()
    return dto


@st.cache_data(ttl=30)
def _sidebar_status_snapshot() -> tuple[str, int, bool]:
    with db_session() as s:
        model = resolve_gemini_model(s)
        paper_count = int(s.scalar(select(func.count()).select_from(Paper)) or 0)
        pgvector_ok = True
    return model, paper_count, pgvector_ok


def _render_sidebar_status() -> None:
    try:
        model, paper_count, pgvector_ok = _sidebar_status_snapshot()
        pgvector_label = "pgvector online" if pgvector_ok else "pgvector offline"
    except Exception:
        model, paper_count, pgvector_label = "model unknown", 0, "pgvector offline"

    paper_word = "paper" if paper_count == 1 else "papers"
    st.sidebar.divider()
    st.sidebar.caption(f"{model} · {paper_count} {paper_word} · {pgvector_label}")
