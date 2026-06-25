from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from academicflow.storage.models import EMBEDDING_DIM, Topic
from academicflow.storage.repositories import ChunkRepository, PaperRepository


def _seed_paper(db_session: Session, topic: Topic) -> int:
    from academicflow.storage.repositories import PaperTopicRepository

    paper = PaperRepository(db_session).save(
        arxiv_id="2401.99999",
        title="Test Paper",
        authors=["A. Researcher"],
        abstract="abstract",
    )
    PaperTopicRepository(db_session).attach(paper.id, topic.id)
    return paper.id


def _vec(seed: float) -> list[float]:
    return [seed] * EMBEDDING_DIM


def test_save_many_writes_chunks_in_index_order(
    db_session: Session, seeded_topic: Topic
) -> None:
    repo = ChunkRepository(db_session)
    paper_id = _seed_paper(db_session, seeded_topic)
    contents = ["a", "b", "c"]
    embeddings = [_vec(0.1), _vec(0.2), _vec(0.3)]

    saved = repo.save_many(paper_id, contents, embeddings)

    assert [c.chunk_index for c in saved] == [0, 1, 2]
    fetched = repo.get_by_paper(paper_id)
    assert [c.content for c in fetched] == contents
    assert all(c.paper_id == paper_id for c in fetched)
    assert len(fetched[0].embedding) == EMBEDDING_DIM


def test_save_many_duplicate_chunk_index_raises(
    db_session: Session, seeded_topic: Topic
) -> None:
    repo = ChunkRepository(db_session)
    paper_id = _seed_paper(db_session, seeded_topic)
    repo.save_many(paper_id, ["a"], [_vec(0.1)])

    with pytest.raises(IntegrityError):
        repo.save_many(paper_id, ["a-again"], [_vec(0.2)])


def test_save_many_empty_is_noop(db_session: Session, seeded_topic: Topic) -> None:
    repo = ChunkRepository(db_session)
    paper_id = _seed_paper(db_session, seeded_topic)
    assert repo.save_many(paper_id, [], []) == []
    assert repo.get_by_paper(paper_id) == []


def test_save_many_length_mismatch_raises(
    db_session: Session, seeded_topic: Topic
) -> None:
    repo = ChunkRepository(db_session)
    paper_id = _seed_paper(db_session, seeded_topic)
    with pytest.raises(ValueError):
        repo.save_many(paper_id, ["a", "b"], [_vec(0.1)])


def test_save_many_persists_mixed_section_names(
    db_session: Session, seeded_topic: Topic
) -> None:
    repo = ChunkRepository(db_session)
    paper_id = _seed_paper(db_session, seeded_topic)
    contents = ["intro text", "methods text", "legacy text"]
    embeddings = [_vec(0.1), _vec(0.2), _vec(0.3)]
    section_names: list[str | None] = ["Introduction", "Methods", None]

    saved = repo.save_many(paper_id, contents, embeddings, section_names)

    assert [c.section_name for c in saved] == section_names
    fetched = repo.get_by_paper(paper_id)
    assert [c.section_name for c in fetched] == section_names


def test_save_many_section_names_length_mismatch_raises(
    db_session: Session, seeded_topic: Topic
) -> None:
    repo = ChunkRepository(db_session)
    paper_id = _seed_paper(db_session, seeded_topic)
    with pytest.raises(ValueError, match="section_names"):
        repo.save_many(
            paper_id,
            ["a", "b"],
            [_vec(0.1), _vec(0.2)],
            section_names=["only one"],
        )


def test_delete_by_paper(db_session: Session, seeded_topic: Topic) -> None:
    repo = ChunkRepository(db_session)
    paper_id = _seed_paper(db_session, seeded_topic)
    repo.save_many(paper_id, ["a", "b"], [_vec(0.1), _vec(0.2)])
    assert repo.delete_by_paper(paper_id) == 2
    assert repo.get_by_paper(paper_id) == []
