from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from academicflow.ingestion.arxiv_client import ArxivClient
from academicflow.ingestion.pdf_chunker import extract_text
from academicflow.ingestion.pdf_downloader import download_pdf
from academicflow.storage.models import Topic
from academicflow.storage.repositories import PaperRepository

pytestmark = pytest.mark.integration


def test_fetch_parse_save_three_papers(db_session: Session) -> None:
    topic = Topic(name="integration-llm-eval", keywords=["llm", "evaluation"])
    db_session.add(topic)
    db_session.flush()

    client = ArxivClient()
    fetched = client.search(keywords=["large language model evaluation"], max_results=3)
    assert len(fetched) == 3, f"expected 3 papers, got {len(fetched)}"

    repo = PaperRepository(db_session)
    new_ids = repo.filter_new_arxiv_ids([p.arxiv_id for p in fetched])
    assert set(new_ids) == {p.arxiv_id for p in fetched}, (
        "test DB should be empty for these ids"
    )

    saved = []
    for paper in fetched:
        saved.append(
            repo.save(
                topic_id=topic.id,
                arxiv_id=paper.arxiv_id,
                title=paper.title,
                authors=paper.authors,
                abstract=paper.abstract,
                pdf_url=paper.pdf_url,
            )
        )
    assert len(saved) == 3
    assert all(p.id is not None for p in saved)

    pdf_bytes = download_pdf(fetched[0].pdf_url)
    text = extract_text(pdf_bytes)
    assert len(text) > 500, f"expected substantial text, got {len(text)} chars"

    refetched = repo.get_by_arxiv_id(fetched[0].arxiv_id)
    assert refetched is not None

    second_call_new_ids = repo.filter_new_arxiv_ids([p.arxiv_id for p in fetched])
    assert second_call_new_ids == [], "ids should now be considered seen"
