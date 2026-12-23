"""Conversion of official textual PDF documents into publication candidates.

The converter reads the Poppler layout text, leaves out only the letterhead,
running titles and page numbers it reports in ``Conversion.edits``, rebuilds
paragraphs without dropping any character and formats legal devices.

Whatever plain text cannot represent stays pending (Constitution Principle II):
pages without text (``ocr-pendente``), column gaps that suggest a table
(``tabela-nao-reproduzida``) and images outside the letterhead area
(``imagem-nao-verificada``). ``gates.pdf`` then reviews the result against the
file itself.
"""

from __future__ import annotations

import re

from cvm_archive.models import Conversion
from cvm_archive.normalize.text import (
    collapse_whitespace,
    format_pdf_blocks,
    reconstruct_pdf_paragraphs,
    strip_page_furniture,
)
from cvm_archive.poppler import PopplerError, find_tool, image_boxes, page_texts

__all__ = ["convert_pdf", "extract_pdf_pages_raw", "find_pdftotext"]

#: Letterhead images end above this fraction of the page height.
_LETTERHEAD_BOTTOM = 0.16

_MARKER_GAP_RE = re.compile(
    r"^\s*[“\"]?(?:Art\.\s*\S+|§\s*\S+|Par[áa]grafo\s+[úu]nico\.|[IVXLCDM]+(?:-[A-Z])?\s*[-–—]?|[a-z][.)]|•|\d+(?:\.\d+)*[.)])\s+"
)
_COLUMN_GAP_RE = re.compile(r"\S\s{3,}\S")


def find_pdftotext() -> str | None:
    """Locate Poppler's pdftotext."""
    return find_tool("pdftotext")


def extract_pdf_pages_raw(data: bytes) -> list[str]:
    """Extract all pages, including empty ones, to preserve 1-based indexing."""
    return page_texts(data, "layout")


def _without_summary(page: str) -> str:
    """Leave out the summary between the act title and the enacting clause.

    It is justified in a narrow column, so its word gaps look like table columns.
    """
    lines = page.split("\n")
    for index, line in enumerate(lines[:30]):
        if re.match(r"\s*[OA] (?:PRESIDENTE|SUPERINTENDENTE|COLEGIADO|COMISSÃO DE VALORES)\b", line):
            return "\n".join(lines[index:])
    return page


def _has_complex_table(pages: list[str]) -> bool:
    """Suspect a table wherever a line has a column gap; doubts stay pending."""
    pages = [_without_summary(pages[0]), *pages[1:]] if pages else pages
    return any(
        "|" in line or _COLUMN_GAP_RE.search(_MARKER_GAP_RE.sub("", line, count=1).strip())
        for page in pages
        for line in page.split("\n")
    )


def convert_pdf(
    pdf_bytes: bytes,
    source_url: str,
    *,
    allow_ocr: bool = False,
    tesseract_bin: str | None = None,
    pdftoppm_bin: str | None = None,
) -> Conversion:
    """Convert official textual PDF bytes into a Markdown conversion candidate.

    Raises ``PopplerError`` when Poppler is not installed: that is a problem of
    the environment, not a property of the document.
    """
    if allow_ocr:
        from cvm_archive.convert.ocr import convert_pdf_ocr

        return convert_pdf_ocr(pdf_bytes, source_url, tesseract_bin=tesseract_bin, pdftoppm_bin=pdftoppm_bin)

    if not pdf_bytes or not pdf_bytes.strip():
        return Conversion(source_text="", markdown="", pending_reason="arquivo-vazio")
    if find_pdftotext() is None:
        raise PopplerError("Poppler pdftotext not found; install poppler-utils or set POPPLER_PATH")
    try:
        pages = page_texts(pdf_bytes, "layout")
        images = image_boxes(pdf_bytes)
    except PopplerError as exc:
        return Conversion(source_text="", markdown="", warnings=(str(exc),), pending_reason="pdf-conversor-falha")

    raw_text = "\n\n".join(collapse_whitespace(page) for page in pages)
    cleaned, edits = strip_page_furniture(pages)
    reason = None
    if not pages or any(not page.strip() for page in cleaned):
        reason = "ocr-pendente"
    elif any(bottom > _LETTERHEAD_BOTTOM for _, _, bottom in images):
        reason = "imagem-nao-verificada"
    elif _has_complex_table(cleaned):
        reason = "tabela-nao-reproduzida"
    if reason:
        return Conversion(source_text=raw_text, markdown="", pending_reason=reason, edits=edits)

    paragraphs = reconstruct_pdf_paragraphs(cleaned)
    return Conversion(source_text="\n\n".join(paragraphs), markdown=format_pdf_blocks(paragraphs), edits=edits)
