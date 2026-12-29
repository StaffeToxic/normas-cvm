"""Editorial normalization shared by every converter.

The normalizer formats legal text, it never rewrites it.  It bolds the device
markers (``Art.``, ``§`` and ``Parágrafo único``), recognizes the structural
headings of the acts, escapes list-like markers so Markdown never renumbers a
legal item, and resolves a line-break hyphen only when the source proves it was
a soft hyphen.  URLs, codes and lexical hyphens are left untouched, because a
missing hyphen changes the legal text while a redundant one is only a visible
artifact.
"""

from __future__ import annotations

import collections
import re
import unicodedata
from enum import Enum

from cvm_archive.models import Edit

__all__ = [
    "BlockKind",
    "LEXICAL_HYPHEN_PREFIXES",
    "bold_device_markers",
    "classify_block",
    "clean_page_zones",
    "collapse_whitespace",
    "device_marker",
    "escape_leading_list_marker",
    "format_pdf_blocks",
    "heading_level",
    "join_hyphenated_lines",
    "join_pdf_lines",
    "normalize_heading",
    "normalize_paragraph",
    "reconstruct_pdf_paragraphs",
    "strip_page_furniture",
]


class BlockKind(str, Enum):
    """Editorial role of a block of legal text."""

    HEADING = "heading"
    ANNEX = "annex"
    ARTICLE = "article"
    SECTION = "section"
    UNIQUE_PARAGRAPH = "unique_paragraph"
    ITEM = "item"
    SUBITEM = "subitem"
    PLAIN = "plain"


#: Roman numerals used as inciso markers in the official acts.
ROMAN_NUMERALS: tuple[str, ...] = (
    "I",
    "II",
    "III",
    "IV",
    "V",
    "VI",
    "VII",
    "VIII",
    "IX",
    "X",
    "XI",
    "XII",
    "XIII",
    "XIV",
    "XV",
    "XVI",
    "XVII",
    "XVIII",
    "XIX",
    "XX",
)

#: Left fragments whose hyphen is lexical in Brazilian legal Portuguese and is
#: therefore preserved instead of being joined.
LEXICAL_HYPHEN_PREFIXES: frozenset[str] = frozenset(
    {
        "anti",
        "auto",
        "contra",
        "e",
        "hífen",
        "inter",
        "intra",
        "micro",
        "multi",
        "off",
        "on",
        "pós",
        "pré",
        "self",
        "semi",
        "sub",
        "super",
        "ultra",
    }
)
_WHITESPACE_RE = re.compile(r"\s+")
_NON_BREAKING_SPACE = "\u00a0"

_ARTICLE_MARKER_RE = re.compile(r"^Art\.?\s*(?:\d+(?:[º°]+|o(?![a-zà-ú]))?(?:[-–]?[A-Z]+)?|[IVXLCDM]+)\.?(?=[\s.,–-]|$)")
_SECTION_MARKER_RE = re.compile(r"^§\s*(?:\d+(?:[º°]+|o(?![a-zà-ú]))?(?:-?[A-Z]+)?)?\.?(?=[\s.]|$)")
_UNIQUE_PARAGRAPH_MARKER_RE = re.compile(
    r"^Par[áa]grafo\s+[úu]nico(?:[.:]?(?=\s|$)|(?=\.{4}))", re.IGNORECASE
)
_DEVICE_MARKER_RE = re.compile(
    r"^(?:"
    r"Art\.\s*(?:\d+(?:[º°]|o\b)?(?:-[A-Z]\b)?|[IVXLCDM]+)\.?"
    r"|§\s*(?:\d+(?:[º°]|o\b)?(?:-[A-Z]\b)?)?\.?"
    r"|Par[áa]grafo\s+[úu]nico[.:]?"
    r")"
)

_ROMAN_ALTERNATION = "|".join(ROMAN_NUMERALS)
_ITEM_MARKER_RE = re.compile(rf"^(?:{_ROMAN_ALTERNATION})(?:\s*[-–—])\s")
_SUBITEM_MARKER_RE = re.compile(r"^[a-z]\)\s")

