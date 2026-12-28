"""Review a PDF conversion against the file itself.

This gate extracts the text again and never imports the converter or the
normalizer: a rule shared with them would approve its own mistakes.
"""

from __future__ import annotations

import collections
import math
import re
import statistics
import unicodedata

from cvm_archive.gates.fidelity import _markdown_parts, _read_html, _tokens
from cvm_archive.gates.pdf_columns import columns_match
from cvm_archive.models import Conversion
from cvm_archive.poppler import box_text, page_texts, region_text, rulings, word_boxes

__all__ = ["check_pdf"]

_LETTERHEAD = (
    r"comis ?s ?[ãa]o de valores mobili[áa]rios(?: - cvm)?",
    r"minist[ée]rio da economia - me",
    r"\(21\) ?3554-8245 - www\.cvm\.gov\.br",
    r"rua sete de setembro, 111\b.*",
    r"rua cincinato braga, 340\b.*",
    r"rua teixeira da silva, (?:nº )?217\b.*",
    r"scn q\. ?02\b.*",
    r"superintend[êe]ncia de registro de valores mobili[áa]rios",
    r"(?:(?:\(61\) ?)?3327-)?2030/2031",
    r"(?:\(21\) ?)?3554-8686",
    r"(?:(?:\(11\) ?)?2146-)?2000",
    r"901 – brasil",
    r"tel(?:\.|efone): ?\(21\) ?3554[-‐]\d{4} [-‐] www\.cvm\.gov\.br",
    r"(?:https?://)?www\.(?:cvm\.gov\.br|gov\.br/cvm)/?",
)
_ACT_TITLE = re.compile(r"(?:(?:RESOLUÇÃO|INSTRU[ÇC]ÃO|DELIBERAÇÃO|PARECER DE ORIENTAÇÃO)\s*CVM|(?:PARECER DE ORIENTAÇÃO|INSTRUÇÃO|DELIBERAÇÃO) Nº|OF[ÍI]CIO[\s/\u00ad-]*CIRCULAR"
                        r"|NOTA EXPLICATIVA(?: (?:À|A|DA|DE) (?:RESOLUÇÃO|INSTRU[ÇC]ÃO|DELIBERAÇÃO))? CVM"
                        r"|(?:DECIS[ÃA]O|RESOLUÇÃO|COMUNICADO)(?:[ -]| - )CONJUNT[AO]|PORTARIA[ /]CVM/[A-Z]+|EDITAL DE (?:CONSULTA|AUDIÊNCIA) PÚBLICA|MANUAL DE|GUIA|FUNDO 157)\b", re.I)
_ANNEX_TITLE = re.compile(r"ANEXO\s+(?:NORMATIVO\s+)?[“\"]?(?:[A-Z]|[IVXLCDM]+|\d+)[”\"]?(?:$|\s+(?:[–—-]\s+)?[ÀA-Z][^a-z]*$)")
_EDGE = 3
#: Superscripts extracted as a line of their own lost their place in the text.
_DETACHED = re.compile(r"(?:[ºª°oa]s?|\d{1,3})(?:\s+(?:[ºª°oa]s?|\d{1,3}))*")


def _characters(text: str) -> collections.Counter:
    return collections.Counter("".join(unicodedata.normalize("NFC", text).split()))


def _compact(text: str) -> str:
    return "".join(text.split())


def _title_parts(text: str) -> list[str]:
    """Return the words of a title; the pages of one file write "Nº 8" and "No 08", or "12DE"."""
    # A call for comments may leave out its unit and the century of its year below the first page.
    call = re.fullmatch(r"(EDITAL DE (?:AUDIÊNCIA|CONSULTA) PÚBLICA) (?:[A-Z]{2,4} )?(?:N\D{0,3})?(\d+)\s*/\s*(?:20)?(\d\d)\.?(?: (\d{1,3}))?", text, re.I)
    text = " ".join(filter(None, call.groups())) if call else text
    # "D E 2 2" is a title in spaced letters; elsewhere only the space between two words may be missing.
    text = _compact(text) if re.fullmatch(r"(?:\S{1,2} )+\S{1,2}", text) else text
    text = re.sub(r"(?:\b|(?<=cvm))n[oº°]?[.\s]*(?=\d)", " ", text.lower())
    text = re.sub(r"(?<=[^\W\d])\W+(?=[^\W\d])", "", text)
    # Some guidance opinions and deliberations add "CVM" on some pages of the same file.
    text = re.sub(r"^(parecerdeorientação|deliberação)cvm", r"\1", text)
    return [part.lstrip("0") for part in re.findall(r"\d+|[^\W\d]+", text)]


