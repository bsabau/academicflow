from __future__ import annotations

from typing import cast

from pydantic import BaseModel, Field

from academicflow.processing.skills.gemini import GeminiTextSkill


class ThemeContributionView(BaseModel):
    paper_id: int
    paper_title: str
    contribution: str


class PaperThemeView(BaseModel):
    theme_id: int
    theme_name: str
    contribution: str


class ThemeView(BaseModel):
    theme_id: int
    name: str
    description: str | None = None
    contributions: list[ThemeContributionView]


class PaperView(BaseModel):
    paper_id: int
    title: str
    themes_for_this_paper: list[PaperThemeView]


class MatrixSynthesisInput(BaseModel):
    topic_name: str
    themes: list[ThemeView]
    papers: list[PaperView]


class ThemeSynthesisOut(BaseModel):
    theme_id: int
    content: str = Field(..., max_length=600)


class PaperSynthesisOut(BaseModel):
    paper_id: int
    content: str = Field(..., max_length=600)


class MatrixSynthesisResult(BaseModel):
    theme_syntheses: list[ThemeSynthesisOut]
    paper_syntheses: list[PaperSynthesisOut]


class MatrixSynthesisSkill(GeminiTextSkill):
    prompt_file = "matrix_synthesis_skill.md"
    response_model = MatrixSynthesisResult

    def synthesize(self, payload: MatrixSynthesisInput) -> MatrixSynthesisResult:
        if not payload.themes:
            raise ValueError("MatrixSynthesisSkill needs at least one theme")
        if not payload.papers:
            raise ValueError("MatrixSynthesisSkill needs at least one paper")
        user_content = _format_payload(payload)
        result = self.run(user_content, topic_name=payload.topic_name)
        return cast("MatrixSynthesisResult", result)


def _format_payload(payload: MatrixSynthesisInput) -> str:
    theme_blocks: list[str] = []
    for t in payload.themes:
        contributions = (
            "\n".join(
                f"  - paper_id={c.paper_id} ({c.paper_title}): {c.contribution}"
                for c in t.contributions
            )
            or "  (no per-paper contributions on file)"
        )
        theme_blocks.append(
            f"=== THEME id={t.theme_id} name={t.name}\n"
            f"description: {t.description or '(none)'}\n"
            f"contributions:\n{contributions}"
        )

    paper_blocks: list[str] = []
    for p in payload.papers:
        themes_for_paper = (
            "\n".join(
                f"  - theme_id={th.theme_id} ({th.theme_name}): {th.contribution}"
                for th in p.themes_for_this_paper
            )
            or "  (this paper does not appear under any theme)"
        )
        paper_blocks.append(
            f"=== PAPER id={p.paper_id} title={p.title}\nthemes:\n{themes_for_paper}"
        )

    return (
        "THEMES (columns of the synthesis matrix):\n"
        + "\n\n".join(theme_blocks)
        + "\n\nPAPERS (rows of the synthesis matrix):\n"
        + "\n\n".join(paper_blocks)
    )
