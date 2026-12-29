"""Official CVM document pages: epigraph, metadata, artifacts and relations."""

from __future__ import annotations

import html as html_module
import re
import unicodedata
from datetime import date as calendar_date
from html.parser import HTMLParser
from pathlib import PurePosixPath
from urllib.parse import urljoin, urlsplit, urlunsplit

from .catalog import UnsupportedCategoryError

METADATA_CATEGORIES = frozenset({"resolucoes", "instrucoes", "deliberacoes", "pareceres-orientacao", "oficios-circulares",
                                 "notas-explicativas", "decisoes-conjuntas", "portarias"})

VERSION_ORIGINAL = "publicação original"
VERSION_CONSOLIDATED = "consolidada"

_VOID_TAGS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
)
_SKIP_TEXT_TAGS = frozenset({"script", "style"})
_BLOCK_TAGS = frozenset(
    {"p", "div", "li", "ul", "ol", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article"}
)
_MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
_JAVA_DATE_RE = re.compile(
    r"\b(?:mon|tue|wed|thu|fri|sat|sun)\s+([a-z]{3})\s+(\d{1,2})\s+"
    r"\d{2}:\d{2}:\d{2}\s+\S+\s+(\d{4})\b",
    re.IGNORECASE,
)
_NUMERIC_DATE_RE = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{2,4})\b")
_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_PUBLICATION_RE = re.compile(r"^\(?\s*(?:publicad|retificad|republicad)", re.IGNORECASE)
_RELATION_STOP_RE = re.compile(
    r"\b(?:alterad[oa]s?|revogad[oa]s?\s+(?:pela|pelo|por)|audiencias\s+publicas)\b",
    re.IGNORECASE,
)
_EPIGRAPH_TYPES = (
    ("parecer-de-orientacao", r"parecer\s+de\s+orientacao"),
    # Joint resolutions and notices are listed, and numbered, with the joint decisions.
    ("decisao-conjunta", r"(?:decisao|resolucao|comunicado)\s+conjunt[ao]"),
    ("oficio-circular", r"oficio[\s-]+circular"),
    ("nota-explicativa", r"nota\s+explicativa"),
    ("resolucao", r"resolucao"),
    ("instrucao", r"instrucao"),
    ("deliberacao", r"deliberacao"),
    ("portaria", r"portaria"),
)
_TYPE_NUMBER_RE = re.compile(r"(?:cvm\s+)?(?:n[.º°o]*\s*)?(\d+)", re.IGNORECASE)
_STATUS_SUFFIX_RE = re.compile(r"\s*\((?:revogad[ao]|em\s+vigor)\)\s*$", re.IGNORECASE)
_SUPPORTED_FORMATS = {
    ".htm": "html",
    ".html": "html",
    ".pdf": "pdf",
    ".docx": "docx",
    ".doc": "doc",
    ".rtf": "doc",
    ".xlsx": "xlsx",
}


class DocumentParseError(ValueError):
    """The official document page does not expose a trustworthy central act."""


class DocumentConflictError(DocumentParseError):
    """Contradictory official statements remain available for coverage evidence."""

    def __init__(self, message, *, source_url, claims, identity):
        super().__init__(message)
        self.source_url, self.claims, self.identity = source_url, claims, identity


class _Node:
    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag: str, attrs: dict[str, str], parent: _Node | None = None) -> None:
        self.tag = tag
        self.attrs = attrs
        self.children: list[_Node | str] = []
        self.parent = parent

    def classes(self) -> list[str]:
        return self.attrs.get("class", "").split()


class _TreeParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("#document", {})
        self.current = self.root

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag.lower(), {key.lower(): value or "" for key, value in attrs}, self.current)
        self.current.children.append(node)
        if tag.lower() not in _VOID_TAGS:
            self.current = node

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag.lower(), {key.lower(): value or "" for key, value in attrs}, self.current)
        self.current.children.append(node)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        node: _Node | None = self.current
        while node is not None and node.tag != tag:
            node = node.parent
        if node is not None and node.parent is not None:
            self.current = node.parent

    def handle_data(self, data: str) -> None:
        self.current.children.append(data)


def _collapse(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split())


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).lower()


