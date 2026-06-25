from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from dagster import build_asset_context
from sqlalchemy.orm import Session

from academicflow.pipeline.assets import processing as proc
from academicflow.pipeline.config import PipelineConfig
from academicflow.storage.models import Paper, Topic


@pytest.fixture
def paper_pdf(tmp_path: Path) -> Path:
    p = tmp_path / "fake.pdf"
    p.write_bytes(b"%PDF-1.4\n%fake\n")
    return p


def test_run_extraction_agent_continues_after_per_paper_failure(
    db_session: Session,
    paper_pdf: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    topic = Topic(name="T", keywords=["k"])
    db_session.add(topic)
    db_session.flush()

    papers = [
        Paper(
            arxiv_id=f"iso.{i}",
            title=f"P{i}",
            authors=["a"],
            pdf_local_path=str(paper_pdf),
        )
        for i in range(3)
    ]
    db_session.add_all(papers)
    db_session.flush()
    paper_ids = [p.id for p in papers]
    failing_id = paper_ids[1]

    db = MagicMock()

    @contextmanager
    def _fake_session():
        yield db_session

    db.session.side_effect = _fake_session

    monkeypatch.setattr(proc, "default_gemini_client", lambda: MagicMock())
    monkeypatch.setattr(proc, "TriageSkill", lambda **_: MagicMock())
    monkeypatch.setattr(proc, "TriageTextSkill", lambda **_: MagicMock())
    monkeypatch.setattr(proc, "ExtractionSkill", lambda **_: MagicMock())
    monkeypatch.setattr(proc, "resolve_gemini_model", lambda _s: "m")
    monkeypatch.setattr(proc, "resolve_gemini_temperature", lambda _s: 0.0)

    class _OkResult:
        triage = type("T", (), {"is_relevant": False, "reason": "x"})()
        triage_stage = "text"
        reused = False
        saved_synthesis_id = None
        extraction = None
        attempts = 0

    class _Agent:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        def run(self, *, paper_id: int, **_kw):
            if paper_id == failing_id:
                raise RuntimeError("simulated Gemini 400")
            return _OkResult()

    monkeypatch.setattr(proc, "ExtractionAgent", _Agent)

    outcome = proc.run_extraction_agent(
        context=build_asset_context(),
        pipeline_config=PipelineConfig(topic_name="T"),
        db=db,
        ensure_paper_rows=paper_ids,
    )

    assert outcome.synthesis_ids == []
    assert outcome.relevant_paper_ids == []
    by_id = {p.id: p for p in papers}
    assert by_id[failing_id].processed_at is None
    for pid in (pid for pid in paper_ids if pid != failing_id):
        assert by_id[pid].processed_at is not None