_HEADING_RE = re.compile(
    r"^(?P<kind>T[ÍI]TULO|CAP[ÍI]TULO|SUBSE[ÇC][ÃA]O|SE[ÇC][ÃA]O)"
    r"\s+(?P<number>(?:[IVXLCDM]+|\d+)\b|[A-Z]\.(?=\s))",
    re.IGNORECASE,
)
_ANNEX_RE = re.compile(r"^(?:ANEXO(?:\s+NORMATIVO)?|Anexo\s+Normativo(?=\s+[IVXLCDM]+$)|Anexo(?=\s+[IVXLCDM]+\s+[–(][^.;:]{3,80}$|\s+[A-Z]\s+–\s[^.;:]{3,80}$|\s+(?:\d+|[IVXLCDM]+)(?:-(?:[A-Z]|[IVXLC]+))?$|\s+[A-Z]\s+à\s+Resolução\s+CVM\s+nº\s+\d+,\s+de\s+[^.;:]{8,25}\d{4}(?:,\s+(?i:com\s+as?\s+altera)[^.;:]+)?$))\s+[“\"]?(?P<label>[IVXLCDM]+|[A-Z]|\d+)\b"
                       # The only annex of an act has no number, only a name.
                       r"|^ANEXO(?=\s+[A-ZÀ-Ý][A-ZÀ-Ý ,–-]{15,}$|\s+À\s+(?:RESOLUÇÃO|INSTRUÇÃO|DELIBERAÇÃO)\s+CVM\b)")

_LIST_MARKER_RE = re.compile(r"^(?P<marker>\d+[.)]|[*+-])(?=\s)")
_URL_TOKEN_RE = re.compile(r"(?:[a-z][a-z0-9+.-]*://|www\.)\S+", re.IGNORECASE)

_HEADING_LEVELS = {"TITULO": 2, "CAPITULO": 3, "SECAO": 4, "SUBSECAO": 5}


def collapse_whitespace(text: str) -> str:
    """Collapse every whitespace run into a single space and trim the result."""

    return _WHITESPACE_RE.sub(" ", text.replace(_NON_BREAKING_SPACE, " ")).strip()


def classify_block(text: str) -> BlockKind:
    """Return the editorial role of a block of legal text."""

    collapsed = collapse_whitespace(text)
    if not collapsed:
        return BlockKind.PLAIN
    if _ANNEX_RE.match(collapsed):
        return BlockKind.ANNEX
    if _HEADING_RE.match(collapsed):
        return BlockKind.HEADING
    if _ARTICLE_MARKER_RE.match(collapsed):
        return BlockKind.ARTICLE
    if _SECTION_MARKER_RE.match(collapsed):
        return BlockKind.SECTION
    if _UNIQUE_PARAGRAPH_MARKER_RE.match(collapsed):
        return BlockKind.UNIQUE_PARAGRAPH
    if _ITEM_MARKER_RE.match(collapsed):
        return BlockKind.ITEM
    if _SUBITEM_MARKER_RE.match(collapsed):
        return BlockKind.SUBITEM
    return BlockKind.PLAIN


def heading_level(text: str) -> int | None:
    """Return the Markdown level of a structural heading, or ``None``."""

    collapsed = collapse_whitespace(text)
    kind = classify_block(collapsed)
    if kind is BlockKind.ANNEX:
        return 2
    if kind is not BlockKind.HEADING:
        return None
    match = _HEADING_RE.match(collapsed)
    if match is None:
        return None
    key = unicodedata.normalize("NFD", match.group("kind").upper())
    return _HEADING_LEVELS["".join(c for c in key if not unicodedata.combining(c))]


def device_marker(text: str) -> str | None:
    """Return the device marker that opens a block, if the block has one."""

    collapsed = collapse_whitespace(text)
    for pattern in (
        _ARTICLE_MARKER_RE,
        _SECTION_MARKER_RE,
        _UNIQUE_PARAGRAPH_MARKER_RE,
    ):
        match = pattern.match(collapsed)
        if match:
            return match.group(0)
    return None


def bold_device_markers(text: str) -> str:
    """Bold the device marker that opens a block, if there is one.

    The marker is reproduced exactly as the source wrote it; no point or
    ordinal is invented and the remaining text is not touched.
    """

    collapsed = collapse_whitespace(text)
    marker = device_marker(collapsed)
    if marker is None:
        return collapsed
    return f"**{marker}**{collapsed[len(marker):]}"