def _text(node: _Node, breaks: bool = False) -> str:
    parts: list[str] = []

    def walk(current: _Node | str) -> None:
        if isinstance(current, str):
            parts.append(current)
            return
        if current.tag in _SKIP_TEXT_TAGS:
            return
        if current.tag == "br":
            parts.append("\n" if breaks else " ")
            return
        if current.tag in _BLOCK_TAGS:
            parts.append(" ")
        for child in current.children:
            walk(child)
        if current.tag in _BLOCK_TAGS:
            parts.append(" ")

    walk(node)
    raw = "".join(parts).replace("\xa0", " ")
    if not breaks:
        return _collapse(raw)
    return "\n".join(line for line in (_collapse(part) for part in raw.split("\n")) if line)


def _find_all(node: _Node, tag: str, class_token: str | None = None) -> list[_Node]:
    found: list[_Node] = []
    for child in node.children:
        if not isinstance(child, _Node):
            continue
        if child.tag == tag and (class_token is None or class_token in child.classes()):
            found.append(child)
        found.extend(_find_all(child, tag, class_token))
    return found


def _find_first(node: _Node, tag: str, class_token: str | None = None) -> _Node | None:
    for child in node.children:
        if not isinstance(child, _Node):
            continue
        if child.tag == tag and (class_token is None or class_token in child.classes()):
            return child
        nested = _find_first(child, tag, class_token)
        if nested is not None:
            return nested
    return None


def _direct(node: _Node, tag: str) -> list[_Node]:
    return [child for child in node.children if isinstance(child, _Node) and child.tag == tag]


def _anchors(node: _Node) -> list[_Node]:
    return _find_all(node, "a")


def _href(node: _Node) -> str:
    return html_module.unescape(node.attrs.get("href", "")).strip()


def _anchor_label(node: _Node) -> str:
    label = _text(node)
    if label:
        return label
    parent = node.parent
    while parent is not None:
        if parent.tag in {"td", "tr"}:
            row = _text(parent)
            if row:
                return row
        parent = parent.parent
    label = html_module.unescape(node.attrs.get("title", "")).strip()
    if label and _normalize(label) != "download":
        return label
    return PurePosixPath(urlsplit(_href(node)).path).name


def _parse_date(value: str) -> str | None:
    match = _JAVA_DATE_RE.search(value)
    if match is not None:
        month = _MONTHS.get(match.group(1).lower())
        if month is not None:
            try:
                return calendar_date(int(match.group(3)), month, int(match.group(2))).isoformat()
            except ValueError:
                return None
    match = _ISO_DATE_RE.search(value)
    if match is not None:
        try:
            return calendar_date(int(match.group(1)), int(match.group(2)), int(match.group(3))).isoformat()
        except ValueError:
            return None
    match = _NUMERIC_DATE_RE.search(value)
    if match is not None:
        year = int(match.group(3))
        if year < 100:
            year += 2000 if year < 70 else 1900
        try:
            return calendar_date(year, int(match.group(2)), int(match.group(1))).isoformat()
        except ValueError:
            return None
    return None


def _epigraph(epigraph: str) -> tuple[str, str | None]:
    normalized = _collapse(_normalize(epigraph))
    for name, pattern in _EPIGRAPH_TYPES:
        match = re.match(pattern + r"\b", normalized)
        if match is None:
            continue
        remainder = normalized[match.end() :]
        number_match = _TYPE_NUMBER_RE.search(remainder)
        return name, number_match.group(1) if number_match is not None else None
    raise DocumentParseError(f"unrecognised document epigraph: {epigraph!r}")


def letter_identity(epigraph: str) -> tuple[str | None, str | None, str | None]:
    """Read the units, the number and the year of a circular letter; the number restarts every year in each unit.

    Titles vary, as in "Ofício Circular CVM/SEP 06/26" and "Ofício-Circular nº 4/2026/CVM/SMI".
    A title with anything else in it is not understood, and the letter stays without identity.
    """
    rest = re.sub(r"(?i)^of[íi]cio[\s/-]*circular(?:[\s-]*conjunto)?", "", epigraph.strip().replace("\u00ad", "-"))
    number = re.search(r"(?<!\d)(\d{1,4})\s*/\s*(\d{4}|\d{2})(?!\d)", rest)
    annual = re.search(r"(?i)\banual[\s-]+(\d{4})\b", rest)
    found = number or annual
    if found is None or number and annual:
        return None, None, None
    rest = rest[:found.start()] + " " + rest[found.end():]
    rest = re.sub(r"(?i)\bn\s*[.ºo°]+\s*(?=\s|$)|\bCVM\b", " ", rest)
    units = [unit for unit in re.split(r"[\s/]+|-(?!\d)", rest) if unit]
    if not units or any(re.fullmatch(r"[A-Z]{3,5}(?:-\d)?", unit) is None for unit in units):
        return None, None, None
    return "/".join(units), number[1] if number else None, _full_year(found[found.lastindex])


