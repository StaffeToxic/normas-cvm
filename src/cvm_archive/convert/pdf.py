"""Conversion of official textual PDF documents into publication candidates.

The converter reads the Poppler layout text, leaves out only the letterhead,
running titles and page numbers it reports in ``Conversion.edits``, rebuilds
paragraphs without dropping any character and formats legal devices.

Tables with drawn borders are rebuilt cell by cell (``pdf_tables``). Whatever
cannot be represented stays pending (Constitution Principle II): pages without
text (``ocr-pendente``), other column gaps that suggest a table
(``tabela-nao-reproduzida``) and images outside the letterhead area
(``imagem-nao-verificada``). ``gates.pdf`` then reviews the result against the
file itself.
"""

from __future__ import annotations

import itertools
import math
import re
import statistics

from cvm_archive.convert.pdf_columns import lift_columns, render_columns
from cvm_archive.convert.pdf_notes import place_notes, split_notes
from cvm_archive.convert.pdf_signers import split_signers
from cvm_archive.convert.pdf_strikes import UnclearStrike, mark_struck, struck_characters, without_strikes
from cvm_archive.convert.pdf_tables import (
    UnreadableTable,
    cell_words,
    word_lines,
    extent,
    find_tables,
    join_pages,
    render_table,
    table_cells,
    table_text,
)
from cvm_archive.models import Conversion
from cvm_archive.normalize.text import (
    collapse_whitespace,
    format_pdf_blocks,
    reconstruct_pdf_paragraphs,
    strip_page_furniture,
)
from cvm_archive.poppler import (
    PopplerError,
    box_text,
    find_tool,
    image_boxes,
    page_heights,
    page_texts,
    region_text,
    rulings,
    word_boxes,
)

__all__ = ["convert_pdf", "extract_pdf_pages_raw", "find_pdftotext"]

#: Letterhead images end above the first fraction of the page height, and the band with the addresses starts below the second.
_LETTERHEAD_BOTTOM, _ADDRESSES_TOP = 0.17, 0.9

_CLOSING_RE = re.compile(r"(?:Atenciosamente|Cordialmente|Respeitosamente),?\.?", re.I)
_NAME_RE = re.compile(r"[A-ZÀ-Ú][\w.'’]*(?: (?:d[aeo]s?|e|[A-ZÀ-Ú][\w.'’]*))+")
_OFFICE_RE = re.compile(r"(?:Presidente|Diretora?|Superintendente|Gerente|Chefe|Coordenadora?|Procuradora?)\b", re.I)

_MARKER_GAP_RE = re.compile(
    r"^\s*[“\"]?(?:Art\.\s*\S+|o|\(\d+\)|Assunto:|Objeto:|§\s*\S+|Par[áa]grafo\s+[úu]nico\.|[IVXLCDM]+(?:-[A-Z])?\s*[-–—.]?|[a-z][.)-]|[A-Z]\)|\(\*+\)|\d+-[A-Z]\.|\d+(?=\s+[A-ZÀ-Ú][^|]{8,}:$)|[ivxl]+[.)]|\([a-z]+\)|[^\w\s\[(]|\d+(?:\.\d+)*[.)]"
    r"|(?:[A-Z]{1,3}\d+[A-Z]*|\d+[A-Z]{1,2})(?:\.\d+)*[.)]"
    r"|[A-Z]\.|\d+(?:\.\d+)*-(?=\s+[^\W\d])|[IVXLCDM]+\)"
    # A number such as "3.3" opens a title without figures.
    r"|\d+(?:\.\d+)+(?=\s+[A-ZÀ-Ú][^\d|]{12,}$)"
    # So does "6.1" a phrase of a list, which ends as one.
    r"|\d+(?:\.\d+)+(?=\s+[a-zà-ú][^|]{10,}[;.]$)"
    # An item may have nothing but the sign of an omitted or eliminated text.
    r"|\d+[A-Z]{0,2}(?=\s+(?:\(\.\.\.\)|[\[(](?:[Ee]liminad|[Rr]evogad)[oa]s?[\])])\.?$)"
    # An item number without punctuation counts only before a long sentence.
    r"|(?:[A-Z]{2}\s)?[A-Z]{0,3}\d+(?:\.\d+)*[A-Z]{0,2}(?=\s+[“\"]?[A-ZÀ-Ú].{45}))\s+"
)
_COLUMN_GAP_RE = re.compile(r"\S\s{3,}\S")


