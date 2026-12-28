"""Rebuild the tables of a PDF from the lines drawn around their cells.

A cell exists only where the file draws its four borders. Nothing is inferred
from the position of the text, so a table without borders stays pending.
"""

from __future__ import annotations

import re
from html import escape

from cvm_archive.convert.pdf_strikes import mark_struck
from cvm_archive.models import DrawnTable
from cvm_archive.normalize.text import reconstruct_pdf_paragraphs

__all__ = ["UnreadableTable", "word_lines", "cell_words", "extent", "find_tables", "join_pages", "render_table", "table_cells", "table_text"]

#: Lines closer than this, in points, are one border.
_NEAR = 3.0
#: No text fits between two lines this close: they are the two strokes of a double border.
_DOUBLE = 5.0


class UnreadableTable(ValueError):
    """The drawn lines do not describe a complete grid, or text crosses them."""


def _borders(lines, axis: int) -> list[tuple[float, float, float]]:
    """Join pieces of the same border as ``(position, start, end)``; ``axis`` 0 is horizontal."""
    other = 1 - axis
    pieces = sorted(((line[other] + line[other + 2]) / 2, line[axis], line[axis + 2])
                    for line in lines if line[other + 2] - line[other] <= 2.5)
    groups: list[list] = []
    for piece in pieces:
        if groups and piece[0] - groups[-1][-1][0] <= 1:
            groups[-1].append(piece)
        else:
            groups.append([piece])
    joined = []
    for group in groups:
        position = sum(piece[0] for piece in group) / len(group)
        spans: list[list[float]] = []
        for _, start, end in sorted(group, key=lambda piece: piece[1]):
            if spans and start - spans[-1][1] <= 2:
                spans[-1][1] = max(spans[-1][1], end)
            else:
                spans.append([start, end])
        joined.extend((position, start, end) for start, end in spans if end - start > _NEAR)
    return joined


def _connected(horizontal, vertical):
    """Group the borders that touch each other."""
    remaining = {("h", item) for item in horizontal} | {("v", item) for item in vertical}
    while remaining:
        group, queue = set(), [remaining.pop()]
        while queue:
            kind, (position, start, end) = item = queue.pop()
            group.add(item)
            touching = {other for other in remaining if other[0] != kind
                        and start - _NEAR <= other[1][0] <= end + _NEAR
                        and other[1][1] - _NEAR <= position <= other[1][2] + _NEAR}
            remaining -= touching
            queue.extend(touching)
        yield [item for kind, item in group if kind == "h"], [item for kind, item in group if kind == "v"]


def _positions(borders) -> list[float]:
    groups: list[list[float]] = []
    for position in sorted(border[0] for border in borders):
        if groups and position - groups[-1][0] <= _DOUBLE:
            groups[-1].append(position)
        else:
            groups.append([position])
    return [group[0] if group[-1] - group[0] <= _NEAR else (group[0] + group[-1]) / 2 for group in groups]


def _wall(borders, position: float, start: float, end: float, frame: bool = False) -> bool:
    """Tell whether a border closes this side; half a border is neither yes nor no.

    In a ``frame`` of one column it divides nothing: the text goes on beside it.
    """
    covered, reached = 0.0, start
    for begin, stop in sorted((begin, min(end, stop)) for at, begin, stop in borders if abs(at - position) <= _NEAR):
        covered += max(0.0, stop - max(begin, reached))
        reached = max(reached, stop)
    share = covered / (end - start)
    if share >= 0.8:
        return True
    if share <= 0.2 or frame and share <= 0.7:
        return False
    raise UnreadableTable("incomplete border")


def _open_corners(rows: int, columns: int, right, below) -> set[tuple[int, int]]:
    """Return the places outside the borders at the corners of a grid, such as the one above the row labels.

    Boxes joined by arrows also leave places open, so the rest of the grid must be a table by itself.
    """
    beside = lambda r, c: (((r, c - 1), right[r, c]), ((r, c + 1), right[r, c + 1]), ((r - 1, c), below[r, c]), ((r + 1, c), below[r + 1, c]))
    inside = lambda spot: 0 <= spot[0] < rows and 0 <= spot[1] < columns
    outside = {(r, c) for r in range(rows) for c in range(columns) if any(not wall and not inside(spot) for spot, wall in beside(r, c))}
    queue = list(outside)
    while queue:
        fresh = {spot for spot, wall in beside(*queue.pop()) if not wall and inside(spot)} - outside
        outside |= fresh
        queue.extend(fresh)
    for r, c in outside:
        # Each open place reaches a corner through open places only, along its row and its column.
        across = [all((r, other) in outside for other in side) for side in (range(c), range(c, columns))]
        along = [all((other, c) in outside for other in side) for side in (range(r), range(r, rows))]
        if not any(across) or not any(along):
            raise UnreadableTable("open side")
    if outside:
        whole = [1 + sum(right[r, c] for c in range(1, columns)) for r in range(rows) if not any((r, c) in outside for c in range(columns))]
        if not (whole and max(whole) >= 3 or sum(count >= 2 for count in whole) >= 2):
            raise UnreadableTable("open side")
    return outside


