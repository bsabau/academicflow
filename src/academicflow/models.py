from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ArxivPaper(BaseModel):
    arxiv_id: str = Field(
        ..., description="ArXiv identifier without version, e.g. '2401.00001'"
    )
    title: str
    authors: list[str]
    abstract: str
    pdf_url: str
    published: datetime
