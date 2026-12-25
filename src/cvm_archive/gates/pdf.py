"""Review a PDF conversion against the file itself.

This gate extracts the text again and never imports the converter or the
normalizer: a rule shared with them would approve its own mistakes.
"""

from __future__ import annotations

import collections
import math
import re
import unicodedata

from cvm_archive.gates.fidelity import _markdown_parts, _read_html, _tokens
from cvm_archive.models import Conversion
from cvm_archive.poppler import page_texts, region_text, rulings, word_boxes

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
_ANNEX_TITLE = re.compile(r"ANEXO\s+(?:NORMATIVO\s+)?[“\"]?(?:[A-Z]|[IVXLCDM]+|\d+)[”\"]?(?:$|\s+(?:[–—-]\s+)?[ÀA-Z][^a-z]*$)")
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


def _note_inside_sentence(pages: list[list[str]]) -> bool:
    """Find a footnote placed between the two halves of a sentence that crosses a page break."""
    for number, lines in enumerate(pages):
        text = [line for line in lines if not isinstance(line, _Table)]
        for before, line in zip(text, text[1:]):
            note = re.match(r"(\d{1,2})\s+[A-ZÀ-Ú]", line)
            # The mark of a note touches the word it follows.
            if note and not re.search(r"[.:;]\d*$", before) and re.search(
                    rf"[^\W\d][.,;:)”]*{note[1]}(?!\d)", " ".join(text)):
                return True
        following = pages[number + 1] if number + 1 < len(pages) else []
        if (text and following and text[-1] == lines[-1] and re.search(r"\.$", text[-1])
                and re.match(r"[a-zà-ú]{2,}\s", following[0])):
            return True
    return False


def _has_wall(lines, across: int, position: float, start: float, end: float) -> bool:
    """Tell whether the lines of the file cover a side; ``across`` is the axis the side runs along."""
    spans = sorted((max(start, line[across]), min(end, line[across + 2])) for line in lines
                   if abs((line[1 - across] + line[3 - across]) / 2 - position) <= 3
                   and line[3 - across] - line[1 - across] <= 2.5)
    covered, reached = 0.0, start
    for begin, stop in spans:
        covered += max(0.0, stop - max(begin, reached))
        reached = max(reached, stop)
    return covered >= 0.75 * (end - start)


def _is_drawn(box, lines) -> bool:
    """Require the four borders of a cell and no other border across it."""
    _, left, top, right, bottom = box
    if not (_has_wall(lines, 1, left, top, bottom) and _has_wall(lines, 1, right, top, bottom)
            and _has_wall(lines, 0, top, left, right) and _has_wall(lines, 0, bottom, left, right)):
        return False
    inner_x = {(line[0] + line[2]) / 2 for line in lines if left + 4 < (line[0] + line[2]) / 2 < right - 4}
    inner_y = {(line[1] + line[3]) / 2 for line in lines if top + 4 < (line[1] + line[3]) / 2 < bottom - 4}
    return not (any(_has_wall(lines, 1, x, top, bottom) for x in inner_x)
                or any(_has_wall(lines, 0, y, left, right) for y in inner_y))


def _published_tables(markdown: str):
    """Read each published table: its whole text, cells per row, and ``(text, colspan, rowspan)`` per cell."""
    tables = []
    for table in re.findall(r"^<table>$(.*?)^</table>$", markdown, re.M | re.S):
        cells = re.findall(r'<td(?: colspan="(\d+)")?(?: rowspan="(\d+)")?>(.*?)</td>', table, re.S)
        reader = _read_html(f"<table>{table}</table>")
        tables.append((reader.text, [len(row) for grid in reader.tables for row in grid],
                       [(_read_html(text).text, int(columns or 1), int(rows or 1)) for columns, rows, text in cells]))
    return tables


def _spans(cells) -> list[tuple[int, int]]:
    """Derive the column and row spans of each cell from its position."""
    lefts = {cell[0][1] for cell in cells}
    tops = {(cell[0][0], cell[0][2]) for cell in cells}
    return [(sum(cell[0][1] <= left < cell[0][3] - 3 for left in lefts),
             sum((cell[0][0], cell[0][2]) <= top < (cell[-1][0], cell[-1][4] - 3) for top in tops)) for cell in cells]