def _justified(kind: str, text: str, page: int, total: int, title: str, leading: bool, kept: set[str] = frozenset(), repeated: set[str] = frozenset()) -> bool:
    if kind == "draft-title":
        # The draft of an act, inside a call for comments, has blanks for its number; the first title stays.
        return leading and title.upper().startswith("EDITAL ") and text in kept and bool(
            re.fullmatch(r"(?:RESOLUÇÃO|INSTRUÇÃO|DELIBERAÇÃO) CVM Nº (?:\[[^\]\d]*\],? DE ){2}\[[^\]\d]*\] DE (?:\d{4}|\d{0,3}\[[^\]\d]*\])", text))
    if kind == "letterhead":
        return leading and any(re.fullmatch(pattern, text, re.I) for pattern in _LETTERHEAD)
    if kind == "stray-letter":
        return leading and text == "v"
    if kind == "running-title":
        # The first page of a consolidated act adds the amending acts after the date.
        dated = re.match(r".*?\bDE\s+\d{4}(?=\W+COM\b)", title, re.I)
        same = _title_parts(dated[0] if dated else title)
        if leading and page > 1 and _ACT_TITLE.match(title) and text in repeated:
            # The file was typed over another one: the same title on every page, with one other number.
            other = _title_parts(text)
            if len(other) == len(same) and [one.isdecimal() and two.isdecimal() for one, two in zip(other, same) if one != two] == [True] and (
                    total > 2 or other[1] == same[1]):
                return True
        letter = re.fullmatch(r"(OF[ÍI]CIO-CIRCULAR/\S.*?/\d{4})(?:, de [\d/]{10})? – (?:fls\.|página) (\d+)(?:/(\d+))?\.?", text, re.I)
        if letter:
            return leading and page > 1 and int(letter[2]) == page and letter[3] in (None, str(total)) and _title_parts(letter[1]) == same
        return leading and page > 1 and bool(_ACT_TITLE.match(title)) and _title_parts(text) in (same, [*same, str(page)])
    if kind == "system-footer":
        if re.fullmatch(r"https://sei\.cvm\.gov\.br/sei/controlador\.php\S+\.\.\. \d\d/\d\d/\d{4}", text):
            return not leading
        stamp = re.fullmatch(r"(?:\D+\d+|Ofício-\w+ \d+ .+) \(\d+\) SEI [\d./-]+ / pg\. (\d+)|(?:https://)?sei\.cvm\.gov\.br/controlador\.php\S+ (\d+/\d+)"
                             r"|https://\w+\.cvm\.gov\.br/sei/controlador\.php\S+ (\d+(?:/\d+)?)", text)
        printed = re.fullmatch(r"(\d+) (?:of|de) (\d+) \d\d?/\d\d?/\d{4},? \d\d:\d\d", text)
        if printed:
            return not leading and printed.groups() == (str(page), str(total))
        return not leading and stamp is not None and (stamp[1] or stamp[2] or stamp[3]) in (str(page), f"{page}/{total}")
    if kind == "address-footer":
        return not leading and bool(re.fullmatch(
            r"(?:Sede: |(?:Superintendência )?Regional d[ea] (?:São Paulo|Brasília): )?(?:Rua Sete de Setembro, 111|Rua Cincinato Braga, 340|SCN Q)\b.* CEP: ?\d.* Tel\.: ?\(\d.*", text, re.I))
    if kind == "system-header":
        plain = text.replace("\u00ad", "-").replace(":: ", "").replace(" ::", "").replace("SEI / CVM", "SEI/CVM")
        counted = re.fullmatch(r"SEI/CVM - \d+ - Ofício-Circular Página (\d+) de (\d+)", plain)
        if counted:
            return leading and counted.groups() == (str(page), str(total))
        return leading and bool(re.fullmatch(
            r"\d\d/\d\d/(\d\d){1,2}(,? \d\d:\d\d)? SEI/CVM - \d+ - Ofício[^\d]*|SEI/CVM - \d+ - Ofício-Circular https://(?:super|sei)\.cvm\.gov\.br/\S+", plain))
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
    title, kept = "", set()
    tops = [{line for line in lines[:8] if _ACT_TITLE.match(line)} for lines in pages[1:]]
    repeated = set.intersection(*tops) if tops else set()
    for number, lines in enumerate(remaining, 1):
        for edit in by_page[number]:
            leading = edit.kind not in ("page-number", "system-footer", "address-footer") or edit.text == (lines[0] if lines else None)
            position = 0 if leading else -1
            if edit.kind == "stray-letter" and not _ACT_TITLE.match("".join(lines[1:2])):
                return None
            if (not lines or lines[position] != edit.text
                    or not _justified(edit.kind, edit.text, number, len(pages), title, leading, kept, repeated)):
                return None
            del lines[position]
        if number == 1 and lines:
            title = _opening_title(lines)
        kept.update(lines[:1])
    return remaining


def _opening_title(lines: list[str]) -> str:
    """Return the act title that opens the file, below the banner of the older consolidated acts."""
    if lines[0].startswith(("TEXTO INTEGRAL DA ", "TEXTO INTEGRAL DO ")):
        # Some have only the banner, which contains the title.
        cut = lines[0].endswith(" DE") and len(lines) > 1 and re.match(r"\d{4}\b", lines[1])
        return next((line for line in lines[1:8] if _ACT_TITLE.match(line)), lines[0][len("TEXTO INTEGRAL DA "):] + (" " + lines[1] if cut else ""))
    return lines[0]


def _without(found: list[str], text: str) -> list[str] | None:
    """Take a text off the lines, where it may be split into consecutive ones; ``None`` if it is not there."""
    for start in range(len(found)):
        for end in range(start + 1, min(len(found), start + 4) + 1):
            if "".join(found[start:end]) == text:
                return found[:start] + found[end:]
    return None


