from __future__ import annotations

import re

from pydantic import BaseModel

from academicflow.processing.skills.literature_review_skill import (
    LiteratureReviewInput,
    LiteratureReviewSkill,
    PaperReference,
    ThemeForReview,
)
from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.models import LiteratureReview, Paper
from academicflow.storage.repositories import (
    LiteratureReviewRepository,
    PaperRepository,
    ThemeRepository,
    TopicRepository,
)


class LiteratureReviewDocument(BaseModel):
    id: int
    topic_id: int
    title: str
    content_md: str
    paper_count: int
    theme_count: int
    model_used: str
    generated_at_iso: str
    paper_ids: list[int] = []
    theme_ids: list[int] = []


class LiteratureReviewAgent:
    def __init__(
        self,
        skill: LiteratureReviewSkill,
        topic_repo: TopicRepository,
        theme_repo: ThemeRepository,
        paper_repo: PaperRepository,
        review_repo: LiteratureReviewRepository,
        model_name: str,
    ) -> None:
        self._skill = skill
        self._topic_repo = topic_repo
        self._theme_repo = theme_repo
        self._paper_repo = paper_repo
        self._review_repo = review_repo
        self._model_name = model_name

    def generate_for_topic(
        self,
        topic_id: int,
        paper_ids: list[int] | None = None,
    ) -> LiteratureReviewDocument:
        topic = self._topic_repo.get_by_id(topic_id)
        if topic is None:
            raise RowNotFound(f"Topic {topic_id} not found")

        all_papers = self._paper_repo.get_by_topic(topic_id)
        if paper_ids is not None:
            allowed = set(paper_ids)
            papers = [p for p in all_papers if p.id in allowed]
        else:
            papers = list(all_papers)
        if not papers:
            raise ValueError(
                f"Topic {topic_id} has no papers in the selection — cannot "
                "generate a review."
            )

        themes_db = self._theme_repo.get_by_topic(topic_id, only_verified=True)
        if not themes_db:
            raise ValueError(
                f"Topic {topic_id} has no approved themes — verify themes on "
                "the Synthesis Matrix before drafting a review."
            )

        allowed_paper_ids = {p.id for p in papers}
        themes: list[ThemeForReview] = []
        contributing_theme_ids: list[int] = []
        for t in themes_db:
            contribs = [
                (pt.paper_id, pt.contribution)
                for pt in t.paper_themes
                if pt.paper_id in allowed_paper_ids
            ]
            if not contribs:
                continue
            contributing_theme_ids.append(t.id)
            themes.append(
                ThemeForReview(
                    name=t.name,
                    description=t.description,
                    paper_contributions=contribs,
                )
            )
        if not themes:
            raise ValueError(
                "Selected papers do not intersect any theme — re-run theme "
                "extraction or broaden the paper selection."
            )

        references = [_to_reference(p) for p in papers]

        result = self._skill.generate(
            LiteratureReviewInput(
                topic_name=topic.name,
                topic_keywords=list(topic.keywords),
                themes=themes,
                papers=references,
            )
        )

        contributing_paper_ids = [p.id for p in papers]

        row: LiteratureReview = self._review_repo.save(
            topic_id=topic_id,
            title=result.title,
            content_md=result.content_md,
            paper_count=len(papers),
            theme_count=len(themes),
            model_used=self._model_name,
            paper_ids=contributing_paper_ids,
            theme_ids=contributing_theme_ids,
        )
        return LiteratureReviewDocument(
            id=row.id,
            topic_id=row.topic_id,
            title=row.title,
            content_md=row.content_md,
            paper_count=row.paper_count or 0,
            theme_count=row.theme_count or 0,
            model_used=row.model_used or "",
            generated_at_iso=row.generated_at.isoformat(),
            paper_ids=contributing_paper_ids,
            theme_ids=contributing_theme_ids,
        )


_ARXIV_YEAR_RE = re.compile(r"(\d{2})(\d{2})")


def _to_reference(paper: Paper) -> PaperReference:
    return PaperReference(
        paper_id=paper.id,
        title=paper.title,
        authors=list(paper.authors or []),
        year=_year_from_arxiv_id(paper.arxiv_id),
        arxiv_id=paper.arxiv_id,
    )


def _year_from_arxiv_id(arxiv_id: str) -> int | None:
    ident = arxiv_id.split("/")[-1]
    m = _ARXIV_YEAR_RE.match(ident)
    if not m:
        return None
    yy = int(m.group(1))
    return 1900 + yy if yy >= 91 else 2000 + yy