def _table_pages(data: bytes, conversion: Conversion) -> dict[int, list[tuple[float, float, int, str]]] | None:
    """Check every cell against the file; return ``(top, bottom, table, text)`` per page, or ``None``."""
    published = _published_tables(conversion.markdown)
    if len(published) != len(conversion.tables):
        return None
    drawn, words = rulings(data), word_boxes(data)
    found = collections.defaultdict(list)
    for index, (table, (whole, rows, texts)) in enumerate(zip(conversion.tables, published)):
        # Nothing may be written between the cells, and rows must start where the file starts them.
        tops = collections.Counter((cell[0][0], cell[0][2]) for cell in table.cells)
        if (rows != [tops[top] for top in sorted(tops)]
                or _characters(whole) - collections.Counter("|" * len(texts)) != _characters("".join(text for text, _, _ in texts))
                - collections.Counter("|" * len(texts))):
            return None
        if len(table.cells) != len(texts) or _spans(table.cells) != [cell[1:] for cell in texts]:
            return None
        order = [(cell[0][0], cell[0][2], cell[0][1]) for cell in table.cells]
        if order != sorted(order):
            return None
        pieces = collections.defaultdict(list)
        for cell, (text, _, _) in zip(table.cells, texts):
            rest, expected = _compact(unicodedata.normalize("NFC", text)), collections.Counter()
            for box in cell:
                page, left, top, right, bottom = box
                if not 1 <= page <= min(len(drawn), len(words)) or not _is_drawn(box, drawn[page - 1]):
                    return None
                inside, previous = [], None
                for word in words[page - 1]:
                    if left <= (word[0] + word[2]) / 2 <= right and top <= (word[1] + word[3]) / 2 <= bottom:
                        # A superscript is a word of its own, but it touches the number before it.
                        touching = previous and 0.5 > word[0] - previous[2] > -2 and word[1] < previous[3] and previous[1] < word[3]
                        inside.append(("" if touching else " ") + word[4])
                        previous = word
                own = "".join(inside)
                size = len(_compact(unicodedata.normalize("NFC", own)))
                part, rest = rest[:size], rest[size:]
                if _characters(own) != _characters(part):
                    return None
                expected.update(_tokens(own))
                pieces[page].append((top, bottom, left, part))
            if rest or expected != collections.Counter(_tokens(text)):
                return None
        for page, parts in pieces.items():
            parts.sort(key=lambda part: (part[0], part[2]))
            found[page].append((min(part[0] for part in parts), max(part[1] for part in parts), index,
                                "".join(part[3] for part in parts)))
    return found


def _read_pages(data: bytes, layout: list[str], conversion: Conversion):
    """Return the lines of each page, with a ``_Table`` in the place of each checked table."""
    found = _table_pages(data, conversion) if conversion.tables or "<table>" in conversion.markdown else {}
    if found is None:
        return None
    pages = []
    for number, text in enumerate(layout, 1):
        parts, top = [], 0
        for start, end, index, content in sorted(found.get(number, ())):
            parts += [*region_text(data, number, top, math.floor(start)).split("\n"), _Table(content, index)]
            top = math.ceil(end)
        parts += (region_text(data, number, top, 10000) if parts else text).split("\n")
        pages.append([line if isinstance(line, _Table) else " ".join(line.split())
                      for line in parts if isinstance(line, _Table) or line.strip()])
    return pages


class _Table(str):
    """The text of a table on one page, already compared with the file cell by cell."""

    index: int

    def __new__(cls, text: str, index: int):
        table = super().__new__(cls, text)
        table.index = index
        return table


def check_pdf(data: bytes, conversion: Conversion) -> tuple[str, ...]:
    """Require every word of the file, in order, except the justified edits."""
    layout, raw = page_texts(data, "layout"), page_texts(data, "raw")
    failures = []
    pages = _read_pages(data, layout, conversion)
    if pages is None:
        failures.append("pdf-tabela")
        pages = [[" ".join(line.split()) for line in page.split("\n") if line.strip()] for page in layout]
    read = "".join(line for lines in pages for line in lines)
    if not _characters("".join(layout)) == _characters("".join(raw)) == _characters(read):
        failures.append("pdf-extracao-divergente")
    if not layout or any(not page.strip() for page in layout):
        failures.append("pdf-pagina-sem-texto")
    remaining = _apply_edits(pages, conversion)
    if remaining is None:
        failures.append("pdf-edicao-nao-justificada")
        remaining = pages
    elif not _same_order(remaining, raw, conversion):
        failures.append("pdf-ordem-divergente")
    if not remaining or not remaining[0] or not _ACT_TITLE.match(remaining[0][0]):
        failures.append("pdf-inicio-inesperado")
    if any(_DETACHED.fullmatch(line) for lines in remaining for line in lines if not isinstance(line, _Table)):
        failures.append("pdf-sobrescrito-isolado")
    if _note_inside_sentence(remaining):
        failures.append("pdf-nota-no-meio")
    if _repeated_edges(remaining):
        failures.append("pdf-cabecalho-no-corpo")
    # A table split by a page break is published whole, where it begins.
    written, seen = [], set()
    published = [whole for whole, _, _ in _published_tables(conversion.markdown)]
    for line in (line for lines in remaining for line in lines):
        if not isinstance(line, _Table):
            written.append(line)
        elif line.index not in seen:
            seen.add(line.index)
            written.append(published[line.index])
    source = "\n".join(written)
    plain = _markdown_parts(conversion.markdown)[0]
    if _tokens(source) != _tokens(plain):
        failures.append("pdf-sequencia")
    # An annex title inside a paragraph would also be missing from the metadata.
    starts = {_compact(line) for line in plain.splitlines()}
    titles = [line for line in source.splitlines() if _ANNEX_TITLE.match(line)]
    if any(not any(start.startswith(_compact(title)) for start in starts) for title in titles):
        failures.append("pdf-anexo-no-paragrafo")
    return tuple(failures)
