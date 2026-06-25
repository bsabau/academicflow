import pymupdf
import pytest

from academicflow.ingestion.pdf_chunker import PdfExtractionError, extract_text


def _make_pdf(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for body in pages:
        page = doc.new_page()
        page.insert_text((72, 72), body)
    data: bytes = doc.tobytes()
    doc.close()
    return data


def test_extract_text_single_page() -> None:
    pdf = _make_pdf(["Hello world"])
    text = extract_text(pdf)
    assert "Hello world" in text


def test_extract_text_multiple_pages_joined() -> None:
    pdf = _make_pdf(["page one body", "page two body"])
    text = extract_text(pdf)
    assert "page one body" in text
    assert "page two body" in text


def test_extract_text_invalid_pdf_raises() -> None:
    with pytest.raises(PdfExtractionError):
        extract_text(b"not a pdf at all")


def test_extract_text_strips_nul_bytes(monkeypatch) -> None:
    import academicflow.ingestion.pdf_chunker as mod

    class _FakePage:
        def get_text(self) -> str:
            return "before\x00after\x00\x00end"

    class _FakeDoc:
        def pages(self):
            return iter([_FakePage()])

        def close(self) -> None:
            pass

    monkeypatch.setattr(mod.pymupdf, "open", lambda **_: _FakeDoc())

    out = extract_text(b"unused")

    assert "\x00" not in out
    assert out == "beforeafterend"