def _same_order(remaining: list[list[str]], raw: list[str], conversion: Conversion, words, printed=()) -> bool:
    """Compare the reading order of both extractions, page by page.

    ``printed`` has the lines before the numbers of an index were moved to the end of their titles.
    """
    if len(remaining) != len(raw):
        return False
    for number, (lines, page) in enumerate(zip(remaining, raw), 1):
        found = [_compact(line) for line in page.split("\n") if line.strip()]
        for edit in conversion.edits:
            if edit.page != number:
                continue
            whole = _compact(edit.text)
            # The two extractions may split "title  2" into two lines or not.
            counted = re.fullmatch(r"(::SEI/CVM.+::)(P[áa]gina\d+de\d+)", whole)
            parts = [whole] if _without(found, whole) is not None else list(counted.groups()) if counted else [whole.removesuffix(str(number)), str(number)]
            for part in parts:
                found = _without(found, part)
                if found is None:
                    return False
        if "".join(found) != _compact("".join(lines)) and not (
                len(words) == len(raw) and (_top_down(lines, "".join(found), words[number - 1])
                                            or len(printed) == len(raw) and _is_index_page(printed[number - 1], words[number - 1], [
                                                edit.text for edit in conversion.edits if edit.page == number]))):
            return False
    return True


_INDEX_NUMBER = re.compile(r"Ite(?:m|ns)|\d+ ?[A-Z]*(?: ?[-–]{1,2} ?\d+ ?[A-Z]*)*")


def _is_index_page(lines: list[str], words, edits: list[str]) -> bool:
    """Prove by position that each line of a page with an index is a whole row, from top to bottom.

    A row is a run of close words, which only the item number at the right may leave. So no column is mixed with another.
    """
    rows: list[list] = []
    for word in sorted(words, key=lambda word: (word[1] + word[3]) / 2):
        middle = (word[1] + word[3]) / 2
        if rows and abs(middle - (rows[-1][-1][1] + rows[-1][-1][3]) / 2) < 3:
            rows[-1].append(word)
        else:
            rows.append([word])
    texts, left, numbered = [], [_compact(text) for text in edits], 0
    for row in map(sorted, rows):
        text = _compact("".join(word[4] for word in row))
        if text in left:
            left.remove(text)
            continue
        texts.append(text)
        for index, (word, after) in enumerate(zip(row, row[1:]), 1):
            if after[0] - word[2] > 2 * (word[3] - word[1]):
                if not _INDEX_NUMBER.fullmatch(" ".join(other[4] for other in row[index:])):
                    return False
                numbered += 1
                break
    return numbered > 2 and texts == [_compact(line) for line in lines]


def _top_down(lines: list[str], raw: str, words) -> bool:
    """Accept the lines of a page from top to bottom when the file only stores a header or a footer out of its place.

    Each line must be whole in the other extraction, in at most three runs, and the
    lines where a run ends may not be side by side: columns fail both conditions.
    """
    texts, rest = [_compact(line) for line in lines], _compact(raw)
    free, ends, runs = set(range(len(texts))), set(), 0
    while rest:
        best: list[int] = []
        for start in sorted(free):
            run, position = [], 0
            for index in range(start, len(texts)):
                if index not in free or not rest.startswith(texts[index], position):
                    break
                run.append(index)
                position += len(texts[index])
            best = max(best, run, key=len)
        runs += 1
        if not best or runs > 3:
            return False
        rest = rest[sum(len(texts[index]) for index in best):]
        free.difference_update(best)
        ends.update((best[0] - 1, best[-1]))
    if free:
        return False
    rows: list[list] = []
    for word in sorted(words, key=lambda word: word[3]):
        if rows and abs(word[3] - rows[-1][-1][3]) < 4:
            rows[-1].append(word)
        else:
            rows.append([word])
    heights: dict[str, list] = collections.defaultdict(list)
    for row in rows:
        heights[_compact("".join(word[4] for word in sorted(row)))].append((min(word[1] for word in row), max(word[3] for word in row)))
    for index in ends:
        if 0 <= index < len(texts) - 1:
            above, below = heights[texts[index]], heights[texts[index + 1]]
            if len(above) != 1 or len(below) != 1 or below[0][0] < above[0][1] - 2:
                return False
    return True


