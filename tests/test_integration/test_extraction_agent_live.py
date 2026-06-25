from __future__ import annotations

import os

import pytest
from sqlalchemy.orm import Session

from academicflow.ingestion.arxiv_client import ArxivClient
from academicflow.ingestion.pdf_chunker import extract_text
from academicflow.ingestion.pdf_downloader import download_pdf
from academicflow.processing.agents.extraction_agent import ExtractionAgent
from academicflow.processing.skills.extraction_skill import ExtractionSkill
from academicflow.processing.skills.triage_skill import TriageSkill
from academicflow.storage.models import SynthesisEntry, Topic
from academicflow.storage.repositories import PaperRepository, SynthesisRepository

pytestmark = pytest.mark.integration

MAX_TEXT_CHARS = 12_000


@pytest.fixture(scope="module", autouse=True)
def _require_gemini() -> None:
    if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
        pytest.skip("GEMINI_API_KEY not set; ExtractionAgent needs Gemini")


def test_extract_three_real_papers(db_session: Session) -> None:
    topic = Topic(name="llm-eval-live", keywords=["llm", "evaluation"])
    db_session.add(topic)
    db_session.flush()

    arxiv = ArxivClient()
    papers_dto = arxiv.search(["large language model evaluation"], max_results=3)
    assert len(papers_dto) == 3

    paper_repo = PaperRepository(db_session)
    saved_papers = [
        paper_repo.save(
            topic_id=topic.id,
            arxiv_id=p.arxiv_id,
            title=p.title,
            authors=p.authors,
            abstract=p.abstract,
            pdf_url=p.pdf_url,
        )
        for p in papers_dto
    ]

    syn_repo = SynthesisRepository(db_session)
    agent = ExtractionAgent(
        triage=TriageSkill(),
        extraction=ExtractionSkill(),
        synthesis_repo=syn_repo,
        confidence_threshold=0.7,
        max_retries=1,
    )

    relevant_count = 0
    for dto, paper in zip(papers_dto, saved_papers, strict=False):
        pdf_bytes = download_pdf(dto.pdf_url)
        text = extract_text(pdf_bytes)[:MAX_TEXT_CHARS]

        result = agent.run(
            topic_id=topic.id,
            topic_name=topic.name,
            topic_keywords=topic.keywords,
            paper_id=paper.id,
            paper_title=dto.title,
            paper_abstract=dto.abstract,
            paper_text=text,
        )

        assert result.triage.confidence >= 0.0
        if result.triage.is_relevant:
            relevant_count += 1
            assert result.saved_synthesis_id is not None
            assert result.extraction is not None

    assert relevant_count >= 1, "expected at least one of 3 papers to be relevant"

    persisted = syn_repo.get_by_topic(topic.id)
    assert len(persisted) == relevant_count
    for entry in persisted:
        assert isinstance(entry, SynthesisEntry)
        assert entry.methodology
        assert entry.findings
        assert 0.0 <= (entry.confidence_score or 0.0) <= 1.0
