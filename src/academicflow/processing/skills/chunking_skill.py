from __future__ import annotations

from typing import cast

from pydantic import BaseModel, Field, field_validator

from academicflow.processing.skills.gemini import GeminiPDFSkill
from academicflow.processing.skills.gemini_files import GeminiFileRef

_MAX_NAME_LEN = 200


class ChunkSection(BaseModel):
    name: str = Field(..., max_length=_MAX_NAME_LEN)
    paragraphs: list[str] = Field(default_factory=list)

    @field_validator("name", mode="before")
    @classmethod
    def _truncate_name(cls, value: object) -> object:
        if isinstance(value, str) and len(value) > _MAX_NAME_LEN:
            return value[: _MAX_NAME_LEN - 1] + "…"
        return value


class ChunkingResult(BaseModel):
    sections: list[ChunkSection] = Field(default_factory=list)
    confidence: float = Field(..., ge=0.0, le=1.0)

    def flatten(self) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for section in self.sections:
            for paragraph in section.paragraphs:
                text = paragraph.strip()
                if text:
                    out.append((section.name, text))
        return out


class ChunkingSkill(GeminiPDFSkill):
    prompt_file = "chunking_skill.md"
    response_model = ChunkingResult

    def chunk(self, pdf: bytes | GeminiFileRef) -> ChunkingResult:
        return cast("ChunkingResult", self.run(pdf))
