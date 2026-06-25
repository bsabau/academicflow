from __future__ import annotations

from pydantic import BaseModel, Field

DEFAULT_CHUNK_TOKENS = 500
DEFAULT_OVERLAP_TOKENS = 50
CHARS_PER_TOKEN = 4


class TextChunk(BaseModel):
    chunk_index: int = Field(..., ge=0)
    content: str


def _normalize(text: str) -> str:
    return "\n".join(line.rstrip() for line in text.splitlines()).strip()


def chunk_text(
    text: str,
    chunk_tokens: int = DEFAULT_CHUNK_TOKENS,
    overlap_tokens: int = DEFAULT_OVERLAP_TOKENS,
) -> list[TextChunk]:
    if chunk_tokens <= 0:
        raise ValueError("chunk_tokens must be positive")
    if not 0 <= overlap_tokens < chunk_tokens:
        raise ValueError("overlap_tokens must be in [0, chunk_tokens)")

    cleaned = _normalize(text)
    if not cleaned:
        return []

    chunk_chars = chunk_tokens * CHARS_PER_TOKEN
    overlap_chars = overlap_tokens * CHARS_PER_TOKEN
    stride = chunk_chars - overlap_chars

    chunks: list[TextChunk] = []
    start = 0
    n = len(cleaned)
    idx = 0
    while start < n:
        end = min(start + chunk_chars, n)
        if end < n:
            ws = cleaned.rfind(" ", start, end)
            if ws > start + stride // 2:
                end = ws
        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(TextChunk(chunk_index=idx, content=piece))
            idx += 1
        if end >= n:
            break
        start = max(end - overlap_chars, start + 1)
    return chunks