def _grid_cells(horizontal, vertical) -> tuple[list[tuple[float, float, float, float]], list[tuple[float, float, float, float]]]:
    """Return the cells in reading order, and which of them are corners without borders."""
    xs, ys = _positions(vertical), _positions(horizontal)
    if len(xs) < 2 or len(ys) < 2:
        return [], []
    columns, rows = len(xs) - 1, len(ys) - 1
    right = {(row, column): _wall(vertical, xs[column], ys[row], ys[row + 1])
             for row in range(rows) for column in range(columns + 1)}
    below = {(row, column): _wall(horizontal, ys[row], xs[column], xs[column + 1], columns == 1)
             for row in range(rows + 1) for column in range(columns)}
    # A cell with its three other sides is closed, even without its part of the outline.
    for row, column in ((r, c) for r in range(rows) for c in range(columns)):
        sides = [(right, (row, column)), (right, (row, column + 1)), (below, (row, column)), (below, (row + 1, column))]
        lacking = [(walls, place) for walls, place in sides if not walls[place]]
        if len(lacking) == 1:
            walls, place = lacking[0]
            if place[1] in (0, columns) if walls is right else place[0] in (0, rows):
                walls[place] = True
    outside = _open_corners(rows, columns, right, below)
    cells, seen = [], set(outside)
    for row in range(rows):
        for column in range(columns):
            if (row, column) in outside:
                cells.append((xs[column], ys[row], xs[column + 1], ys[row + 1]))
            if (row, column) in seen:
                continue
            region, queue = set(), [(row, column)]
            while queue:
                r, c = spot = queue.pop()
                if spot in region:
                    continue
                region.add(spot)
                queue.extend(next_spot for next_spot, wall in (
                    ((r, c - 1), right[r, c]), ((r, c + 1), right[r, c + 1]),
                    ((r - 1, c), below[r, c]), ((r + 1, c), below[r + 1, c])) if not wall)
            last_row, last_column = max(r for r, _ in region), max(c for _, c in region)
            if len(region) != (last_row - row + 1) * (last_column - min(c for _, c in region) + 1):
                raise UnreadableTable("cell is not a rectangle")
            seen |= region
            cells.append((xs[column], ys[row], xs[last_column + 1], ys[last_row + 1]))
    return cells, [(xs[column], ys[row], xs[column + 1], ys[row + 1]) for row, column in sorted(outside)]


def extent(table: DrawnTable) -> tuple[float, float, float, float]:
    """Return the outer ``(left, top, right, bottom)`` of a table on a single page."""
    boxes = [box for cell in table.cells for box in cell]
    return (min(box[1] for box in boxes), min(box[2] for box in boxes),
            max(box[3] for box in boxes), max(box[4] for box in boxes))


def find_tables(page: int, lines) -> list[DrawnTable]:
    """Return the tables of a page from top to bottom."""
    tables = []
    for horizontal, vertical in _connected(_borders(lines, 0), _borders(lines, 1)):
        cells, blank = _grid_cells(horizontal, vertical)
        # A single cell is a frame around ordinary text.
        if len(cells) > 1:
            tables.append(DrawnTable(tuple(((page, *cell),) for cell in cells), tuple((page, *cell) for cell in blank)))
    tables.sort(key=lambda table: extent(table)[1])
    if any(extent(above)[3] > extent(below)[1] for above, below in zip(tables, tables[1:])):
        raise UnreadableTable("tables side by side or nested")
    return tables


def table_cells(tables: list[DrawnTable], words) -> list[list[str]]:
    """Return the text of every cell; paragraphs inside a cell are separated by a line feed."""
    contents = [[[] for _ in table.cells] for table in tables]
    for word in words:
        x, y = (word[0] + word[2]) / 2, (word[1] + word[3]) / 2
        for table, filled in zip(tables, contents):
            _, top, _, bottom = extent(table)
            if not top <= y <= bottom:
                continue
            for ((page, left, upper, right, lower),), inside in zip(table.cells, filled):
                if left <= x <= right and upper <= y <= lower:
                    if (page, left, upper, right, lower) in table.blank:
                        raise UnreadableTable("open side")
                    if word[0] < left - 1 or word[2] > right + 1:
                        raise UnreadableTable("text crosses a border")
                    inside.append(word)
                    break
            else:
                raise UnreadableTable("text beside the table")
    return [[_cell_text(words) for words in filled] for filled in contents]