def find_pdftotext() -> str | None:
    """Locate Poppler's pdftotext."""
    return find_tool("pdftotext")


def extract_pdf_pages_raw(data: bytes) -> list[str]:
    """Extract all pages, including empty ones, to preserve 1-based indexing."""
    return page_texts(data, "layout")


#: An index line: a title and, in the right column, the items it covers.
_INDEX_HEAD_RE = re.compile(
    r"\s*(?:Índice|Sumário|ÍNDICE|SUMÁRIO)\b(?:\s{3,}Ite(?:m|ns))?\s*|\s*(?:Conteúdo|CONTEÚDO|Descrição)\s{3,}Ite(?:m|ns)\s*|\s{20,}Ite(?:m|ns)\s*"
)
_INDEX_LINE_RE = re.compile(
    r"\s*\S.*?\s{3,}(?:Ite(?:m|ns)|[A-Z]{0,3}\d+ ?[A-Z]*(?:\s*(?:[-–]{1,2}|[,ae]|até)\s*[A-Z]{0,3}\d+ ?[A-Z]*)*)\s*"
)
#: The document system prints these two references on one line.
_REFERENCE_RE = re.compile(r"\s*Ref ?erência: Proces\s?s\s?o nº (?:[\d./‐-]+|Of[íi]cios-[Cc]irculares [A-Z]+ \d{4})\s+Documento SEI nº \d+\s*")
#: The two bodies that issue a joint act are named side by side below its title.
_BODIES_RE = re.compile(r"\s*(?:[A-ZÀ-Ú]+ )+\s{2,}COMISSÃO DE VALORES MOBILIÁRIOS\s*|\s*COMISSÃO DE VALORES MOBILIÁRIOS\s{3,}(?:[A-ZÀ-Ú]+ ?)+\s*")
_FIELD_RE = re.compile(r"[^:]+:|[\[(]\s*[\])]\s*\S.*")


_WRAPPED_ENTRY_RE = re.compile(r"(\s*(?:(?=.*[^\W\d]{2})\S.*?\s+)?)(?<![-–] )((?:[A-Z]{1,3}(?=\d+[A-Z]*\s*(?:[-–]|$)))?\d+(?:\.\d+)*[A-Z]*(?:\s*[-–]{1,2}\s*[A-Z]{0,3}\d+(?:\.\d+)*[A-Z]*)*)\s*")


def _join_wrapped_entry(line: str, following: list[str], raw: str = "", near: bool = True) -> tuple[str, int]:
    """Put the item number of an index entry after the rest of its title, printed in the next lines.

    A next line that opens with a capital letter may be another entry: ``raw``, the text of the page in
    the order of the file and without spaces, tells. So does it when the last entry is not ``near``.
    Return the entry and how many of the next lines it took.
    """
    found, size = _WRAPPED_ENTRY_RE.fullmatch(line), 0
    if not found:
        return line, 0
    below = [(place, text.strip()) for place, text in enumerate(following[:9], 1) if text.strip()][:4]
    gap = re.compile(r"\S\s{3,}\S")
    while near and size < len(below) and re.match(r"[a-zà-ú]", below[size][1]) and not re.search(r"\d$", below[size][1]) and not gap.search(below[size][1]):
        size += 1
    if not size:
        for taken in range(1, len(below) + 1):
            texts = [text for _, text in below[:taken]]
            if not re.match(r"[\w(]", texts[-1]) or gap.search(texts[-1]):
                break
            if "".join("".join([found[1], *texts, found[2]]).split()) in raw and "".join((line + texts[0]).split()) not in raw:
                size = taken
    if not size:
        return line, 0
    return " ".join([found[1].rstrip(), *(text for _, text in below[:size])]) + f"   {found[2]}", below[size - 1][0]


