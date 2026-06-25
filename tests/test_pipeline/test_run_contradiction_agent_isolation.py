from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest
from dagster import build_asset_context
from sqlalchemy.orm import Session

from academicflow.pipeline.assets import processing as proc
from academicflow.storage.models import Paper, SynthesisEntry, Topic


def test_run_contradiction_agent_continues_after_per_entry_failure(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    topic = Topic(name="T", keywords=["k"])
    db_session.add(topic)
    db_session.flush()

    papers = [
        Paper(arxiv_id=f"con.{i}", title=f"P{i}", authors=["a"]) for i in range(3)
    ]
    db_session.add_all(papers)
    db_session.flush()
    entries = [SynthesisEntry(paper_id=p.id) for p in papers]
    db_session.add_all(entries)
    db_session.flush()
    entry_ids = [e.id for e in entries]
    failing_id = entry_ids[1]

    db = MagicMock()

    @contextmanager
    def _fake_session():
        yield db_session

    db.session.side_effect = _fake_session

    monkeypatch.setattr(proc, "ContradictionSkill", lambda **_: MagicMock())
    monkeypatch.setattr(proc, "resolve_gemini_model", lambda _s: "m")
    monkeypatch.setattr(proc, "resolve_gemini_temperature", lambda _s: 0.0)
    monkeypatch.setattr(proc, "resolve_contradiction_threshold", lambda _s: 0.85)

    class _Pair:
        saved_contradiction_id = 1

    class _OkResult:
        pairs = [_Pair()]
        candidates_found = 1

    class _Agent:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def run(self, entry: SynthesisEntry, *, topic_id: int):
            if entry.id == failing_id:
                raise RuntimeError("simulated Gemini 500")
            return _OkResult()

    monkeypatch.setattr(proc, "ContradictionAgent", _Agent)

    saved = proc.run_contradiction_agent(
        context=build_asset_context(),
        db=db,
        run_extraction_agent=proc.ExtractionAgentOutcome(
            synthesis_ids=entry_ids, topic_id=topic.id
        ),
    )

    assert saved == 2
