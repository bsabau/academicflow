import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from academicflow.storage.enums import PipelineStatus
from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.models import (
    Contradiction,
    Paper,
    PaperTopic,
    PipelineRun,
    SynthesisEntry,
    Topic,
)
from academicflow.storage.repositories import (
    PaperRepository,
    PaperTopicRepository,
    PipelineRunRepository,
    SynthesisRepository,
    TopicRepository,
)


def test_delete_removes_topic(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    topic = repo.create("Solo", ["k"])

    repo.delete(topic.id)

    assert repo.get_by_id(topic.id) is None


def test_delete_missing_raises(db_session: Session) -> None:
    with pytest.raises(RowNotFound):
        TopicRepository(db_session).delete(999_999)


def test_delete_cascades_through_children_and_purges_orphan_papers(
    db_session: Session,
) -> None:
    topic_repo = TopicRepository(db_session)
    paper_repo = PaperRepository(db_session)
    pt_repo = PaperTopicRepository(db_session)
    syn_repo = SynthesisRepository(db_session)
    run_repo = PipelineRunRepository(db_session)

    topic = topic_repo.create("Doomed", ["k"])
    p1 = paper_repo.save(arxiv_id="2401.99991", title="P1", authors=["A"])
    p2 = paper_repo.save(arxiv_id="2401.99992", title="P2", authors=["A"])
    pt_repo.attach(p1.id, topic.id)
    pt_repo.attach(p2.id, topic.id)
    syn_repo.upsert_for_paper(p1.id, "m", "f", "l", 0.9)
    contra = Contradiction(
        paper_a_id=p1.id, paper_b_id=p2.id, topic_id=topic.id, description="d"
    )
    db_session.add(contra)
    run_repo.save(
        topic_id=topic.id,
        status=PipelineStatus.SUCCESS,
        papers_scanned=2,
        papers_added=2,
    )
    db_session.flush()

    topic_repo.delete(topic.id)

    assert db_session.scalar(select(Topic).where(Topic.id == topic.id)) is None
    assert db_session.scalars(select(Paper)).all() == []
    assert db_session.scalars(select(SynthesisEntry)).all() == []
    assert (
        db_session.scalars(
            select(Contradiction).where(Contradiction.topic_id == topic.id)
        ).all()
        == []
    )
    assert (
        db_session.scalars(
            select(PipelineRun).where(PipelineRun.topic_id == topic.id)
        ).all()
        == []
    )


def test_delete_keeps_papers_attached_to_another_topic(db_session: Session) -> None:
    topic_repo = TopicRepository(db_session)
    paper_repo = PaperRepository(db_session)
    pt_repo = PaperTopicRepository(db_session)

    keep_topic = topic_repo.create("Keep", ["k"])
    drop_topic = topic_repo.create("Drop", ["k"])
    shared = paper_repo.save(arxiv_id="2401.shared", title="S", authors=[])
    pt_repo.attach(shared.id, keep_topic.id)
    pt_repo.attach(shared.id, drop_topic.id)
    db_session.flush()

    topic_repo.delete(drop_topic.id)

    assert db_session.get(Paper, shared.id) is not None
    surviving_attachments = db_session.scalars(
        select(PaperTopic.topic_id).where(PaperTopic.paper_id == shared.id)
    ).all()
    assert list(surviving_attachments) == [keep_topic.id]


def test_delete_leaves_other_topics_untouched(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    keep = repo.create("Keep", ["k"])
    drop = repo.create("Drop", ["k"])

    repo.delete(drop.id)

    assert repo.get_by_id(keep.id) is not None
    assert {t.id for t in repo.get_all()} == {keep.id}
