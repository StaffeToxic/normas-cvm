"""Columns without borders, kept as the file prints them.

Where one column ends is a guess when no line is drawn. So nothing is turned
into cells: the lines are published in fixed width, each part where the file prints it.
"""

from __future__ import annotations

import math
import re
from html import escape

from cvm_archive.convert.pdf_tables import UnreadableTable, word_lines

__all__ = ["lift_columns", "render_columns"]

_WORD_RE = re.compile(r"[^\W\d_]{2,}")
#: Letters that are not a word of their own. Several of them show a font whose other letters were lost.
_LOOSE_RE = re.compile(r"(?<![\w.,'’/&$])[b-df-hj-np-uwyzçíúãõâêô](?![\w.,)'’/%º°ª-])")
_HEADING_RE = re.compile(r"\s*[A-Z]{0,3}\d+(?:\.\d+)*[A-Z]{0,2}[.)-]?\s{3,}(?=\S*[^\W\d_]{3})\S+(?:\s{1,2}\S+)*\s*")
#: A lone row at the edge of a page is a row, not a header, when it ends with an amount.
_VALUE_RE = re.compile(r"\s{3,}(?:\$ ?\(?\d[\d.,]*\)?|\(?\d{1,3}(?:\.\d{3})+\)?|\(\d+\))$")
#: The widest line of a block.
_WIDEST = 200
#: The most lines without a gap between two rows, such as the rest of a label.
_BETWEEN = 3


def _blocks(lines: list[str], suspects: set[str], spaced: set[str]) -> list[tuple[int, int]]:
    """Return the first and the last line of each group of lines with columns."""
    written = [index for index, line in enumerate(lines) if line.strip()]
    marked = [place for place, index in enumerate(written) if "".join(lines[index].split()) in suspects]
    wrapped = lambda place: (0 <= place < len(written) and not lines[written[place]].startswith("\x00")
                             and len(_WORD_RE.findall(lines[written[place]])) <= 8 and not re.search(r"[.:;]$", lines[written[place]].rstrip()))
    groups: list[list[int]] = []
    for place in marked:
        if groups and place - groups[-1][1] <= _BETWEEN + 1 and all(wrapped(other) for other in range(groups[-1][1] + 1, place)):
            groups[-1][1] = place
        else:
            groups.append([place, place])
    # A row with equal gaps does not look like columns by itself, but beside other rows it is one of them.
    joined = lambda place, step: wrapped(place) and len(marked) > 1 and (
        abs(written[place + step] - written[place]) == 1 or "".join(lines[written[place]].split()) in spaced)
    for group in groups:
        # The rest of a label is right above or right below its row, without an empty line.
        while joined(group[0] - 1, 1):
            group[0] -= 1
        while joined(group[1] + 1, -1):
            group[1] += 1
    merged: list[list[int]] = []
    for first, last in groups:
        if merged and first <= merged[-1][1] + 1:
            merged[-1][1] = last
        else:
            merged.append([first, last])
    return [(written[first], written[last]) for first, last in merged]


def _check(block: list[str], suspects: set[str], alone: bool, words, drawn) -> None:
    """Refuse what the printed position of the words does not settle."""
    rows = [line for line in block if line.strip()]
    marked = [re.split(r"\s{3,}", line.strip()) for line in rows if "".join(line.split()) in suspects]
    if len(_LOOSE_RE.findall("\n".join(rows))) >= 3:
        raise UnreadableTable("letters without their word beside a column gap")
    if any("|" in line for line in rows):
        raise UnreadableTable("borders typed as text")
    if len(rows) == 1 and (alone and not _VALUE_RE.search(rows[0]) or len(_WORD_RE.findall(rows[0])) >= 5 and not re.search(r"\s{3,}[^a-zà-ú]*\d[^a-zà-ú]*$", rows[0])):
        raise UnreadableTable("a lone column gap")
    counts = [[len(_WORD_RE.findall(cell)) for cell in cells] for cells in marked]
    if any(sum(sorted(count)[-2:]) >= 8 and sorted(count)[-2] >= 4 for count in counts if len(count) > 1) and sum(
            len(count) > 1 and sorted(count)[-2] >= 4 for count in counts) >= 2:
        raise UnreadableTable("text in two columns")
    if any(sum(count) >= 8 and re.match(r"[a-zà-ú]", cells[-1]) for count, cells in zip(counts, marked)):
        raise UnreadableTable("a column gap inside a sentence")
    texts = {"".join(line.split()) for line in rows}
    boxes = [word for line in word_lines(words) if "".join(word[4] for word in line) in texts for word in line]
    if not boxes:
        raise UnreadableTable("a column gap in a line without position")
    left, top, right, bottom = (min(word[0] for word in boxes), min(word[1] for word in boxes),
                                max(word[2] for word in boxes), max(word[3] for word in boxes))
    # Boxes, arrows and charts would disappear, and so would a border that is not a whole table.
    if any(line[3] - line[1] > 6 and line[3] - line[1] > line[2] - line[0] and left - 6 < line[2] and line[0] < right + 6
           and min(bottom, line[3]) - max(top, line[1]) > 3 for line in drawn):
        raise UnreadableTable("a line drawn beside a column gap")