def normalize_paragraph(text: str) -> str:
    """Format a paragraph of legal text for Markdown."""

    return escape_leading_list_marker(bold_device_markers(text))


def escape_leading_list_marker(text: str) -> str:
    """Escape a leading Markdown list marker so legal numbering is literal."""

    match = _LIST_MARKER_RE.match(text)
    if match is None:
        return text
    marker = match.group("marker")
    if marker[0].isdigit():
        escaped = f"{marker[:-1]}\\{marker[-1]}"
    else:
        escaped = f"\\{marker}"
    return escaped + text[len(marker):]


def normalize_heading(text: str) -> str:
    """Format a structural heading for Markdown, keeping its own wording."""

    return collapse_whitespace(text)


def join_hyphenated_lines(text: str) -> str:
    """Join words split by a line-break hyphen when the source allows it.

    A hyphen is removed only when the fragment before it is a plain word, the
    next line starts with a lowercase letter and neither side belongs to a URL
    or to a code.  Lexical compounds listed in ``LEXICAL_HYPHEN_PREFIXES`` keep
    their hyphen, because removing it would change the legal text.
    """

    joined: list[str] = []
    for line in text.split("\n"):
        if joined and _can_join_hyphen(joined[-1], line):
            joined[-1] = joined[-1][:-1] + line.lstrip()
        else:
            joined.append(line)
    return "\n".join(joined)


def _can_join_hyphen(previous: str, following: str) -> bool:
    """Decide whether the trailing hyphen of ``previous`` was a soft hyphen."""

    if not previous.endswith("-") or not following[:1].islower():
        return False
    if previous.endswith(" -"):
        return False
    if _URL_TOKEN_RE.search(previous) or "/" in previous:
        return False
    fragment = previous[:-1]
    if not fragment:
        return False
    word = fragment.rsplit(" ", 1)[-1]
    if not word.isalpha() or any(character.isdigit() for character in fragment):
        return False
    if word.lower() in LEXICAL_HYPHEN_PREFIXES:
        return False
    return True


_PAGE_NUMBER_RE = re.compile(
    r"^(?:"
    r"\d{1,4}"
    r"|P[áa]gina\s+\d+(?:\s+de\s+\d+)?"
    r"|fls?\.?\s*\d+"
    r")$",
    re.IGNORECASE,
)

_PDF_BLOCK_START_RE = re.compile(
    r"^(?:"
    r"Art\.\s*\d"
    r"|§\s*\d"
    r"|Par[áa]grafo\s+[úu]nico\b"
    r"|[IVXLCDM]+(?:-[A-Z])?\s*[-–—]\s"
    r"|[a-z]\)\s"
    r"|(?:T[ÍI]TULO|T[íi]tulo|CAP[ÍI]TULO|Cap[íi]tulo|SE[ÇC][ÃA]O|Se[çc][ãa]o"
    r"|SUBSE[ÇC][ÃA]O|Subse[çc][ãa]o|ANEXO(?:\s+NORMATIVO)?|Anexo)\s+[“\"]?(?:[IVXLCDM\d]|[A-Z]\b)"
    r"|\d+\.\s+[A-ZÀ-Ú]"
    r"|\d+(?:\.\d+)+\.\s"
    r"|•\s"
    r")"
)

#: A line ending like this closes a device, so the next marker opens another.
_SENTENCE_END_RE = re.compile(r"(?:[.:;!?”\"’)…]|[;,]\s*(?:e|ou|e/ou))$")

_SIGNATURE_RE = re.compile(r"Assinado (?:eletronicamente|digitalmente) por|\(Assinado (?:eletronicamente|digitalmente) por\)")