def _signer_columns(lines: list[str], words, edits) -> list[str]:
    """Read two signatures at the end of the file one after the other, if a clear space divides them.

    ``lines`` come back unchanged when the position of the words does not prove it.
    """
    taken = {edit.text for edit in edits}
    rows: list[list] = []
    for word in sorted(words, key=lambda word: word[3]):
        if rows and abs(word[3] - rows[-1][-1][3]) < 4:
            rows[-1].append(word)
        else:
            rows.append([word])
    rows = [sorted(row) for row in rows]
    while rows and " ".join(word[4] for word in rows[-1]) in taken:
        rows.pop()
    # A note of publication may come below both signatures, over their whole width.
    if rows and lines and re.match(r"\(? ?Publicad[ao] no D\.? ?O\.? ?U", lines[-1], re.I) and len(lines[-1]) < 75 and _compact(lines[-1]) == "".join(word[4] for word in rows[-1]):
        words = [word for row in rows[:-1] for word in row]
        above = _signer_columns(lines[:-1], words, ())
        return lines if above == lines[:-1] else [*above, lines[-1]]
    office = re.compile(r"\b(?:presidente|diretora?|ministr[oa]|(?:sub)?secret[áa]ri[oa]|superintendente|gerente)\b", re.I)
    for start in range(max(0, len(rows) - 6), len(rows) - 1):
        block = rows[start:]
        spans = sorted((word[0], word[2]) for row in block for word in row)
        reach, widest, left = spans[0][1], 0, 0
        for begin, end in spans[1:]:
            if begin - reach > widest:
                widest, left = begin - reach, begin
            reach = max(reach, end)
        if widest < 9 or not block[0][0][0] < left <= block[0][-1][0]:
            continue
        sides = [[[word[4] for word in row if (word[0] >= left) is side] for row in block] for side in (False, True)]
        kept, ending = lines[:-len(block)], lines[-len(block):]
        tail, texts = _compact("".join(ending)), ["", ""]
        if len(lines) < len(block) or any(_compact(line) != "".join(first + second) for line, first, second in zip(ending, *sides)):
            continue
        for line, first in zip(ending, sides[0]):
            # The space after the last letter of the first column; the words of the line keep their spaces.
            cut = next((end for end in range(len(line) + 1) if len(_compact(line[:end])) == len("".join(first))), 0)
            texts = [f"{texts[0]} {line[:cut]}".strip(), f"{texts[1]} {line[cut:].strip()}".strip()]
        if (all(sum(map(bool, side)) > 1 and office.search(text) for side, text in zip(sides, texts))
                and not re.search(r"\d", re.sub(r"(?<=Empresas)\d(?!\d)", "", tail)) and _characters(tail) == _characters("".join(texts))):
            return [*kept, *texts]
    return lines


def _attach_marks(lines: list[str], raw: str) -> list[str]:
    """Join the raised marks alone in a line to the next one, at the only places that the other extraction allows."""
    raw, joined = _compact(raw), list(lines)
    for index in range(len(lines) - 2, -1, -1):
        mark, below = joined[index], joined[index + 1]
        if isinstance(mark, _Table) or isinstance(below, _Table) or not _DETACHED.fullmatch(mark) or len(mark.split()) > 3:
            continue
        found = [below]
        for text in reversed(mark.split()):
            # From the last mark to the first, each one goes after a short word and before the marks already placed.
            found = [line[:place.end()] + "\0" + text + line[place.end():] for line in found
                     for place in re.finditer(r"(?<!\w)\w{1,3}(?=\W|$)", line.split("\0")[0])]
        found = [line for line in (line.replace("\0", "") for line in found) if _compact(line) in raw]
        if len(found) == 1 and _compact(below) not in raw:
            joined[index:index + 2] = found
    return joined


def _join_index_entries(lines: list[str], raw: str) -> list[str]:
    """Put the item number of an index entry after the whole title, when only the other extraction shows it there."""
    raw, joined = _compact(raw), list(lines)
    for index, line in enumerate(lines):
        found = None if isinstance(line, _Table) else re.fullmatch(r"((?:.*[^\W\d].*? )?)(?<![-–] )([A-Z]{0,3}\d+(?:\.\d+)*[A-Z]*(?: ?[-–]{1,2} ?[A-Z]{0,3}\d+(?:\.\d+)*[A-Z]*)*)", line)
        for size in range(1, 5):
            rest = lines[index + 1:index + 1 + size]
            if not found or len(rest) < size or isinstance(rest[-1], _Table) or not re.match(r"[\w(]", rest[-1]):
                break
            title = _compact(found[1] + "".join(rest))
            # A number alone in its line needs the title above it as well; the first of the page is the page number.
            if not found[1] and not index:
                break
            title = title if found[1] else _compact(lines[index - 1]) + title
            if _compact(line + rest[0]) not in raw and title + _compact(found[2]) in raw:
                joined[index:index + 1 + size] = [found[1].strip(), *rest[:-1], f"{rest[-1]} {found[2]}"]
                break
    return [line for line in joined if line]


def _is_whole_line(text: str, words) -> bool:
    """Tell whether a short number fills a line of the text, at the usual size, and is not a raised mark."""
    size = statistics.median(word[3] - word[1] for word in words) if words else 0
    alone = [word for word in words if word[4] == text and word[3] - word[1] > 0.9 * size and not any(
        other is not word and min(other[3], word[3]) - max(other[1], word[1]) > 0.3 * size for other in words)]
    return len(alone) == 1


def _same_order_above_signers(rows, remaining, raw: list[str], conversion: Conversion, words) -> bool:
    """Compare the order above two signatures whose columns were proved; the file may store their parts in any order."""
    if len(rows) != len(raw) or not rows or rows[-1] == remaining[-1]:
        return False
    start = next((index for index, pair in enumerate(zip(rows[-1], remaining[-1])) if pair[0] != pair[1]), 0)
    found = [_compact(line) for line in raw[-1].split("\n") if line.strip()]
    for edit in conversion.edits:
        if edit.page == len(raw):
            found = _without(found, _compact(edit.text)) or []
    text = "".join(found)
    return (text.startswith(_compact("".join(rows[-1][:start]))) and _characters(text) == _characters("".join(rows[-1]))
            and _same_order(rows[:-1], raw[:-1], conversion, words[:-1]))


