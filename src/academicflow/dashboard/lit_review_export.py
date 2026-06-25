from __future__ import annotations

import io
import re

from docx import Document
from fpdf import FPDF

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_BULLET_RE = re.compile(r"^[-*]\s+(.*)$")
_BOLD_INLINE_RE = re.compile(r"\*\*(.*?)\*\*")
_ITALIC_INLINE_RE = re.compile(r"\*(.*?)\*")


def to_md_bytes(content_md: str) -> bytes:
    return content_md.encode("utf-8")


def to_docx_bytes(content_md: str) -> bytes:
    doc = Document()
    for raw in content_md.splitlines():
        line = raw.rstrip()
        if not line.strip():
            doc.add_paragraph("")
            continue
        heading = _HEADING_RE.match(line)
        if heading:
            level = min(len(heading.group(1)), 6)
            doc.add_heading(_strip_inline(heading.group(2)), level=level)
            continue
        bullet = _BULLET_RE.match(line)
        if bullet:
            doc.add_paragraph(_strip_inline(bullet.group(1)), style="List Bullet")
            continue
        doc.add_paragraph(_strip_inline(line))
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


_HEADING_SIZE = {1: 18, 2: 14, 3: 12, 4: 11, 5: 11, 6: 11}


def to_pdf_bytes(content_md: str) -> bytes:
    pdf = FPDF(format="A4", unit="mm")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_margins(left=18, top=18, right=18)
    pdf.add_page()
    pdf.set_font("Times", size=11)

    for raw in content_md.splitlines():
        line = raw.rstrip()
        if not line.strip():
            pdf.ln(3)
            continue
        heading = _HEADING_RE.match(line)
        if heading:
            level = min(len(heading.group(1)), 6)
            pdf.set_font("Times", style="B", size=_HEADING_SIZE[level])
            if level <= 2:
                pdf.set_text_color(122, 30, 30)
            else:
                pdf.set_text_color(26, 23, 19)
            pdf.multi_cell(
                0,
                h=_HEADING_SIZE[level] * 0.55,
                text=_pdf_safe(_strip_inline(heading.group(2))),
            )
            pdf.set_text_color(26, 23, 19)
            pdf.set_font("Times", size=11)
            pdf.ln(1)
            continue
        bullet = _BULLET_RE.match(line)
        if bullet:
            pdf.set_x(22)
            pdf.multi_cell(
                0, h=5.5, text=f"-  {_pdf_safe(_strip_inline(bullet.group(1)))}"
            )
            continue
        pdf.multi_cell(0, h=5.5, text=_pdf_safe(_strip_inline(line)))

    out = pdf.output()
    return bytes(out)


def _pdf_safe(text: str) -> str:
    replacements = {
        "‘": "'",
        "’": "'",
        "“": '"',
        "”": '"',
        "–": "-",
        "—": "--",
        "…": "...",
        " ": " ",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def _strip_inline(text: str) -> str:
    text = _BOLD_INLINE_RE.sub(r"\1", text)
    text = _ITALIC_INLINE_RE.sub(r"\1", text)
    return text