#: Institutional letterhead used in CVM files; matched only at the top of a page.
_LETTERHEAD_RE = re.compile(
    r"^(?:COMIS\s?S\s?[ÃA]O DE VALORES MOBILI[ÁA]RIOS(?: - CVM)?"
    r"|MINIST[ÉE]RIO DA ECONOMIA - ME"
    r"|\(21\) ?3554-8245 - www\.cvm\.gov\.br"
    r"|Rua Sete de Setembro, 111\b.*"
    r"|Rua Cincinato Braga, 340\b.*"
    r"|Rua Teixeira da Silva, (?:nº )?217\b.*"
    r"|SCN Q\. ?02\b.*"
    r"|SUPERINTEND[ÊE]NCIA DE REGISTRO DE VALORES MOBILI[ÁA]RIOS"
    # The ends of the address lines, when they do not fit in one line.
    r"|(?:\(21\) ?)?3554-8686|(?:\(11\) ?)?2146-2000|(?:(?:\(61\) ?)?3327-)?2030/2031|901 – Brasil"
    r"|Tel(?:\.|efone): ?\(21\) ?3554[-‐]\d{4} [-‐] www\.cvm\.gov\.br"
    r"|(?:https?://)?www\.(?:cvm\.gov\.br|gov\.br/cvm)/?)$",
    re.IGNORECASE,
)

#: Some letterheads print the addresses at the bottom of the page.
_ADDRESS_FOOTER_RE = re.compile(
    r"(?:(?:Sede|(?:Superintendência )?Regional d[ea] (?:São Paulo|Brasília)): *)?"
    r"(?:Rua Sete de Setembro, *111|Rua Cincinato Braga, *340|SCN *Q)\b.*\bCEP: *\d.*\bTel\.: *\(\d.*",
    re.IGNORECASE,
)

_TOPIC_HEADING_RE = re.compile(r"^\d+\.\s+[A-ZÀ-Ú]")
_ACT_TITLE_RE = re.compile(
    r"^(?:(?:PARECER\s+DE\s+ORIENTA[ÇC][ÃA]O|RESOLU[ÇC][ÃA]O|INSTRU[ÇC][ÃA]O|DELIBERA[ÇC][ÃA]O)\s*CVM|(?:PARECER\s+DE\s+ORIENTA[ÇC][ÃA]O|INSTRUÇÃO|DELIBERAÇÃO)\s+N[ºo°]|OF[ÍI]CIO[\s/\u00ad-]*CIRCULAR"
    r"|NOTA\s+EXPLICATIVA(?:\s+(?:[ÀA]|DA|DE)\s+(?:RESOLU[ÇC][ÃA]O|INSTRU[ÇC][ÃA]O|DELIBERA[ÇC][ÃA]O))?\s+CVM"
    r"|(?:DECIS[ÃA]O|RESOLU[ÇC][ÃA]O|COMUNICADO)[\s-]+CONJUNT[AO]|PORTARIA[\s/]CVM/[A-Z]+|EDITAL\s+DE\s+(?:CONSULTA|AUDI[ÊE]NCIA)\s+P[ÚU]BLICA)\b",
    re.IGNORECASE,
)


#: The whole title of an act on a line of its own, as it opens the document.
_OPENING_TITLE_RE = re.compile(
    r"^(?:(?:(?:RESOLUÇÃO|INSTRU[ÇC]ÃO|DELIBERAÇÃO|PARECER DE ORIENTAÇÃO|NOTA EXPLICATIVA(?: (?:À|A|DA|DE) (?:RESOLUÇÃO|INSTRU[ÇC]ÃO|DELIBERAÇÃO))?) CVM|(?:PARECER DE ORIENTAÇÃO|INSTRUÇÃO)(?= N)"
    r"|(?:DECISÃO|RESOLUÇÃO|COMUNICADO)(?:[ -]| - )CONJUNT[AO](?: [A-Z]+/[A-Z]+)?) N[ºO°o.]*\s*|PORTARIA CVM/[A-Z]+/Nº )"
    r"\d+\s*,?\s+DE,?\s+\d{1,2}[ºo°]?\s+DE\s+[A-ZÇ]+\s+DE\s+\d{4}\s*\.?$|^NOTA EXPLICATIVA CVM Nº \d+(?:/\d{2})?\.?$"
    r"|^EDITAL DE (?:CONSULTA|AUDIÊNCIA) PÚBLICA(?: [A-Z/]+)?(?: N[ºO°o.]*)?\s*\d+/\d{2,4}\.?$")
#: Older consolidated acts open with a banner before the title.
_BANNER_RE = re.compile(r"^TEXTO INTEGRAL D[AO] ")