def _separate_entries(pages: list[str], raw: list[str] | None = None) -> tuple[list[str], set[str]]:
    """Give a paragraph to each index line and to each line of form fields.

    Both have wide gaps but read from left to right, one line at a time, so
    they need no table. Return the pages and those lines, without spaces.
    """
    separated, entries, index = [], set(), False
    for page, stored in zip(pages, raw or [""] * len(pages)):
        stored = "".join(stored.split())
        # Lines since the last entry: only the title of the next one may come between them.
        lines, taken, since, source = [], 0, 9, page.split("\n")
        for number, line in enumerate(source):
            if taken:
                taken -= 1
                continue
            if index or stored:
                line, taken = _join_wrapped_entry(line, source[number + 1:], stored, index and since < 4)
            index = index or bool(_INDEX_HEAD_RE.fullmatch(line))
            fields = re.split(r"\s{3,}", line.strip())
            single = len(fields) == 2 and bool(_INDEX_LINE_RE.fullmatch(line))
            # A long title leaves only one space before its number.
            single = single or since < 4 and bool(re.fullmatch(r"\s*[^\W\d]\D*\s\d+[A-Z]*(?:\s*[-–]\s*\d+[A-Z]*)?\s*", line))
            if (index and single) or _REFERENCE_RE.fullmatch(line) or _BODIES_RE.fullmatch(line) or (len(fields) > 1 and all(_FIELD_RE.fullmatch(field) for field in fields)):
                since = 0
                entries.add("".join(line.split()))
                lines += [line, ""]
            else:
                since += bool(line.strip())
                lines.append(line)
        # An index is not longer than the page where it starts and the next one.
        index = index and any(_INDEX_HEAD_RE.fullmatch(line) for line in page.split("\n"))
        separated.append("\n".join(lines))
    return separated, entries


def _without_summary(page: str) -> str:
    """Leave out the summary between the act title and the enacting clause.

    It is justified in a narrow column, so its word gaps look like table columns.
    """
    lines = page.split("\n")
    for index, line in enumerate(lines[:3]):
        # The heading of a letter may have the place and date on the right.
        if re.match(r"\s*OF[ÍI]CIO[\s-]*CIRCULAR\b.*\sde\s+\d{4}\.?$", line, re.I):
            return "\n".join(lines[index + 1:])
    for index, line in enumerate(lines[:30]):
        if re.match(r"\s*[OA] (?:PRESIDENTE|SUPERINTENDENTE|COLEGIADO|COMISSÃO DE VALORES)\b", line):
            return "\n".join(lines[index:])
    return page


def _justified_lines(words) -> set[str]:
    """Return the lines whose wide gaps only spread the words over the column.

    In a table some gaps are much wider than the others of the same line.
    """
    found = set()
    for line in word_lines(words):
        gaps = [after[0] - before[2] for before, after in zip(line, line[1:])]
        if len(gaps) > 5 and re.fullmatch(r"\d+\.", line[0][4]):
            gaps = gaps[1:]
        # A short line needs equal gaps, and no numbers that could be the values of a row.
        equal = len(gaps) == 3 and max(gaps) <= 1.05 * min(gaps) and not any(re.search(r"\d", word[4]) for word in line[1:])
        if equal or (len(gaps) >= 4 and max(gaps) <= 1.6 * statistics.median(gaps)):
            found.add("".join(word[4] for word in line))
    return found


