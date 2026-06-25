from __future__ import annotations

from unittest.mock import MagicMock

from sqlalchemy.orm import Session

from academicflow.processing.agents.extraction_agent import ExtractionAgent
from academicflow.processing.skills.extraction_skill import ExtractionResult
from academicflow.processing.skills.triage_skill import TriageResult
from academicflow.storage.models import Paper, SynthesisEntry, Topic
from academicflow.storage.repositories import SynthesisRepository


def _topic_and_paper(session: Session) -> tuple[Topic, Paper]:
    t = Topic(name="X", keywords=[])
    session.add(t)
    session.flush()
    p = Paper(arxiv_id="agent.1", title="T", authors=[])
    session.add(p)
    session.flush()
    return t, p


def _mock_skills(
    is_relevant: bool = True,
    extract_confidence: float = 0.9,
    retry_confidence: float | None = None,
) -> tuple[MagicMock, MagicMock]:
    triage = MagicMock()
    triage.triage.return_value = TriageResult(
        is_relevant=is_relevant, reason="r", confidence=0.95
    )
    extraction = MagicMock()
    responses = [
        ExtractionResult(
            methodology="m1",
            findings="f1",
            limitations="l1",
            confidence=extract_confidence,
        )
    ]
    if retry_confidence is not None:
        responses.append(
            ExtractionResult(
                methodology="m2",
                findings="f2",
                limitations="l2",
                confidence=retry_confidence,
            )
        )
    extraction.extract.side_effect = responses
    return triage, extraction


def test_run_saves_synthesis_when_relevant_and_confident(db_session: Session) -> None:
    topic, paper = _topic_and_paper(db_session)
    triage, extraction = _mock_skills(is_relevant=True, extract_confidence=0.9)
    repo = SynthesisRepository(db_session)
    agent = ExtractionAgent(triage, extraction, repo)

    result = agent.run(
        topic_name="X",
        topic_keywords=["x"],
        paper_id=paper.id,
        paper_title="T",
        paper_abstract="abstract",
        pdf=b"%PDF-1.4",
    )

    assert result.triage.is_relevant is True
    assert result.attempts == 1
    assert result.saved_synthesis_id is not None
    extraction.extract.assert_called_once()

    persisted = db_session.get(SynthesisEntry, result.saved_synthesis_id)
    assert persisted is not None
    assert persisted.findings == "f1"


def test_run_skips_extraction_when_not_relevant(db_session: Session) -> None:
    topic, paper = _topic_and_paper(db_session)
    triage, extraction = _mock_skills(is_relevant=False)
    repo = SynthesisRepository(db_session)
    agent = ExtractionAgent(triage, extraction, repo)

    result = agent.run(
        topic_name="X",
        topic_keywords=["x"],
        paper_id=paper.id,
        paper_title="T",
        paper_abstract="abstract",
        pdf=b"%PDF-1.4",
    )

    assert result.triage.is_relevant is False
    assert result.extraction is None
    assert result.attempts == 0
    assert result.saved_synthesis_id is None
    extraction.extract.assert_not_called()
    assert repo.get_by_paper_id(paper.id) is None


def test_run_retries_with_abstract_when_low_confidence(db_session: Session) -> None:
    topic, paper = _topic_and_paper(db_session)
    triage, extraction = _mock_skills(
        is_relevant=True, extract_confidence=0.4, retry_confidence=0.85
    )
    repo = SynthesisRepository(db_session)
    agent = ExtractionAgent(triage, extraction, repo, confidence_threshold=0.7)

    result = agent.run(
        topic_name="X",
        topic_keywords=["x"],
        paper_id=paper.id,
        paper_title="T",
        paper_abstract="ABS-ONLY",
        pdf=b"%PDF-1.4-bytes",
    )

    assert result.attempts == 2
    assert result.saved_synthesis_id is not None
    assert result.extraction is not None
    assert result.extraction.findings == "f2"

    calls = extraction.extract.call_args_list
    assert calls[0].kwargs["pdf"] == b"%PDF-1.4-bytes"
    assert calls[1].kwargs["pdf"] == b"%PDF-1.4-bytes"


