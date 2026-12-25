"""Collect several act families into one tree, each with its own catalog and report."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from cvm_archive.cli import KINDS, main, verify_tree
from cvm_archive.fetch.client import BlockedError, DisallowedError
from cvm_archive.models import Artifact, CatalogEntry


BASE = "https://conteudo.cvm.gov.br/legislacao/"
EPIGRAPHS = {"resolucoes": "RESOLUÇÃO CVM Nº", "instrucoes": "INSTRUÇÃO CVM Nº", "deliberacoes": "DELIBERAÇÃO CVM Nº",
             "pareceres-orientacao": "PARECER DE ORIENTAÇÃO CVM Nº"}


class Client:
    stats = {}

    def __init__(self):
        self.replies, self.calls = {}, []

    def fetch(self, url):
        self.calls.append(url)
        if isinstance(self.replies[url], Exception):
            raise self.replies[url]
        return Artifact.from_bytes(url, self.replies[url], "text/html", "2026-10-29T12:00:00Z")


def add_family(root, client, category, count=1, kind=None):
    entries = []
    for number in range(1, count + 1):
        page, text = f"{BASE}{category}/act{number:03}.html", f"{BASE}{category}/anexos/act{number:03}.htm"
        name = kind or KINDS[category]
        client.replies[page] = (
            f'<article class="contentTextoGeral"><h2>{name} CVM {number}</h2><section class="contentArticle">'
            f'<p>Wed Mar 01 12:00:00 BRT 1995</p><p>Ementa.</p><p><a href="{text}">[HTML]</a></p></section></article>').encode()
        client.replies[text] = (f"<html><body><div><p>{EPIGRAPHS[category]} {number}, DE 1º DE MARÇO DE 1995</p>"
                                f"<p>Art. 1º Regra {number}.</p></div></body></html>").encode()
        entries.append(CatalogEntry(page, f"{name} CVM {number}", category, str(number), "1995-03-01"))
    path = root / f"catalogo/{category}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema_versao": "1.0", "gerado_em": "2026-10-29T12:00:00Z", "metodo": "enumeracao",
                                "contador_divulgado": count, "total": count, "registros": [asdict(entry) for entry in entries]}),
                    encoding="utf-8")
    return entries


def run(root, client, *arguments):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main([*arguments], client=client, now=lambda: datetime(2026, 10, 29, 12, tzinfo=timezone.utc))
    return code, stdout.getvalue(), stderr.getvalue()


def collect(root, client, category):
    return run(root, client, "collect", "--category", category, "--output", str(root), "--cache-dir", str(root / "cache"))


def report(root, category):
    return json.loads((root / f"cobertura/{category}.json").read_bytes())


class FamilyTests(unittest.TestCase):
    def test_each_family_has_its_own_folder_and_report(self):
        with TemporaryDirectory() as temporary:
            root, client = Path(temporary), Client()
            for category in EPIGRAPHS:
                add_family(root, client, category)
                code, _, error = collect(root, client, category)
                self.assertEqual((code, error), (0, ""), category)
            for category, name in (("instrucoes", "cvm-instrucao-1-1995"), ("deliberacoes", "cvm-deliberacao-1-1995"),
                                   ("pareceres-orientacao", "cvm-parecer-de-orientacao-1-1995")):
                with self.subTest(category):
                    text = (root / f"reguladores/cvm/{category}/1995/{name}.md").read_text(encoding="utf-8")
                    self.assertIn(f'tipo: "{KINDS[category]}"', text)
                    self.assertIn("**Art. 1º** Regra 1.", text)
                    self.assertEqual(report(root, category)["categorias"][0]["tipo"], KINDS[category])
                    self.assertIn(name, (root / f"cobertura/{category}.md").read_text(encoding="utf-8"))
            self.assertEqual(report(root, "cobertura")["categorias"][0]["tipo"], "Resolução")
            code, output, _ = run(root, client, "verify", "--root", str(root))
            self.assertEqual(code, 0)
            self.assertEqual(sorted(row["tipo"] for row in json.loads(output)["categorias"]), sorted(KINDS[category] for category in EPIGRAPHS))

    def test_verify_reports_a_problem_in_any_family(self):
        with TemporaryDirectory() as temporary:
            root, client = Path(temporary), Client()
            for category in ("resolucoes", "instrucoes"):
                add_family(root, client, category)
                self.assertEqual(collect(root, client, category)[0], 0)
            before = (root / "cobertura/cobertura.json").read_bytes()
            stray = root / "reguladores/cvm/instrucoes/1995/stray.md"
            stray.write_text("stray", encoding="utf-8")
            self.assertEqual(run(root, client, "verify", "--root", str(root))[0], 2)
            self.assertEqual(verify_tree(root)["violacoes"], [])
            self.assertNotEqual(collect(root, client, "instrucoes")[0], 0)
            self.assertEqual(collect(root, client, "resolucoes")[0], 0)
            self.assertEqual((root / "cobertura/cobertura.json").read_bytes(), before)
            stray.unlink()
            (root / "reguladores/cvm/outra").mkdir()
            code, output, _ = run(root, client, "verify", "--root", str(root))
            self.assertEqual((code, json.loads(output)["violacoes"]), (2, ["folder of an unknown family: outra"]))

    def test_act_of_another_family_is_not_published(self):
        with TemporaryDirectory() as temporary:
            root, client = Path(temporary), Client()
            add_family(root, client, "instrucoes", kind="Deliberação")
            self.assertEqual(collect(root, client, "instrucoes")[0], 0)
            record = report(root, "instrucoes")["documentos"][0]
            self.assertEqual((record["estado"], record["motivo"], record["arquivos"]), ("pendente", "tipo-de-outra-familia", []))

    def test_page_excluded_by_robots_is_recorded_and_the_batch_goes_on(self):
        with TemporaryDirectory() as temporary:
            root, client = Path(temporary), Client()
            entries = add_family(root, client, "deliberacoes", count=3)
            client.replies[entries[0].url] = DisallowedError("disallowed-by-robots")
            client.replies[f"{BASE}deliberacoes/anexos/act002.htm"] = DisallowedError("disallowed-by-robots")
            for _ in range(2):
                self.assertEqual(collect(root, client, "deliberacoes")[0], 0)
                records = {record["fonte_cvm"]: record for record in report(root, "deliberacoes")["documentos"]}
                self.assertEqual([(records[entry.url]["estado"], records[entry.url]["motivo"]) for entry in entries],
                                 [("pendente", "excluida-por-robots")] * 2 + [("publicado", None)])

    def test_refusal_by_the_host_still_stops_the_batch(self):
        with TemporaryDirectory() as temporary:
            root, client = Path(temporary), Client()
            entries = add_family(root, client, "deliberacoes", count=2)
            client.replies[entries[0].url] = BlockedError("blocked", status=403)
            self.assertEqual(collect(root, client, "deliberacoes")[0], 3)
            self.assertEqual(client.calls, [entries[0].url])
            self.assertFalse((root / "cobertura").exists())


if __name__ == "__main__":
    unittest.main()