def clean_page_zones(pages: list[str]) -> list[str]:
    """Clean repeating headers and footers from extracted PDF pages.

    Header lines repeating in the top zone of more than half of pages are
    stripped. Solitary page numbers in the bottom zone are removed. Legal
    devices and body content in the middle are never stripped.
    """
    if not pages:
        return []
    if len(pages) == 1:
        lines = pages[0].split("\n")
        while lines and not lines[-1].strip():
            lines.pop()
        if lines and _PAGE_NUMBER_RE.match(lines[-1].strip()):
            lines.pop()
        return ["\n".join(lines)]

    top_candidates: list[str] = []
    bottom_candidates: list[str] = []
    for p in pages:
        lines = [collapse_whitespace(ln) for ln in p.split("\n") if ln.strip()]
        if lines:
            top_candidates.extend(lines[:8])
            bottom_candidates.extend(lines[-4:])

    threshold = len(pages) / 2
    top_counts = collections.Counter(top_candidates)
    bottom_counts = collections.Counter(bottom_candidates)

    repeated_top = {
        ln
        for ln, count in top_counts.items()
        if count > threshold
        and not _DEVICE_MARKER_RE.match(ln)
        and not _ACT_TITLE_RE.match(ln)
    }
    repeated_bottom = {
        ln
        for ln, count in bottom_counts.items()
        if count > threshold and not _DEVICE_MARKER_RE.match(ln)
    }

    cleaned_pages: list[str] = []
    for p in pages:
        raw_lines = p.split("\n")
        start = 0
        for i, ln in enumerate(raw_lines):
            collapsed = collapse_whitespace(ln)
            if not collapsed:
                continue
            if collapsed in repeated_top:
                continue
            start = i
            break

        end = len(raw_lines)
        for i in range(len(raw_lines) - 1, -1, -1):
            collapsed = collapse_whitespace(raw_lines[i])
            if not collapsed:
                continue
            if collapsed in repeated_bottom or _PAGE_NUMBER_RE.match(collapsed):
                continue
            end = i + 1
            break

        cleaned_pages.append("\n".join(raw_lines[start:end]))
    return cleaned_pages


def join_pdf_lines(lines: list[str]) -> str:
    """Join the physical lines of a paragraph without ever dropping a hyphen.

    CVM files break lines at lexical hyphens (``incorporá-lo``), so removing one
    would change the legal text. A URL broken at a slash is not rejoined.
    """
    result = ""
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        glue = "" if not result or re.search(r"\w-$", result) else " "
        result += glue + stripped
    return result


#: The document system stamps this below each page of the letters it issues.
_SEI_FOOTER = (r"[^\W\d][\w -]* \d+ \(\d+\) SEI \d{{5}}\.\d{{6}}/\d{{4}}-\d{{2}} / pg\. {page}"
               # The name of the document may have any sign, but the line ends with its process and its page.
               r"|Of[ií]cio-(?:Circular|Conjunto) \d+ .{{0,120}}\(\d+\) SEI \d{{5}}\.\d{{6}}/\d{{4}}-\d{{2}} / pg\. {page}"
               r"|(?:https://)?(?:sei|super)\.cvm\.gov\.br/\S+ {page}/{total}"
               r"|https://(?:sei|super)\.cvm\.gov\.br/sei/controlador\.php\S+(?:…|\.\.\.) (?:{page}|\d{{2}}/\d{{2}}/\d{{4}})"
               r"|{page} (?:of|de) {total} \d{{1,2}}/\d{{1,2}}/\d{{4}},? \d{{2}}:\d{{2}}")
_SEI_HEADER = (r"\d{2}/\d{2}/(?:\d{4}|\d{2})(?:,? \d{2}:\d{2})? (?:SEI/CVM - \d+ - Of[ií]cio[\w -]*|:: SEI / CVM [-\u00ad] \d+ [-\u00ad] Of[ií]cio[\w \u00ad-]* ::)"
               r"|SEI/CVM - \d+ - Of[ií]cio-Circular https://(?:sei|super)\.cvm\.gov\.br/\S+"
               r"|:: SEI / CVM [-\u00ad] \d+ [-\u00ad] Of[ií]cio[\w \u00ad-]* :: (?:https://sei\.cvm\.gov\.br/\S+|P[áa]gina \d+ de \d+)")


