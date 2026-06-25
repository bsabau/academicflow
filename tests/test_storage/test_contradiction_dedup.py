from __future__ import annotations

from sqlalchemy.orm import Session

from academicflow.storage.models import Paper, Topic
from academicflow.storage.repositories import ContradictionRepository


def _paper(session: Session, arxiv_id: str) -> Paper:
    p = Paper(arxiv_id=arxiv_id, title=arxiv_id, authors=["a"])
    session.add(p)
    session.flush()
    return p


def test_save_is_idempotent_regardless_of_order(db_session: Session) -> None:
    topic = Topic(name="T", keywords=["k"])
    db_session.add(topic)
    db_session.flush()
    a = _paper(db_session, "d.1")
    b = _paper(db_session, "d.2")
    repo = ContradictionRepository(db_session)

    first = repo.save(a.id, b.id, topic.id, "they disagree", 0.9)
    again = repo.save(a.id, b.id, topic.id, "second pass", 0.7)
    swapped = repo.save(b.id, a.id, topic.id, "reverse order", 0.8)

    assert again.id == first.id
    assert swapped.id == first.id
    assert repo.get_by_topic(topic.id) == [first]


def test_distinct_pairs_and_topics_coexist(db_session: Session) -> None:
    t1 = Topic(name="T1", keywords=["k"])
    t2 = Topic(name="T2", keywords=["k"])
    db_session.add_all([t1, t2])
    db_session.flush()
    a = _paper(db_session, "d.3")
    b = _paper(db_session, "d.4")
    c = _paper(db_session, "d.5")
    repo = ContradictionRepository(db_session)

    ab_t1 = repo.save(a.id, b.id, t1.id, "ab", 0.9)
    ab_t2 = repo.save(a.id, b.id, t2.id, "ab other topic", 0.9)
    ac_t1 = repo.save(a.id, c.id, t1.id, "ac", 0.9)

    assert len({ab_t1.id, ab_t2.id, ac_t1.id}) == 3
