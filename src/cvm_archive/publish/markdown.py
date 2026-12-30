"""Emit schema 1.0 YAML using JSON flow values, without a runtime YAML dependency."""

from __future__ import annotations

import json
import os
import re
from pathlib import PurePosixPath

from cvm_archive.gates.fidelity import check_fidelity, check_html_structure, read_html_text
from cvm_archive.gates.faq import check_faq, faq_subject
from cvm_archive.gates.metadata import FIELDS, TYPES, slug, valid_date, validate_metadata
from cvm_archive.gates.pdf import check_pdf
from cvm_archive.models import Artifact, Conversion
from cvm_archive.poppler import PopplerError
from cvm_archive.sources.document import letter_identity


OCR_NOTICE = "> Texto obtido por OCR a partir de PDF sem camada de texto; pode conter erros de reconhecimento."


class PublicationError(ValueError):
    """One or more editorial gates rejected the proposed publication."""


def decode_html(artifact: Artifact) -> str:
    return decode_html_bytes(artifact.bytes, artifact.content_type)


def decode_html_bytes(data: bytes, content_type: str = "text/html") -> str:
    """Honor a byte order mark, then a declared charset; never replace undecodable normative bytes."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeError as exc:
            raise PublicationError("source-encoding") from exc
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig")
    header = re.search(r"charset\s*=\s*[\"']?([\w.-]+)", content_type, re.I)
    declaration = re.search(rb"charset\s*=\s*[\"']?([\w.-]+)", data[:8192], re.I)
    declared = header[1] if header else declaration[1].decode("ascii") if declaration else None
    if declared:
        try:
            return data.decode(declared)
        except (LookupError, UnicodeError) as exc:
            raise PublicationError("source-encoding") from exc
    for encoding in ("utf-8", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise PublicationError("source-encoding")


_MONTHS = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()


def _same_date(day: str, month: str, year: str, date: str | None) -> bool:
    """Compare a printed date with the metadata; the old acts misspell the month by one letter, as in "OUTUBR0"."""
    if not date or (int(day), year) != (int(date[8:]), date[:4]):
        return False
    month, expected = month.lower(), _MONTHS[int(date[5:7]) - 1]
    if month == expected:
        return True
    if month in _MONTHS or len(expected) < 5:
        return False
    # One letter missing, added or changed; no two names of months are this close.
    prefix = len(os.path.commonprefix([month, expected]))
    return any(month[prefix + drop:] == expected[prefix + skip:] for drop, skip in ((0, 1), (1, 0), (1, 1)))


def _title_date(line: str, end: int) -> tuple[str, str, str] | None:
    """Return the date printed next to the number of a title, which ends at ``end``; farther on, a date belongs to a cited act."""
    found = re.search(r"\b(\d{1,2})[ºo°]?\s+DE\s+(\w+)\s+DE\s+(\d{4})\b", line[end:], re.I)
    return found.groups() if found and found.start() <= 40 else None


def _dateline(source_text: str) -> str | None:
    """Return the date printed after the place in the opening of a letter; a date without the place may be of a cited act."""
    opening = " ".join([line.strip() for line in source_text.splitlines() if line.strip()][:4])
    found = re.search(r"\b(?:Rio de Janeiro|São Paulo|Brasília)\b(?:[ ,/(-]*(?:RJ|SP|DF)\b\)?)?[ ,.-]*(?:(\d{1,2})[ºo°]?\s+de\s+("
                      + "|".join(_MONTHS) + r")(?:\s+de)?\s+(\d{4})|(\d{2})/(\d{2})/(\d{4}))\b", opening, re.I)
    if not found:
        return None
    if found[4]:
        return f"{found[6]}-{found[5]}-{found[4]}"
    return f"{found[3]}-{_MONTHS.index(found[2].lower()) + 1:02d}-{int(found[1]):02d}"


def _check_opening(source_text: str, metadata: dict) -> tuple[str, ...]:
    """Compare the title that opens a note, a joint act, an ordinance or a call with the metadata."""
    line = next((line.strip() for line in source_text.splitlines() if line.strip()), "")
    kind, number, unit = metadata["tipo"], str(metadata["numero"]), str(metadata["unidade"])
    if kind == "Nota Explicativa":
        act, _, number = number.rpartition(" ")
        words = r"NOTA EXPLICATIVA " + (rf"(?:À|A|DA|DE) {act.replace('Instrução', 'Instru[çc]ão')} " if act else "") + r"CVM N[º°o.]*"
    elif kind == "Portaria":
        words = rf"PORTARIA[ /]CVM/{re.escape(unit)}/N[º°o.]*"
    elif metadata.get("classe") == "minuta":
        year = metadata["id"][-4:]
        # The calls up to 2010 do not name the unit; the address of the file does.
        named = re.search(rf"/ap_{re.escape(unit)}/", str(metadata.get("fonte")), re.I)
        found = re.match(rf"EDITAL DE {kind} (?:{re.escape(unit)} ){'?' if named else ''}(?:N[º°o.]*)?\s*0*(\d+)\s*/\s*(\d{{4}}|\d{{2}})\b", line, re.I)
        return () if found and found[1] == number and found[2] in (year, year[2:]) else ("artifact-identity",)
    else:
        # Each body signs in its own order, and some titles name neither.
        body = "(?:MINC|MC)" if unit == "MINC" else re.escape(unit)
        # The first files were typed without accents: "DECISAO-CONJUNTA".
        act = "".join({"ç": "[çc]", "ã": "[ãa]"}.get(letter, re.escape(letter)) for letter in str(metadata["titulo"]).split()[0])
        words = (act + r"(?:[ -]| - )CONJUNT[AO] "
                 rf"(?:(?:CVM/{body}|{body}/CVM) )?(?:N[º°o.]*)?")
    found = re.match(rf"{words}\s*0*(\d+)\b", line, re.I)
    errors = [] if found and found[1] == number else ["artifact-identity"]
    date = _title_date(line, found.end()) if found else None
    if date and not _same_date(*date, metadata["data"]):
        errors.append("artifact-act-date")
    return tuple(errors)


def _check_letter(source_text: str, metadata: dict) -> tuple[str, ...]:
    """Compare the heading of a circular letter, and the date below it, with the metadata."""
    lines = [line for line in source_text.splitlines() if line.strip()][:4]
    date = re.search(r"\b(\d{1,2})[ºo°]?\s+de\s+(" + "|".join(_MONTHS) + r")\s+de\s+(\d{4})\b", " ".join(lines), re.I)
    heading = re.split(r"\s+(?:Rio de Janeiro|São Paulo|Brasília)\b", lines[0])[0] if lines else ""
    unit, number, year = letter_identity(heading.rstrip(" ."))
    errors = []
    if (unit is None or sorted(unit.split("/")) != sorted(str(metadata["unidade"]).split("/")) or year != metadata["data"][:4]
            or (number and str(int(number))) != (metadata["numero"] and str(int(metadata["numero"])))):
        errors.append("artifact-identity")
    printed = _dateline(source_text)
    if printed:
        if printed != metadata["data"]:
            errors.append("artifact-act-date")
    elif date and metadata["data"] != f"{date[3]}-{_MONTHS.index(date[2].lower()) + 1:02d}-{int(date[1]):02d}":
        errors.append("artifact-act-date")
    return tuple(errors)


def check_identity(source_text: str, metadata: dict) -> tuple[str, ...]:
    if metadata["tipo"] in ("Perguntas e Respostas", "Manual", "Guia"):
        opening = " ".join([line for line in source_text.splitlines() if line.strip()][:8])
        return () if slug(opening).startswith(slug(metadata["titulo"])) else ("artifact-identity",)
    if metadata["tipo"] == "Ofício Circular":
        return _check_letter(source_text, metadata)
    if metadata.get("classe") == "minuta" or metadata["tipo"] in ("Nota Explicativa", "Decisão Conjunta", "Portaria"):
        return _check_opening(source_text, metadata)
    errors = []
    pattern = (r"^" + re.escape(metadata["tipo"]).replace("Instrução", "Instru[çc]ão") +
               r"\s+(?:CVM\s+)?(?:N[º°o.]?\s*)?0*(\d+)\b")
    epigraphs = [match[1] for line in source_text.splitlines()
                 if (match := re.match(pattern, line, re.I))]
    if not epigraphs:
        # Some older consolidated acts have only a banner, which contains the title.
        pattern = r"^TEXTO INTEGRAL D[AO] " + pattern[1:]
        epigraphs = [match[1] for line in source_text.splitlines()[:1] if (match := re.match(pattern, line, re.I))]
    if not epigraphs:
        # "N.º 287" only counts as the title at the very beginning; elsewhere it is a citation.
        pattern = pattern.replace(r"^TEXTO INTEGRAL D[AO] ", "^").replace("(?:N[º°o.]?", "(?:N\\.º")
        epigraphs = [match[1] for line in [line for line in source_text.splitlines() if line.strip()][:1]
                     if (match := re.match(pattern, line, re.I))]
    # Some acts print their title again below the banner.
    if set(epigraphs) != {metadata["numero"]}:
        errors.append("artifact-identity")
    for line in source_text.splitlines():
        title = re.match(pattern, line, re.I)
        date = _title_date(line, title.end()) if title else None
        if date and not _same_date(*date, metadata["data"]):
            errors.append("artifact-act-date")
    return tuple(errors)


def printed_date(source_text: str, metadata: dict) -> str | None:
    """Return the date the act prints as its own, when it is all that differs from the page of the CVM.

    Any other doubt gives nothing, and the act waits: two dates, another year, a date that does not
    exist or one after the publication.
    """
    if set(check_identity(source_text, metadata)) != {"artifact-act-date"}:
        return None
    if metadata["tipo"] == "Ofício Circular":
        date = _dateline(source_text)
    else:
        line = next(line.strip() for line in source_text.splitlines() if line.strip())
        number = re.search(rf"\b0*{re.escape(str(metadata['numero']).split()[-1])}\b", line)
        day, month, year = (_title_date(line, number.end()) if number else None) or ("0", "", "")
        date = f"{year}-{_MONTHS.index(month.lower()) + 1:02d}-{int(day):02d}" if month.lower() in _MONTHS else None
    if (not valid_date(date) or date[:4] != metadata["data"][:4] or check_identity(source_text, {**metadata, "data": date})
            or metadata["data_publicacao"] and date > metadata["data_publicacao"]):
        return None
    return date


def embedded_annexes(source_text: str, source_url: str, source_hash: str, source_format: str) -> list[dict]:
    """An embedded annex points to the exact integral artifact containing it."""
    labels = [line.strip() for line in source_text.splitlines()
              if re.match(r"^ANEXO\s+(?:NORMATIVO\s+)?[“\"]?(?:[A-Z]+|\d+)\b", line.strip())]
    return [{"rotulo": label, "url": source_url, "sha256": source_hash, "formato": source_format} for label in labels]


def check_embedded_annexes(source_text: str, metadata: dict) -> tuple[str, ...]:
    expected = embedded_annexes(source_text, metadata["fonte"], metadata["sha256_fonte"], metadata["formato_fonte"])
    declared = [annex for annex in metadata["anexos"] if annex["url"] == metadata["fonte"]]
    return () if declared == expected else ("embedded-annex-provenance",)


def check_html_source(source: str, body: str, metadata: dict) -> tuple[str, ...]:
    """Compare a body with the HTML it came from; questions and answers have a page of another kind."""
    if metadata["tipo"] == "Perguntas e Respostas":
        named = faq_subject(source) == metadata["titulo"]
        return (*check_faq(source, body, metadata["fonte"]), *(() if named else ("artifact-identity",)))
    return (*check_html_structure(source, body, metadata["fonte"]), *check_embedded_annexes(read_html_text(source), metadata))


def document_path(metadata: dict) -> str:
    """Use the official title slug only when that title includes its date."""
    year = metadata["data"][:4] if metadata["data"] else metadata["id"][-4:] if metadata["classe"] == "minuta" else "sem-data"
    title_has_date = re.search(r"\b\d{1,2}\s+de\s+\w+\s+de\s+\d{4}\b", metadata["titulo"], re.I)
    stem = slug(metadata["titulo"]) if title_has_date else metadata["id"]
    if metadata["versao_texto"] == "consolidada":
        stem += ".consolidada"
    if metadata["tipo"] in ("Perguntas e Respostas", "Manual", "Guia"):
        return str(PurePosixPath("reguladores", "cvm", TYPES[metadata["tipo"]][2], metadata["id"] + ".md"))
    return str(PurePosixPath("reguladores", "cvm", TYPES[metadata["tipo"]][2], year, stem + ".md"))


def render_document(metadata: dict, artifact: Artifact, conversion: Conversion, *, discovered_annex_urls: tuple[str, ...] | None, revocation_evidence: str | None = None, source_html: str | None = None, annex_artifacts: tuple[Artifact, ...] = ()) -> bytes:
    errors = list(validate_metadata(metadata, artifact, revocation_evidence=revocation_evidence))
    if errors:
        raise PublicationError(", ".join(errors))
    if conversion.pending_reason:
        errors.append(conversion.pending_reason)
    body = conversion.markdown
    if metadata.get("ocr") is True:
        if not body.startswith(OCR_NOTICE + "\n"):
            errors.append("ocr-notice")
        else:
            body = body[len(OCR_NOTICE):].lstrip("\n")
    errors.extend(check_fidelity(conversion.source_text, body))
    if metadata.get("formato_fonte") == "html":
        exact_source = decode_html(artifact)
        if source_html is not None and exact_source != source_html:
            errors.append("source-text-does-not-match-artifact")
        errors.extend(check_html_source(exact_source, body, metadata))
    elif metadata.get("formato_fonte") == "pdf":
        try:
            errors.extend(check_pdf(artifact.bytes, conversion))
        except PopplerError:
            errors.append("pdf-conversor-falha")
        errors.extend(check_embedded_annexes(conversion.source_text, metadata))
    if metadata["tipo"] != "Perguntas e Respostas" or metadata["formato_fonte"] != "html":
        errors.extend(check_identity(conversion.source_text, metadata))
    if discovered_annex_urls is None:
        errors.append("annex-discovery-unverified")
    elif isinstance(metadata.get("anexos"), list):
        declared = [annex.get("url") for annex in metadata["anexos"] if isinstance(annex, dict)]
        if sorted(declared) != sorted(discovered_annex_urls):
            errors.append("missing-annex-provenance")
    artifacts = {item.url: item for item in (artifact, *annex_artifacts)}
    for annex in metadata["anexos"]:
        source = artifacts.get(annex["url"])
        if source is None or annex["sha256"] != source.sha256:
            errors.append("annex-artifact-provenance")
    if errors:
        raise PublicationError(", ".join(dict.fromkeys(errors)))
    header = ["---"]
    for key in (*FIELDS, "natureza", "fase", "resultou_em", "manifestacoes_url"):
        if key in metadata:
            header.append(f"{key}: {json.dumps(metadata[key], ensure_ascii=False)}")
    header.extend(("---", f'# {metadata["titulo"]}', "", conversion.markdown.rstrip(), ""))
    text = "\n".join(header)
    if "\r" in text or any(line.rstrip() != line for line in text.splitlines()):
        raise PublicationError("noncanonical-whitespace")
    return text.encode("utf-8")


def parse_document(data: bytes) -> tuple[dict, str]:
    """Read the emitted YAML profile; reject unsupported edits conservatively."""
    if data.startswith(b"\xef\xbb\xbf") or b"\r" in data or not data.endswith(b"\n"):
        raise PublicationError("document-encoding")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PublicationError("document-encoding") from exc
    if not text.startswith("---\n"):
        raise PublicationError("front-matter-delimiter")
    header, separator, rest = text[4:].partition("\n---\n")
    if not separator:
        raise PublicationError("front-matter-delimiter")
    metadata = {}
    for line in header.splitlines():
        key, colon, value = line.partition(": ")
        if not colon or key in metadata:
            raise PublicationError("front-matter-key")
        try:
            metadata[key] = json.loads(value)
        except json.JSONDecodeError as exc:
            raise PublicationError("unsupported-yaml-value") from exc
    if rest.startswith(f'# {metadata.get("titulo")}\n\n'):
        body = rest.split("\n\n", 1)[1]
    else:
        raise PublicationError("document-heading")
    if not body.strip():
        raise PublicationError("empty-content")
    return metadata, body
