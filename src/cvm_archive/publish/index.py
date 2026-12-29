"""Reading index of the published acts, derived only from the front matter of the archive."""

from __future__ import annotations

import re
from itertools import groupby
from pathlib import Path

from cvm_archive.gates.metadata import TYPES
from cvm_archive.publish.markdown import parse_document

FOLDER = "reguladores/cvm"
FAMILIES = {
    "resolucoes": "Resoluções",
    "instrucoes": "Instruções",
    "deliberacoes": "Deliberações",
    "pareceres-orientacao": "Pareceres de Orientação",
    "oficios-circulares": "Ofícios Circulares",
    "notas-explicativas": "Notas Explicativas",
    "decisoes-conjuntas": "Atos Conjuntos",
    "portarias": "Portarias",
    "audiencias-publicas": "Audiências e Consultas Públicas",
    "perguntas-e-respostas": "Perguntas e Respostas",
    "manuais": "Manuais e Guias",
}
NOTE = ("Arquivo gerado por `python -m cvm_archive.cli index --root .` a partir dos cabeçalhos. "
        "Não edite à mão.")


def _cell(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"([\\|<\[\]*_`])", r"\\\1", text)


def _number(text: str | None) -> int:
    found = re.match(r"\d+", text or "")
    return int(found.group()) if found else 0


def _year(path: Path) -> str:
    return path.parent.name if path.parent.name.isdigit() else ""


def _row(folder: Path, versions: list[tuple[Path, dict]]) -> str:
    # The original text comes first, and its fields describe the act.
    versions.sort(key=lambda item: (item[1]["versao_texto"] == "consolidada", item[0].name))
    fields = versions[0][1]
    links = " · ".join(
        f"[{'consolidado' if item['versao_texto'] == 'consolidada' else 'original'}]({path.relative_to(folder).as_posix()})"
        for path, item in versions)
    # A missing value means that the source did not prove it, so nothing is claimed about the act.
    revoked = {True: "revogada", False: "não revogada"}.get(fields["revogada"], "não comprovada")
    return (f"| {_cell(fields['numero'] or '—')} | {_cell(fields['titulo'])} | {fields['data'] or '—'} "
            f"| {revoked} | {_cell(fields['ementa'] or '—')} | {links} |")


def build_index(root: Path) -> dict[str, bytes]:
    """Return every index file by path. The same archive always gives the same bytes."""
    folder = root / FOLDER
    if set(FAMILIES) != {value[2] for value in TYPES.values()}:
        raise ValueError("index families disagree with the archive families")
    files, summary = {}, []
    for family, name in FAMILIES.items():
        acts: dict[str, list[tuple[Path, dict]]] = {}
        for path in (folder / family).rglob("*.md"):
            fields, _ = parse_document(path.read_bytes())
            acts.setdefault(fields["id"], []).append((path, fields))
        if not acts:
            continue

        def order(item):
            path, fields = min(item[1], key=lambda version: version[0].name)
            return _year(path), fields["data"] or "", _number(fields["numero"]), item[0]

        ordered = sorted(acts.items(), key=order, reverse=True)
        total = f"{len(acts)} {'ato' if len(acts) == 1 else 'atos'}, do mais recente ao mais antigo."
        lines = [f"# Índice: {name}", "", f"[Todas as famílias](INDICE.md) · {total}", "", NOTE]
        for year, group in groupby(ordered, key=lambda item: order(item)[0]):
            lines += ["", f"## {year or 'Sem ano'}", "",
                      "| Número | Título | Data | Revogação | Ementa | Texto |", "|---:|---|---|---|---|---|"]
            lines += [_row(folder, versions) for _, versions in group]
        target = f"INDICE-{family}.md"
        files[f"{FOLDER}/{target}"] = ("\n".join(lines) + "\n").encode("utf-8")
        years = sorted({year for item in acts.items() if (year := order(item)[0])})
        period = "—" if not years else years[0] if len(years) == 1 else f"{years[0]} a {years[-1]}"
        summary.append((f"| [{name}]({target}) | {len(acts)} | {period} |", len(acts)))
    lines = ["# Índice das normas publicadas", "",
             "Abra a família e use a busca do navegador (Ctrl+F) por número, assunto ou data.", "",
             "Revogação \"não comprovada\" quer dizer que a fonte oficial não permitiu confirmar a situação, e não que a norma está em vigor.", "",
             "O total passa o do README porque inclui atos com alguma versão ainda pendente na [cobertura](../../cobertura/COBERTURA.md).", "",
             NOTE, "", "| Família | Atos | Período |", "|---|---:|---|"]
    lines += [row for row, _ in summary]
    lines.append(f"| **Total** | **{sum(count for _, count in summary)}** | |")
    files[f"{FOLDER}/INDICE.md"] = ("\n".join(lines) + "\n").encode("utf-8")
    return files