def _placed(block: list[str], words) -> str:
    """Write each part of the lines at the distance from the margin that the file gives it."""
    rows = [line for line in block if line.strip()]
    texts, lines = ["".join(line.split()) for line in rows], word_lines(words)
    keys = ["".join("".join(word[4].split()) for word in line) for line in lines]
    start = next((index for index in range(len(keys) - len(texts) + 1) if keys[index:index + len(texts)] == texts), None)
    if start is None:
        raise UnreadableTable("a column gap in a line without position")
    placed = []
    for row, line in zip(rows, lines[start:start + len(rows)]):
        position, cells = len(row) - len(row.lstrip()), []
        for before, word in zip([None, *line], line):
            begin = position
            size = len("".join(word[4].split()))
            while size:
                size -= not row[position].isspace()
                position += 1
            height = before and max(before[3] - before[1], word[3] - word[1])
            if before and word[0] - before[2] <= height:
                cells[-1][0] += row[begin:position]
                cells[-1][2] = word[2]
            else:
                cells.append([row[begin:position], word[0], word[2]])
        placed.append([(" ".join(text.split()), left, right) for text, left, right in cells])
    margin = min(left for row in placed for _, left, _ in row)
    # Wide enough for the densest part, so that no part pushes the next one.
    scale = max((len(text) + 2) / max(right - left, 1) for row in placed for text, left, right in row if len(text) > 3) if any(
        len(text) > 3 for row in placed for text, _, _ in row) else 0.4
    scale = max(scale, 2 / min((after[1] - before[2] for row in placed for before, after in zip(row, row[1:])), default=100))
    if (max(right for row in placed for _, _, right in row) - margin) * scale > _WIDEST:
        raise UnreadableTable("columns too wide")
    written = []
    for row in placed:
        line = ""
        for text, left, _ in row:
            line = line.ljust(math.floor((left - margin) * scale)) + text
        written.append(line)
    return "\n".join(written)


def lift_columns(page: str, suspects: set[str], spaced: set[str], words, drawn, struck, mark, blocks: list[str]) -> str:
    """Replace each group of lines with columns by ``mark(index)`` and add its text to ``blocks``.

    ``spaced`` has every line with a wide gap, also those that alone would only be spacing.
    """
    lines = page.split("\n")
    written = [index for index, line in enumerate(lines) if line.strip()]
    for first, last in reversed(_blocks(lines, suspects, spaced)):
        block = lines[first:last + 1]
        if first == last and _HEADING_RE.fullmatch(block[0]):
            # A number and its title are one line, with or without the space between them.
            continue
        _check(block, suspects, first == written[0] or last == written[-1], words, drawn)
        text, (characters, flags) = "".join("".join(block).split()), struck
        place = characters.find(text) if any(flags) else 0
        if place < 0 or any(flags[place:place + len(text)]):
            raise UnreadableTable("a column gap beside a strike")
        blocks.append(_placed(block, words))
        lines[first:last + 1] = ["", mark(len(blocks) - 1), ""]
    return "\n".join(lines)


def render_columns(block: str) -> str:
    """Write a block in fixed width; no character of it is Markdown."""
    text = re.sub(r"[\\`*_~\[\]|#]", lambda match: f"&#{ord(match[0])};", escape(block, quote=False).replace("&", "\0"))
    return "<pre>\n" + text.replace("\0", "&") + "\n</pre>"
