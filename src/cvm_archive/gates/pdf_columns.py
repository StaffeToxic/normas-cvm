"""Independent check of the blocks in fixed width against the position of the words in the file."""

from __future__ import annotations

import html
import re

__all__ = ["published_columns", "columns_match"]


def published_columns(markdown: str) -> list[list[str]]:
    """Return the written lines of each block in fixed width."""
    return [[line for line in html.unescape(block).split("\n") if line.strip()]
            for block in re.findall(r"^<pre>\n(.*?)\n</pre>$", markdown, re.M | re.S)]


def _rows(words) -> list[list]:
    rows: list[list] = []
    for word in sorted(words, key=lambda word: (word[1] + word[3]) / 2):
        if rows and any(other[1] <= (word[1] + word[3]) / 2 <= other[3] for other in rows[-1]):
            rows[-1].append(word)
        else:
            rows.append([word])
    return [sorted(row) for row in rows]


def _cells(line: str, row) -> list[tuple[int, int, float, float]] | None:
    """Return each part of a line between two spaces or more: its characters and its place in the file."""
    places = [index for index, character in enumerate(line) if not character.isspace()]
    spans, position = [], 0
    for word in row:
        size = len("".join(word[4].split()))
        spans.append((places[position], places[position + size - 1] + 1, word[0], word[2]))
        position += size
    cells = [list(spans[0])]
    for before, after, word, following in zip(spans, spans[1:], row, row[1:]):
        height = max(word[3] - word[1], following[3] - following[1])
        apart = after[0] - before[1]
        # A gap of the file may not become an ordinary space.
        if after[2] - before[3] > 1.5 * height and apart < 2:
            return None
        if apart >= 2:
            cells.append(list(after))
        else:
            cells[-1][1], cells[-1][3] = after[1], max(cells[-1][3], after[3])
    return [tuple(cell) for cell in cells]


def _aligned(lines: list[str], rows, drawn) -> bool:
    found = [_cells(line, row) for line, row in zip(lines, rows)]
    if None in found:
        return False
    cells = [cell for row in found for cell in row]
    for start, end, left, right in cells:
        for other_start, other_end, other_left, other_right in cells:
            # What the file prints wholly at the left of a cell stays wholly at its left, and the reverse.
            if right + 2 <= other_left and end > other_start:
                return False
            if end + 1 < other_start and left > other_right:
                return False
    left, right = min(cell[2] for cell in cells), max(cell[3] for cell in cells)
    top, bottom = min(word[1] for row in rows for word in row), max(word[3] for row in rows for word in row)
    return not any(line[3] - line[1] > max(6, line[2] - line[0]) and left - 6 < line[2] and line[0] < right + 6
                   and min(bottom, line[3]) - max(top, line[1]) > 3 for line in drawn)


def columns_match(markdown: str, words, drawn) -> bool:
    """Require every block to be consecutive lines of one page, with its columns in the order of the file."""
    pages = [[(row, "".join("".join(word[4].split()) for word in row)) for row in _rows(page)] for page in words]
    after = (0, 0)
    for lines in published_columns(markdown):
        texts = ["".join(line.split()) for line in lines]
        place = next(((number, start) for number, page in enumerate(pages) for start in range(len(page) - len(texts) + 1)
                      if (number, start) >= after and [text for _, text in page[start:start + len(texts)]] == texts), None)
        if not texts or place is None:
            return False
        number, start = place
        if not _aligned(lines, [row for row, _ in pages[number][start:start + len(texts)]], drawn[number]):
            return False
        after = (number, start + len(texts))
    return True
