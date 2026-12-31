"""Exhaustive catalogs, bounded collection and offline verification, one act family at a time."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import re
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from cvm_archive.convert.faq import convert_faq
from cvm_archive.convert.html import convert_html
from cvm_archive.convert.pdf import convert_pdf
from cvm_archive.fetch.client import DEFAULT_USER_AGENT, BlockedError, DisallowedError, FetchError, PoliteClient, UnreachableError
from cvm_archive.gates.fidelity import check_fidelity, read_html_text
from cvm_archive.gates.metadata import TYPES, confirmed_id, valid_date, valid_url, validate_metadata
from cvm_archive.gates.pdf import check_pdf
from cvm_archive.models import Artifact, CatalogEntry, Conversion
from cvm_archive.poppler import PopplerError, find_tool
from cvm_archive.publish.coverage import KNOWN_CONFLICT, aggregate_aliases, build_coverage, coverage_files, coverage_paths, pending_entry, validate_coverage
from cvm_archive.publish.index import build_index
from cvm_archive.publish.markdown import PublicationError, check_embedded_annexes, check_html_source, check_identity, decode_html, decode_html_bytes, document_path, embedded_annexes, parse_document, printed_date, render_document
from cvm_archive.publish.transaction import promote, safe_target
from cvm_archive.sources import DocumentConflictError, DocumentParseError, enumerate_catalog, parse_document_page
from cvm_archive.sources.catalog import SUPPORTED_CATEGORIES
from cvm_archive.sources.consultations import parse_consultation_page
from cvm_archive.sources.orientations import ORIENTATIONS, orientation_page
from cvm_archive.sources.scope import scope_reason
from cvm_archive.sources.feeds import FEED_URLS, incremental_urls, match_catalog, parse_feed


BATCH_SIZE = 50
#: A pass over the pending acts skips the published ones, so each batch covers more of the catalog.
PENDING_BATCH_SIZE = 200
KINDS = {category: next(kind for kind, value in TYPES.items() if value[2] == category) for category in SUPPORTED_CATEGORIES}
RECORD_KEYS = {"url", "title", "category", "number", "date"}


def _catalog_path(category: str) -> str:
    return f"catalogo/{category}.json"


def _json_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _read_json(data: bytes):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique)


def _catalog_entries(catalog: dict, category: str) -> list[CatalogEntry]:
    keys = {"schema_versao", "gerado_em", "metodo", "contador_divulgado", "total", "registros"}
    if (not isinstance(catalog, dict) or set(catalog) != keys or catalog["schema_versao"] != "1.0" or
            catalog["metodo"] != "enumeracao" or not isinstance(catalog["registros"], list) or
            type(catalog["total"]) is not int or catalog["total"] != len(catalog["registros"])):
        raise ValueError("invalid exhaustive catalog")
    if catalog["contador_divulgado"] is not None and catalog["contador_divulgado"] != catalog["total"]:
        raise ValueError("catalog counter disagrees with enumeration")
    if catalog["contador_divulgado"] is not None and type(catalog["contador_divulgado"]) is not int:
        raise ValueError("catalog counter must be an integer")
    if not isinstance(catalog["gerado_em"], str) or not catalog["gerado_em"].endswith("Z"):
        raise ValueError("catalog timestamp must be UTC")
    datetime.fromisoformat(catalog["gerado_em"].replace("Z", "+00:00"))
    entries = []
    for row in catalog["registros"]:
        if (not isinstance(row, dict) or set(row) != RECORD_KEYS or row["category"] != category or
                not valid_url(row["url"]) or not isinstance(row["title"], str) or not row["title"].strip() or
                row["number"] is not None and not isinstance(row["number"], str) or
                row["date"] is not None and not valid_date(row["date"])):
            raise ValueError("invalid catalog candidate")
        if category in ORIENTATIONS:
            if row["url"] not in {url for url, _, _ in ORIENTATIONS[category]}:
                raise ValueError("catalog candidate is outside the reviewed list")
        elif urlsplit(row["url"]).hostname != "conteudo.cvm.gov.br" or not urlsplit(row["url"]).path.startswith(("/legislacao/", "/audiencias_publicas/")):
            raise ValueError("catalog candidate is outside the official source")
        entries.append(CatalogEntry(**row))
    urls = [entry.url for entry in entries]
    if urls != sorted(set(urls)):
        raise ValueError("catalog is not sorted or has duplicate URLs")
    return entries


def _enumerated_catalog(client, category: str, stamp: str, first_page_urls: list[str] | None = None) -> dict:
    first = [] if first_page_urls is not None else None
    entries = sorted(enumerate_catalog(client, category, first_page=first), key=lambda entry: entry.url)
    if first_page_urls is not None:
        first_page_urls.extend(entry.url for entry in first)
    catalog = {"schema_versao": "1.0", "gerado_em": stamp, "metodo": "enumeracao",
               "contador_divulgado": None if category in ORIENTATIONS else len(entries), "total": len(entries), "registros": [asdict(entry) for entry in entries]}
    _catalog_entries(catalog, category)
    return catalog


def _metrics(client) -> dict:
    stats = getattr(client, "stats", {})
    return {"requisicoes": sum(item["requests"] for item in stats.values()),
            "falhas_http": sum(item["failures"] for item in stats.values())}


def _operational_event(args, stamp, event, **details):
    target = Path(args.cache_dir).parent / "logs" / (stamp.replace(":", "-") + ".events.jsonl")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps({"event": event, "ts": stamp, **details}, ensure_ascii=False) + "\n")


def _cached_bytes(cache_dir: Path, digest: str) -> bytes | None:
    if not cache_dir.is_dir():
        return None
    found = None
    for path in sorted(cache_dir.glob(digest + ".*")):
        if path.name.endswith(".meta.json"):
            continue
        if path.is_symlink() or path.is_junction():
            raise ValueError("cache symlinks are not accepted")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("cached bytes disagree with their digest")
        found = raw
    return found


def _poppler_ready() -> bool:
    return all(find_tool(name) for name in ("pdftotext", "pdftohtml", "pdftocairo"))


def verify_tree(root: Path, category: str = "resolucoes", *, cache_dir: Path | None = None, updates: dict[str, bytes | None] | None = None) -> dict:
    """Inspect the proposed or existing files of one family without modifying them or using HTTP."""
    machine_path, human_path = coverage_paths(category)
    folder = f"reguladores/cvm/{category}/"
    updates = updates or {}
    def read(name):
        if name in updates:
            if updates[name] is None:
                raise FileNotFoundError(name)
            return updates[name]
        return safe_target(root, name).read_bytes()
    errors, unverified = [], []
    try:
        report = _read_json(read(machine_path))
        errors.extend(validate_coverage(report))
        if not errors and report["categorias"][0]["tipo"] != KINDS[category]:
            errors.append("coverage report of another family")
        if errors:
            return {"violacoes": errors, "UNVERIFIED": unverified}
    except (OSError, ValueError, TypeError) as exc:
        return {"violacoes": [str(exc)], "UNVERIFIED": unverified}
    listed = set()
    expected_files = coverage_files(report)
    try:
        if read(human_path) != expected_files[human_path]:
            errors.append("human coverage disagrees with machine coverage")
    except OSError as exc:
        errors.append(str(exc))
    for record in report["documentos"]:
        for name in record["arquivos"]:
            listed.add(name)
            try:
                fields, body = parse_document(read(name))
                errors.extend(f"{name}: {error}" for error in validate_metadata(fields, require_evidence=False))
                if fields["id"] != record["id"] or name != document_path(fields):
                    errors.append(f"{name}: coverage identity or document path mismatch")
                if (fields["fonte_cvm"] or fields["fonte"]) not in (record["fonte_cvm"], *record["urls_alternativas"]):
                    errors.append(f"{name}: source page mismatch")
                if record["sha256_fontes"].get(fields["fonte"]) != fields["sha256_fonte"]:
                    errors.append(f"{name}: source digest missing from coverage index")
                for annex in fields["anexos"]:
                    if record["sha256_fontes"].get(annex["url"]) != annex["sha256"]:
                        errors.append(f"{name}: annex digest missing from coverage index")
                raw = _cached_bytes(cache_dir, fields["sha256_fonte"]) if cache_dir else None
                if raw is None:
                    unverified.append(f"source bytes: {fields['fonte']}")
                elif fields["formato_fonte"] == "html":
                    source = decode_html_bytes(raw)
                    errors.extend(f"{name}: {error}" for error in check_html_source(source, body, fields))
                    if fields["tipo"] != "Perguntas e Respostas":
                        errors.extend(f"{name}: {error}" for error in check_identity(read_html_text(source), fields))
                elif fields["formato_fonte"] == "pdf":
                    if not _poppler_ready():
                        unverified.append(f"PDF text (Poppler not found): {fields['fonte']}")
                    else:
                        converted = convert_pdf(raw, fields["fonte"])
                        published = Conversion(converted.source_text, body, edits=converted.edits, tables=converted.tables)
                        errors.extend(f"{name}: {error}" for error in check_pdf(raw, published))
                        errors.extend(f"{name}: {error}" for error in check_identity(converted.source_text, fields))
                        errors.extend(f"{name}: {error}" for error in check_embedded_annexes(converted.source_text, fields))
                if fields["revogada"] is not None:
                    unverified.append(f"current revocation evidence (offline): {record['fonte_cvm']}")
            except (OSError, ValueError, TypeError, KeyError, PopplerError) as exc:
                errors.append(f"{name}: {exc}")
        if cache_dir:
            for url, digest in record["sha256_fontes"].items():
                try:
                    if _cached_bytes(cache_dir, digest) is None:
                        unverified.append(f"source bytes: {url}")
                except (OSError, ValueError) as exc:
                    errors.append(f"{url}: {exc}")
    actual = {path.relative_to(root).as_posix() for path in (root / folder).rglob("*.md")}
    actual.update(name for name, data in updates.items() if name.startswith(folder) and name.endswith(".md") and data is not None)
    actual.difference_update(name for name, data in updates.items() if data is None)
    if actual != listed:
        errors.append("published files outside coverage or missing files")
    try:
        catalog_name = _catalog_path(category)
        if catalog_name in updates or safe_target(root, catalog_name).is_file():
            entries = _catalog_entries(_read_json(read(catalog_name)), category)
            for entry in entries:
                matches = [record for record in report["documentos"] if entry.url in (record["fonte_cvm"], *record["urls_alternativas"])]
                if not matches:
                    errors.append("catalog entry absent from coverage and aliases")
                elif len(matches) > 1 and all(record["id"] is not None for record in matches):
                    errors.append("catalog URL assigned to multiple confirmed identities")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        errors.append(f"catalog coverage: {exc}")
    return {"categorias": report["categorias"], "violacoes": sorted(set(errors)), "UNVERIFIED": sorted(set(unverified))}


def _read_page(artifact: Artifact, entry: CatalogEntry) -> dict:
    category = entry.category
    if category in ORIENTATIONS:
        return orientation_page(entry, artifact.url)
    if category == "audiencias-publicas":
        return parse_consultation_page(decode_html(artifact), artifact.url)
    return parse_document_page(decode_html(artifact), artifact.url, category)


def _relation(row: dict) -> dict:
    return {"id": None, "titulo": row["title"], "url": row["url"], "contexto": row["context"]}


#: Bodies that sign acts together with the CVM, by the acronym in the title.
_PARTNERS = {"BACEN": "Banco Central do Brasil", "SPC": "Secretaria de Previdência Complementar",
             "MINC": "Ministério da Cultura", "ANCINE": "Agência Nacional do Cinema"}


def _metadata(page: dict, artifact: Artifact, source_page: str, version: str, source_format: str) -> dict:
    kind = next((label for label, value in TYPES.items() if value[1] == page["type"]), None)
    if kind is None:
        raise ValueError("unconfirmed official type")
    details = page["document_metadata"]
    fields = {
        "schema_versao": "1.0", "id": confirmed_id(kind, page["number"], page["date"], page["unit"], page["title"]),
        "classe": TYPES[kind][0], "tipo": kind, "titulo": page["title"],
        "orgao": "Comissão de Valores Mobiliários", "unidade": page["unit"],
        "numero": page["number"], "data": page["date"], "revogada": page["revoked"],
        "revogada_por": [_relation(row) for row in page["relations"]["revoked_by"]],
        "alterada_por": [_relation(row) for row in page["relations"]["altered_by"]],
        "versao_texto": version, "publicacao": details["publication"],
        "data_publicacao": details["data_publication"], "edicao": details["edition"],
        "ementa": details["ementa"], "fonte": artifact.url,
        "fonte_cvm": source_page if source_page != artifact.url else None,
        "sha256_fonte": artifact.sha256, "formato_fonte": source_format, "ocr": False,
        "baixado_em": artifact.fetched_at[:10], "anexos": [],
    }
    if kind == "Decisão Conjunta":
        fields["orgao"] = f"{_PARTNERS.get(page['unit'], page['unit'])} / {fields['orgao']}"
    if fields["classe"] == "orientação":
        fields["natureza"] = None
    if fields["classe"] == "minuta":
        fields.update(fase=page["phase"], resultou_em=[_relation(row) for row in page["resulted_in"]], manifestacoes_url=page["submissions_url"])
    return fields


def _annex_candidate(artifact: dict) -> bool:
    return bool(re.search(r"(?:_anexo|_suplement|_partegeral)|^(?:Anexo|Suplementos|Parte Geral)\b",
                          artifact["url"] + "\n" + artifact["label"], re.I | re.M))


def _is_supporting(artifact: dict) -> bool:
    """Recognize a document listed with the act that is not its text: a waiver note, an explanatory note or a later declaration."""
    return bool(re.match(r"\s*(?:Justificativa\b.*\b(?:An[áa]lise\s+de\s+Impacto|AIR)|Nota\s+Explicativa|Ato\s+Declarat[óo]rio)\b", artifact["label"], re.I | re.S))


def _own_artifacts(page: dict) -> list[dict]:
    """Return the files that may be the text of the act."""
    # The summaries of these acts link other acts by their number alone, as in "204/93".
    named = {"nota-explicativa": r"\s*Nota\s+Explicativa\b", "decisao-conjunta": r"\s*(?:Decisão|Resolução|Comunicado)\s+Conjunt[ao]\b"}
    if page["type"] in named:
        return [item for item in page["artifacts"] if re.match(named[page["type"]], item["label"], re.I)]
    return [item for item in page["artifacts"] if not _is_supporting(item)]


def _is_ambiguous(page: dict) -> bool:
    """Tell whether some version still offers two files of the preferred format."""
    formats = [(item["version"], item["format"]) for item in _own_artifacts(page)]
    return any(formats.count((version, "html" if (version, "html") in formats else "pdf")) > 1
               for version in {version for version, _ in formats} - {None})


def _linked_annexes(html: str, base: str) -> list[str]:
    class Anchors(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.href, self.label, self.result = None, [], []
        def handle_starttag(self, tag, attrs):
            if tag == "a":
                self.href, self.label = dict(attrs).get("href"), []
        def handle_data(self, data):
            if self.href:
                self.label.append(data)
        def handle_endtag(self, tag):
            if tag == "a" and self.href:
                target = urljoin(base, self.href)
                path = urlsplit(target).path
                if path != urlsplit(base).path and re.match(r"\s*(?:ANEXO|SUPLEMENTO|APÊNDICE)\b", "".join(self.label), re.I):
                    self.result.append(target)
                self.href = None
    parser = Anchors()
    parser.feed(html)
    parser.close()
    return parser.result


def _same_publication(old: bytes, new: bytes, *, page_changes: bool = False) -> bool:
    previous, previous_body = parse_document(old)
    current, current_body = parse_document(new)
    for name in ("baixado_em", *(("sha256_fonte",) if page_changes else ())):
        previous.pop(name)
        current.pop(name)
    return previous == current and previous_body == current_body


def _process(entry: CatalogEntry, client, stamp: str, fetched: dict[str, Artifact], root: Path, old: dict | None, *, findings: list[dict], views: dict[str, dict]) -> tuple[dict, dict[str, bytes]]:
    record = pending_entry(entry)
    record["verificado_em"] = stamp[:10]
    scope = scope_reason(entry)
    if scope is not None:
        record["estado"], record["motivo"] = scope
        return record, {}
    def fetch(url):
        if url not in fetched:
            fetched[url] = client.fetch(url)
        artifact = fetched[url]
        record["sha256_fontes"][artifact.url] = artifact.sha256
        return artifact
    try:
        page_artifact = fetch(entry.url)
    except DisallowedError:
        record["motivo"] = "excluida-por-robots"
        return record, {}
    except FetchError as exc:
        if exc.status not in (404, 410):
            raise
        if old and old["id"] is not None:
            record = copy.deepcopy(old)
            record.update(estado="pendente", motivo="publicação original: pagina-indisponivel", verificado_em=stamp[:10])
        else:
            record.update(estado="indisponivel", motivo=f"http-{exc.status}")
        return record, {}
    if page_artifact.url != entry.url:
        record["urls_alternativas"] = [page_artifact.url]
    try:
        page = _read_page(page_artifact, entry)
    except DocumentConflictError as exc:
        identity = exc.identity
        try:
            kind = next(label for label, value in TYPES.items() if value[1] == identity["type"])
            record["id"] = confirmed_id(kind, identity["number"], identity["date"], identity["unit"])
        except (StopIteration, ValueError):
            pass
        record.update(estado="divergente", motivo="revogacao-conflitante")
        findings.append({"id": record["id"], "descricao": "Declarações oficiais incompatíveis na mesma página: " + " / ".join(exc.claims),
                         "evidencias": [exc.source_url]})
        return record, {}
    except PublicationError as exc:
        record["motivo"] = str(exc)
        return record, {}
    except DocumentParseError as exc:
        record["motivo"] = "revisao-manual: " + str(exc)
        return record, {}
    views[entry.url] = page
    try:
        kind = next(label for label, value in TYPES.items() if value[1] == page["type"])
        record["id"] = confirmed_id(kind, page["number"], page["date"], page["unit"], page["title"])
    except (StopIteration, ValueError):
        record["motivo"] = "identidade-nao-confirmada"
        return record, {}
    if TYPES[kind][2] != entry.category:
        record["motivo"] = "tipo-de-outra-familia"
        return record, {}
    artifacts = _own_artifacts(page)
    if not artifacts:
        record["motivo"] = "integra-nao-encontrada"
        return record, {}
    uncertain = [item for item in artifacts if item["version"] is None]
    files, dates = {}, {}
    pending = [("artefato " + item["url"], item["pending_reason"]) for item in uncertain]
    versions = sorted({artifact["version"] for artifact in artifacts if artifact["version"] is not None})
    for version in versions:
        variants = [item for item in artifacts if item["version"] == version]
        if any(_annex_candidate(item) for item in variants):
            pending.append((version, "anexo-revisao-manual"))
            continue
        source_format = next((name for name in ("html", "pdf") if any(item["format"] == name for item in variants)), None)
        if source_format is None:
            pending.append((version, "conversor-pendente"))
            continue
        candidates = [item for item in variants if item["format"] == source_format]
        if len(candidates) != 1:
            pending.append((version, "integra-ambigua"))
            continue
        if urlsplit(candidates[0]["url"]).hostname != "conteudo.cvm.gov.br":
            pending.append((version, "fonte-externa-revisao-manual"))
            continue
        try:
            artifact = fetch(candidates[0]["url"])
        except DisallowedError:
            pending.append((version, "excluida-por-robots"))
            continue
        except FetchError as exc:
            if exc.status not in (404, 410):
                raise
            pending.append((version, f"integra-http-{exc.status}"))
            continue
        if urlsplit(artifact.url).hostname != "conteudo.cvm.gov.br":
            pending.append((version, "fonte-externa-revisao-manual"))
            continue
        if source_format == "html":
            try:
                source = decode_html(artifact)
            except PublicationError as exc:
                pending.append((version, str(exc)))
                continue
            if entry.category == "perguntas-e-respostas":
                conversion = convert_faq(source, artifact.url)
                source_text = conversion.source_text
            elif _linked_annexes(source, artifact.url):
                pending.append((version, "anexo-revisao-manual"))
                continue
            else:
                conversion = convert_html(source, artifact.url)
                source_text = read_html_text(source)
        else:
            conversion = convert_pdf(artifact.bytes, artifact.url)
            source_text = conversion.source_text
        if conversion.pending_reason:
            pending.append((version, conversion.pending_reason))
            continue
        fields = _metadata(page, artifact, page_artifact.url, version, source_format)
        fields["anexos"] = embedded_annexes(source_text, artifact.url, artifact.sha256, source_format)
        # The act tells its own date; the page often lists the day it was published or posted.
        fields["data"] = printed_date(source_text, fields) or fields["data"]
        annexes = []
        try:
            # The report and the annexes of a consultation are cited with their hash, not copied.
            for item in page.get("annexes", ()):
                annexes.append(fetch(item["url"]))
                fields["anexos"].append({"rotulo": item["label"], "url": annexes[-1].url, "sha256": annexes[-1].sha256, "formato": item["format"]})
        except (DisallowedError, FetchError) as exc:
            if not isinstance(exc, DisallowedError) and exc.status not in (404, 410):
                raise
            pending.append((version, "anexo-indisponivel"))
            continue
        try:
            data = render_document(fields, artifact, conversion, discovered_annex_urls=tuple(annex["url"] for annex in fields["anexos"]),
                                   revocation_evidence=page["revocation_evidence"], annex_artifacts=tuple(annexes))
        except PublicationError as exc:
            pending.append((version, "portao-fidelidade: " + str(exc)))
            continue
        if dates and fields["data"] not in dates:
            pending.append((version, "data-divergente-entre-versoes"))
            continue
        dates.setdefault(fields["data"], []).append(artifact.url)
        name = document_path(fields)
        previous = safe_target(root, name)
        if previous.is_file() and _same_publication(previous.read_bytes(), data):
            data = previous.read_bytes()
        elif previous.is_file() and entry.category == "perguntas-e-respostas" and _same_publication(previous.read_bytes(), data, page_changes=True):
            # The search form prints the time it took, so the bytes differ on every visit to the same questions.
            data = previous.read_bytes()
            record["sha256_fontes"][artifact.url] = parse_document(data)[0]["sha256_fonte"]
        files[name] = data
    for date, sources in dates.items():
        if date != page["date"]:
            findings.append({"id": record["id"], "evidencias": [page_artifact.url, *sources],
                             "descricao": f"data do ato: a página da CVM declara {page['date']!r}; o texto do ato declara {date!r}; vale a data do texto"})
            # Two pages of one act are compared by the date of the act.
            views[entry.url] = {**page, "date": date}
    record["arquivos"] = sorted(files)
    if pending:
        record["motivo"] = "; ".join(version + ": " + reason for version, reason in pending) if files or len(versions) > 1 or uncertain else pending[0][1]
    elif files:
        record.update(estado="publicado", motivo=None)
    return record, files


def _pdf_needs_conversion(old: dict | None, fetched: dict[str, Artifact], root: Path, category: str) -> bool:
    """Tell whether today's converter gives another result for the same PDF bytes."""
    if not old:
        return False
    # Records left by releases that could not convert PDF, or could not see struck text in it.
    if any(reason in str(old["motivo"]) for reason in ("pdf-conversor-pendente", "tachado-nao-verificavel")):
        return True
    for name in old["arquivos"]:
        fields, body = parse_document(safe_target(root, name).read_bytes())
        if fields["formato_fonte"] == "pdf" and fields["fonte"] in fetched:
            conversion = convert_pdf(fetched[fields["fonte"]].bytes, fields["fonte"])
            if conversion.markdown.strip() != body.strip():
                return True
    waiting = [reason for reason in ("tabela-nao-reproduzida", "imagem-nao-verificada", "ocr-pendente", "tachado-ambiguo") if reason in str(old["motivo"])]
    if waiting:
        for url in old["sha256_fontes"]:
            if url in fetched and fetched[url].bytes.startswith(b"%PDF"):
                return convert_pdf(fetched[url].bytes, url).pending_reason not in waiting
    if "integra-ambigua" in str(old["motivo"]) and old["fonte_cvm"] in fetched:
        page = fetched[old["fonte_cvm"]]
        return not _is_ambiguous(_read_page(page, CatalogEntry(old["fonte_cvm"], "", category, None, None)))
    if "portao-fidelidade" in str(old["motivo"]):
        for url in old["sha256_fontes"]:
            if url in fetched and fetched[url].bytes.startswith(b"%PDF"):
                conversion = convert_pdf(fetched[url].bytes, url)
                return not (conversion.pending_reason or check_fidelity(conversion.source_text, conversion.markdown)
                            or check_pdf(fetched[url].bytes, conversion))
    return False