def _crosses(line, left: float, right: float) -> bool:
    """Tell whether the words of a line run over a place, with no more than ordinary spaces in it."""
    size = line[0][3] - line[0][1]
    ends = [(before[2], after[0]) for before, after in zip(line, line[1:])]
    return line[0][0] < left and line[-1][2] > right and all(
        min(right, stop) - max(left, start) <= 0.8 * size for start, stop in ends)


def _neighbours(lines, number: int, reach: float) -> list:
    """Return the lines right above and right below, when they are near enough to be of the same block."""
    middle = lambda line: statistics.median((word[1] + word[3]) / 2 for word in line)
    size = max(word[3] - word[1] for word in lines[number])
    return [lines[other] for other in (number - 1, number + 1)
            if 0 <= other < len(lines) and abs(middle(lines[other]) - middle(lines[number])) < reach * size]


#: The label of an item: "(a)", "3.1.", "IN5", "AG24", "19D".
_LABEL_RE = re.compile(r"[“\"]?\(?(?:[A-Z]{0,3}\d+(?:\.\d+)*[A-Z]{0,2}|[a-z]|[ivxl]+)[.)]?|[•●▪–-]")


def _flowing_lines(words) -> set[str]:
    """Return the lines whose wide gaps are inside a paragraph.

    Either the lines beside them run across the same place, or a long line fills the
    column with one gap that no line beside it repeats. Between two columns the gap would go on.
    """
    lines, found = word_lines(words), set()
    ends = [line[-1][2] for line in lines]
    for number, line in enumerate(lines):
        size = max(word[3] - word[1] for word in line)
        gaps = [(index, before[2], after[0]) for index, (before, after) in enumerate(zip(line, line[1:]), 1) if after[0] - before[2] > 0.8 * size]
        # The space after the label of an item belongs to the item.
        long = len(re.findall(r"[^\W\d]{2,}", " ".join(word[4] for word in line))) >= 8
        if gaps and gaps[0][0] == 1 and _LABEL_RE.fullmatch(line[0][4]) and (long or line[0][4][-1] in ".)"):
            gaps.pop(0)
        if line[0][4] in ("Art.", "Art", "§") and long:
            gaps = [gap for gap in gaps if gap[0] > 3 or line[gap[0] - 1][4][-1].isalpha() and len(line[gap[0] - 1][4]) > 1]
        near = _neighbours(lines, number, 2.2)
        full = sum(abs(end - line[-1][2]) <= 3 for end in ends) > 1 and line[-1][2] >= max(ends) - 6
        wide = [gap for gap in gaps if gap[2] - gap[1] > 1.2 * size]
        for index, left, right in gaps:
            rest = " ".join(word[4] for word in line[index:])
            # A figure alone after the gap may be the value of a row.
            if not re.search(r"[^\W\d]{2,}|^[aeo]$", rest):
                break
            across = [_crosses(other, left, right) for other in near]
            # The last line of a paragraph may end before the gap, and the first may begin after it.
            short = [other[-1][2] < left or other[0][0] > right for other in near]
            if any(across) and all(one or two for one, two in zip(across, short)):
                continue
            repeated = any(min(right, after[0]) - max(left, before[2]) > 0.8 * size for other in _neighbours(lines, number, 4)
                           for before, after in zip(other, other[1:]))
            if repeated or not long or len(wide) > 1 or right - left > 3 * size or not (
                    full or index >= 8 and re.match(r"(?:de|d[ao]s?|e|em|n[ao]s?|com|para|por|que)\b", rest)):
                break
        else:
            found.add("".join(word[4] for word in line))
    return found