#: The draft inside a call for comments repeats its own title, with the number still blank, on each page.
_DRAFT_TITLE_RE = re.compile(r"(?:RESOLUÇÃO|INSTRUÇÃO|DELIBERAÇÃO) CVM Nº \[[^\]\d]*\], DE \[[^\]\d]*\] DE \[[^\]\d]*\] DE (?:\d{4}|\d{0,3}\[[^\]\d]*\])")


def strip_page_furniture(pages: list[str]) -> tuple[list[str], tuple[Edit, ...]]:
    """Remove letterheads, running titles and page numbers, reporting each line.

    The act title is kept on the first page. Anything not recognized stays in
    the text, where the publication gate can refuse it.
    """
    title = draft = None
    known: set[str] = set()
    cleaned: list[str] = []
    edits: list[Edit] = []
    for number, page in enumerate(pages, 1):
        lines = page.split("\n")
        start = 0
        for index, line in enumerate(lines):
            collapsed = collapse_whitespace(line)
            if not collapsed:
                continue
            # "2000" is the end of a telephone number that did not fit in the address line.
            if _LETTERHEAD_RE.match(collapsed) or (collapsed == "2000" and edits and edits[-1].kind == "letterhead" and edits[-1].page == number):
                kind = "letterhead"
            # Some deliberations have a lone "v" typed beside the emblem, above the title.
            elif collapsed == "v" and _ACT_TITLE_RE.match(collapse_whitespace(next((text for text in lines[index + 1:] if text.strip()), ""))):
                kind = "stray-letter"
            elif re.fullmatch(_SEI_HEADER, collapsed):
                kind = "system-header"
            elif number > 1 and title is not None and (_title_key(collapsed) in (title, title + str(number)) or collapsed in known
                                                       or _title_key(_numbered_title(collapsed, number, len(pages))) == title):
                kind = "running-title"
            elif draft is not None and collapsed == draft:
                kind = "draft-title"
            elif number > 1 and collapsed == str(number):
                kind = "page-number"
            else:
                opening = [collapse_whitespace(text) for text in lines[index:] if text.strip()][:8] if number == 1 else []
                if number > 1 and draft is None and _DRAFT_TITLE_RE.fullmatch(collapsed):
                    draft = collapsed
                if opening and _BANNER_RE.match(collapsed):
                    # Some have only the banner, which contains the title.
                    collapsed = next((text for text in opening if _ACT_TITLE_RE.match(text)), _BANNER_RE.sub("", collapsed))
                    # The banner may be cut before the year.
                    if re.search(r"\bDE$", collapsed) and len(opening) > 1 and re.match(r"\d{4}\b", opening[1]):
                        collapsed += " " + opening[1]
                if opening and _ACT_TITLE_RE.match(collapsed):
                    title = _title_key(collapsed)
                    # A consolidated act adds the amending acts after the date, only on the first page.
                    dated = re.match(r".*?\bDE\s+\d{4}(?=\W+COM\b)", collapsed, re.I)
                    if dated:
                        title = _title_key(dated[0])
                    known = _variant_titles(pages, dated[0] if dated else collapsed)
                break
            edits.append(Edit(number, kind, collapsed))
            start = index + 1
        end = len(lines)
        while end > start and not lines[end - 1].strip():
            end -= 1
        while end > start and _ADDRESS_FOOTER_RE.fullmatch(collapse_whitespace(lines[end - 1])):
            edits.append(Edit(number, "address-footer", collapse_whitespace(lines[end - 1])))
            end -= 1
            while end > start and not lines[end - 1].strip():
                end -= 1
        if end > start and re.fullmatch(_SEI_FOOTER.format(page=number, total=len(pages)), collapse_whitespace(lines[end - 1])):
            edits.append(Edit(number, "system-footer", collapse_whitespace(lines[end - 1])))
            end -= 1
            while end > start and not lines[end - 1].strip():
                end -= 1
        if end > start:
            last = collapse_whitespace(lines[end - 1])
            if re.fullmatch(rf"(?:P[áa]gina\s+)?{number}(?:\s*(?:/|de)\s*{len(pages)})?", last, re.I):
                edits.append(Edit(number, "page-number", last))
                end -= 1
        cleaned.append("\n".join(lines[start:end]))
    return cleaned, tuple(edits)


