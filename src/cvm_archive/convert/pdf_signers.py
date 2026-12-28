"""The two signatures printed side by side at the end of a joint act.

Read line by line, the names and the offices of the two signers would mix. The
left column is written first, then the right one. Only the end of the last page
is read this way, and only if both columns name an office; anything else that
looks like columns stays a suspected table.
"""

from __future__ import annotations

import re

from cvm_archive.convert.pdf_tables import word_lines

__all__ = ["split_signers"]

_OFFICE_RE = re.compile(r"\b(?:Presidente|Diretora?|Ministr[oa]|(?:Sub)?secret[áa]ri[oa]|Superintendente|Gerente)\b", re.I)
_SIGNED_RE = re.compile(r"(?:Original\s+)?assinado\s+(?:eletronicamente\s+|digitalmente\s+)?por", re.I)
#: The older joint acts say below the signatures where they were published.
_NOTE_RE = re.compile(r"\(?\s*Publicad[ao] no D\.?\s?O\.?\s?U\.? de \d.{0,45}", re.I)
#: The free space between the columns, in points, and the most lines a signature takes.
_GUTTER, _ROWS = 9, 6


def _columns(lines, texts) -> tuple[list[str], list[str]] | None:
    """Split the lines at a space that no word crosses; ``texts`` are the same lines, with the spaces of the file."""
    starts = sorted({word[0] for line in lines for word in line})
    width, right = max((right - max(word[2] for line in lines for word in line if word[0] < right), right) for right in starts[1:])
    # The first line has both names, or both notes of signature.
    if width < _GUTTER or not lines[0][0][0] < right <= lines[0][-1][0]:
        return None
    sides: list[list[str]] = [[], []]
    for line, text in zip(lines, texts):
        # Small capitals split a word of the position data in two, so the text comes from the line itself.
        size, position = sum(len(word[4]) for word in line if word[0] < right), 0
        while size:
            size -= not text[position].isspace()
            position += 1
        for side, part in zip(sides, (text[:position], text[position:])):
            if part.strip():
                side.append(" ".join(part.split()))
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
    written = page.rstrip().split("\n")
    if lines and _NOTE_RE.fullmatch(" ".join(written[-1].split())) and "".join(written[-1].split()) == "".join(word[4] for word in lines[-1]):
        note = " ".join(written.pop().split())
        lines.pop()
        above = split_signers("\n".join(written), [word for line in lines for word in line])
        return page if above == "\n".join(written) else f"{above}\n\n{note}"
    for size in range(min(_ROWS, len(lines)), 1, -1):
        block = lines[-size:]
        # A department may have a number ("Acompanhamento de Empresas 5"); any other number may be a value.
        if any(re.search(r"\d", word[4]) and not (len(word[4]) == 1 and before and before[4] == "Empresas")
               for line in block for before, word in zip([None, *line], line)):
            continue
        written = [line for line in page.split("\n") if line.strip()][-size:]
        if ["".join(line.split()) for line in written] != ["".join(word[4] for word in line) for line in block]:
            continue
        columns = _columns(block, written)
        if columns is None:
            continue
        rest, left = page.rstrip().split("\n"), size
        while left:
            left -= bool(rest.pop().strip())
        return "\n".join([*rest, "", "\n\n".join(entry for column in columns for entry in _entries(column))])
    return page
