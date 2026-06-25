from __future__ import annotations

import os

from pydantic import BaseModel
from sqlalchemy.orm import Session

from academicflow.processing.embeddings import EmbedFn, embed_text
from academicflow.processing.skills.contradiction_skill import (
    ContradictionResult,
    ContradictionSkill,
)
from academicflow.storage.models import SynthesisEntry
from academicflow.storage.repositories import (
    CONTRADICTION_SIMILARITY_THRESHOLD_KEY,
    ContradictionRepository,
    PaperRepository,
    SettingsRepository,
    SynthesisRepository,
)

DEFAULT_SIMILARITY_THRESHOLD = 0.85
SIMILARITY_THRESHOLD_MIN = 0.50
SIMILARITY_THRESHOLD_MAX = 0.99


def resolve_contradiction_threshold(session: Session | None = None) -> float:
    raw: str | None = None
    if session is not None:
        raw = SettingsRepository(session).get(CONTRADICTION_SIMILARITY_THRESHOLD_KEY)
    if raw is None:
        raw = os.environ.get("CONTRADICTION_SIMILARITY_THRESHOLD")
    if raw is None or raw == "":
        return DEFAULT_SIMILARITY_THRESHOLD
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_SIMILARITY_THRESHOLD
    return max(SIMILARITY_THRESHOLD_MIN, min(SIMILARITY_THRESHOLD_MAX, value))


class CandidatePair(BaseModel):
    other_entry_id: int
    similarity: float
    arbitration: ContradictionResult
    saved_contradiction_id: int | None = None


class ContradictionAgentResult(BaseModel):
    new_entry_id: int
    candidates_found: int
    pairs: list[CandidatePair] = []


class ContradictionAgent:
    def __init__(
        self,
        contradiction_skill: ContradictionSkill,
        synthesis_repo: SynthesisRepository,
        contradiction_repo: ContradictionRepository,
        paper_repo: PaperRepository,
        embed_fn: EmbedFn = embed_text,
        similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
        max_pairs: int = 5,
    ) -> None:
        self._skill = contradiction_skill
        self._syn_repo = synthesis_repo
        self._con_repo = contradiction_repo
        self._paper_repo = paper_repo
        self._embed = embed_fn
        self._threshold = similarity_threshold
        self._max_pairs = max_pairs

    def run(self, entry: SynthesisEntry, *, topic_id: int) -> ContradictionAgentResult:
        if not entry.findings:
            return ContradictionAgentResult(new_entry_id=entry.id, candidates_found=0)

        if entry.finding_embedding is None:
            vec = self._embed(entry.findings)
            self._syn_repo.update_embedding(entry.id, vec)
        else:
            vec = list(entry.finding_embedding)

        candidates = self._syn_repo.find_similar(
            embedding=vec,
            topic_id=topic_id,
            threshold=self._threshold,
            exclude_id=entry.id,
            exclude_paper_ids=[entry.paper_id],
            limit=self._max_pairs,
        )

        paper_ids = [entry.paper_id] + [other.paper_id for other, _ in candidates]
        titles = {p.id: p.title for p in self._paper_repo.get_by_ids(paper_ids)}

        pairs: list[CandidatePair] = []
        for other, similarity in candidates:
            arbitration = self._skill.arbitrate(
                finding_a=entry.findings,
                finding_b=other.findings or "",
                paper_a_title=titles.get(entry.paper_id, ""),
                paper_b_title=titles.get(other.paper_id, ""),
            )
            saved_id: int | None = None
            if arbitration.is_contradiction:
                saved = self._con_repo.save(
                    paper_a_id=entry.paper_id,
                    paper_b_id=other.paper_id,
                    topic_id=topic_id,
                    description=arbitration.description,
                    similarity_score=similarity,
                )
                saved_id = saved.id
            pairs.append(
                CandidatePair(
                    other_entry_id=other.id,
                    similarity=similarity,
                    arbitration=arbitration,
                    saved_contradiction_id=saved_id,
                )
            )

        return ContradictionAgentResult(
            new_entry_id=entry.id,
            candidates_found=len(candidates),
            pairs=pairs,
        )