def _numbered_title(text: str, number: int, total: int) -> str:
    """Take off the date and the page that some letters add to their title, or return nothing."""
    found = re.fullmatch(r"(OF[ÍI]CIO-CIRCULAR/.+?/\d{4})(?:, de \d\d/\d\d/\d{4})? – (?:fls\.|página) 0*(\d+)(?:/(\d+))?\.?", text, re.I)
    return found[1] if found and int(found[2]) == number and found[3] in (None, str(total)) else ""


def _variant_titles(pages: list[str], title: str) -> set[str]:
    """Return the title that every page after the first repeats, when it has one other number than the act.

    Several files were typed over the one of another day: "DE 05 DE JUNHO" is "DE 08 DE JUNHO" from the second page on.
    """
    def parts(text: str) -> list[str]:
        return re.findall(r"\d+|\D+", _title_key(text))

    tops = [{line for line in [collapse_whitespace(line) for line in page.split("\n") if line.strip()][:8]
             if _ACT_TITLE_RE.match(line)} for page in pages[1:]]
    act = parts(title)
    return {line for line in (set.intersection(*tops) if tops else ()) if len(parts(line)) == len(act) and [
        one.isdecimal() and other.isdecimal() for one, other in zip(parts(line), act) if one != other] == [True]
        # One page does not repeat the title: there the number of the act has to be right.
        and (len(pages) > 2 or parts(line)[1] == act[1])}


def _title_key(text: str) -> str:
    """Reduce a title to its letters and numbers: the pages of one file write "Nº 8" and "No 08"."""
    # The pages of one call write "SDM Nº 02/2012", "SDM Nº 02/12" and "Nº 02/12".
    text = re.sub(r"^(EDITAL DE \w+ PÚBLICA)(?: [A-Z]{2,4}(?= ))?(?: N\D{0,3})?\s*(\d+\s*/\s*)(?:20)?(\d{2})(?=\.?$| \d{1,3}$)", r"\1 nº \2\3", text, flags=re.IGNORECASE)
    text = re.sub(r"(?<!\d)0+(?=\d)", "", unicodedata.normalize("NFKC", text.replace("°", "º")).casefold())
    # Some guidance opinions and deliberations add "CVM" on some pages of the same file.
    return re.sub(r"^(parecerdeorientação|deliberação)cvm", r"\1", re.sub(r"\W", "", text))


def _starts_block(line: str, current: list[str]) -> bool:
    """Tell a new device from a reference that merely begins a physical line."""
    previous = current[-1]
    if any(_SIGNATURE_RE.fullmatch(text) or _DRAFT_TITLE_RE.fullmatch(text) for text in (previous, line)):
        return True
    if previous.isupper() and re.match(r"(?:Presidente|Diretora?|Superintendente)\b", line) and len(line) < 60:
        return True
    if re.search(r"\b(?:RESOLVEU|DELIBEROU):$", previous) or (previous.endswith(",") and re.match(r"1\. [A-ZÀ-Ú]", line)):
        return True
    if re.match(r"[OA] (?:PRESIDENTE|COLEGIADO|SUPERINTENDENTE)\b", line) and _SENTENCE_END_RE.search(previous):
        return True
    # The accounting standards attached to a resolution begin with the name of their committee.
    if _ANNEX_RE.match(previous) and line.startswith("COMITÊ DE PRONUNCIAMENTOS CONTÁBEIS"):
        return True
    if line == "ÍNDICE" and re.match(r"OF[ÍI]CIO[ -]CIRCULAR\b", previous):
        return True
    # Word bullets come out as characters of the Symbol and Wingdings private range.
    if re.match(r"[•▪●\uf000-\uf0ff]\s", line):
        return True
    # Form fields often have no punctuation: the numbering itself shows where the next one begins.
    # After "de", "em" or "$" the number is a date or an amount of the same sentence.
    if re.match(r"\d+(?:\.\d+)+\.\s+[A-ZÀ-Ú]", line) and not re.search(r"(?:\b(?:ite(?:m|ns)|e|ou|a|de|em)|[,$])$", previous, re.I):
        return True
    letter = re.match(r"([a-z])\)\s", line)
    if letter and re.match(r"\d+(?:\.\d+)+\.\s" if letter[1] == "a" else rf"{chr(ord(letter[1]) - 1)}\)\s", current[0]):
        return True
    item = re.match(r"(\d{1,2})\.\s", line)
    if item and re.match(rf"{int(item[1]) - 1}\.\s", current[0]) and re.search(r";(?: (?:e|ou))?$", previous):
        return True
    if not _PDF_BLOCK_START_RE.match(line):
        return False
    # The ordinal sign counts as lowercase, as in "ANEXO A À RESOLUÇÃO CVM Nº 20".
    if re.sub(r"[ºª]", "", line).isupper() and heading_level(line) is not None:
        return True
    return bool(
        _SENTENCE_END_RE.search(previous)
        or heading_level(join_pdf_lines(current)) is not None
        or (line.startswith("Art.") and not previous.endswith(","))
    )