_LOWERCASE = re.compile(r"[a-zà-ú](?![.)])")
_ITEM = re.compile(r"(?:[IVXLCDM]+\s*[-–—]|[a-z][.)]|\d+[.)]|[•▪●\uf000-\uf0ff–-])\s*")


def _continues(above: str, below: str) -> bool:
    """Tell whether a cell after the page break can finish the cell before it."""
    if not above or not below:
        return True
    if re.search(r"[.:;]$|;\s*(?:e|ou)$", above):
        return bool(_ITEM.match(below))
    return bool(_LOWERCASE.match(below))


#: A sentence never ends with one of these words.
_HANGING_RE = re.compile(r"(?:^|\s)(?:[ao]s?|[dn][ao]s?|de|em|com|para|por|pel[ao]s?|ao?s?|à|às|e|ou|que|sem|sob|sobre|entre|um|uma)$|\w,$")
_ITEM_RE = re.compile(r"(?:[ivxl]+|[a-z])[.)]\s")


def _hangs(text: str) -> bool:
    """Tell whether a text stops in the middle of a sentence, whatever comes next."""
    return bool(_HANGING_RE.search(text)) or text.rfind("(") > text.rfind(")") and not text.endswith((".", ";", ":"))


def _is_split_row(above: list[str], below: list[str], others: list[list[str]]) -> bool:
    """Tell whether two rows around a page break are one, from every column.

    ``others`` are the remaining rows with the same columns. When they show that
    the sign found is also normal between two rows, the table is refused.
    """
    if any(one and two and _hangs(one) for one, two in zip(above, below)) and all(
            not two or one and (_hangs(one) or _continues(one, two)) for one, two in zip(above, below)):
        return True
    # When every row is one item of a list, an item number opens a new row.
    items = [column for column, text in enumerate(below) if _ITEM_RE.match(text)]
    if items and others and not any(re.search(r"\n" + _ITEM_RE.pattern, row[column]) for row in [above, *others] for column in items) and any(
            _ITEM_RE.match(above[column]) for column in items):
        return False
    blank_label = bool(above[0]) and not below[0] and any(below)
    lowercase = any(one and _LOWERCASE.match(two) and not items and _continues(one, two) for one, two in zip(above, below))
    if (blank_label or lowercase) and all(_continues(one, two) for one, two in zip(above, below)):
        if (blank_label and any(not row[0] for row in others)) or (
                not blank_label and any(_LOWERCASE.match(row[column]) and not _ITEM_RE.match(row[column]) for row in others
                                        for column, text in enumerate(below) if _LOWERCASE.match(text))):
            raise UnreadableTable("unclear row at a page break")
        return True
    # A blank in a column that is never blank may be the rest of a split row.
    if len(others) > 1 and any(one and not two and all(row[column] for row in others)
                               for column, (one, two) in enumerate(zip(above, below))):
        raise UnreadableTable("unclear row at a page break")
    return False


