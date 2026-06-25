from unittest.mock import MagicMock

from sqlalchemy.orm import Session

from academicflow.eval.contradiction_pairs import ALL_PAIRS, FindingPair
from academicflow.processing.skills.contradiction_skill import ContradictionResult
from scripts.seed_contradictions import seed_pairs
from scripts.sweep_contradiction_thresholds import (
    SweepRow,
    evaluate_threshold,
    format_table,
)


def _vec(n: int = 768) -> list[float]:
    v = [0.0] * n
    v[0] = 1.0
    return v


def _seed_with_embeddings(db_session: Session) -> None:
    seed_pairs(db_session, ALL_PAIRS, embed=False)
    from academicflow.storage.models import SynthesisEntry

    for entry in db_session.query(SynthesisEntry).all():
        entry.finding_embedding = _vec()
    db_session.flush()


def test_perfect_skill_gives_perfect_metrics(db_session: Session) -> None:
    _seed_with_embeddings(db_session)

    skill = MagicMock()

    def perfect_verdict(*, finding_a: str, finding_b: str, **_) -> ContradictionResult:
        pair: FindingPair | None = next(
            (
                p
                for p in ALL_PAIRS
                if p.finding_a == finding_a or p.finding_b == finding_a
            ),
            None,
        )
        is_contra = pair is not None and pair.label == "contradiction"
        return ContradictionResult(
            is_contradiction=is_contra, description="x", confidence=0.9
        )

    skill.arbitrate.side_effect = perfect_verdict

    row = evaluate_threshold(
        db_session, skill, threshold=0.5, pairs=ALL_PAIRS, embed_fn=lambda _t: _vec()
    )
    assert row.true_positive == 5
    assert row.false_positive == 0
    assert row.true_negative == 5
    assert row.false_negative == 0
    assert row.precision == 1.0
    assert row.recall == 1.0
    assert row.f1 == 1.0


def test_always_no_skill_gives_zero_recall(db_session: Session) -> None:
    _seed_with_embeddings(db_session)
    skill = MagicMock()
    skill.arbitrate.return_value = ContradictionResult(
        is_contradiction=False, description="never", confidence=0.5
    )

    row = evaluate_threshold(
        db_session, skill, threshold=0.5, pairs=ALL_PAIRS, embed_fn=lambda _t: _vec()
    )
    assert row.true_positive == 0
    assert row.false_negative == 5
    assert row.recall == 0.0
    assert row.precision == 0.0


def test_format_table_contains_columns() -> None:
    text = format_table([SweepRow(0.85, 4, 1, 4, 1)])
    for col in ["threshold", "TP", "FP", "TN", "FN", "P", "R", "F1"]:
        assert col in text