def joint_identity(title: str) -> tuple[str | None, str | None, str | None]:
    """Read the other body, the number and the year of a joint act; each body has its own numbers."""
    found = re.fullmatch(r"(?i:(?:decis[ãa]o|resolu[çc][ãa]o|comunicado)\s+conjunt[ao])\s+([A-Z]+)/CVM\s+(\d{1,3})/(\d{4}|\d{2})", title.strip())
    return (found[1], str(int(found[2])), _full_year(found[3])) if found else (None, None, None)


def note_number(title: str) -> str | None:
    """Return the number of an explanatory note, or the act it explains: notes since 1984 have no number of their own."""
    found = re.fullmatch(r"(?i:nota\s+explicativa)(?:\s+[àa]\s+(Instrução|Resolução|Deliberação))?\s+CVM\s+(\d+)", title.strip())
    return (f"{found[1]} " if found[1] else "") + str(int(found[2])) if found else None


def ordinance_identity(title: str) -> tuple[str | None, str | None, str | None]:
    found = re.fullmatch(r"(?i:portaria)\s+CVM/([A-Z]+)\s+N[º°o.]*\s*(\d+)/(\d{4})", title.strip())
    return (found[1], str(int(found[2])), found[3]) if found else (None, None, None)


def _full_year(year: str) -> str:
    return year if len(year) == 4 else ("20" if int(year) < 70 else "19") + year


def _publication_date(publication: str | None) -> str | None:
    if not publication:
        return None
    match = _NUMERIC_DATE_RE.search(publication)
    if match is None:
        return None
    year = int(match.group(3))
    if year < 100:
        year += 2000 if year < 70 else 1900
    try:
        return calendar_date(year, int(match.group(2)), int(match.group(1))).isoformat()
    except ValueError:
        return None


def _edition(publication: str | None) -> str | None:
    if not publication:
        return None
    match = re.search(r"edi[cç][aã]o\s*(?:n[.º°o]*\s*)?(\d+)", publication, re.IGNORECASE)
    return match.group(1) if match is not None else None


def _artifact_format(url: str) -> str | None:
    suffix = PurePosixPath(urlsplit(url).path).suffix.lower()
    return _SUPPORTED_FORMATS.get(suffix)


def _is_html_artifact(url: str, label: str) -> bool:
    suffix = PurePosixPath(urlsplit(url).path).suffix.lower()
    if suffix == ".htm":
        return True
    if suffix != ".html":
        return True
    normalized = _normalize(label)
    return "[html]" in normalized or "integral" in normalized or "consolid" in normalized or "republic" in normalized


def _matches_own_number(url: str, number: str | None) -> bool:
    if number is None:
        return True
    stem = _normalize(PurePosixPath(urlsplit(url).path).stem)
    match = re.search(r"(?:resol|inst|deli|pare|oc)[-_]?0*(\d{1,4})", stem)
    if match is None:
        return True
    # The number of an explanatory note may name the act it explains, as in "Instrução 617".
    return match.group(1).lstrip("0") == re.sub(r"\D", "", number).lstrip("0")


def _inside_relation(anchor: _Node, content: _Node) -> bool:
    node = anchor.parent
    while node is not None and node is not content:
        if node.tag == "p":
            normalized = _collapse(_normalize(_text(node)))
            if _RELATION_STOP_RE.search(normalized):
                return True
        node = node.parent
    return False


def _artifact_version(url: str, label: str, publication: str | None = None) -> str | None:
    haystack = _normalize(f"{url} {label}")
    normalized_label = _normalize(label)
    if "republic" in haystack:
        return None
    if "original" in normalized_label and "consolid" in haystack:
        return None
    if "consolid" in haystack:
        return VERSION_CONSOLIDATED
    if "sem marcas" in haystack or "semmarcas" in haystack:
        return None
    if publication and "republic" in _normalize(publication) and "original" not in normalized_label:
        return None
    return VERSION_ORIGINAL