def join_pages(above: DrawnTable, texts: list[str], below: DrawnTable, more: list[str]):
    """Join two parts of a table split by a page break, or return ``None`` if they are two tables."""
    edges = sorted({edge for cell in above.cells for box in cell for edge in (box[1], box[3])})
    others = sorted({edge for cell in below.cells for box in cell for edge in (box[1], box[3])})
    if abs(edges[0] - others[0]) > _NEAR or abs(edges[-1] - others[-1]) > _NEAR:
        return None
    small, large = sorted((edges, others), key=len)
    nearest = {edge: min(large, key=lambda other: abs(other - edge)) for edge in small}
    if any(abs(edge - other) > _NEAR for edge, other in nearest.items()):
        return None

    # A corner without borders closes the table above, or opens the one below.
    if any(box[4] == max(cell[-1][4] for cell in above.cells if cell[-1][0] == box[0]) and box[0] == above.cells[-1][-1][0] for box in above.blank) or any(
            box[2] == below.cells[0][0][2] for box in below.blank):
        return None

    def aligned(table):
        return [tuple((page, nearest.get(left, left), top, nearest.get(right, right), bottom)
                      for page, left, top, right, bottom in cell) for cell in table.cells]

    upper, lower = aligned(above), aligned(below)
    texts, more = list(texts), list(more)
    end, start = max(cell[-1][0::4] for cell in upper), min(cell[0][0::2][:2] for cell in lower)
    last = [index for index, cell in enumerate(upper) if cell[-1][0::4] == end]
    first = [index for index, cell in enumerate(lower) if cell[0][0::2][:2] == start]
    pairs = list(zip(last, first))
    same_columns = len(last) == len(first) and all(
        upper[i][-1][1::2] == lower[j][0][1::2] for i, j in pairs)
    columns = [upper[i][-1][1::2] for i in last]
    others = []
    for cells, contents, skip in ((upper, texts, last), (lower, more, first)):
        rows: dict = {}
        for index, (cell, text) in enumerate(zip(cells, contents)):
            if index not in skip:
                rows.setdefault(cell[0][0::2][:2], []).append((cell[0][1::2], text))
        others += [[text for _, text in row] for row in rows.values() if [box for box, _ in row] == columns]
    # Word leaves the label of a split row blank on the next page.
    if same_columns and _is_split_row([texts[i] for i in last], [more[j] for j in first], others):
        for i, j in pairs:
            upper[i] += lower[j]
            texts[i] = "\n".join(reconstruct_pdf_paragraphs([texts[i], more[j]]))
        lower = [cell for index, cell in enumerate(lower) if index not in first]
        more = [text for index, text in enumerate(more) if index not in first]
    return DrawnTable((*upper, *lower), below.blank), texts + more


def word_lines(words) -> list[list]:
    lines: list[list] = []
    for word in sorted(words, key=lambda word: (word[1] + word[3]) / 2):
        middle = (word[1] + word[3]) / 2
        if lines and any(other[1] <= middle <= other[3] for other in lines[-1]):
            lines[-1].append(word)
        else:
            lines.append([word])
    return [sorted(line, key=lambda word: word[0]) for line in lines]


def _cell_text(words) -> str:
    text, bottom = [], None
    for line in word_lines(words):
        top = min(word[1] for word in line)
        if bottom is not None and top - bottom > 0.6 * (line[0][3] - line[0][1]):
            text.append("")
        bottom = max(word[3] for word in line)
        joined = line[0][4]
        for before, word in zip(line, line[1:]):
            joined += ("" if word[0] - before[2] < 0.5 else " ") + word[4]
        text.append(joined)
    return "\n".join(reconstruct_pdf_paragraphs(["\n".join(text)]))


def cell_words(cell, pages) -> list:
    """Return the words of a finished cell in reading order; ``pages`` has the words of the file."""
    return [word for page, left, top, right, bottom in cell for line in word_lines(
        [word for word in pages[page - 1] if left <= (word[0] + word[2]) / 2 <= right and top <= (word[1] + word[3]) / 2 <= bottom])
        for word in line]


def _rows(table: DrawnTable, texts: list[str]):
    """Yield, row by row, ``(text, colspan, rowspan)`` per cell."""
    lefts = sorted({cell[0][1] for cell in table.cells})
    tops = sorted({(cell[0][0], cell[0][2]) for cell in table.cells})
    for top in tops:
        yield [(text, sum(cell[0][1] <= left < cell[0][3] for left in lefts),
                sum((cell[0][0], cell[0][2]) <= other < (cell[-1][0], cell[-1][4]) for other in tops))
               for cell, text in zip(table.cells, texts) if (cell[0][0], cell[0][2]) == top]


def render_table(table: DrawnTable, texts: list[str], strikes=None) -> str:
    """Render HTML with plain cells: a PDF does not tell which cells are headers.

    ``strikes`` has the characters of each cell and whether each one is struck.
    """
    contents = []
    for index, text in enumerate(texts):
        content = escape(text, quote=False).replace("\n", "<br>")
        # Entities keep the characters that Markdown would consume.
        content = re.sub(r"[\\`*_~|\[\]]", lambda match: f"&#{ord(match[0])};", content)
        contents.append(mark_struck(content, *strikes[index], cell=True) if strikes else content)
    lines = ["<table>"]
    for row in _rows(table, contents):
        cells = []
        for content, columns, rows in row:
            spans = (f' colspan="{columns}"' if columns > 1 else "") + (f' rowspan="{rows}"' if rows > 1 else "")
            cells.append(f"<td{spans}>{content}</td>")
        lines.append("<tr>" + "".join(cells) + "</tr>")
    lines.append("</table>")
    return "\n".join(lines)


def table_text(table: DrawnTable, texts: list[str]) -> str:
    """Render the same cells as plain text, with the separators the fidelity gate expects."""
    return "\n".join(" | ".join(text for text, _, _ in row) for row in _rows(table, texts))
