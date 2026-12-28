"""Find the footnotes of a PDF page below the short line Word draws above them.

Nothing is taken for a note without that line and without small, consecutive
marks at the left of the text. Such a page keeps its text as the file gives it.
"""

from __future__ import annotations

import collections
import re

__all__ = ["split_notes", "place_notes"]


def _separator(words, lines) -> float | None:
    """Return the height of the line above the notes: two inches wide, with only notes below."""
    found = [line[3] for line in lines if line[3] - line[1] <= 2.5 and 140 <= line[2] - line[0] <= 148]
    return max(found, default=None) if words else None


def _marks(words) -> list[int]:
    """Return the small numbers that open a line, from top to bottom."""
    marks = []
    for word in words:
        if not re.fullmatch(r"\d{1,3}", word[4]):
            continue
        beside = [other for other in words if other is not word and min(other[3], word[3]) - max(other[1], word[1]) > 0.3 * (word[3] - word[1])]
        after = min((other for other in beside if other[0] >= word[2] - 1), key=lambda other: other[0], default=None)
        if after is None and not beside:
            # An address that does not fit beside the mark goes to the next line.
            after = next((other for other in words if 0 <= other[1] - word[1] < 18 and abs(other[0] - word[0]) < 3 and re.match(r"https?:", other[4])), None)
        if (after and after[0] - word[2] < 14 and not any(other[0] < word[0] for other in beside)
                and word[3] - word[1] < 0.85 * (after[3] - after[1])):
            marks.append((word[1], int(word[4])))
    return [number for _, number in sorted(marks)]


def split_notes(page: str, words, lines, edits) -> tuple[str, list[str]]:
    """Separate the notes at the foot of a page, one text per note, from the text above them."""
    top = _separator(words, lines)
    below = [word for word in words if top is not None and word[1] > top - 1]
    marks = _marks(below)
    if not marks or marks != list(range(marks[0], marks[0] + len(marks))):
        return page, []
    text = page.split("\n")
    start = next((index for index in range(len(text) - 1, -1, -1)
                  if re.match(rf"\s*{marks[0]}(?:\s*$|\s+\S|https?:)", text[index])), None)
    if start is None:
        return page, []
    inside = collections.Counter("".join("".join(text[start:]).split()))
    drawn = collections.Counter("".join(word[4] for word in below))
    furniture = collections.Counter("".join("".join(edits).split()))
    first = start
    # The last note of the page before may go on here, above the first mark.
    while first and not inside - drawn and (drawn - inside) - furniture:
        first -= 1
        inside.update("".join(text[first].split()))
    if inside - drawn or (drawn - inside) - furniture:
        return page, []
    notes: list[list[str]] = []
    for line in text[start:]:
        number = marks[len(notes)] if len(notes) < len(marks) else None
        if number is not None and re.match(rf"\s*{number}(?:\s*$|\s+\S|https?:)", line):
            notes.append([line.strip()])
        elif line.strip():
            # The mark may be alone in its line, above the text it belongs to.
            if notes[-1][-1].isdigit() and len(notes[-1]) == 1:
                notes[-1][-1] += " " + line.strip()
            else:
                notes[-1].append(line)
    if len(notes) != len(marks) or any(len(note) == 1 and note[0].isdigit() for note in notes):
        return page, []
    rest = [line for line in text[first:start] if line.strip()]
    return "\n".join(text[:first]), ["\n".join(note) for note in ([rest] if rest else []) + notes]


def place_notes(paragraphs: list[str], pages: list[str], notes: list[list[str]]) -> list[tuple[str, bool]] | None:
    """Put the notes of each page after the paragraph that ends it, or return ``None`` if it is not clear.

    Each text comes with whether it is a note.
    """
    if "".join("".join(paragraphs).split()) != "".join("".join(pages).split()):
        return None
    ends, total = [], 0
    for paragraph in paragraphs:
        total += len("".join(paragraph.split()))
        ends.append(total)
    after, position = collections.defaultdict(list), 0
    for page, texts in zip(pages, notes):
        position += len("".join(page.split()))
        if texts:
            index = next(number for number, end in enumerate(ends) if end >= position)
            # A table that goes on in the next page is not cut by the notes.
            while paragraphs[index].startswith("\x00") and paragraphs[index + 1:] and paragraphs[index + 1].startswith("\x00"):
                index += 1
            after[index] += texts
    return [text for index, paragraph in enumerate(paragraphs) for text in ((paragraph, False), *((note, True) for note in after[index]))]