def _headings(words) -> set[str]:
    """Return the items whose only gap is between the label and a text without columns, beside running text."""
    lines, found = word_lines(words), set()

    def labelled(line) -> int:
        """Return how many words the label of a line has, when a gap divides it from the rest."""
        size = max(word[3] - word[1] for word in line)
        for count in (1, 2):
            if len(line) > count and all(re.search(r"\d", word[4]) and _LABEL_RE.fullmatch(word[4]) for word in line[:count]):
                if line[count][0] - line[count - 1][2] > 0.8 * size:
                    return count
        return 0

    for number, line in enumerate(lines):
        count = labelled(line)
        if not count:
            continue
        size, title = max(word[3] - word[1] for word in line), " ".join(word[4] for word in line[count:])
        gaps = [after[0] - before[2] for before, after in zip(line[count:], line[count + 1:])]
        near = _neighbours(lines, number, 5)
        # The row of a table would have a gap at the same place in the row beside it.
        rows = any(labelled(other) for other in near)
        beside = any(len(other) >= 8 for other in near) or len(re.findall(r"[^\W\d]{2,}", title)) >= 2
        # A number and a phrase say the same in one line as in two columns.
        rows = rows and (len(re.findall(r"[^\W\d]{2,}", title)) < 2 or bool(re.search(r"\d", title)))
        if near and beside and not rows and max(gaps, default=0) < 0.8 * size and "|" not in title and re.search(
                r"[^\W\d]{2,}", title) and not re.search(r"\d\)?$", title):
            found.add("".join(word[4] for word in line))
    return found


def _is_signature_seal(words, top: float, bottom: float) -> bool:
    """Recognize the seal and the code printed beside the text of an electronic signature."""
    beside = " ".join(word[4] for word in words if top - 3 <= (word[1] + word[3]) / 2 <= bottom + 3)
    return bottom - top < 90 and bool(re.search(r"assinado eletronicamente por|autenticidade do documento|código verificador", beside))


_MARKS_RE = re.compile(r"\s*(?:[ºª°oa]s?|\d{1,2})(?:\s+(?:[ºª°oa]s?|\d{1,2}))*\s*")


def _attach_marks(page: str, words) -> str:
    """Put the raised marks that the extraction left on a line of their own ("n" + "o") after the word they touch."""
    lines = page.split("\n")
    for index in range(len(lines) - 2, -1, -1):
        below = next((number for number in range(index + 1, len(lines)) if lines[number].strip()), None)
        if below is None or not _MARKS_RE.fullmatch(lines[index]):
            continue
        marks, text = lines[index].split(), "".join(lines[below].split())
        for line in word_lines(words):
            row = sorted(line)
            raised = [number for number, (before, mark) in enumerate(zip(row, row[1:]), 1)
                      if abs(mark[0] - before[2]) < 1.5 and mark[1] < before[1] < mark[3] < before[3]
                      and mark[3] - mark[1] < 0.8 * (before[3] - before[1])]
            # Some marks of the line may already be in their place.
            taken = [chosen for chosen in itertools.combinations(raised, len(marks)) if [row[number][4] for number in chosen] == marks
                     and "".join(word[4] for number, word in enumerate(row) if number not in chosen) == text]
            if len(taken) != 1:
                continue
            places = {len("".join(word[4] for number, word in enumerate(row[:mark]) if number not in taken[0])): row[mark][4] for mark in taken[0]}
            count, written = 0, []
            for character in lines[below]:
                written.append(character)
                if not character.isspace():
                    count += 1
                    written.append(places.pop(count, ""))
            lines[below] = "".join(written)
            # An empty line here would divide the paragraph.
            del lines[index]
            break
    return "\n".join(lines)


def _is_drawn_signature(words, top: float, bottom: float) -> bool:
    """Recognize the drawing of a signature by its place: after the closing words, over the name and the office.

    The name of the signer is text in the file, so the drawing adds no word.
    """
    lines = [(" ".join(word[4] for word in line), min(word[1] for word in line), max(word[3] for word in line))
             for line in map(sorted, word_lines(words))]
    for (closing, start, _), (name, _, _), (office, _, end) in zip(lines, lines[1:], lines[2:]):
        if _CLOSING_RE.fullmatch(closing) and _NAME_RE.fullmatch(name) and _OFFICE_RE.match(office):
            return bottom - top < 110 and start - 8 <= top and bottom <= end + 3
    return False


