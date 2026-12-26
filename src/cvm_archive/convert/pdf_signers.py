"""The two signatures printed side by side at the end of a joint act.

Read line by line, the names and the offices of the two signers would mix. The
left column is written first, then the right one. Only the end of the last page
is read this way, and only if both columns name an office; anything else that
looks like columns stays a suspected table.
"""

from __future__ import annotations

import re
from collections import Counter

from cvm_archive.convert.pdf_tables import word_lines

__all__ = ["split_signers"]

_OFFICE_RE = re.compile(r"\b(?:Presidente|Diretora?|Ministr[oa]|Secret[áa]ri[oa]|Superintendente)\b", re.I)
_SIGNED_RE = re.compile(r"(?:Original\s+)?assinado\s+(?:eletronicamente\s+|digitalmente\s+)?por", re.I)
#: The free space between the columns, in points, and the most lines a signature takes.
_GUTTER, _ROWS = 9, 6


def _columns(lines) -> tuple[list[str], list[str]] | None:
    """Split the lines at a space that no word crosses."""
    starts = sorted({word[0] for line in lines for word in line})
    width, right = max((right - max(word[2] for line in lines for word in line if word[0] < right), right) for right in starts[1:])
    # The first line has both names, or both notes of signature.
    if width < _GUTTER or not lines[0][0][0] < right <= lines[0][-1][0]:
        return None
    sides = [[" ".join(word[4] for word in line if (word[0] >= right) == side) for line in lines] for side in (False, True)]
    sides = [[text for text in side if text] for side in sides]
    if all(len(side) > 1 and _OFFICE_RE.search(" ".join(side[1:])) for side in sides):
        return sides[0], sides[1]
    return None


def _entries(column: list[str]) -> list[str]:
    """Return the note of signature, if there is one, the name and the office of a signer."""
    head = 2 if _SIGNED_RE.fullmatch(column[0]) else 1
    return [*column[:head], " ".join(column[head:])]


def split_signers(page: str, words, ignored=()) -> str:
    """Rewrite the side-by-side signatures that end a page, one signer after the other."""
    lines = [sorted(line) for line in word_lines(words)]
    while lines and " ".join(word[4] for word in lines[-1]) in ignored:
        lines.pop()
    for size in range(min(_ROWS, len(lines)), 1, -1):
        block = lines[-size:]
        if any(re.search(r"\d", word[4]) for line in block for word in line):
            continue
        columns = _columns(block)
        if columns is None:
            continue
        text = "".join(word[4] for line in block for word in line)
        rest = page.rstrip().split("\n")
        tail = ""
        while rest and len(tail) < len(text):
            tail = "".join(rest.pop().split()) + tail
        if Counter(tail) != Counter(text):
            return page
        return "\n".join([*rest, "", "\n\n".join(entry for column in columns for entry in _entries(column))])
    return page
