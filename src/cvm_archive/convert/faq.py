"""Conversion of a page of questions and answers of the CVM portal.

Only the list of questions is read: the search form around it shows the time
each search took, so the bytes of the page change on every visit.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from urllib.parse import urljoin

from cvm_archive.models import Conversion
from cvm_archive.normalize.text import _escape_inline, bold_device_markers, collapse_whitespace, escape_leading_list_marker

__all__ = ["convert_faq"]

_BLOCKS = {"p", "div", "li", "ul", "ol", "br", "section", "article"}
_UNSUPPORTED = {"table", "img", "iframe", "object", "video", "h1", "h2", "h3", "h4", "h5", "h6", "del", "s", "strike"}


class _Reader(HTMLParser):
    """Collect ``(is question, plain text, Markdown)`` for each block of the list."""

    def __init__(self, url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.url, self.blocks, self.unsupported = url, [], False
        self.depth = 0
        self.question = False
        self.href: str | None = None
        self.plain, self.marked = "", ""

    def flush(self) -> None:
        plain = collapse_whitespace(self.plain)
        if plain:
            self.blocks.append((self.question, plain, collapse_whitespace(self.marked)))
        self.plain = self.marked = ""

    def handle_starttag(self, tag, attrs) -> None:
        attributes = dict(attrs)
        if tag == "section":
            self.depth += 1
        if not self.depth:
            return
        if tag in _UNSUPPORTED or "line-through" in (attributes.get("style") or ""):
            self.unsupported = True
        if tag in _BLOCKS:
            self.flush()
            if tag != "br":
                self.question = tag == "p" and attributes.get("class") == "pergunta"
        elif tag == "a" and attributes.get("href"):
            self.href = urljoin(self.url, attributes["href"].strip())
            self.marked += "["

    def handle_endtag(self, tag) -> None:
        if not self.depth:
            return
        if tag == "a" and self.href is not None:
            self.marked += f"](<{self.href}>)"
            self.href = None
        elif tag in _BLOCKS:
            self.flush()
            self.question = False
        if tag == "section":
            self.depth -= 1

    def handle_data(self, data) -> None:
        if self.depth:
            self.plain += data
            self.marked += _escape_inline(data)


def convert_faq(html: str, url: str) -> Conversion:
    """Write each question as a heading, with its answer below."""
    start = html.rfind("<section", 0, max(html.find('class="pergunta"'), 0))
    if start < 0:
        return Conversion(source_text="", markdown="", pending_reason="perguntas-nao-encontradas")
    reader = _Reader(url)
    reader.feed(html[start:html.find("</section>", start) + len("</section>")])
    reader.close()
    # The name of the subject comes before each question; it is the title of the document.
    subjects = [blocks[0] for blocks in zip(reader.blocks, reader.blocks[1:]) if blocks[1][0] and not blocks[0][0]][:1]
    blocks = [block for block in reader.blocks if block not in subjects]
    if reader.unsupported or not blocks or not blocks[0][0]:
        return Conversion(source_text="", markdown="", pending_reason="revisao-manual-perguntas")
    markdown = "\n\n".join("## " + marked if question else bold_device_markers(escape_leading_list_marker(marked)) for question, _, marked in blocks)
    return Conversion(source_text="\n\n".join(plain for _, plain, _ in blocks), markdown=markdown)