def _is_known_image(words, height: float, top: float, bottom: float) -> bool:
    """Accept only the images whose place shows that they carry no text of the act."""
    if bottom <= _LETTERHEAD_BOTTOM:
        return True
    top, bottom = top * height, bottom * height
    addresses = top >= _ADDRESSES_TOP * height and all(word[3] <= top + 3 for word in words)
    return addresses or _is_signature_seal(words, top, bottom) or _is_drawn_signature(words, top, bottom)


def _suspects(page: str, words=None, known=frozenset()) -> set[str]:
    """Return the lines with a column gap, without spaces; doubts are included."""
    lines = [line for line in page.split("\n")
             # "* * *" marks the end of a text.
             if "|" in line or not re.fullmatch(r"[\s*]+", line) and _COLUMN_GAP_RE.search(re.sub(r"(?:(?<=\.{5})\s+[”\"])?\s+(?:\(NR\)|[eE])$", "", _MARKER_GAP_RE.sub("", line, count=1).strip()))]
    suspects = {"".join(line.split()) for line in lines} - known
    # A table has more than one line. A single gap between long halves of a lone line is spacing.
    if len(suspects) == 1 and len(lines) == 1:
        halves = re.split(r"\s{3,}", lines[0].strip())
        counts = [len(re.findall(r"[^\W\d]{2,}", half)) for half in halves]
        if len(halves) == 2 and (min(counts) >= 4 or counts[0] >= 4 and re.search(r"[.;]$", halves[0]) and re.match(r"[A-ZÀ-Ú]", halves[1])):
            return set()
    if suspects and words and suspects <= (spread := _justified_lines(words) | _flowing_lines(words) | _headings(words)):
        return set()
    return suspects - spread if suspects and words else suspects


def _has_complex_table(pages: list[str], words=(), known=frozenset()) -> bool:
    """Suspect a table wherever a line has a column gap."""
    pages = [_without_summary(pages[0]), *pages[1:]] if pages else pages
    return any(_suspects(page, words[number] if number < len(words) else None, known) for number, page in enumerate(pages))


#: Stands for a rebuilt table while the text around it is formatted.
_PLACEHOLDER = "\x00{}\x00"


def _lift_tables(data: bytes, pages: list[str], words, drawn) -> tuple[list[str], list, list]:
    """Replace every table drawn in the file with a placeholder line."""
    if len(drawn) != len(pages) or len(words) != len(pages):
        raise PopplerError("the drawing and the text have different page counts")
    lifted, tables, texts = [], [], []
    for number, (page, lines) in enumerate(zip(pages, drawn), 1):
        found = find_tables(number, without_strikes(lines, words[number - 1]))
        if found:
            cells, parts, top = table_cells(found, words[number - 1]), [], 0
            for table, contents in zip(found, cells):
                parts.append(region_text(data, number, top, math.floor(extent(table)[1])))
                parts.append(_PLACEHOLDER.format(len(tables)))
                tables.append(table)
                texts.append(contents)
                top = math.ceil(extent(table)[3])
            parts.append(region_text(data, number, top, 10000))
            page = "\n".join(parts)
        lifted.append(page)
    return lifted, tables, texts


#: The placeholders of the blocks in fixed width come after those of the tables.
_COLUMNS = 1_000_000


def _lift_columns(pages: list[str], words, drawn, known, struck, blocks: list[str]) -> list[str]:
    """Replace the lines whose columns have no borders with placeholders."""
    lifted = list(pages)
    summary = _without_summary(pages[0])
    for number, page in enumerate(pages):
        suspects = _suspects(summary if not number else page, words[number], known)
        if suspects:
            lifted[number] = lift_columns(page, suspects, _suspects(page, None, known), words[number], drawn[number], struck[number],
                                          lambda index: _PLACEHOLDER.format(_COLUMNS + index), blocks)
    return lifted