def _repeated_edges(pages: list[list[str]]) -> bool:
    """Find an unreported header or footer: the same edge line on most pages."""
    counts = collections.Counter()
    for lines in pages:
        # The same person may sign the call and the draft inside it.
        lines = [line for line, below in zip(lines, [*lines[1:], ""]) if not (below == "Presidente" and line.isupper())]
        # A header or footer keeps its side, and the dots of an omitted text are neither.
        edges = {(side, re.sub(r"\d+", "#", line)) for side, zone in enumerate((lines[:_EDGE], lines[-_EDGE:])) for line in zone if "....." not in line}
        # An act with several signatures repeats these words above each name.
        counts.update(edge for edge in edges if re.search(r"\w", edge[1]) and edge[1] not in ("Original assinado por", "Assinado digitalmente por", "Presidente"))
    return any(count > 1 and count > len(pages) / 2 for count in counts.values())


def _called(number: str, words, bottom: float) -> bool:
    """Tell whether a raised number follows a word above the notes, or is the end of it."""
    return any(word[3] < bottom and re.fullmatch(rf"[^\W\d_]{{4,}}{number}", word[4]) for word in words) or any(word[4] == number and word[3] < bottom and any(
        (0 <= word[0] - other[2] + 1 < 9 or 0 <= other[0] - word[2] + 1 < 6) and other[1] < word[3] <= other[3] and word[3] - word[1] < 0.8 * (other[3] - other[1])
        for other in words) for word in words)


def _join_notes(data: bytes, pages: list[list[str]]) -> tuple[list[list[str]], list[int | None]]:
    """Put each footnote mark, alone in its line, next to its text; also return where the notes of each page start.

    The file must show the proof: a two-inch line above, small consecutive marks at the left and their calls in the text.
    """
    joined, starts, last = [], [], None
    for lines, words, rules in zip(pages, word_boxes(data), rulings(data)):
        result, start = lines, None
        tops = [rule[3] for rule in rules if 140 <= rule[2] - rule[0] <= 148 and rule[3] - rule[1] <= 2.5]
        numbers = []
        for word in sorted(words, key=lambda word: word[1]):
            if not tops or word[1] < max(tops) - 1 or not word[4].isdecimal():
                continue
            row = sorted((other for other in words if min(other[3], word[3]) - max(other[1], word[1]) > 0.4 * (word[3] - word[1])), key=lambda other: other[0])
            if len(row) == 1:
                # An address that does not fit beside the mark goes to the next line.
                row += sorted((other for other in words if 0 <= other[1] - word[1] < 18 and other is not word and abs(other[0] - word[0]) < 3
                               and re.match(r"https?:", other[4])), key=lambda other: other[1])[:1]
            if row[0] == word and len(row) > 1 and row[1][0] - word[2] < 14 and (
                    word[3] - word[1]) / (row[1][3] - row[1][1]) < 0.85:
                numbers.append(word[4])
        if numbers and [int(number) for number in numbers] == list(range(int(numbers[0]), int(numbers[0]) + len(numbers))):
            for index in range(len(lines) - 1, -1, -1):
                if re.match(rf"{numbers[0]}(?:$| |https?:)", lines[index]):
                    start = index
                    break
        if start is not None:
            above = " ".join(lines[:start])
            pending, result = list(numbers), lines[:start]
            for line in lines[start:]:
                if pending and re.match(rf"{pending[0]}(?:$| |https?:)", line):
                    result.append(line)
                    pending.pop(0)
                elif result[-1] in numbers and not isinstance(line, _Table):
                    result[-1] += " " + line
                else:
                    result.append(line)
            # A note that goes on with the numbers of the page before may have its call in a figure or out of its place.
            called = all(re.search(rf"[^\W\d_][^\w\s]*{number}(?!\d)", above) or _called(number, words, max(tops))
                         or int(number) - 1 == (int(numbers[index - 1]) if index else last) for index, number in enumerate(numbers))
            if pending or not called:
                result, start = lines, None
        if start is not None and last is not None:
            # Above the first number, but below the line, the last note of a page before goes on.
            drawn = _characters("".join(word[4] for word in words if word[1] > max(tops) - 1))
            while start and not isinstance(lines[start - 1], _Table) and not _characters("".join(lines[start - 1:])) - drawn:
                start -= 1
        joined.append(result)
        starts.append(start)
        last = int(numbers[-1]) if start is not None else last
    return joined, starts


def _place_notes(pages: list[list[str]], starts: list[int | None], plain: str) -> tuple[list[list[str]], list[tuple[int, int, int]]]:
    """Move the notes that cut a sentence at a page break to where the published paragraph ends.

    Also return each move: the page, its first line of notes and how many lines of the next page come before them.
    """
    paragraphs = [_compact(line) for line in plain.splitlines() if line.strip()]
    placed, moves = [list(lines) for lines in pages], []
    # From the last page to the first, so that moving lines does not change the positions still to use.
    for number, start in reversed(list(enumerate(starts[:-1]))):
        if not start or isinstance(pages[number][start - 1], _Table):
            continue
        note = _compact(pages[number][start])
        found = [index for index, paragraph in enumerate(paragraphs) if paragraph.startswith(note)]
        following = pages[number + 1][:starts[number + 1]]
        if len(found) != 1 or not found[0]:
            continue
        whole = _compact(pages[number][start - 1])
        for size, line in enumerate(following, 1):
            whole += _compact(line)
            if isinstance(line, _Table):
                break
            if paragraphs[found[0] - 1].endswith(whole):
                placed[number + 1][size:size] = pages[number][start:]
                del placed[number][start:]
                moves.append((number, start, size))
                break
    return placed, moves