def test_text_triage_high_confidence_skips_pdf_triage(db_session: Session) -> None:
    topic, paper = _topic_and_paper(db_session)
    pdf_triage, extraction = _mock_skills(is_relevant=True, extract_confidence=0.9)
    text_triage = MagicMock()
    text_triage.triage.return_value = TriageResult(
        is_relevant=True, reason="title spells it out", confidence=0.95
    )
    repo = SynthesisRepository(db_session)
    agent = ExtractionAgent(
        pdf_triage,
        extraction,
        repo,
        triage_text=text_triage,
        triage_text_threshold=0.8,
    )

    result = agent.run(
        topic_name="X",
        topic_keywords=["x"],
        paper_id=paper.id,
        paper_title="T",
        paper_abstract="ABS",
        pdf=b"%PDF",
    )

    assert result.triage_stage == "text"
    assert result.saved_synthesis_id is not None
    text_triage.triage.assert_called_once()
    pdf_triage.triage.assert_not_called()


def test_text_triage_high_confidence_negative_skips_pdf_and_extraction(
    db_session: Session,
) -> None:
    topic, paper = _topic_and_paper(db_session)
    pdf_triage, extraction = _mock_skills(is_relevant=True)
    text_triage = MagicMock()
    text_triage.triage.return_value = TriageResult(
        is_relevant=False, reason="off-topic from abstract", confidence=0.92
    )
    repo = SynthesisRepository(db_session)
    agent = ExtractionAgent(
        pdf_triage,
        extraction,
        repo,
        triage_text=text_triage,
        triage_text_threshold=0.8,
    )

    result = agent.run(
        topic_name="X",
        topic_keywords=["x"],
        paper_id=paper.id,
        paper_title="T",
        paper_abstract="ABS",
        pdf=b"%PDF",
    )

    assert result.triage_stage == "text"
    assert result.triage.is_relevant is False
    assert result.saved_synthesis_id is None
    pdf_triage.triage.assert_not_called()
    extraction.extract.assert_not_called()


def test_text_triage_low_confidence_falls_through_to_pdf(db_session: Session) -> None:
    topic, paper = _topic_and_paper(db_session)
    pdf_triage, extraction = _mock_skills(is_relevant=True, extract_confidence=0.9)
    text_triage = MagicMock()
    text_triage.triage.return_value = TriageResult(
        is_relevant=False, reason="ambiguous abstract", confidence=0.55
    )
    repo = SynthesisRepository(db_session)
    agent = ExtractionAgent(
        pdf_triage,
        extraction,
        repo,
        triage_text=text_triage,
        triage_text_threshold=0.8,
    )

    result = agent.run(
        topic_name="X",
        topic_keywords=["x"],
        paper_id=paper.id,
        paper_title="T",
        paper_abstract="ABS",
        pdf=b"%PDF",
    )

    assert result.triage_stage == "pdf"
    assert result.triage.is_relevant is True
    assert result.saved_synthesis_id is not None
    text_triage.triage.assert_called_once()
    pdf_triage.triage.assert_called_once()


def test_no_text_triage_falls_back_to_pdf_only(db_session: Session) -> None:
    topic, paper = _topic_and_paper(db_session)
    pdf_triage, extraction = _mock_skills(is_relevant=True, extract_confidence=0.9)
    repo = SynthesisRepository(db_session)
    agent = ExtractionAgent(pdf_triage, extraction, repo)

    result = agent.run(
        topic_name="X",
        topic_keywords=["x"],
        paper_id=paper.id,
        paper_title="T",
        paper_abstract="ABS",
        pdf=b"%PDF",
    )

    assert result.triage_stage == "pdf"
    assert result.saved_synthesis_id is not None
    pdf_triage.triage.assert_called_once()


def test_run_stops_after_max_retries(db_session: Session) -> None:
    topic, paper = _topic_and_paper(db_session)
    triage, extraction = _mock_skills(
        is_relevant=True, extract_confidence=0.2, retry_confidence=0.3
    )
    repo = SynthesisRepository(db_session)
    agent = ExtractionAgent(
        triage, extraction, repo, confidence_threshold=0.7, max_retries=1
    )

    result = agent.run(
        topic_name="X",
        topic_keywords=["x"],
        paper_id=paper.id,
        paper_title="T",
        paper_abstract="abs",
        pdf=b"%PDF",
    )

    assert result.attempts == 2
    assert result.saved_synthesis_id is not None
    assert result.extraction.confidence == 0.3