def _join_split_tables(paragraphs: list[str], tables: list, texts: list) -> tuple[list[str], list, list]:
    """Join the parts of a table that only a page break separates."""
    kept, joined, contents, previous = [], [], [], None
    marks = {_PLACEHOLDER.format(index): index for index in range(len(tables))}
    for paragraph in paragraphs:
        index = marks.get(paragraph)
        if index is None:
            kept.append(paragraph)
        else:
            both = None
            if previous is not None and tables[index].cells[0][0][0] == previous + 1:
                both = join_pages(joined[-1], contents[-1], tables[index], texts[index])
            if both:
                joined[-1], contents[-1] = both
            else:
                kept.append(_PLACEHOLDER.format(len(joined)))
                joined.append(tables[index])
                contents.append(texts[index])
        previous = None if index is None else tables[index].cells[0][0][0]
    return kept, joined, contents


def _reader(data: bytes, page: int):
    """Return the function that reads a part of a word of one page."""
    return lambda word, left, right: box_text(data, page, left, word[1], right, word[3])


def _outside_tables(text: str) -> str:
    return "".join(re.sub(r"\x00\d+\x00", "", text).split())


def _paragraphs(pages: list[str], words, drawn, edits, struck) -> tuple[list[str], list[int] | None]:
    """Return the paragraphs of the file, with each footnote after the paragraph that ends its page.

    When that moves a note, also return the place in the file of each character outside tables.
    """
    split = [split_notes(page, words[number - 1], drawn[number - 1], [edit.text for edit in edits if edit.page == number])
             for number, page in enumerate(pages, 1)]
    bodies = [page for page, _ in split]
    notes = [[text for note in notes for text in reconstruct_pdf_paragraphs([note])] for _, notes in split]
    placed = place_notes(reconstruct_pdf_paragraphs(bodies), bodies, notes)
    if placed is None:
        if any(any(flags) for _, flags in struck):
            pages = ["\n\n".join([page, *texts]) for page, texts in split]
        return reconstruct_pdf_paragraphs(pages), None
    # Both the text and the notes keep their own order; only one moves past the other.
    origin, position = {False: [], True: []}, 0
    for body, texts in zip(bodies, notes):
        for note, size in ((False, len(_outside_tables(body))), (True, len(_outside_tables("".join(texts))))):
            origin[note] += range(position, position + size)
            position += size
    streams, order = {note: iter(places) for note, places in origin.items()}, []
    for text, note in placed:
        order += itertools.islice(streams[note], len(_outside_tables(text)))
    return [text for text, _ in placed], order


def _body_strikes(pages: list[str], struck) -> tuple[str, list[bool]]:
    """Return the characters of the text outside tables, in order, and whether each one is struck."""
    body, marks = "", []
    for page, (characters, flags) in zip(pages, struck):
        position = 0
        for part in re.split(r"\x00\d+\x00", page):
            part = "".join(part.split())
            if any(flags):
                position = characters.find(part, position)
                if position < 0:
                    raise UnclearStrike("the two extractions read the page in different orders")
                marks += flags[position:position + len(part)]
                position += len(part)
            else:
                marks += [False] * len(part)
            body += part
    return body, marks


