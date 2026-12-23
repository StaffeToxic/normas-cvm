"""Review a PDF conversion against the file itself.

This gate extracts the text again and never imports the converter or the
normalizer: a rule shared with them would approve its own mistakes.
"""

from __future__ import annotations

import collections
import re
import unicodedata

from cvm_archive.gates.fidelity import _markdown_parts, _tokens
from cvm_archive.models import Conversion
from cvm_archive.poppler import page_texts

__all__ = ["check_pdf"]

_LETTERHEAD = (
    r"comiss[ãa]o de valores mobili[áa]rios",
    r"rua sete de setembro, 111\b.*",
    r"rua cincinato braga, 340\b.*",
    r"scn q\. ?02\b.*",
    r"2030/2031",
    r"tel\.: ?\(21\) 3554-8686 - www\.cvm\.gov\.br",
    r"(?:https?://)?www\.(?:cvm\.gov\.br|gov\.br/cvm)/?",
)
_ACT_TITLE = re.compile(r"(?:RESOLUÇÃO|INSTRUÇÃO|DELIBERAÇÃO|PARECER DE ORIENTAÇÃO)\s+CVM\b", re.I)
_ANNEX_TITLE = re.compile(r"ANEXO\s+(?:NORMATIVO\s+)?(?:[A-Z]|[IVXLCDM]+|\d+)(?:$|\s+(?:[–—-]\s+)?[ÀA-Z][^a-z]*$)")
_EDGE = 3
#: Superscripts extracted as a line of their own lost their place in the text.
_DETACHED = re.compile(r"(?:[ºª°oa]s?|\d{1,3})(?:\s+(?:[ºª°oa]s?|\d{1,3}))*")


def _characters(text: str) -> collections.Counter:
    return collections.Counter("".join(unicodedata.normalize("NFC", text).split()))


def _compact(text: str) -> str:
    return "".join(text.split())


def _justified(kind: str, text: str, page: int, total: int, title: str, leading: bool) -> bool:
    if kind == "letterhead":
        return leading and any(re.fullmatch(pattern, text, re.I) for pattern in _LETTERHEAD)
    if kind == "running-title":
        return leading and page > 1 and bool(_ACT_TITLE.match(title)) and _compact(text) in (
            _compact(title), _compact(title) + str(page))
    if kind == "page-number":
        if leading:
            return page > 1 and text == str(page)
        return re.findall(r"\d+", text) in ([str(page)], [str(page), str(total)]) and bool(
            re.fullmatch(r"(?:P[áa]gina\s+)?\d+(?:\s*(?:/|de)\s*\d+)?", text, re.I))
    return False


def _apply_edits(pages: list[list[str]], conversion: Conversion) -> list[list[str]] | None:
    """Take the reported lines off the page edges, or ``None`` if one is not justified."""
    by_page = collections.defaultdict(list)
    for edit in conversion.edits:
        by_page[edit.page].append(edit)
    if any(not 1 <= number <= len(pages) for number in by_page):
        return None
    remaining = [list(lines) for lines in pages]
    title = ""
    for number, lines in enumerate(remaining, 1):
        for edit in by_page[number]:
            leading = edit.kind != "page-number" or edit.text == (lines[0] if lines else None)
            position = 0 if leading else -1
            if (not lines or lines[position] != edit.text
                    or not _justified(edit.kind, edit.text, number, len(pages), title, leading)):
                return None
            del lines[position]
        if number == 1 and lines:
            title = lines[0]
    return remaining


def _same_order(remaining: list[list[str]], raw: list[str], conversion: Conversion) -> bool:
    """Compare the reading order of both extractions, page by page."""
    if len(remaining) != len(raw):
        return False
    for number, (lines, page) in enumerate(zip(remaining, raw), 1):
        found = [_compact(line) for line in page.split("\n") if line.strip()]
        for edit in conversion.edits:
            if edit.page != number:
                continue
            whole = _compact(edit.text)
            # The two extractions may split "title  2" into two lines or not.
            parts = [whole] if whole in found else [whole.removesuffix(str(number)), str(number)]
            if any(part not in found for part in parts):
                return False
            for part in parts:
                found.remove(part)
        if "".join(found) != _compact("".join(lines)):
            return False
    return True


def _repeated_edges(pages: list[list[str]]) -> bool:
    """Find an unreported header or footer: the same edge line on most pages."""
    counts = collections.Counter()
    for lines in pages:
        edges = {re.sub(r"\d+", "#", line) for line in (*lines[:_EDGE], *lines[-_EDGE:])}
        counts.update(edge for edge in edges if re.search(r"\w", edge))
    return any(count > 1 and count > len(pages) / 2 for count in counts.values())


def check_pdf(data: bytes, conversion: Conversion) -> tuple[str, ...]:
    """Require every word of the file, in order, except the justified edits."""
    layout, raw = page_texts(data, "layout"), page_texts(data, "raw")
    failures = []
    if _characters("".join(layout)) != _characters("".join(raw)):
        failures.append("pdf-extracao-divergente")
    if not layout or any(not page.strip() for page in layout):
        failures.append("pdf-pagina-sem-texto")
    pages = [[" ".join(line.split()) for line in page.split("\n") if line.strip()] for page in layout]
    remaining = _apply_edits(pages, conversion)
    if remaining is None:
        failures.append("pdf-edicao-nao-justificada")
        remaining = pages
    elif not _same_order(remaining, raw, conversion):
        failures.append("pdf-ordem-divergente")
    if not remaining or not remaining[0] or not _ACT_TITLE.match(remaining[0][0]):
        failures.append("pdf-inicio-inesperado")
    if any(_DETACHED.fullmatch(line) for lines in remaining for line in lines):
        failures.append("pdf-sobrescrito-isolado")
    if _repeated_edges(remaining):
        failures.append("pdf-cabecalho-no-corpo")
    source = "\n".join(line for lines in remaining for line in lines)
    plain = _markdown_parts(conversion.markdown)[0]
    if _tokens(source) != _tokens(plain):
        failures.append("pdf-sequencia")
    # An annex title inside a paragraph would also be missing from the metadata.
    starts = {_compact(line) for line in plain.splitlines()}
    titles = [line for line in source.splitlines() if _ANNEX_TITLE.match(line)]
    if any(not any(start.startswith(_compact(title)) for start in starts) for title in titles):
        failures.append("pdf-anexo-no-paragrafo")
    return tuple(failures)
