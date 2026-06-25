import argparse
import os
import sys
from collections.abc import Iterable

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from academicflow.eval.contradiction_pairs import (
    ALL_PAIRS,
    FindingPair,
)
from academicflow.processing.embeddings import embed_texts
from academicflow.storage.repositories import (
    PaperRepository,
    SynthesisRepository,
    TopicRepository,
)


def seed_pairs(session: Session, pairs: Iterable[FindingPair], embed: bool) -> int:
    pairs = list(pairs)
    if not pairs:
        return 0

    from academicflow.storage.repositories import PaperTopicRepository

    topic_repo = TopicRepository(session)
    paper_repo = PaperRepository(session)
    paper_topic_repo = PaperTopicRepository(session)
    syn_repo = SynthesisRepository(session)

    topic_name = pairs[0].topic_name
    topic = next((t for t in topic_repo.get_all() if t.name == topic_name), None)
    if topic is None:
        topic = topic_repo.create(topic_name, pairs[0].topic_keywords)

    findings: list[str] = []
    entry_ids: list[int] = []
    for p in pairs:
        if p.topic_name != topic_name:
            raise ValueError("All seed pairs must share a single topic")
        for arxiv_id, title, finding in [
            (p.arxiv_id_a, p.title_a, p.finding_a),
            (p.arxiv_id_b, p.title_b, p.finding_b),
        ]:
            paper, _ = paper_repo.get_or_create_by_arxiv_id(
                arxiv_id=arxiv_id,
                title=title,
                authors=["Synthetic Author"],
                abstract=finding,
            )
            paper_topic_repo.attach(paper.id, topic.id)
            entry = syn_repo.upsert_for_paper(
                paper_id=paper.id,
                methodology=None,
                findings=finding,
                limitations=None,
                confidence_score=0.95,
            )
            findings.append(finding)
            entry_ids.append(entry.id)

    if embed:
        vectors = embed_texts(findings)
        for entry_id, vec in zip(entry_ids, vectors, strict=False):
            syn_repo.update_embedding(entry_id, vec)

    return len(entry_ids)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--no-embeddings",
        action="store_true",
        help="Skip Gemini embedding calls (rows will have NULL embeddings).",
    )
    args = parser.parse_args()

    load_dotenv()
    engine = create_engine(os.environ["DATABASE_URL"])
    with Session(engine) as s:
        inserted = seed_pairs(s, ALL_PAIRS, embed=not args.no_embeddings)
        s.commit()
    print(f"seeded {inserted} synthesis entries from ALL_PAIRS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
