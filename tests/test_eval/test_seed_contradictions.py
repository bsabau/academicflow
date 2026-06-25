from sqlalchemy.orm import Session

import scripts.seed_contradictions as seed_script
from academicflow.eval.contradiction_pairs import (
    ALL_PAIRS,
    COMPLEMENTARY_PAIRS,
    CONTRADICTION_PAIRS,
)
from academicflow.storage.repositories import (
    PaperRepository,
    SynthesisRepository,
    TopicRepository,
)


def test_seeds_one_topic_two_papers_two_entries_per_pair(db_session: Session) -> None:
    inserted = seed_script.seed_pairs(db_session, ALL_PAIRS, embed=False)
    assert inserted == 2 * len(ALL_PAIRS)

    topics = TopicRepository(db_session).get_all()
    assert [t.name for t in topics] == [ALL_PAIRS[0].topic_name]

    papers = PaperRepository(db_session).get_by_topic(topics[0].id)
    assert len(papers) == 2 * len(ALL_PAIRS)

    entries = SynthesisRepository(db_session).get_by_topic(topics[0].id)
    assert {e.findings for e in entries} == {
        f for p in ALL_PAIRS for f in (p.finding_a, p.finding_b)
    }
    assert all(e.finding_embedding is None for e in entries)


def test_dataset_balance() -> None:
    assert len(CONTRADICTION_PAIRS) == 5
    assert len(COMPLEMENTARY_PAIRS) == 5
    assert {p.label for p in CONTRADICTION_PAIRS} == {"contradiction"}
    assert {p.label for p in COMPLEMENTARY_PAIRS} == {"compatible"}


def test_seeding_is_idempotent(db_session: Session) -> None:
    seed_script.seed_pairs(db_session, ALL_PAIRS, embed=False)
    seed_script.seed_pairs(db_session, ALL_PAIRS, embed=False)

    topics = TopicRepository(db_session).get_all()
    assert len(topics) == 1
    papers = PaperRepository(db_session).get_by_topic(topics[0].id)
    assert len(papers) == 2 * len(ALL_PAIRS), "papers should not duplicate"
