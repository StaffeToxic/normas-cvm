"""Pages of the public hearings and consultations: the call, its phase and the act that resulted.

The comments sent by the participants are never read: not their files, not the
names in their links. Only the address of the official page is kept.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

from . import document as page_tree
from .document import DocumentParseError

__all__ = ["consultation_identity", "parse_consultation_page"]

PHASES = {"aberta para manifestacoes": "aberta", "em analise": "em análise", "norma publicada": "norma publicada",
          "encerrada sem edicao de norma": "encerrada sem norma"}
_SECTIONS = {"edital", "tema", "prazo para manifestacao", "fase", "manifestacoes recebidas", "relatorio", "anexos", "norma editada", "norma proposta"}
_TITLE_RE = re.compile(r"(Audiência|Consulta) Pública ([A-Z]{3}(?:/[A-Z]{3})*) (?:N[º°o.]*\s*)?(\d{1,3})/(\d{4}|\d{2})", re.I)
#: The call itself is named after the consultation; the files listed with it are its annexes.
_CALL_RE = re.compile(r"\s*(?:Edital\b|(?:Audiência|Consulta) Pública\b|S(?:DM|NC)\b)", re.I)


def consultation_identity(title: str) -> tuple[str | None, str | None, str | None, str | None]:
    """Read the type, the unit, the number and the year of a consultation; its page has no other date."""
    found = _TITLE_RE.fullmatch(" ".join(title.split()))
    if found is None:
        return None, None, None, None
    year = found[4] if len(found[4]) == 4 else "20" + found[4]
    return ("audiencia-publica" if found[1].lower().startswith("a") else "consulta-publica"), found[2].upper(), str(int(found[3])), year


def _sections(article) -> dict[str, list]:
    """Return the nodes below each heading, in the order of the page."""
    found: dict[str, list] = {}
    current = None

    def walk(node) -> None:
        nonlocal current
        for child in node.children:
            if isinstance(child, str):
                continue
            if child.tag == "p":
                heading = page_tree._collapse(page_tree._normalize(page_tree._text(child)))
                if heading in _SECTIONS and page_tree._find_first(child, "b") is not None:
                    current = heading
                    found.setdefault(current, [])
                    continue
            if current is not None and child.tag in ("p", "a"):
                found[current].append(child)
            if child.tag != "a":
                walk(child)

    walk(article)
    return found


def _links(nodes, base: str) -> list[dict]:
    """Return each file of a section once; the page repeats every link in an icon without text."""
    links: dict[str, str] = {}
    for node in nodes:
        for anchor in ([node] if node.tag == "a" else page_tree._anchors(node)):
            url = urljoin(base, page_tree._href(anchor)).split("#")[0]
            if urlsplit(url).scheme in ("http", "https") and "download" not in anchor.classes():
                links.setdefault(url, page_tree._anchor_label(anchor))
    return [{"url": url, "label": label, "format": page_tree._artifact_format(url)} for url, label in links.items()]


def parse_consultation_page(html: str, url: str) -> dict[str, object]:
    """Parse one page into the same fields as the page of an act, plus those of a draft."""
    parser = page_tree._TreeParser()
    parser.feed(html)
    parser.close()
    article = page_tree._find_first(parser.root, "article", "contentTextoGeral")
    heading = article and page_tree._find_first(article, "h2")
    if heading is None:
        raise DocumentParseError("central consultation article was not found")
    title = page_tree._text(heading)
    kind, unit, number, _ = consultation_identity(title)
    sections = _sections(article)
    phase = " ".join(page_tree._text(node) for node in sections.get("fase", ()))
    phase = PHASES.get(page_tree._collapse(page_tree._normalize(phase)))
    # Once the act is published, some pages keep it below "Norma proposta".
    acts = [(name, link) for name in ("editada", "proposta") if name == "editada" or phase == "norma publicada"
            for link in _links(sections.get("norma " + name, ()), url)]
    topic = " ".join(filter(None, (page_tree._text(node) for node in sections.get("tema", ()) if node.tag == "p")))
    listed = [link for link in _links(sections.get("edital", ()), url) if link["format"]]
    calls = [link for link in listed if _CALL_RE.match(link["label"])] if len(listed) > 1 else listed
    annexes = [link for link in listed if link not in calls]
    for name in ("relatorio", "anexos"):
        annexes += [link for link in _links(sections.get(name, ()), url) if link["format"]]
    return {
        "title": title, "type": kind, "number": number, "unit": unit, "date": None,
        "revoked": None, "revocation_evidence": None,
        "artifacts": [{**call, "version": page_tree.VERSION_ORIGINAL} for call in calls],
        "annexes": annexes,
        "phase": phase,
        "resulted_in": [{"title": link["label"], "url": link["url"], "context": f"Norma {name}: {link['label']}"}
                        for name, link in acts],
        "submissions_url": url if "manifestacoes recebidas" in sections else None,
        "relations": {"altered_by": [], "revoked_by": []},
        "document_metadata": {"ementa": topic or None, "publication": None, "data_publication": None, "edition": None},
    }