def _parse_metadata(content: _Node, date_text: str | None) -> dict[str, str | None]:
    ementa_lines: list[str] = []
    publication_lines: list[str] = []
    stopped = False
    for paragraph in _direct(content, "p"):
        text = _text(paragraph, breaks=True)
        if not text:
            continue
        if any(re.fullmatch(r"\[(?:HTML|PDF|DOCX?)\]", _text(anchor), re.I) for anchor in _anchors(paragraph)):
            break
        if date_text is not None and _parse_date(text) == date_text:
            continue
        normalized = _collapse(_normalize(text))
        if _RELATION_STOP_RE.search(normalized):
            break
        for line in text.split("\n"):
            if _PUBLICATION_RE.match(line) or "no dou de" in _normalize(line):
                publication_lines.append(line)
            elif not publication_lines:
                ementa_lines.append(line)
            else:
                stopped = True
                break
        if stopped:
            break

    publication = "; ".join(publication_lines) if publication_lines else None
    return {
        "ementa": " ".join(ementa_lines) if ementa_lines else None,
        "publication": publication,
        "data_publication": _publication_date(publication),
        "edition": _edition(publication),
    }


_NOTICE_RE = re.compile(
    r"(?:(?P<qualifier>nao|parcialmente)\s+)?(?P<kind>alterad[oa]s?|revogad[oa]s?)"
    r"(?:,?\s+em\s+parte,?)?\s+(?:pel[oa]s?|por)\s+"
)


def _relation_prefix(paragraph: _Node, target: _Node) -> str:
    parts = []
    def walk(node):
        if node is target:
            return True
        if isinstance(node, str):
            parts.append(node)
        elif node.tag not in _SKIP_TEXT_TAGS:
            if node.tag in _BLOCK_TAGS:
                parts.append(" ")
            for child in node.children:
                if walk(child):
                    return True
        return False
    walk(paragraph)
    return _collapse(_normalize("".join(parts))) + " "


def _parse_relations(content: _Node) -> tuple[list[dict[str, str]], list[dict[str, str]], str | None]:
    altered_by: list[dict[str, str]] = []
    revoked_by: list[dict[str, str]] = []
    revocation_evidence: str | None = None
    altered_seen: set[tuple[str, str]] = set()
    revoked_seen: set[tuple[str, str]] = set()

    for paragraph in _find_all(content, "p"):
        context = _text(paragraph)
        if not context:
            continue
        normalized = _collapse(_normalize(context))
        if _NOTICE_RE.match(normalized + " ") is None:
            continue
        for anchor in _anchors(paragraph):
            raw_href = _href(anchor)
            if not raw_href or raw_href.startswith(("#", "javascript:", "mailto:", "tel:")):
                continue
            notices = list(_NOTICE_RE.finditer(_relation_prefix(paragraph, anchor)))
            if not notices or notices[-1]["qualifier"] == "nao":
                continue
            notice = notices[-1]
            is_revoked = notice["kind"].startswith("revogad")
            url = urljoin(content.attrs.get("_base", ""), raw_href)
            if urlsplit(url).scheme not in {"http", "https"}:
                continue
            title = _anchor_label(anchor)
            target = revoked_by if is_revoked else altered_by
            seen = revoked_seen if is_revoked else altered_seen
            key = (url, title)
            if key in seen:
                continue
            seen.add(key)
            target.append({"title": title, "url": url, "context": context})
        for notice in _NOTICE_RE.finditer(normalized + " "):
            if (notice["kind"].startswith("revogad") and notice["qualifier"] is None
                    and "em parte" not in notice[0] and revocation_evidence is None):
                revocation_evidence = context

    return altered_by, revoked_by, revocation_evidence


