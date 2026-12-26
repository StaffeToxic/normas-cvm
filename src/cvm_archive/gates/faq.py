"""Compare published questions and answers with the page, without the converter."""

from __future__ import annotations

import re
from html import unescape
from urllib.parse import urljoin

__all__ = ["check_faq", "faq_subject"]


def _list(html: str) -> str:
    match = re.search(r'<section(?:(?!<section).)*?class="pergunta".*?</section>', html, re.S)
    return match[0] if match else ""


def _letters(text: str) -> str:
    return "".join(text.replace("\xa0", " ").split())


def faq_subject(html: str) -> str | None:
    """Return the subject printed before every question, if it is only one."""
    found = {" ".join(unescape(text).split()) for text in re.findall(r"<article>\s*<p>([^<]*)</p>", _list(html))}
    return found.pop() if len(found) == 1 else None


def check_faq(html: str, markdown: str, url: str) -> tuple[str, ...]:
    """Require every question, answer and link of the page, in order."""
    listed, failures = _list(html), []
    if not listed or faq_subject(html) is None:
        return ("faq-not-found",)
    listed = re.sub(r"<article>\s*<p>[^<]*</p>", "", listed)
    if re.search(r"<(?:table|img|iframe|del|strike|s)\b|line-through|display\s*:\s*none", listed, re.I):
        failures.append("faq-unsupported-content")
    questions = [_letters(unescape(re.sub(r"<[^>]*>", "", text))) for text in re.findall(r'<p class="pergunta">(.*?)</p>', listed, re.S)]
    links = [urljoin(url, unescape(target).strip()) for target in re.findall(r'<a\b[^>]*\bhref="([^"]+)"', listed)]
    if re.findall(r"\]\(<([^>]*)>\)", markdown) != links:
        failures.append("faq-links")
    plain = re.sub(r"(?<!\\)\[((?:\\.|[^\]\\])*)\]\(<[^>]*>\)", r"\1", markdown)
    plain = [re.sub(r"\*\*|\\(?=[^\w\s])", "", line) for line in plain.splitlines()]
    if [_letters(line[3:]) for line in plain if line.startswith("## ")] != questions:
        failures.append("faq-questions")
    if _letters("".join(line.removeprefix("## ") for line in plain)) != _letters(unescape(re.sub(r"<[^>]*>", "", listed))):
        failures.append("faq-text")
    return tuple(failures)