def _collect(args, client, stamp: str) -> dict:
    root = Path(args.output)
    catalog_name, coverage_name = _catalog_path(args.category), coverage_paths(args.category)[0]
    catalog_path = safe_target(root, catalog_name)
    previous_catalog = _read_json(catalog_path.read_bytes()) if catalog_path.is_file() else None
    # Invalid existing state must fail before any source requests.
    entries = _catalog_entries(previous_catalog, args.category) if previous_catalog is not None else None
    coverage_path = safe_target(root, coverage_name)
    previous = _read_json(coverage_path.read_bytes()) if coverage_path.is_file() else None
    if previous is not None:
        checked = verify_tree(root, args.category, cache_dir=Path(args.cache_dir))
        if checked["violacoes"]:
            raise PublicationError("; ".join(checked["violacoes"]))
    elif any((root / "reguladores/cvm" / args.category).rglob("*.md")):
        raise PublicationError("published files exist without coverage")
    first_page_urls, feed_items = [], []
    if args.incremental:
        for url in FEED_URLS:
            artifact = client.fetch(url)
            items = parse_feed(artifact.bytes)
            feed_items.extend(items)
            _operational_event(args, stamp, "rss-signals", source=artifact.url, sha256=artifact.sha256,
                               items=[{"url": item.url, "title": item.title, "pub_date": item.pub_date} for item in items])
    if previous_catalog is None or args.incremental:
        catalog = _enumerated_catalog(client, args.category, stamp, first_page_urls)
        if previous_catalog is not None and {key: value for key, value in catalog.items() if key != "gerado_em"} == {key: value for key, value in previous_catalog.items() if key != "gerado_em"}:
            catalog = previous_catalog
        entries = _catalog_entries(catalog, args.category)
    else:
        catalog = previous_catalog
    old_records = {url: record for record in previous["documentos"] for url in (record["fonte_cvm"], *(record["urls_alternativas"] if record["id"] is not None else []))} if previous else {}
    catalog_urls = {entry.url for entry in entries}
    if previous and any(not catalog_urls.intersection((record["fonte_cvm"], *record["urls_alternativas"])) for record in previous["documentos"]):
        if args.incremental:
            _operational_event(args, stamp, "catalog-removal-needs-review", removed=sorted(set(old_records) - catalog_urls))
        raise PublicationError("catalog removal or alias needs manual reconciliation; old coverage preserved")
    records = {entry.url: copy.deepcopy(old_records.get(entry.url, pending_entry(entry))) for entry in entries}
    if args.incremental:
        urls = incremental_urls(entries, known_urls={row["url"] for row in previous_catalog["registros"]} if previous_catalog else set(),
                                signal_urls=match_catalog(feed_items, entries), first_page_urls=first_page_urls,
                                today=datetime.fromisoformat(stamp.replace("Z", "+00:00")).date())
        by_url = {entry.url: entry for entry in entries}
        selected = [by_url[url] for url in urls]
        _operational_event(args, stamp, "incremental-selection", urls=urls, complete_catalog_total=len(entries))
    elif args.document:
        selected = [entry for entry in entries if entry.url == args.document]
        if len(selected) != 1:
            raise ValueError("document URL must exist in the complete local catalog")
    else:
        size = PENDING_BATCH_SIZE if args.pending else BATCH_SIZE
        selected = entries[args.batch * size:(args.batch + 1) * size]
        if not selected and entries:
            raise ValueError("batch is outside the complete catalog")
        if args.pending:
            # The batch is cut from the catalog, which stays the same while acts leave the pending set.
            selected = [entry for entry in selected if (old := old_records.get(entry.url)) and old["verificado_em"]
                        and old["estado"] in ("pendente", "divergente")]
    updates, processed = {}, 0
    prepared, views = {}, {}
    handled_urls, processed_keys = set(), set()
    findings = copy.deepcopy(previous["divergencias"]) if previous else []
    for entry in selected:
        if entry.url in handled_urls:
            continue
        if not args.document and args.limit is not None and processed >= args.limit:
            break
        old = old_records.get(entry.url)
        fetched = {}
        scope = scope_reason(entry)
        if old and scope is not None and (old["estado"], old["motivo"]) == scope:
            # What is out of scope is never requested, on the first visit or later.
            handled_urls.add(entry.url)
            continue
        unchanged = bool(old and old["sha256_fontes"])
        if old and scope is None:
            try:
                page = client.fetch(entry.url)
                fetched[entry.url] = fetched[page.url] = page
                if old["sha256_fontes"].get(page.url) != page.sha256:
                    unchanged = False
            except DisallowedError:
                unchanged = False
            except FetchError as exc:
                if exc.status not in (404, 410):
                    raise
                unchanged = False
            for url, digest in old["sha256_fontes"].items():
                try:
                    if url not in fetched:
                        fetched[url] = client.fetch(url)
                    if fetched[url].sha256 != digest or fetched[url].url != url:
                        unchanged = False
                except FetchError as exc:
                    if exc.status not in (404, 410):
                        raise
                    unchanged = False
        needs_reconciliation = old and (old["estado"] == "divergente" or str(old["motivo"]).startswith("reconciliacao-de-metadados"))
        if unchanged and not needs_reconciliation:
            # The pass over the pending acts exists to read them again with today's converter.
            needs_reconciliation = args.pending or _pdf_needs_conversion(old, fetched, root, args.category)
        if unchanged and not args.document and not needs_reconciliation:
            handled_urls.update(url for url, record in old_records.items() if record is old)
            continue
        # A normal unchanged published document is not reconverted, including document mode.
        if unchanged and old["estado"] == "publicado" and not needs_reconciliation:
            handled_urls.update(url for url, record in old_records.items() if record is old)
            continue
        findings = [finding for finding in findings if entry.url not in finding["evidencias"]
                    and not (old and old["id"] is not None and finding["id"] == old["id"])]
        work = [entry]
        if old and old["id"] is not None:
            work.extend(candidate for candidate in entries if candidate.url != entry.url and
                        old_records.get(candidate.url, {}).get("id") == old["id"])
        for member in work:
            member_old = old_records.get(member.url)
            record, files = _process(member, client, stamp, fetched, root, member_old, findings=findings, views=views)
            if member_old and member_old["id"] is not None:
                if record["id"] is None:
                    record["id"] = member_old["id"]
                elif record["id"] != member_old["id"]:
                    raise PublicationError("official identity changed; manual reconciliation required")
                record["urls_alternativas"] = sorted(set((member.url, member_old["fonte_cvm"], *member_old["urls_alternativas"], *record["urls_alternativas"])) - {record["fonte_cvm"]})
            if args.pending and unchanged and member_old and {**record, "verificado_em": member_old["verificado_em"]} == member_old and all(
                    safe_target(root, name).read_bytes() == data for name, data in files.items()):
                # Same sources, same result: the act keeps its record and does not count in the limit.
                handled_urls.add(member.url)
                continue
            records[member.url] = record
            prepared[member.url] = files
            updates.update(files)
            for name in member_old["arquivos"] if member_old else ():
                if name not in record["arquivos"]:
                    updates[name] = None
            handled_urls.add(member.url)
            processed_keys.add(("id", record["id"]) if record["id"] else ("url", member.url))
        processed = len(processed_keys)
    grouped, alias_updates, alias_findings = aggregate_aliases(records, prepared, lambda name: safe_target(root, name).read_bytes(), views)
    updates.update(alias_updates)
    findings.extend(finding for finding in alias_findings if finding not in findings)
    # A page that was not read again only repeats that there is a conflict; its description is already here.
    described = {finding["id"] for finding in findings if finding["descricao"] != KNOWN_CONFLICT}
    findings = [finding for finding in findings if finding["descricao"] != KNOWN_CONFLICT or finding["id"] not in described]
    report = build_coverage(grouped, len(grouped), stamp,
                            {"modo": "incremental" if args.incremental else "documento" if args.document else "completa", **_metrics(client)}, existing=previous,
                            divergences=sorted(findings, key=lambda item: (item["id"] or "", item["evidencias"], item["descricao"])),
                            kind=KINDS[args.category])
    reports = coverage_files(report)
    if previous is not None and report == previous:
        reports = {name: safe_target(root, name).read_bytes() for name in reports}
    updates.update(reports)
    if previous_catalog is None or catalog != previous_catalog:
        updates[catalog_name] = _json_bytes(catalog)
    checked = verify_tree(root, args.category, cache_dir=Path(args.cache_dir), updates=updates)
    if checked["violacoes"]:
        raise PublicationError("; ".join(checked["violacoes"]))
    before = {name: safe_target(root, name).read_bytes() if safe_target(root, name).is_file() else None for name in updates}
    promote(root, updates)
    changed = any(before[name] != value for name, value in updates.items() if name.startswith(("reguladores/", "cobertura/")))
    category = report["categorias"][0]
    return {"changed": changed, "publicados": category["publicados"], "pendentes": category["pendentes"],
            "indisponiveis": category["indisponiveis"], "processados": processed, **_metrics(client)}