def _notes_apart(pages: list[list[str]], starts: list[int | None], plain: str) -> bool:
    """Require a paragraph of its own for each note proved by position."""
    paragraphs = [_compact(line) for line in plain.splitlines()]
    for lines, start in zip(pages, starts):
        if start is None:
            continue
        number = next(int(found[0]) for found in (re.match(r"\d+(?= |https?:)", line) for line in lines[start:]) if found)
        for line in lines[start:]:
            if re.match(rf"{number}(?: |https?:)", line):
                if not any(paragraph.startswith(_compact(line)) for paragraph in paragraphs):
                    return False
                number += 1
    return True


def _note_inside_sentence(pages: list[list[str]], notes: set[str] = frozenset()) -> bool:
    """Find a footnote placed between the two halves of a sentence that crosses a page break.

    ``notes`` has the lines of the notes already proved by position: one of them, not a sentence, comes before the next note.
    """
    for number, lines in enumerate(pages):
        text = [line for line in lines if not isinstance(line, _Table)]
        following = pages[number + 1] if number + 1 < len(pages) else []
        for before, line in zip(text, text[1:]):
            note = re.match(r"(\d{1,2})\s+[A-ZÀ-Ú]", line)
            # A list item or a new device after the notes shows that the sentence before them had ended.
            item = re.match(r"\(?[a-z]+\)\s|\d+(?:\.\d+)*\.\s|Art\. \d|§ \d|[IVXLC]+ [–-] |ANEXO ", following[0]) if following else None
            # The mark of a note touches the word it follows.
            if note and not item and before not in notes and not re.search(r"(?:[.:;][”\"]?|\(NR\)|^Atenciosamente,)\d*$", before) and re.search(
                    rf"[^\W\d][.,;:)”]*{note[1]}(?!\d)", " ".join(text)):
                return True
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


def _is_drawn(box, lines, outline) -> bool:
    """Require the borders of a cell and no other border across it; one side may be open if it is on the outline of the table."""
    _, left, top, right, bottom = box
    lacking = [side for side, wall in enumerate((_has_wall(lines, 1, left, top, bottom), _has_wall(lines, 0, top, left, right),
                                                 _has_wall(lines, 1, right, top, bottom), _has_wall(lines, 0, bottom, left, right))) if not wall]
    if len(lacking) > 1 or lacking and abs(box[lacking[0] + 1] - outline[lacking[0]]) > 3:
        return False
    inner_x = {(line[0] + line[2]) / 2 for line in lines if left + 4 < (line[0] + line[2]) / 2 < right - 4}
    inner_y = {(line[1] + line[3]) / 2 for line in lines if top + 4 < (line[1] + line[3]) / 2 < bottom - 4}
    return not (any(_has_wall(lines, 1, x, top, bottom) for x in inner_x)
                or any(_has_wall(lines, 0, y, left, right) for y in inner_y))


def _outlines(cells) -> dict[int, tuple[float, float, float, float]]:
    """Return the outer limits of a table on each page."""
    boxes = collections.defaultdict(list)
    for cell in cells:
        for box in cell:
            boxes[box[0]].append(box[1:])
    return {page: (min(box[0] for box in found), min(box[1] for box in found), max(box[2] for box in found), max(box[3] for box in found))
            for page, found in boxes.items()}


def _corners_are_blank(cells, drawn, words) -> bool:
    """Accept a cell without its borders only in a corner of the table, without a word and beside a complete grid."""
    outlines = _outlines(cells)
    lacking = {index for index, cell in enumerate(cells) if any(
        not 1 <= box[0] <= min(len(drawn), len(words)) or not _is_drawn(box, drawn[box[0] - 1], outlines[box[0]]) for box in cell)}
    if not lacking:
        return True
    rows = collections.defaultdict(list)
    for index, cell in enumerate(cells):
        rows[cell[0][0], cell[0][2]].append(index)
    ordered = [[index in lacking for index in sorted(rows[top], key=lambda index: cells[index][0][1])] for top in sorted(rows)]
    whole = [len(row) for row in ordered if not any(row)]
    if not whole or not (max(whole) >= 3 or sum(count >= 2 for count in whole) >= 2):
        return False
    for row in ordered:
        # From one end or from both, never in the middle.
        middle = "".join("-" if blank else "x" for blank in row).strip("-")
        if "-" in middle or not middle:
            return False
    whole_rows = [number for number, row in enumerate(ordered) if not any(row)]
    if any(any(row) for row in ordered[whole_rows[0]:whole_rows[-1] + 1]):
        return False
    return not any(left <= (word[0] + word[2]) / 2 <= right and top <= (word[1] + word[3]) / 2 <= bottom
                   for index in lacking for page, left, top, right, bottom in cells[index] for word in words[page - 1])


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


