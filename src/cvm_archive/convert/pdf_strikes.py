"""Keep the text a PDF strikes out, which consolidated acts use for revoked wording.

The strike is a line drawn across the middle of the words. Text extraction does
not show it, so the words are compared with the lines drawn on the page.
"""

from __future__ import annotations

import html
import re

__all__ = ["UnclearStrike", "mark_struck", "struck_characters", "without_strikes"]


class UnclearStrike(ValueError):
    """A line covers only part of a word, or the struck words cannot be placed in the text."""


def _crosses(line, word) -> float:
    """Return how much of the word, in points, runs along the line at half height."""
    left, top, right, bottom = word[:4]
    middle, height = (line[1] + line[3]) / 2, bottom - top
    if line[2] - line[0] <= line[3] - line[1] or not top + 0.3 * height < middle < top + 0.75 * height:
        return 0.0
    return max(0.0, min(right, line[2]) - max(left, line[0]))


def _spans(word, lines) -> list[list[float]]:
    """Return the parts of the word that are struck out, from left to right."""
    left, _, right, _, text = word
    lines = [line for line in lines if _crosses(line, word)]
    # The raised ordinal of "Nº" is underlined at this height, and so are the signs of symbol fonts.
    if re.search(r"[ºª°]\W*$", text) and all(line[0] > left + 0.35 * (right - left) for line in lines):
        return []
    if re.fullmatch(r"[\ue000-\uf8ff•▪−]+", text) and all(line[0] > left - 2 and line[2] < right + 2 for line in lines):
        return []
    spans: list[list[float]] = []
    for start, end in sorted((max(left, line[0]), min(right, line[2])) for line in lines):
        if spans and start - spans[-1][1] < 1:
            spans[-1][1] = max(spans[-1][1], end)
        else:
            spans.append([start, end])
    # What is left is the end of a line drawn for the neighbor.
    return [span for span in spans if span[1] - span[0] >= 1]


def without_strikes(lines, words) -> list:
    """Return the lines that are not strikes, so that they can be read as table borders."""
    return [line for line in lines
            if sum(_crosses(line, word) for word in words) < 0.5 * (line[2] - line[0]) or line[2] - line[0] <= line[3] - line[1]]


def struck_characters(words, lines, read=None) -> tuple[str, list[bool]]:
    """Return the characters of the words, without spaces, and whether each one is struck.

    ``read(word, left, right)`` returns the characters of a word between two
    positions, which tells the struck ones when a line covers only a part.
    """
    text, flags = "", []
    for word in words:
        characters, (left, right) = "".join(word[4].split()), (word[0], word[2])
        text += characters
        spans = _spans(word, lines)
        if not spans or (spans[0][0] - left < 1 and right - spans[-1][1] < 1 and len(spans) == 1):
            flags += [bool(spans)] * len(characters)
            continue
        if read is None:
            raise UnclearStrike("partly struck word")
        edges = [left, *(edge for span in spans for edge in span), right]
        # The extraction includes any character that the box touches, so the box stays 1 point inside.
        parts = [read(word, start + 1, max(start + 1.1, end - 1)) if end - start >= 1 else ""
                 for start, end in zip(edges, edges[1:])]
        if "".join(parts) != characters:
            raise UnclearStrike("partly struck word")
        flags += [index % 2 == 1 for index, part in enumerate(parts) for _ in part]
    return text, flags


_TOKENS = {False: re.compile(r"^#+ |\*\*|\\.|.", re.S), True: re.compile(r"<br>|&#?\w+;|.", re.S)}


def _wrap(tokens: list[str], kinds: str, cell: bool) -> str:
    """Wrap each run of struck tokens; ``kinds`` has S for struck, N for neutral and U for the others."""
    output, position = [], 0
    for run in re.finditer(r"S(?:[SN]*S)?", kinds):
        output += tokens[position:run.start()]
        before, content = "".join(output)[-1:], "".join(tokens[run.start():run.end()])
        after = "".join(tokens[run.end():run.end() + 1])[:1]
        # Markdown ignores tildes between a letter and a punctuation mark.
        loose = (before.isalnum() and not content[0].isalnum()) or (after.isalnum() and not content[-1].isalnum())
        output.append(f"<del>{content}</del>" if cell or loose else f"~~{content}~~")
        position = run.end()
    return "".join(output + tokens[position:])


def mark_struck(markup: str, text: str, flags: list[bool], *, cell: bool = False) -> str:
    """Mark the struck characters of formatted text; ``text`` has its characters without spaces."""
    if not any(flags):
        return markup
    position, marked = 0, []
    for line in [markup] if cell else markup.split("\n"):
        tokens, kinds = _TOKENS[cell].findall(line), []
        for token in tokens:
            shown = html.unescape(token) if cell else token.removeprefix("\\") if len(token) == 2 else token
            if token == "<br>" or shown.isspace():
                kinds.append("N" if token != "<br>" else "U")
            elif not cell and (token == "**" or re.fullmatch(r"#+ ", token)):
                kinds.append("*" if token == "**" else "U")
            else:
                if text[position:position + 1] != shown:
                    raise UnclearStrike("the struck words do not match the formatted text")
                kinds.append("S" if flags[position] else "U")
                position += 1
        # Bold that is struck from end to end stays inside the strike; otherwise it splits it.
        kinds = re.sub(r"\*([^*]*)\*", lambda bold: f"S{bold[1]}S" if set(bold[1]) <= {"S", "N"} else f"U{bold[1]}U", "".join(kinds))
        marked.append(_wrap(tokens, kinds, cell))
    if position != len(text):
        raise UnclearStrike("the struck words do not match the formatted text")
    return "\n".join(marked)
