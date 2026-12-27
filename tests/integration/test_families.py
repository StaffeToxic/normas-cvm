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
from cvm_archive.publish.markdown import check_identity
from cvm_archive.sources.scope import scope_reason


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
        kind = "application/pdf" if url.endswith(".pdf") else "text/html"
        return Artifact.from_bytes(url, self.replies[url], kind, "2026-10-29T12:00:00Z")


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


PDF_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/pdf"


def add_letter(root, client, name, title, date, stamp, category="oficios-circulares", label="[PDF]", summary="Ementa."):
    """Catalog with one act, published as its official PDF."""
    page, pdf = f"{BASE}{category}/{name}.html", f"{BASE}{category}/anexos/{name}.pdf"
    client.replies[page] = (f'<article class="contentTextoGeral"><h2>{title}</h2><section class="contentArticle"><p>{stamp}</p>'
                            f'<p>{summary}</p><p><a href="{pdf}">{label}</a></p></section></article>').encode()
    client.replies[pdf] = (PDF_FIXTURES / f"{name}.pdf").read_bytes()
    path = root / f"catalogo/{category}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = CatalogEntry(page, title, category, None, date)
    path.write_text(json.dumps({"schema_versao": "1.0", "gerado_em": "2026-10-29T12:00:00Z", "metodo": "enumeracao",
                                "contador_divulgado": 1, "total": 1, "registros": [asdict(entry)]}), encoding="utf-8")


class CircularLetterTests(unittest.TestCase):
    LETTERS = (("oc-sep-0224", "Ofício-Circular CVM/SEP 02/24", "2024-02-15", "Thu Feb 15 12:00:00 BRT 2024"),
               ("oc-sin-0205", "Ofício-Circular CVM/SIN 02/05", "2005-02-14", "Mon Feb 14 12:00:00 BRT 2005"),
               ("oc-smi-0119", "Ofício-Circular nº 1/2019-CVM/SMI", "2019-08-07", "Wed Aug 07 12:00:00 BRT 2019"))

    def test_official_letters_are_published_and_verified(self):
        for letter in self.LETTERS:
            with self.subTest(letter[0]), TemporaryDirectory() as temporary:
                root, client = Path(temporary), Client()
                add_letter(root, client, *letter)
                self.assertEqual(collect(root, client, "oficios-circulares")[0], 0)
                record = report(root, "oficios-circulares")["documentos"][0]
                self.assertEqual((record["estado"], record["motivo"]), ("publicado", None))
                text = (root / record["arquivos"][0]).read_text(encoding="utf-8")
                self.assertNotIn("\u00ad", text)
                self.assertNotIn("/ pg. ", text)
                self.assertNotIn("controlador.php", text)
                self.assertEqual(verify_tree(root, "oficios-circulares")["violacoes"], [])

    def test_heading_of_another_letter_is_refused(self):
        text = "Ofício-Circular nº 4/2024/CVM/SIN\n\nRio de Janeiro, 6 de agosto de 2024\n\nTexto"
        good = {"tipo": "Ofício Circular", "unidade": "SIN", "numero": "04", "data": "2024-08-06"}
        self.assertEqual(check_identity(text, good), ())
        for change, failure in (({"unidade": "SMI"}, "artifact-identity"), ({"numero": "5"}, "artifact-identity"),
                                ({"numero": None}, "artifact-identity"), ({"data": "2024-08-07"}, "artifact-act-date")):
            with self.subTest(change):
                self.assertIn(failure, check_identity(text, {**good, **change}))
        self.assertIn("artifact-identity", check_identity("Manual de uso\n\n" + text, good))