def reconstruct_pdf_paragraphs(pages: list[str]) -> list[str]:
    """Reconstruct legal paragraphs from cleaned PDF pages."""
    paragraphs: list[str] = []
    current: list[str] = []

    def flush() -> None:
        if current:
            paragraphs.append(join_pdf_lines(current))
            current.clear()

    for page in pages:
        # A page break alone does not end a sentence.
        blank = bool(current) and bool(
            _SENTENCE_END_RE.search(current[-1]) or heading_level(join_pdf_lines(current)) is not None
        )
        leading = True
        for line in page.split("\n"):
            stripped = line.strip()
            if not stripped:
                blank = blank or not leading
                continue
            leading = False
            if current and re.match(r"o\s{3,}\S", stripped):
                # Lists of some old files use this letter as the bullet.
                flush()
            if stripped.startswith("\x00"):
                # A rebuilt table is a block of its own.
                flush()
                paragraphs.append(stripped)
                blank = False
                continue
            if current:
                # A closing parenthesis or quote ends a sentence only if the next one opens another.
                unfinished = not _SENTENCE_END_RE.search(current[-1]) or current[-1][-1] in ")”’\""
                continues = unfinished and (
                    (stripped[0].islower() and not re.match(r"[a-z]\)\s", stripped))
                    or (current[-1].endswith(",") and stripped[0] in "§0123456789")
                )
                if len(paragraphs) < 2 and (_OPENING_TITLE_RE.match(collapse_whitespace(current[0])) and len(current) == 1
                                            or _BANNER_RE.match(current[0]) and _OPENING_TITLE_RE.match(collapse_whitespace(stripped))):
                    flush()
                    current.append(stripped)
                    blank = False
                    continue
                signer = bool(paragraphs) and _SIGNATURE_RE.fullmatch(paragraphs[-1])
                if signer or (blank and not continues) or _starts_block(stripped, current):
                    flush()
            current.append(stripped)
            blank = False
    flush()
    return paragraphs


def format_pdf_blocks(paragraphs: list[str]) -> str:
    """Format reconstructed paragraphs for Markdown."""
    formatted: list[str] = []
    # Only guidance opinions use numbered topics as section headings.
    topics = any(re.match(r"PARECER\b", collapse_whitespace(para), re.I) for para in paragraphs[:1])

    for para in paragraphs:
        collapsed = collapse_whitespace(para)
        if not collapsed:
            continue
        lvl = heading_level(collapsed)
        if lvl is not None and len(collapsed) < 200:
            formatted.append(f"{'#' * lvl} {_escape_inline(collapsed)}")
        elif topics and _TOPIC_HEADING_RE.match(collapsed) and len(collapsed) < 150:
            formatted.append(f"## {_escape_inline(collapsed)}")
        else:
            formatted.append(normalize_paragraph(_escape_inline(collapsed)))

    return "\n\n".join(formatted) + "\n"


def _escape_inline(text: str) -> str:
    """Keep characters that Markdown would consume, such as masked digits."""
    text = re.sub(r"([\\`*_~])", r"\\\1", text)
    # "<Documentos Enviados>" would be read as an HTML tag and disappear.
    return re.sub(r"<(?=[A-Za-zÀ-ú/!?])", "&lt;", text)
