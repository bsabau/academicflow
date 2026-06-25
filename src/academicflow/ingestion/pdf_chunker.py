from __future__ import annotations

import pymupdf


class PdfExtractionError(Exception):
    pass


def extract_text(pdf_bytes: bytes) -> str:
    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise PdfExtractionError(f"Could not open PDF: {exc}") from exc

    try:
        raw = "\n".join(page.get_text() for page in doc.pages())
    finally:
        doc.close()
    return raw.replace("\x00", "")