class SmallFamilyTests(unittest.TestCase):
    """Explanatory notes, joint acts and ordinances, from their official files."""

    def publish(self, category, *arguments, **options):
        with TemporaryDirectory() as temporary:
            root, client = Path(temporary), Client()
            add_letter(root, client, *arguments, category=category, **options)
            self.assertEqual(collect(root, client, category)[0], 0)
            self.assertEqual(verify_tree(root, category)["violacoes"], [])
            record = report(root, category)["documentos"][0]
            texts = [(root / name).read_text(encoding="utf-8") for name in record["arquivos"]]
            return record, "".join(texts), client

    def test_note_is_identified_by_the_act_it_explains(self):
        # The summary links the act, which must not be taken for the text of the note.
        record, text, _ = self.publish(
            "notas-explicativas", "nota204", "Nota Explicativa à Instrução CVM 204", "1993-12-07", "Tue Dec 07 12:00:00 BRST 1993",
            label="Nota Explicativa referente à Instrução CVM 204 [PDF]",
            summary='Referente à Instrução CVM <a href="/legislacao/instrucoes/anexos/200/inst204.pdf">204/93</a>')
        self.assertEqual((record["id"], record["estado"]), ("cvm-nota-explicativa-instrucao-204-1993", "publicado"))
        self.assertIn('classe: "orientação"', text)
        self.assertEqual(text.count("NOTA EXPLICATIVA À INSTRUÇÃO CVM Nº 204"), 1)

    def test_joint_act_names_both_bodies_and_keeps_each_signer_together(self):
        record, text, _ = self.publish("decisoes-conjuntas", "dcspcvm12", "Decisão Conjunta SPC/CVM 12/08 (Revogada)", "2008-05-07",
                                       "Wed May 07 12:00:00 BRT 2008", label="Decisão Conjunta SPC/CVM 12/08 [PDF]")
        self.assertEqual((record["id"], record["estado"]), ("cvm-decisao-conjunta-spc-12-2008", "publicado"))
        self.assertIn('orgao: "Secretaria de Previdência Complementar / Comissão de Valores Mobiliários"', text)
        self.assertTrue(text.endswith("Original assinado por\n\nMARIA HELENA DOS SANTOS FERNANDES DE SANTANA\n\n"
                                      "Presidente da Comissão de Valores Mobiliários\n\nOriginal assinado por\n\n"
                                      "RICARDO PENA PINHEIRO\n\nSecretário de Previdência Complementar\n"))

    def test_normative_ordinance_is_published(self):
        record, text, _ = self.publish("portarias", "PortariaPTE2022_123", "Portaria CVM/PTE Nº 123/2022", "2022-08-30", "Tue Aug 30 12:00:00 BRT 2022")
        self.assertEqual((record["id"], record["estado"]), ("cvm-portaria-pte-123-2022", "publicado"))
        self.assertNotIn("MINISTÉRIO DA ECONOMIA - ME", text)

    def test_other_ordinances_are_not_even_requested(self):
        for number, state in (("177/2026", ("fora-de-escopo", "portaria-administrativa")), ("101/2021", ("fora-de-escopo", "portaria-administrativa")),
                              ("999/2027", ("pendente", "revisao-de-escopo"))):
            with self.subTest(number):
                record, text, client = self.publish("portarias", "PortariaPTE2022_123", f"Portaria CVM/PTE Nº {number}", "2022-08-30", "")
                self.assertEqual((record["estado"], record["motivo"], text, client.calls), (*state, "", []))

    def test_general_rule_of_proceedings_is_in_scope(self):
        self.assertIsNone(scope_reason(CatalogEntry("https://conteudo.cvm.gov.br/legislacao/portarias/portaria2022_103.html",
                                                    "Portaria CVM/PTE Nº 103/2022", "portarias", None, "2022-07-14")))

    def test_title_of_another_act_is_refused(self):
        cases = (("Nota Explicativa", None, "Instrução 204", "1993-12-07", "Nota Explicativa à Instrução CVM 204",
                  "NOTA EXPLICATIVA À INSTRUÇÃO CVM Nº 204, DE 07 DE DEZEMBRO DE 1993."),
                 ("Decisão Conjunta", "SPC", "1", "1996-12-19", "Decisão Conjunta SPC/CVM 01/96", "DECISÃO-CONJUNTA CVM/SPC Nº 01, DE 19 DE DEZEMBRO DE 1996."),
                 ("Portaria", "PTE", "123", "2022-08-30", "Portaria CVM/PTE Nº 123/2022", "PORTARIA CVM/PTE/Nº 123, DE 30 DE AGOSTO DE 2022"))
        for kind, unit, number, date, title, line in cases:
            fields = {"tipo": kind, "unidade": unit, "numero": number, "data": date, "titulo": title}
            with self.subTest(kind):
                self.assertEqual(check_identity(line + "\n\nTexto", fields), ())
                self.assertIn("artifact-act-date", check_identity(line, {**fields, "data": "2001-01-01"}))
                self.assertIn("artifact-identity", check_identity(line, {**fields, "numero": number[:-1] + "9"}))
                self.assertIn("artifact-identity", check_identity("Outro texto\n\n" + line, fields))
        self.assertIn("artifact-identity", check_identity(cases[1][-1], {"tipo": "Decisão Conjunta", "unidade": "BACEN", "numero": "1", "data": "1996-12-19",
                                                                         "titulo": "Decisão Conjunta BACEN/CVM 01/96"}))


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