def _bands(word, lines) -> list[tuple[float, float]]:
    """Return the stretches of a word with a line along its middle, in order and without overlaps."""
    left, top, right, bottom, text = word
    along = [line for line in lines
             if line[3] - line[1] < line[2] - line[0] and min(right, line[2]) > max(left, line[0])
             and abs((line[1] + line[3] - top - bottom) / 2) < 0.24 * (bottom - top)]
    # A line only under a raised ordinal, or only under a lone sign of a symbol font, is an underline.
    ordinal = text.rstrip(".,;:)").endswith(("º", "ª", "°")) and min((line[0] for line in along), default=0) > left + 0.35 * (right - left)
    symbol = all("\ue000" <= character <= "\uf8ff" or character in "•▪−" for character in text) and not any(
        line[0] <= left - 2 or line[2] >= right + 2 for line in along)
    bands: list[tuple[float, float]] = []
    for start, end in sorted((max(left, line[0]), min(right, line[2])) for line in along if not ordinal and not symbol):
        if bands and start <= bands[-1][1] + 1:
            start, end = bands[-1][0], max(end, bands.pop()[1])
        bands.append((start, end))
    return [(start, end) for start, end in bands if end - start >= 1]


def _struck(data: bytes, page: int, word, lines) -> list[tuple[str, bool]] | None:
    """Return each character of a word and whether it is struck; ``None`` when the file does not settle it."""
    left, top, right, bottom = word[:4]
    text, bands = unicodedata.normalize("NFC", _compact(word[4])), _bands(word, lines)
    if not bands or bands[0][0] < left + 1 and bands[0][1] > right - 1:
        return [(character, bool(bands)) for character in text]
    marks = [False] * len(text)
    for band in bands:
        # Count the characters up to each end of the line; a box also takes the character it touches.
        before, until = (text if edge > right - 1 else "" if edge < left + 1 else unicodedata.normalize(
            "NFC", box_text(data, page, left + 1, top, max(left + 1.1, edge - 1), bottom)) for edge in band)
        if not text.startswith(until) or not until.startswith(before):
            return None
        marks[len(before):len(until)] = [True] * (len(until) - len(before))
    return list(zip(text, marks))


def _flagged(markdown: str) -> list[tuple[str, bool]]:
    """Return each character of the published text, without spaces, and whether it is struck."""
    # Markers that no document has stand for the strikes while the text is read.
    text = re.sub(r"(?<!\\)~~([^\n]+?)(?<!\\)~~", "\ufdd0\\1\ufdd1", markdown)
    text = re.sub(r"<del>", "\ufdd0", re.sub(r"</del>", "\ufdd1", text))
    found, struck = [], False
    for character in unicodedata.normalize("NFC", _markdown_parts(text)[0]):
        if character in "\ufdd0\ufdd1":
            struck = character == "\ufdd0"
        elif not character.isspace():
            found.append((character, struck))
    return found


def _length(lines: list[str]) -> int:
    """Count the characters outside tables, without spaces."""
    return sum(len(_compact(unicodedata.normalize("NFC", line))) for line in lines if not isinstance(line, _Table))


def _strikes_match(data: bytes, remaining: list[list[str]], conversion: Conversion, moves=()) -> bool:
    """Compare the struck words of the file with the published ones, character by character, after the moves of the notes."""
    words, lines = word_boxes(data), rulings(data)
    if len(words) != len(remaining) or len(lines) != len(remaining):
        return False
    pages, any_struck = [], False
    for number, page in enumerate(words):
        marks = [_struck(data, number + 1, word, lines[number]) for word in page]
        if None in marks:
            return False
        pages.append([pair for mark in marks for pair in mark])
        any_struck = any_struck or any(struck for _, struck in pages[-1])
    if not any_struck:
        return not any(struck for _, struck in _flagged(conversion.markdown))
    expected = []
    for characters, content in zip(pages, remaining):
        text, position = "".join(character for character, _ in characters), 0
        expected.append([])
        for line in content:
            if isinstance(line, _Table):
                continue
            line = _compact(unicodedata.normalize("NFC", line))
            if not any(mark for _, mark in characters):
                expected[-1] += [(character, False) for character in line]
                continue
            start = text.find(line, position)
            if start < 0:
                return False
            expected[-1] += characters[start:start + len(line)]
            position = start + len(line)
    for number, start, before in moves:
        expected[number], expected[number + 1][before:before] = expected[number][:start], expected[number][start:]
    if sum(expected, []) != _flagged(re.sub(r"(?ms)^<table>$.*?^</table>$", "", conversion.markdown)):
        return False
    contents = [cell for table in re.findall(r"(?ms)^<table>$(.*?)^</table>$", conversion.markdown)
                for cell in re.findall(r"<td[^>]*>(.*?)</td>", table, re.S)]
    cells = [cell for table in conversion.tables for cell in table.cells]
    for cell, content in zip(cells, contents):
        inside = collections.Counter()
        for page, left, top, right, bottom in cell:
            for word in words[page - 1]:
                if left <= (word[0] + word[2]) / 2 <= right and top <= (word[1] + word[3]) / 2 <= bottom:
                    inside.update(_struck(data, page, word, lines[page - 1]))
        if inside != collections.Counter(_flagged(content)):
            return False
    return True


