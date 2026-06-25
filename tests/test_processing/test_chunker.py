from __future__ import annotations

import pytest

from academicflow.processing.chunker import (
    CHARS_PER_TOKEN,
    DEFAULT_CHUNK_TOKENS,
    DEFAULT_OVERLAP_TOKENS,
    chunk_text,
)


def test_empty_text_returns_no_chunks() -> None:
    assert chunk_text("") == []
    assert chunk_text("   \n  ") == []


def test_short_text_single_chunk() -> None:
    text = "Hello world."
    chunks = chunk_text(text)
    assert len(chunks) == 1
    assert chunks[0].chunk_index == 0
    assert chunks[0].content == "Hello world."


def test_chunk_indices_are_sequential() -> None:
    text = " ".join(["word"] * 5000)
    chunks = chunk_text(text)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    assert len(chunks) >= 2


def test_chunks_overlap_by_roughly_overlap_tokens() -> None:
    text = " ".join(f"w{i}" for i in range(4000))
    chunks = chunk_text(text, chunk_tokens=200, overlap_tokens=40)
    for a, b in zip(chunks, chunks[1:], strict=False):
        tail = a.content[-80:]
        assert any(tok in b.content[:200] for tok in tail.split() if tok), (
            a.content[-100:],
            b.content[:100],
        )


def test_default_chunk_size_bounds() -> None:
    text = " ".join(["token"] * 3000)
    chunks = chunk_text(text)
    max_chars = DEFAULT_CHUNK_TOKENS * CHARS_PER_TOKEN
    assert all(len(c.content) <= max_chars + 10 for c in chunks)
    assert DEFAULT_OVERLAP_TOKENS < DEFAULT_CHUNK_TOKENS


def test_invalid_params() -> None:
    with pytest.raises(ValueError):
        chunk_text("hi", chunk_tokens=0)
    with pytest.raises(ValueError):
        chunk_text("hi", chunk_tokens=100, overlap_tokens=100)
    with pytest.raises(ValueError):
        chunk_text("hi", chunk_tokens=100, overlap_tokens=-1)
