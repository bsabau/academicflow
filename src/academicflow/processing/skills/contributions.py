from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, Field


class PaperContribution(BaseModel):
    paper_id: int
    contribution: str = Field(..., max_length=800)


class FindingSlice(BaseModel):
    paper_id: int
    title: str
    methodology: str | None
    findings: str | None
    limitations: str | None
    arxiv_id: str | None = None


def format_finding_blocks(items: Sequence[FindingSlice]) -> str:
    blocks: list[str] = []
    for f in items:
        header = f"--- paper_id={f.paper_id}"
        if f.arxiv_id is not None:
            header += f" | arxiv_id={f.arxiv_id}"
        header += f" | title={f.title}"
        blocks.append(
            f"{header}\n"
            f"Methodology: {f.methodology or '(none)'}\n"
            f"Findings: {f.findings or '(none)'}\n"
            f"Limitations: {f.limitations or '(none)'}"
        )
    return "\n\n".join(blocks)