def _strike_blocks(markdown: str, strikes: tuple[str, list[bool]]) -> str:
    """Mark the struck text between the placeholders of the tables."""
    text, flags = strikes
    parts = re.split(r"(\x00\d+\x00)", markdown)
    position = 0
    for index, part in enumerate(parts):
        if index % 2 == 0:
            size = len("".join(re.sub(r"(?m)^#+ |\*\*|\\(?=.)", lambda match: "", re.sub(r"\\(.)", "x", part)).split()))
            parts[index] = mark_struck(part, text[position:position + size], flags[position:position + size])
            position += size
    if position != len(text):
        raise UnclearStrike("the struck words do not match the formatted text")
    return "".join(parts)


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
        if not pages or any(not page.strip() for page in strip_page_furniture(pages)[0]):
            return Conversion(source_text="", markdown="", pending_reason="ocr-pendente")
        images = image_boxes(pdf_bytes)
        words = word_boxes(pdf_bytes)
        drawn = rulings(pdf_bytes)
        lifted, tables, texts = _lift_tables(pdf_bytes, pages, words, drawn)
        struck = [struck_characters(*page, _reader(pdf_bytes, number))
                  for number, page in enumerate(zip(words, drawn), 1)]
    except UnreadableTable as exc:
        return Conversion(source_text="", markdown="", warnings=(str(exc),), pending_reason="tabela-nao-reproduzida")
    except UnclearStrike as exc:
        return Conversion(source_text="", markdown="", warnings=(str(exc),), pending_reason="tachado-ambiguo")
    except PopplerError as exc:
        return Conversion(source_text="", markdown="", warnings=(str(exc),), pending_reason="pdf-conversor-falha")

    raw_text = "\n\n".join(collapse_whitespace(page) for page in pages)
    cleaned, edits = strip_page_furniture([_attach_marks(*page) for page in zip(lifted, words)])
    cleaned[-1] = split_signers(cleaned[-1], words[-1], [edit.text for edit in edits if edit.page == len(pages)])
    cleaned, entries = _separate_entries(cleaned, page_texts(pdf_bytes, "raw"))
    reason = None
    heights = page_heights(pdf_bytes)
    if not all(_is_known_image(words[page - 1], heights[page - 1], top, bottom) for page, top, bottom in images):
        reason = "imagem-nao-verificada"
    if reason:
        return Conversion(source_text=raw_text, markdown="", pending_reason=reason, edits=edits)

    blocks: list[str] = []
    try:
        cleaned = _lift_columns(cleaned, words, drawn, entries, struck, blocks)
        paragraphs, order = _paragraphs(cleaned, words, drawn, edits, struck)
        paragraphs, tables, texts = _join_split_tables(paragraphs, tables, texts)
    except UnreadableTable as exc:
        return Conversion(source_text=raw_text, markdown="", warnings=(str(exc),),
                          pending_reason="tabela-nao-reproduzida", edits=edits)
    source_text, markdown, strikes = "\n\n".join(paragraphs), format_pdf_blocks(paragraphs), None
    if any(any(flags) for _, flags in struck):
        try:
            text, flags = _body_strikes(cleaned, struck)
            if order is not None:
                text, flags = "".join(text[place] for place in order), [flags[place] for place in order]
            markdown = _strike_blocks(markdown, (text, flags))
            strikes = [[struck_characters([word], drawn[box[0] - 1], _reader(pdf_bytes, box[0])) for box in cell for word in cell_words((box,), words)]
                       for table in tables for cell in table.cells]
            strikes = [("".join(text for text, _ in parts), [flag for _, flags in parts for flag in flags]) for parts in strikes]
        except UnclearStrike as exc:
            return Conversion(source_text=raw_text, markdown="", warnings=(str(exc),), pending_reason="tachado-ambiguo", edits=edits)
    for index, (table, cells) in enumerate(zip(tables, texts)):
        mark = _PLACEHOLDER.format(index)
        source_text = source_text.replace(mark, table_text(table, cells))
        marks = strikes and [strikes.pop(0) for _ in table.cells]
        try:
            markdown = markdown.replace(mark, render_table(table, cells, marks))
        except UnclearStrike as exc:
            return Conversion(source_text=raw_text, markdown="", warnings=(str(exc),), pending_reason="tachado-ambiguo", edits=edits)
    for index, block in enumerate(blocks):
        mark = _PLACEHOLDER.format(_COLUMNS + index)
        source_text, markdown = source_text.replace(mark, block), markdown.replace(mark, render_columns(block))
    return Conversion(source_text=source_text, markdown=markdown, edits=edits, tables=tuple(tables))
