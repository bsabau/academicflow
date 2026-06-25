from __future__ import annotations

from typing import cast

from pydantic import BaseModel, Field

from academicflow.processing.skills.gemini import GeminiTextSkill


class PaperReference(BaseModel):
    paper_id: int
    title: str
    authors: list[str]
    year: int | None
    arxiv_id: str


class ThemeForReview(BaseModel):
    name: str
    description: str | None
    paper_contributions: list[tuple[int, str]]


class LiteratureReviewInput(BaseModel):
    topic_name: str
    topic_keywords: list[str]
    themes: list[ThemeForReview]
    papers: list[PaperReference]


class ThemeSection(BaseModel):
    name: str
    body: str


class LiteratureReviewSections(BaseModel):
    title: str = Field(..., max_length=300)
    abstract: str
    introduction: str
    themes: list[ThemeSection]
    discussion: str
    conclusion: str
    references: list[str]


class LiteratureReviewResult(BaseModel):
    title: str = Field(..., max_length=300)
    content_md: str


class LiteratureReviewSkill(GeminiTextSkill):
    prompt_file = "literature_review_skill.md"
    response_model = LiteratureReviewSections

    def generate(self, payload: LiteratureReviewInput) -> LiteratureReviewResult:
        user_content = _format_payload(payload)
        result = cast("LiteratureReviewSections", self.run(user_content))
        return LiteratureReviewResult(
            title=result.title,
            content_md=_assemble_markdown(result),
        )


def _assemble_markdown(sections: LiteratureReviewSections) -> str:
    parts: list[str] = [
        f"# {sections.title}",
        "## Abstract",
        sections.abstract.strip(),
        "## 1. Introduction",
        sections.introduction.strip(),
    ]
    for idx, theme in enumerate(sections.themes, start=2):
        parts.append(f"## {idx}. {theme.name}")
        parts.append(theme.body.strip())
    next_idx = 2 + len(sections.themes)
    parts.append(f"## {next_idx}. Discussion")
    parts.append(sections.discussion.strip())
    parts.append(f"## {next_idx + 1}. Conclusion")
    parts.append(sections.conclusion.strip())
    parts.append("## References")
    refs = "\n".join(
        line if line.startswith("- ") else f"- {line}"
        for line in (r.strip() for r in sections.references)
        if line
    )
    parts.append(refs)
    return "\n\n".join(parts) + "\n"


def _format_payload(payload: LiteratureReviewInput) -> str:
    lines: list[str] = []
    lines.append(f"Topic: {payload.topic_name}")
    if payload.topic_keywords:
        lines.append(f"Keywords: {', '.join(payload.topic_keywords)}")
    lines.append("")
    lines.append("=== Themes ===")
    for theme in payload.themes:
        lines.append(f"\n# {theme.name}")
        if theme.description:
            lines.append(theme.description)
        for paper_id, contribution in theme.paper_contributions:
            lines.append(f"  - paper_id={paper_id}: {contribution}")
    lines.append("")
    lines.append("=== References (use the year and arxiv_id verbatim) ===")
    for p in payload.papers:
        authors = ", ".join(p.authors) if p.authors else "Unknown"
        year = str(p.year) if p.year is not None else "n.d."
        lines.append(
            f"paper_id={p.paper_id} | {authors} ({year}). {p.title}. arXiv:{p.arxiv_id}"
        )
    return "\n".join(lines)
