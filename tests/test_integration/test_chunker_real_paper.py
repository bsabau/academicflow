from __future__ import annotations

import pytest

from academicflow.ingestion.arxiv_client import ArxivClient
from academicflow.ingestion.pdf_chunker import extract_text
from academicflow.ingestion.pdf_downloader import download_pdf
from academicflow.processing.chunker import (
    CHARS_PER_TOKEN,
    DEFAULT_CHUNK_TOKENS,
    DEFAULT_OVERLAP_TOKENS,
    chunk_text,
)

pytestmark = pytest.mark.integration


def test_chunk_real_paper_count_and_overlap() -> None:
    client = ArxivClient()
    papers = client.search(keywords=["large language model evaluation"], max_results=1)
    assert len(papers) == 1

    text = extract_text(download_pdf(papers[0].pdf_url))
    assert len(text) > 5000, f"expected substantial text, got {len(text)} chars"

    chunks = chunk_text(text)

    stride_chars = (DEFAULT_CHUNK_TOKENS - DEFAULT_OVERLAP_TOKENS) * CHARS_PER_TOKEN
    expected = len(text) // stride_chars
    assert 0.4 * expected <= len(chunks) <= 1.5 * expected + 2, (
        f"chunk count {len(chunks)} far from expected ~{expected}"
    )

    max_chars = DEFAULT_CHUNK_TOKENS * CHARS_PER_TOKEN
    assert all(len(c.content) <= max_chars + 10 for c in chunks)

    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))

    for a, b in zip(chunks, chunks[1:], strict=False):
        tail_words = set(a.content[-200:].split())
        head_words = set(b.content[:400].split())
        assert tail_words & head_words, (
            f"no overlap between chunk {a.chunk_index} and {b.chunk_index}"
        )
