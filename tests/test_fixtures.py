from sqlalchemy.orm import Session

from academicflow.storage.models import Topic


def test_seeded_topic_present(db_session: Session, seeded_topic: Topic) -> None:
    assert seeded_topic.id is not None
    fetched = db_session.get(Topic, seeded_topic.id)
    assert fetched is not None
    assert fetched.name == "LLM Evaluation"
    assert fetched.keywords == ["llm", "evaluation", "benchmark"]


def test_session_rolls_back_between_tests(db_session: Session) -> None:
    assert db_session.query(Topic).count() == 0
