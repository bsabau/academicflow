import argparse
import os
import sys
from dataclasses import dataclass

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from academicflow.eval.contradiction_pairs import ALL_PAIRS, FindingPair
from academicflow.processing.agents.contradiction_agent import ContradictionAgent
from academicflow.processing.embeddings import embed_text
from academicflow.processing.skills.contradiction_skill import ContradictionSkill
from academicflow.storage.models import Paper, SynthesisEntry
from academicflow.storage.repositories import (
    ContradictionRepository,
    PaperRepository,
    SynthesisRepository,
)

DEFAULT_THRESHOLDS = (0.75, 0.80, 0.85, 0.90)


@dataclass
class SweepRow:
    threshold: float
    true_positive: int
    false_positive: int
    true_negative: int
    false_negative: int

    @property
    def precision(self) -> float:
        denom = self.true_positive + self.false_positive
        return self.true_positive / denom if denom else 0.0

    @property
    def recall(self) -> float:
        denom = self.true_positive + self.false_negative
        return self.true_positive / denom if denom else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) else 0.0


def _entry_b_for(session: Session, pair: FindingPair) -> SynthesisEntry:
    paper_b = session.query(Paper).filter(Paper.arxiv_id == pair.arxiv_id_b).one()
    return (
        session.query(SynthesisEntry)
        .filter(SynthesisEntry.paper_id == paper_b.id)
        .order_by(SynthesisEntry.id.desc())
        .first()
    )  # type: ignore[return-value]


def evaluate_threshold(
    session: Session,
    skill: ContradictionSkill,
    threshold: float,
    pairs: list[FindingPair],
    embed_fn=embed_text,
) -> SweepRow:
    from academicflow.storage.repositories import PaperTopicRepository

    syn_repo = SynthesisRepository(session)
    con_repo = ContradictionRepository(session)
    paper_repo = PaperRepository(session)
    paper_topic_repo = PaperTopicRepository(session)
    agent = ContradictionAgent(
        contradiction_skill=skill,
        synthesis_repo=syn_repo,
        contradiction_repo=con_repo,
        paper_repo=paper_repo,
        embed_fn=embed_fn,
        similarity_threshold=threshold,
    )

    tp = fp = tn = fn = 0
    for pair in pairs:
        savepoint = session.begin_nested()
        try:
            entry_b = _entry_b_for(session, pair)
            topic_ids = paper_topic_repo.list_topic_ids_for_paper(entry_b.paper_id)
            if not topic_ids:
                continue
            result = agent.run(entry_b, topic_id=topic_ids[0])
            predicted = any(p.arbitration.is_contradiction for p in result.pairs)
        finally:
            savepoint.rollback()
        is_gold = pair.label == "contradiction"
        if predicted and is_gold:
            tp += 1
        elif predicted and not is_gold:
            fp += 1
        elif not predicted and is_gold:
            fn += 1
        else:
            tn += 1
    return SweepRow(threshold, tp, fp, tn, fn)


def format_table(rows: list[SweepRow]) -> str:
    header = (
        f"{'threshold':>10} {'TP':>4} {'FP':>4} {'TN':>4} {'FN':>4}"
        f"   {'P':>6} {'R':>6} {'F1':>6}"
    )
    out = [header, "-" * len(header)]
    for r in rows:
        out.append(
            f"{r.threshold:>10.2f} {r.true_positive:>4} {r.false_positive:>4} "
            f"{r.true_negative:>4} {r.false_negative:>4}   "
            f"{r.precision:>6.2f} {r.recall:>6.2f} {r.f1:>6.2f}"
        )
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--thresholds",
        type=float,
        nargs="+",
        default=list(DEFAULT_THRESHOLDS),
        help="Cosine similarity thresholds to evaluate (default 0.75 0.80 0.85 0.90).",
    )
    args = parser.parse_args()

    load_dotenv()
    engine = create_engine(os.environ["DATABASE_URL"])

    import scripts.seed_contradictions as seed_script

    with Session(engine) as s:
        seed_script.seed_pairs(s, ALL_PAIRS, embed=True)
        s.commit()

    skill = ContradictionSkill()
    rows: list[SweepRow] = []
    with Session(engine) as s:
        for t in args.thresholds:
            rows.append(evaluate_threshold(s, skill, t, ALL_PAIRS))
    print(format_table(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