def _table_pages(data: bytes, conversion: Conversion) -> dict[int, list[tuple[float, float, int, str]]] | None:
    """Check every cell against the file; return ``(top, bottom, table, text)`` per page, or ``None``."""
    published = _published_tables(conversion.markdown)
    if len(published) != len(conversion.tables):
        return None
    words = word_boxes(data)
    # A strike across a cell is not a border.
    drawn = [[line for line in lines if line[3] - line[1] >= line[2] - line[0] or not any(
        _bands(word, [line]) for word in page)] for lines, page in zip(rulings(data), words)]
    found = collections.defaultdict(list)
    for table in conversion.tables:
        if not _corners_are_blank(table.cells, drawn, words):
            return None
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
        pieces, outlines = collections.defaultdict(list), _outlines(table.cells)
        for cell, (text, _, _) in zip(table.cells, texts):
            rest, expected = _compact(unicodedata.normalize("NFC", text)), collections.Counter()
            for box in cell:
                page, left, top, right, bottom = box
                if not 1 <= page <= min(len(drawn), len(words)) or text and not _is_drawn(box, drawn[page - 1], outlines[page]):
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


#: Some fonts do not say which letters their "ti", "fi" and "fí" stand for, and the words come out with a hole.
_LOST_LETTERS = re.compile(r"\b(?:O cios?|o cios? [Cc]ircular(?:es)?|[Aa]r gos?|[Oo]bje vos?|[Ii]nves mentos?|rela v[oa]s?|respec v[oa]s?|especí c[oa]s?|de ni(?:ção|ções|d[oa]s?)|ins tui(?:ção|ções))\b")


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
    if _LOST_LETTERS.search(" ".join("".join(layout).split())):
        failures.append("pdf-letras-perdidas")
    if not layout or any(not page.strip() for page in layout):
        failures.append("pdf-pagina-sem-texto")
    pages = [_attach_marks(lines, text) for lines, text in zip(pages, raw)] if len(raw) == len(pages) else pages
    printed = _apply_edits(pages, conversion) or ()
    pages = [_join_index_entries(lines, text) for lines, text in zip(pages, raw)] if len(raw) == len(pages) else pages
    remaining = _apply_edits(pages, conversion)
    if remaining is None:
        failures.append("pdf-edicao-nao-justificada")
        remaining = pages
    else:
        rows, words = list(remaining), word_boxes(data)
        if remaining and remaining[-1]:
            remaining[-1] = _signer_columns(remaining[-1], words[-1], [edit for edit in conversion.edits if edit.page == len(pages)])
        # The file may store the two signatures by line or by column.
        if not (_same_order(remaining, raw, conversion, words, printed) or _same_order(rows, raw, conversion, words)
                or _same_order_above_signers(rows, remaining, raw, conversion, words)):
            failures.append("pdf-ordem-divergente")
    if not remaining or not remaining[0] or not _ACT_TITLE.match(_opening_title(remaining[0])):
        failures.append("pdf-inicio-inesperado")
    plain = _markdown_parts(conversion.markdown)[0]
    edges, moves, notes, joined, starts = remaining, [], set(), [], []
    if remaining is not pages or not conversion.edits:
        joined, starts = _join_notes(data, remaining)
        notes = {line for lines, start in zip(joined, starts) if start is not None for line in lines[start:]}
        remaining, moves = _place_notes(joined, starts, plain)
        # The characters before each place, which joining a mark to its note does not change.
        moves = [(number, _length(joined[number][:start]), _length(joined[number + 1][:size])) for number, start, size in moves]
    if "<pre>" in conversion.markdown and not columns_match(conversion.markdown, word_boxes(data), rulings(data)):
        failures.append("pdf-colunas")
    if not _strikes_match(data, edges, conversion, moves):
        failures.append("pdf-tachado")
    if any(_DETACHED.fullmatch(line) and not (line.isdecimal() and _is_whole_line(line, words))
           for lines, words in zip(remaining, word_boxes(data)) for line in lines if not isinstance(line, _Table)):
        failures.append("pdf-sobrescrito-isolado")
    if _note_inside_sentence(remaining, notes) or not _notes_apart(joined, starts, plain):
        failures.append("pdf-nota-no-meio")
    # A title in spaced letters is a header wherever it is.
    spaced = [_compact(line) for lines in edges for line in lines[:_EDGE] if re.fullmatch(r"(?:\S{1,2} ){15,}\S{1,2}", line)]
    if _repeated_edges(edges) or any(_ACT_TITLE.match(re.sub(r"(?<=[OA])(?=CVMN)", " ", line)) for line in spaced):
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
    if _tokens(source) != _tokens(plain):
        failures.append("pdf-sequencia")
    # An annex title inside a paragraph would also be missing from the metadata.
    starts = {_compact(line) for line in plain.splitlines()}
    titles = [line for line in source.splitlines() if _ANNEX_TITLE.match(line)]
    if any(not any(start.startswith(_compact(title)) for start in starts) for title in titles):
        failures.append("pdf-anexo-no-paragrafo")
    return tuple(failures)