def _nonnegative(value):
    parsed = int(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be nonnegative")
    return parsed


def _positive(value):
    parsed = _nonnegative(value)
    if not parsed:
        raise argparse.ArgumentTypeError("must be positive")
    return parsed


def main(argv=None, *, client=None, now=None) -> int:
    parser = argparse.ArgumentParser(description="Official CVM act archive collector")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("catalog", "collect"):
        command = commands.add_parser(name)
        command.add_argument("--category", choices=sorted(SUPPORTED_CATEGORIES), required=True)
        command.add_argument("--output", required=True)
        command.add_argument("--min-interval", type=float, default=5.0)
        command.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
        if name == "collect":
            command.add_argument("--cache-dir", default=".scratch/cache")
            command.add_argument("--document")
            command.add_argument("--incremental", action="store_true")
            command.add_argument("--batch", type=_nonnegative, default=0)
            command.add_argument("--pending", action="store_true")
            command.add_argument("--limit", type=_positive)
    verify = commands.add_parser("verify")
    verify.add_argument("--root", required=True)
    index = commands.add_parser("index")
    index.add_argument("--root", required=True)
    try:
        args = parser.parse_args(argv)
        if args.command == "verify":
            root = Path(args.root)
            # Resolutions are always expected; the other families count once they were collected.
            results = [verify_tree(root, category, cache_dir=Path(".scratch/cache")) for category in sorted(SUPPORTED_CATEGORIES)
                       if category == "resolucoes" or (root / coverage_paths(category)[0]).is_file()
                       or any((root / "reguladores/cvm" / category).rglob("*.md"))]
            result = {"categorias": [row for item in results for row in item.get("categorias", [])],
                      **{key: sorted({error for item in results for error in item[key]}) for key in ("violacoes", "UNVERIFIED")}}
            folders = {path.name for path in (root / "reguladores/cvm").glob("*") if path.is_dir()}
            result["violacoes"].extend(f"folder of an unknown family: {name}" for name in sorted(folders - SUPPORTED_CATEGORIES))
            print(json.dumps(result, ensure_ascii=False))
            return 2 if result["violacoes"] else 0
        if args.command == "index":
            root = Path(args.root)
            files = build_index(root)
            print(json.dumps({"changed": promote(root, files), "arquivos": len(files)}))
            return 0
        if args.command == "collect" and args.incremental and args.document:
            raise ValueError("--incremental and --document are mutually exclusive")
        if args.command == "collect" and args.pending and (args.incremental or args.document):
            raise ValueError("--pending needs a batch")
        if args.min_interval < 5 or not math.isfinite(args.min_interval):
            raise ValueError("minimum interval must be finite and at least five seconds")
        if "https://github.com/StaffeToxic/normas-cvm" not in args.user_agent:
            raise ValueError("User-Agent must identify this repository")
        if args.command == "collect" and not _poppler_ready():
            raise ValueError("Poppler (pdftotext, pdftohtml, pdftocairo) not found; install poppler-utils or set POPPLER_PATH")
        clock = now or (lambda: datetime.now(timezone.utc))
        stamp = clock().astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        if client is None:
            cache = Path(getattr(args, "cache_dir", ".scratch/cache"))
            client = PoliteClient(min_interval=args.min_interval, user_agent=args.user_agent,
                                  cache_dir=cache, log_path=cache.parent / "logs" / (stamp.replace(":", "-") + ".jsonl"))
        if args.command == "catalog":
            catalog = _enumerated_catalog(client, args.category, stamp)
            name = _catalog_path(args.category)
            target = safe_target(Path(args.output), name)
            encoded = _json_bytes(catalog)
            if target.is_file():
                old_bytes = target.read_bytes()
                old = _read_json(old_bytes)
                _catalog_entries(old, args.category)
                if {key: value for key, value in old.items() if key != "gerado_em"} == {key: value for key, value in catalog.items() if key != "gerado_em"}:
                    catalog = old
                    encoded = old_bytes
            changed = promote(Path(args.output), {name: encoded})
            print(json.dumps({"changed": changed, "total": catalog["total"], **_metrics(client)}))
        else:
            print(json.dumps(_collect(args, client, stamp), ensure_ascii=False))
        return 0
    except SystemExit as exc:
        return int(exc.code)
    except BlockedError as exc:
        print(f"blocked: {exc}", file=sys.stderr)
        return 3
    except UnreachableError as exc:
        print(f"unreachable: {exc}", file=sys.stderr)
        return 4
    except (FetchError, OSError, ValueError, TypeError, KeyError, PopplerError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