def parse_document_page(html: str, url: str, category: str) -> dict[str, object]:
    """Parse one official metadata page without approving any linked integral text."""
    if category not in METADATA_CATEGORIES:
        raise UnsupportedCategoryError(f"unsupported metadata category {category!r}")
    if not isinstance(html, str):
        raise TypeError("document HTML must be text")
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("document URL must be an absolute HTTP(S) URL")

    parser = _TreeParser()
    parser.feed(html)
    parser.close()

    article = _find_first(parser.root, "article", "contentTextoGeral")
    if article is None:
        raise DocumentParseError("central document article was not found")
    heading = _find_first(article, "h2")
    if heading is None:
        raise DocumentParseError("document epigraph (h2) was not found")

    epigraph_text = _text(heading)
    doc_type, number = _epigraph(epigraph_text)
    title = _STATUS_SUFFIX_RE.sub("", epigraph_text).strip()
    unit = None
    readers = {"oficio-circular": letter_identity, "decisao-conjunta": joint_identity, "portaria": ordinance_identity}
    if doc_type in readers:
        unit, number, title_year = readers[doc_type](title)
    elif doc_type == "nota-explicativa":
        number = note_number(title)
    content = _find_first(article, "section", "contentArticle") or article
    content.attrs["_base"] = url

    date_text: str | None = None
    revoked: bool | None = None
    revocation_evidence: str | None = None
    for paragraph in _direct(content, "p"):
        paragraph_text = _text(paragraph)
        if not paragraph_text:
            continue
        # A date embedded in an ementa or DOU notice is not the act's date.
        if not (_JAVA_DATE_RE.fullmatch(paragraph_text) or
                _NUMERIC_DATE_RE.fullmatch(paragraph_text) or
                _ISO_DATE_RE.fullmatch(paragraph_text)):
            continue
        candidate = _parse_date(paragraph_text)
        if candidate is not None:
            date_text = candidate
            break

    if unit is not None and date_text is not None and date_text[:4] != title_year:
        unit = number = None

    metadata = _parse_metadata(content, date_text)
    altered_by, revoked_by, explicit_evidence = _parse_relations(content)

    epigraph_status = bool(re.search(r"\((?:revogad[ao])\)", _normalize(epigraph_text)))
    if epigraph_status or explicit_evidence is not None:
        revoked = True
        revocation_evidence = explicit_evidence or epigraph_text

    negative_evidence = (
        epigraph_text if re.search(r"\(em\s+vigor\)", _normalize(epigraph_text)) else None
    )
    for paragraph in _find_all(content, "p"):
        normalized = _collapse(_normalize(_text(paragraph)))
        if re.fullmatch(r"nao\s+(?:foi\s+)?revogad[ao][.!]?", normalized):
            negative_evidence = _text(paragraph)
            break

    if negative_evidence is not None:
        if revoked is True:
            raise DocumentConflictError(
                "conflicting explicit revocation evidence on official page", source_url=url,
                claims=(revocation_evidence, negative_evidence),
                identity={"type": doc_type, "number": number, "date": date_text, "unit": unit},
            )
        revoked = False
        revocation_evidence = negative_evidence

    artifacts: list[dict[str, object]] = []
    artifact_seen: set[str] = set()
    for anchor in _anchors(content):
        raw_href = _href(anchor)
        if not raw_href or raw_href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        absolute = urljoin(url, raw_href)
        parts = urlsplit(absolute)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            continue
        absolute = urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))
        label = _anchor_label(anchor)
        artifact_format = _artifact_format(absolute)
        if artifact_format is None:
            continue
        if not _is_html_artifact(absolute, label):
            continue
        if _inside_relation(anchor, content):
            continue
        if not _matches_own_number(absolute, number):
            continue
        if absolute in artifact_seen:
            continue
        artifact_seen.add(absolute)
        version = _artifact_version(absolute, label, metadata["publication"])
        item = {
                "url": absolute,
                "format": artifact_format,
                "version": version,
                "label": label,
            }
        if version is None:
            item["pending_reason"] = (
                "republicacao-parcial" if "em parte" in _normalize(label)
                else "republicacao-revisao-manual" if "republic" in _normalize(label + absolute + (metadata["publication"] or ""))
                else "versao-ambigua"
            )
        artifacts.append(item)

    return {
        "title": title,
        "type": doc_type,
        "number": number,
        "unit": unit,
        "date": date_text,
        "revoked": revoked,
        "revocation_evidence": revocation_evidence,
        "artifacts": artifacts,
        "relations": {"altered_by": altered_by, "revoked_by": revoked_by},
        "document_metadata": metadata,
    }
