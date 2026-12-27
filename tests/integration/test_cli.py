"""Exercise the full MVP command boundary, including failure preservation."""

import collections
import io
import hashlib
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cvm_archive.cli import _is_supporting, main, verify_tree
from cvm_archive.convert.pdf import convert_pdf
from cvm_archive.fetch.client import BlockedError, FetchError, UnreachableError
from cvm_archive.models import Artifact, CatalogEntry, Conversion
from cvm_archive.publish.coverage import coverage_files
from cvm_archive.sources.catalog import catalog_url


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
PAGE = "https://conteudo.cvm.gov.br/legislacao/resolucoes/resol249.html"
HTML = "https://conteudo.cvm.gov.br/legislacao/resolucoes/anexos/200/resol249.htm"
STAMP = "2026-10-29T12:00:00Z"


class Client:
    def __init__(self, replies=None):
        self.replies = replies or {}
        self.calls = []

    def fetch(self, url):
        self.calls.append(url)
        reply = self.replies[url]
        if isinstance(reply, Exception):
            raise reply
        return Artifact.from_bytes(url, reply, "text/html", STAMP)

    @property
    def stats(self):
        return {"conteudo.cvm.gov.br": {"requests": len(self.calls), "failures": 0}}


def real_client():
    replies = {catalog_url("resolucoes", page): (FIXTURES / "sources" / f"catalog-resolucoes-p{page}.html").read_bytes() for page in range(1, 6)}
    replies[PAGE] = (FIXTURES / "sources/document-resol249.html").read_bytes()
    replies[HTML] = (FIXTURES / "html/resol249.htm").read_bytes()
    return Client(replies)


def command(args, client=None, day=29):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main(args, client=client, now=lambda: datetime(2026, 10, day, 12, tzinfo=timezone.utc))
    output = json.loads(stdout.getvalue().splitlines()[-1]) if stdout.getvalue().strip() else None
    return code, output, stderr.getvalue()


def snapshot(root):
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in root.rglob("*") if path.is_file()}


def synthetic(root, count=1, pdf=False, consolidated=False):
    entries, replies = [], {}
    for number in range(1, count + 1):
        page = f"https://conteudo.cvm.gov.br/legislacao/resolucoes/resol{number:03d}.html"
        html = f"https://conteudo.cvm.gov.br/legislacao/resolucoes/anexos/resol{number:03d}.htm"
        entries.append(CatalogEntry(page, f"Resolução CVM {number}", "resolucoes", str(number), "2026-10-13"))
        links = f'<a href="{html[:-4]}.pdf">[PDF]</a>' if pdf else f'<a href="{html}">[HTML]</a>'
        if consolidated:
            links += f'<a href="{html[:-4]}consolid.pdf">Texto consolidado</a>'
        replies[page] = (f'<article class="contentTextoGeral"><h2>Resolução CVM {number}</h2><section class="contentArticle">'
                         f'<p>Tue Oct 13 18:00:00 BRT 2026</p><p>Regra de teste.</p><p>{links}</p></section></article>').encode()
        if pdf:
            replies[html[:-4] + ".pdf"] = (FIXTURES / "pdf/tabela-complexa.pdf").read_bytes()
        replies[html] = (f'<html><body><div><p>RESOLUÇÃO CVM Nº {number}, DE 13 DE OUTUBRO DE 2026</p>'
                         f'<p>Art. 1º Regra {number}.</p></div></body></html>').encode()
    catalog = {"schema_versao": "1.0", "gerado_em": STAMP, "metodo": "enumeracao", "contador_divulgado": count,
               "total": count, "registros": [asdict(entry) for entry in entries]}
    (root / "catalogo").mkdir(parents=True)
    (root / "catalogo/resolucoes.json").write_text(json.dumps(catalog), encoding="utf-8")
    return Client(replies), entries


PDF = "https://conteudo.cvm.gov.br/legislacao/resolucoes/anexos/resol015.pdf"


def consolidated_client(root):
    """Catalog with Resolution 193, published only as its official consolidated PDF."""
    page = "https://conteudo.cvm.gov.br/legislacao/resolucoes/resol193.html"
    url = "https://conteudo.cvm.gov.br/export/sites/cvm/legislacao/resolucoes/anexos/100/resol193consolid.pdf"
    replies = {url: (FIXTURES / "pdf/resol193consolid.pdf").read_bytes(), page: (
        '<article class="contentTextoGeral"><h2>Resolução CVM 193</h2><section class="contentArticle">'
        '<p>Fri Oct 20 18:00:00 BRT 2023</p><p>Regra de teste.</p>'
        f'<p><a href="{url}">Texto consolidado</a></p></section></article>').encode()}
    catalog = {"schema_versao": "1.0", "gerado_em": STAMP, "metodo": "enumeracao", "contador_divulgado": 1, "total": 1,
               "registros": [asdict(CatalogEntry(page, "Resolução CVM 193", "resolucoes", "193", "2023-10-20"))]}
    (root / "catalogo").mkdir(parents=True)
    (root / "catalogo/resolucoes.json").write_text(json.dumps(catalog), encoding="utf-8")
    return Client(replies)


def pdf_client(root):
    """Catalog with one act, published only as the official PDF of Resolution 15."""
    page = "https://conteudo.cvm.gov.br/legislacao/resolucoes/resol015.html"
    links = f'<a href="{PDF}">[PDF]</a>'
    replies = {PDF: (FIXTURES / "pdf/resol015.pdf").read_bytes(), page: (
        '<article class="contentTextoGeral"><h2>Resolução CVM 15</h2><section class="contentArticle">'
        f'<p>Tue Jan 19 18:00:00 BRT 2021</p><p>Regra de teste.</p><p>{links}</p></section></article>').encode()}
    catalog = {"schema_versao": "1.0", "gerado_em": STAMP, "metodo": "enumeracao", "contador_divulgado": 1, "total": 1,
               "registros": [asdict(CatalogEntry(page, "Resolução CVM 15", "resolucoes", "15", "2021-01-19"))]}
    (root / "catalogo").mkdir(parents=True)
    (root / "catalogo/resolucoes.json").write_text(json.dumps(catalog), encoding="utf-8")
    return Client(replies)


class CliTests(unittest.TestCase):
    def test_catalog_enumerates_real_five_pages_without_resolving_integral_text(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client = real_client()
            code, output, error = command(["catalog", "--category", "resolucoes", "--output", str(root)], client)
            self.assertEqual((code, error), (0, ""))
            self.assertEqual(output["total"], 249)
            self.assertEqual(client.calls, [catalog_url("resolucoes", page) for page in range(1, 6)])
            rows = json.loads((root / "catalogo/resolucoes.json").read_bytes())["registros"]
            self.assertNotIn("id", rows[0])
            self.assertEqual(len(rows), 249)
            self.assertFalse((root / "cobertura").exists())
            self.assertFalse((root / "reguladores").exists())

    def test_catalog_repeat_keeps_bytes_and_timestamp(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            args = ["catalog", "--category", "resolucoes", "--output", str(root)]
            self.assertEqual(command(args, real_client())[0], 0)
            before = snapshot(root)
            code, output, error = command(args, real_client(), day=30)
            self.assertEqual((code, error), (0, ""))
            self.assertFalse(output["changed"])
            self.assertEqual(snapshot(root), before)

    def test_document_auto_enumerates_and_retains_full_denominator(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client = real_client()
            code, output, error = command(["collect", "--category", "resolucoes", "--output", str(root), "--document", PAGE, "--cache-dir", str(root / "cache")], client)
            self.assertEqual((code, error), (0, ""))
            self.assertEqual(output["publicados"], 1)
            self.assertEqual(output["pendentes"], 248)
            self.assertIs(output["changed"], True)
            self.assertEqual(len(client.calls), 7)
            report = json.loads((root / "cobertura/cobertura.json").read_bytes())
            self.assertEqual(report["categorias"][0]["catalogo_total"], 249)
            self.assertEqual(sum(row["id"] is None for row in report["documentos"]), 248)

    def test_repeated_document_does_not_convert_or_rewrite_unchanged_sources(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            args = ["collect", "--category", "resolucoes", "--output", str(root), "--document", PAGE, "--cache-dir", str(root / "cache")]
            self.assertEqual(command(args, real_client())[0], 0)
            before = snapshot(root)
            with patch("cvm_archive.cli.convert_html", side_effect=AssertionError("unchanged source was reconverted")):
                code, output, error = command(args, real_client(), day=30)
            self.assertEqual((code, error), (0, ""))
            self.assertFalse(output["changed"])
            self.assertEqual(output["processados"], 0)
            self.assertEqual(snapshot(root), before)

    def test_document_mode_uses_existing_complete_catalog(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client, entries = synthetic(root)
            code, _, error = command(["collect", "--category", "resolucoes", "--output", str(root), "--document", entries[0].url], client)
            self.assertEqual((code, error), (0, ""))
            self.assertNotIn(catalog_url("resolucoes", 1), client.calls)

    def test_cached_repeat_does_not_reconvert_during_preflight_verification(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            cache = root / "cache"
            args = ["collect", "--category", "resolucoes", "--output", str(root), "--document", PAGE, "--cache-dir", str(cache)]
            client = real_client()
            self.assertEqual(command(args, client)[0], 0)
            cache.mkdir()
            for url in (PAGE, HTML):
                raw = client.replies[url]
                (cache / (hashlib.sha256(raw).hexdigest() + ".html")).write_bytes(raw)
            with patch("cvm_archive.cli.convert_html", side_effect=AssertionError("cached source reconverted")):
                self.assertEqual(command(args, real_client())[0], 0)

    def test_utf16_mark_wins_over_the_declared_charset(self):
        # Resolution 204 is served as UTF-8 but its bytes are UTF-16 with a mark.
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client, _ = synthetic(root)
            html = next(url for url in client.replies if url.endswith(".htm"))
            client.replies[html] = b"\xff\xfe" + client.replies[html].decode().encode("utf-16-le")
            code, output, error = command(["collect", "--category", "resolucoes", "--output", str(root)], client)
            self.assertEqual((code, error, output["publicados"]), (0, "", 1))
            self.assertIn("Regra 1.", next((root / "reguladores").rglob("*.md")).read_text(encoding="utf-8"))

    def test_undecodable_file_does_not_stop_the_batch(self):
        for suffix in ("resol001.htm", "resol001.html"):
            with self.subTest(suffix), TemporaryDirectory() as temporary:
                root = Path(temporary)
                client, _ = synthetic(root, count=2)
                url = next(url for url in client.replies if url.endswith(suffix))
                client.replies[url] = b'<meta charset="utf-8">\xff\xe9'
                code, output, error = command(["collect", "--category", "resolucoes", "--output", str(root)], client)
                self.assertEqual((code, error, output["publicados"], output["pendentes"]), (0, "", 1, 1))
                self.assertIn("source-encoding", [row["motivo"] for row in self.coverage(root)["documentos"]])

    def collect_pdf(self, root, client, *extra):
        return command(["collect", "--category", "resolucoes", "--output", str(root), "--cache-dir", str(root / "cache"), *extra], client)

    def coverage(self, root):
        return json.loads((root / "cobertura/cobertura.json").read_bytes())

    def test_pdf_only_resolution_is_published_and_verified_against_the_cached_file(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client = pdf_client(root)
            code, output, error = self.collect_pdf(root, client)
            self.assertEqual((code, error, output["publicados"]), (0, "", 1))
            document = next((root / "reguladores").rglob("*.md"))
            text = document.read_text(encoding="utf-8")
            self.assertIn('formato_fonte: "pdf"', text)
            self.assertIn("ocr: false", text)
            self.assertIn("**Art. 2º** Esta Resolução entra em vigor", text)
            self.assertTrue(any("source bytes" in item for item in verify_tree(root)["UNVERIFIED"]))
            cache = root / "cache"
            cache.mkdir(exist_ok=True)
            raw = client.replies[PDF]
            (cache / (hashlib.sha256(raw).hexdigest() + ".pdf")).write_bytes(raw)
            self.assertEqual(verify_tree(root, cache_dir=cache)["violacoes"], [])
            document.write_text(text.replace("passa a vigorar", "deixa de vigorar"), encoding="utf-8", newline="\n")
            self.assertTrue(any("pdf-sequencia" in item for item in verify_tree(root, cache_dir=cache)["violacoes"]))
            with patch("cvm_archive.cli._poppler_ready", return_value=False):
                self.assertTrue(any("Poppler" in item for item in verify_tree(root, cache_dir=cache)["UNVERIFIED"]))

    def test_pdf_with_a_table_passes_the_final_check_against_the_cached_file(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            page = "https://conteudo.cvm.gov.br/legislacao/resolucoes/resol070.html"
            pdf = PDF.replace("015", "070")
            raw = (FIXTURES / "pdf/resol070.pdf").read_bytes()
            client = pdf_client(root)
            client.replies = {pdf: raw, page: (
                '<article class="contentTextoGeral"><h2>Resolução CVM 70</h2><section class="contentArticle">'
                f'<p>Tue Mar 22 18:00:00 BRT 2022</p><p>Regra de teste.</p><p><a href="{pdf}">[PDF]</a></p>'
                "</section></article>").encode()}
            path = root / "catalogo/resolucoes.json"
            catalog = json.loads(path.read_bytes())
            catalog["registros"] = [asdict(CatalogEntry(page, "Resolução CVM 70", "resolucoes", "70", "2022-03-22"))]
            path.write_text(json.dumps(catalog), encoding="utf-8")
            # The real client caches what it downloads, so the collector checks its own output against it.
            cache = root / "cache"
            cache.mkdir()
            (cache / (hashlib.sha256(raw).hexdigest() + ".pdf")).write_bytes(raw)
            code, output, error = self.collect_pdf(root, client)
            self.assertEqual((code, error), (0, ""))
            self.assertEqual(output["publicados"], 1)
            document = next((root / "reguladores").rglob("*.md"))
            text = document.read_text(encoding="utf-8")
            self.assertIn("<td>acima de 100.000.001</td>", text)
            document.write_text(text.replace("<td>acima de 100.000.001</td>", "<td>acima de 100.000.002</td>"),
                                encoding="utf-8", newline="\n")
            self.assertTrue(any("pdf-tabela" in item for item in verify_tree(root, cache_dir=cache)["violacoes"]))

    def test_unconverted_pdf_is_pending_and_stays_in_denominator(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client = pdf_client(root)
            client.replies[PDF] = (FIXTURES / "pdf/tabela-complexa.pdf").read_bytes()
            code, output, error = self.collect_pdf(root, client)
            self.assertEqual((code, error, output["pendentes"]), (0, "", 1))
            report = self.coverage(root)
            self.assertEqual(report["documentos"][0]["motivo"], "tabela-nao-reproduzida")
            self.assertEqual(report["categorias"][0]["catalogo_total"], 1)
            self.assertFalse((root / "reguladores").exists())

    def test_pdf_of_another_act_is_refused(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client = pdf_client(root)
            client.replies[PDF] = (FIXTURES / "pdf/resol249.pdf").read_bytes()
            self.assertEqual(self.collect_pdf(root, client)[0], 0)
            self.assertIn("artifact-identity", self.coverage(root)["documentos"][0]["motivo"])

    def test_converter_that_loses_text_cannot_publish(self):
        def lossy(data, url):
            good = convert_pdf(data, url)
            return replace(good, markdown=good.markdown.replace("na data de ", ""), source_text=good.source_text.replace("na data de ", ""))
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch("cvm_archive.cli.convert_pdf", side_effect=lossy):
                self.assertEqual(self.collect_pdf(root, pdf_client(root))[0], 0)
            self.assertEqual(self.coverage(root)["documentos"][0]["motivo"], "portao-fidelidade: pdf-sequencia")

    def test_old_pdf_pending_is_reevaluated_once_with_unchanged_sources(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client = pdf_client(root)
            client.replies[PDF] = (FIXTURES / "pdf/tabela-complexa.pdf").read_bytes()
            self.assertEqual(self.collect_pdf(root, client)[0], 0)
            before = snapshot(root)
            self.assertEqual(self.collect_pdf(root, client)[1]["processados"], 0)
            self.assertEqual({k: v for k, v in snapshot(root).items() if "logs" not in k}, {k: v for k, v in before.items() if "logs" not in k})
            report = self.coverage(root)
            report["documentos"][0]["motivo"] = "pdf-conversor-pendente"
            for name, data in coverage_files(report).items():
                (root / name).write_bytes(data)
            self.assertEqual(self.collect_pdf(root, client)[1]["processados"], 1)
            self.assertEqual(self.coverage(root)["documentos"][0]["motivo"], "tabela-nao-reproduzida")

    def test_improved_converter_replaces_its_own_old_output_once(self):
        def older(data, url):
            good = convert_pdf(data, url)
            return replace(good, markdown=good.markdown.replace("\n\nPresidente", " Presidente"))
        def blind(data, url):
            return replace(convert_pdf(data, url), markdown="", pending_reason="tabela-nao-reproduzida")
        def refused(data, url):
            good = convert_pdf(data, url)
            return replace(good, markdown=good.markdown.replace("**Art. 2º**", "Art. 2º"))
        for name, converter, files in (("format", older, 1), ("pending", blind, 0), ("refused", refused, 0)):
            with self.subTest(name), TemporaryDirectory() as temporary:
                root = Path(temporary)
                client = pdf_client(root)
                with patch("cvm_archive.cli.convert_pdf", side_effect=converter):
                    self.assertEqual(self.collect_pdf(root, client)[0], 0)
                self.assertEqual(len(self.coverage(root)["documentos"][0]["arquivos"]), files)
                self.assertEqual(self.collect_pdf(root, client)[1]["processados"], 1)
                text = next((root / "reguladores").rglob("*.md")).read_text(encoding="utf-8")
                self.assertIn("\n\nPresidente em exercício\n", text)
                self.assertEqual(self.collect_pdf(root, client)[1]["processados"], 0)

    def test_document_the_gate_still_refuses_is_not_processed_again(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client = pdf_client(root)
            with patch("cvm_archive.cli.check_pdf", return_value=("pdf-sequencia",)), patch(
                    "cvm_archive.publish.markdown.check_pdf", return_value=("pdf-sequencia",)):
                self.assertEqual(self.collect_pdf(root, client)[0], 0)
                self.assertEqual(self.coverage(root)["documentos"][0]["motivo"], "portao-fidelidade: pdf-sequencia")
                self.assertEqual(self.collect_pdf(root, client)[1]["processados"], 0)

    def test_consolidated_pdf_is_published_with_its_struck_text(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client = consolidated_client(root)
            self.assertEqual(self.collect_pdf(root, client)[0], 0)
            record = self.coverage(root)["documentos"][0]
            self.assertEqual((record["estado"], record["motivo"], len(record["arquivos"])), ("publicado", None, 1))
            text = (root / record["arquivos"][0]).read_text(encoding="utf-8")
            self.assertIn("~~**Art. 2º** Fica estabelecida", text)
            self.assertEqual(self.collect_pdf(root, client)[1]["processados"], 0)

    def test_consolidated_act_left_by_an_older_release_is_processed_again(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client = consolidated_client(root)
            def blind(data, url):
                return replace(convert_pdf(data, url), markdown="", pending_reason="tachado-nao-verificavel")
            with patch("cvm_archive.cli.convert_pdf", side_effect=blind):
                self.assertEqual(self.collect_pdf(root, client)[0], 0)
            self.assertIn("tachado-nao-verificavel", self.coverage(root)["documentos"][0]["motivo"])
            self.assertEqual(self.collect_pdf(root, client)[1]["processados"], 1)
            self.assertEqual(self.coverage(root)["documentos"][0]["estado"], "publicado")

    def test_two_pdf_files_for_one_version_are_ambiguous(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client = pdf_client(root)
            page = next(url for url in client.replies if url.endswith(".html"))
            client.replies[page] = client.replies[page].replace(b"[PDF]</a>", b'[PDF]</a> <a href="' + PDF.replace(".pdf", "b.pdf").encode() + b'">[PDF]</a>')
            self.assertEqual(self.collect_pdf(root, client)[0], 0)
            self.assertEqual(self.coverage(root)["documentos"][0]["motivo"], "integra-ambigua")

    def test_justification_file_does_not_make_the_text_ambiguous(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client = pdf_client(root)
            page = next(url for url in client.replies if url.endswith(".html"))
            extra = PDF.replace(".pdf", "_Justificativa_DispensaAIR.pdf")
            label = "Justificativa - Dispensa de Análise de Impacto Regulatório (AIR)"
            client.replies[page] = client.replies[page].replace(
                b"[PDF]</a>", f'[PDF]</a> <a href="{extra}">{label}</a>'.encode())
            with patch("cvm_archive.cli._is_supporting", return_value=False):
                self.assertEqual(self.collect_pdf(root, client)[0], 0)
                self.assertEqual(self.coverage(root)["documentos"][0]["motivo"], "integra-ambigua")
                self.assertEqual(self.collect_pdf(root, client)[1]["processados"], 0)
            # The same sources are tried again once the choice is clear.
            self.assertEqual(self.collect_pdf(root, client)[1]["processados"], 1)
            record = self.coverage(root)["documentos"][0]
            self.assertEqual((record["estado"], len(record["arquivos"])), ("publicado", 1))
            self.assertNotIn(extra, client.calls)
            self.assertEqual(self.collect_pdf(root, client)[1]["processados"], 0)

    def test_only_the_impact_analysis_justification_is_left_out(self):
        url = "https://conteudo.cvm.gov.br/export/a.pdf"
        for label, expected in (("Justificativa - Dispensa de Análise de Impacto Regulatório (AIR)", True),
                                ("Nota Explicativa à Instrução 087", True), ("Ato Declaratório 7902/04", True),
                                ("Anexo - Manual de uso", False), ("Resolução CVM 202", False), ("Justificativa", False),
                                ("Resolução CVM 202 e Justificativa - Dispensa de AIR", False)):
            with self.subTest(label):
                self.assertEqual(_is_supporting({"url": url, "label": label}), expected)

    def test_missing_poppler_stops_before_any_request(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client = pdf_client(root)
            with patch("cvm_archive.cli.find_tool", return_value=None):
                code, _, error = self.collect_pdf(root, client)
            self.assertEqual((code, client.calls), (2, []))
            self.assertIn("Poppler", error)

    def test_stable_batches_do_not_partition_the_mutable_pending_set(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client, entries = synthetic(root, count=60)
            args = ["collect", "--category", "resolucoes", "--output", str(root), "--limit", "1"]
            for batch in (0, 1):
                code, output, error = command([*args, "--batch", str(batch)], client)
                self.assertEqual((code, error), (0, ""))
            report = json.loads((root / "cobertura/cobertura.json").read_bytes())
            published = {row["id"] for row in report["documentos"] if row["estado"] == "publicado"}
            self.assertEqual(published, {"cvm-resolucao-1-2026", "cvm-resolucao-51-2026"})
            self.assertEqual(report["categorias"][0]["catalogo_total"], 60)
            self.assertNotIn(entries[1].url, client.calls)

    def test_source_without_any_answer_has_its_own_exit_code(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client, entries = synthetic(root)
            for error, expected in ((UnreachableError("transport-error"), 4), (FetchError("transport-error"), 2)):
                with self.subTest(expected=expected):
                    client.replies[entries[0].url] = error
                    self.assertEqual(command(["collect", "--category", "resolucoes", "--output", str(root)], client)[0], expected)
            self.assertFalse((root / "cobertura").exists())

    def test_pending_pass_requests_neither_published_nor_new_acts(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client, entries = synthetic(root, count=3)
            args = ["collect", "--category", "resolucoes", "--output", str(root)]
            page = client.replies[entries[1].url]
            client.replies[entries[1].url] = b"<html><body>sem o ato</body></html>"
            self.assertEqual(command([*args, "--limit", "2"], client)[0], 0)
            states = lambda: [row["estado"] for row in json.loads((root / "cobertura/cobertura.json").read_bytes())["documentos"]]
            before = collections.Counter(states())
            client.replies[entries[1].url] = page
            client.calls.clear()
            code, _, error = command([*args, "--pending"], client)
            self.assertEqual((code, error), (0, ""))
            self.assertEqual((before["publicado"], collections.Counter(states())["publicado"]), (1, 2))
            self.assertIn(entries[1].url, client.calls)
            self.assertFalse({entries[0].url, entries[2].url} & set(client.calls))
            for extra in (["--incremental"], ["--document", entries[0].url], ["--batch", "1"]):
                with self.subTest(extra=extra):
                    self.assertEqual(command([*args, "--pending", *extra], client)[0], 2)

    def test_pending_pass_converts_unchanged_sources_again(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client, _ = synthetic(root, count=2)
            args = ["collect", "--category", "resolucoes", "--output", str(root)]
            report = root / "cobertura/cobertura.json"
            with patch("cvm_archive.cli.convert_html", return_value=Conversion("", "", pending_reason="estilo-textual-nao-suportado")) as refused:
                self.assertEqual(command(args, client)[1]["pendentes"], 2)
                before = report.read_bytes()
                calls = refused.call_count
                code, output, error = command([*args, "--pending"], client)
                self.assertEqual((code, error), (0, ""))
                self.assertGreater(refused.call_count, calls)
                self.assertEqual((output["changed"], output["processados"], report.read_bytes() == before), (False, 0, True))
            code, output, error = command([*args, "--pending", "--limit", "1"], client)
            self.assertEqual((code, error), (0, ""))
            self.assertEqual((output["changed"], output["publicados"], output["pendentes"]), (True, 1, 1))
            self.assertEqual(command([*args, "--pending"], client)[1]["publicados"], 2)

    def test_unchanged_pending_does_not_consume_the_next_limit(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client, _ = synthetic(root, count=2, pdf=True)
            args = ["collect", "--category", "resolucoes", "--output", str(root), "--limit", "1"]
            self.assertEqual(command(args, client)[0], 0)
            self.assertEqual(command(args, client)[0], 0)
            report = json.loads((root / "cobertura/cobertura.json").read_bytes())
            self.assertEqual(sum(row["id"] is not None for row in report["documentos"]), 2)

    def test_original_survives_consolidated_pdf_pending(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client, _ = synthetic(root, consolidated=True)
            client.replies["https://conteudo.cvm.gov.br/legislacao/resolucoes/anexos/resol001consolid.pdf"] = (
                FIXTURES / "pdf/sem-texto.pdf").read_bytes()
            code, output, error = command(["collect", "--category", "resolucoes", "--output", str(root)], client)
            self.assertEqual((code, error), (0, ""))
            self.assertEqual((output["pendentes"], output["publicados"]), (1, 0))
            report = json.loads((root / "cobertura/cobertura.json").read_bytes())
            record = report["documentos"][0]
            self.assertEqual(len(record["arquivos"]), 1)
            self.assertIn("consolidada: ocr-pendente", record["motivo"])
            self.assertEqual(verify_tree(root)["violacoes"], [])

    def test_changed_original_that_fails_conversion_leaves_no_current_publication(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client, entries = synthetic(root)
            args = ["collect", "--category", "resolucoes", "--output", str(root)]
            self.assertEqual(command(args, client)[0], 0)
            html = next(url for url in client.replies if url.endswith(".htm"))
            client.replies[html] = b"<html><body>Unavailable document</body></html>"
            code, output, error = command(args, client)
            self.assertEqual((code, error), (0, ""))
            self.assertIs(output["changed"], True)
            self.assertEqual(output["publicados"], 0)
            self.assertFalse(list((root / "reguladores").rglob("*.md")))
            self.assertEqual(verify_tree(root)["violacoes"], [])

    def test_metadata_page_byte_change_updates_index_without_rewriting_body(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client, entries = synthetic(root)
            args = ["collect", "--category", "resolucoes", "--output", str(root)]
            self.assertEqual(command(args, client)[0], 0)
            document = next((root / "reguladores").rglob("*.md"))
            before, timestamp = document.read_bytes(), document.stat().st_mtime_ns
            client.replies[entries[0].url] += b"<!-- source bytes changed -->"
            code, output, error = command(args, client, day=30)
            self.assertEqual((code, error), (0, ""))
            self.assertTrue(output["changed"])
            self.assertEqual((document.read_bytes(), document.stat().st_mtime_ns), (before, timestamp))
            report = json.loads((root / "cobertura/cobertura.json").read_bytes())
            self.assertEqual(report["documentos"][0]["sha256_fontes"][entries[0].url], hashlib.sha256(client.replies[entries[0].url]).hexdigest())

    def test_semantically_unchanged_coverage_preserves_existing_json_bytes(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client, _ = synthetic(root)
            args = ["collect", "--category", "resolucoes", "--output", str(root)]
            self.assertEqual(command(args, client)[0], 0)
            path = root / "cobertura/cobertura.json"
            path.write_bytes((json.dumps(json.loads(path.read_bytes()), ensure_ascii=False) + "\n").encode())
            before = snapshot(root)
            code, output, error = command(args, client, day=30)
            self.assertEqual((code, error), (0, ""))
            self.assertFalse(output["changed"])
            self.assertEqual(snapshot(root), before)

    def test_cache_corruption_is_not_reported_as_verified(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            cache = root / "cache"
            client, _ = synthetic(root)
            self.assertEqual(command(["collect", "--category", "resolucoes", "--output", str(root)], client)[0], 0)
            html = next(url for url in client.replies if url.endswith(".htm"))
            cache.mkdir()
            (cache / (hashlib.sha256(client.replies[html]).hexdigest() + ".html")).write_bytes(b"tampered")
            self.assertTrue(verify_tree(root, cache_dir=cache)["violacoes"])

    def test_external_catalog_url_is_rejected_before_any_request(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client, _ = synthetic(root)
            path = root / "catalogo/resolucoes.json"
            catalog = json.loads(path.read_bytes())
            catalog["registros"][0]["url"] = "https://dados.cvm.gov.br/api/forbidden"
            path.write_text(json.dumps(catalog), encoding="utf-8")
            self.assertEqual(command(["collect", "--category", "resolucoes", "--output", str(root)], client)[0], 2)
            self.assertEqual(client.calls, [])

    def test_blocked_auto_enumeration_or_document_never_promotes_partial_data(self):
        for blocked_url in (catalog_url("resolucoes", 3), PAGE, HTML):
            with self.subTest(url=blocked_url), TemporaryDirectory() as temporary:
                root = Path(temporary) / "data"
                client = real_client()
                client.replies[blocked_url] = BlockedError("denied", 403)
                code, output, _ = command(["collect", "--category", "resolucoes", "--output", str(root), "--document", PAGE], client)
                self.assertEqual(code, 3)
                self.assertIsNone(output)
                self.assertFalse(root.exists())

    def test_failed_catalog_keeps_old_catalog_byte_for_byte(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            args = ["catalog", "--category", "resolucoes", "--output", str(root)]
            self.assertEqual(command(args, real_client())[0], 0)
            before = snapshot(root)
            client = real_client()
            client.replies[catalog_url("resolucoes", 2)] = b'<section class="listaResultados">0 resultados encontrados</section>'
            self.assertEqual(command(args, client)[0], 2)
            self.assertEqual(snapshot(root), before)

    def test_error_after_a_candidate_keeps_all_previous_public_bytes(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client, entries = synthetic(root, count=2)
            args = ["collect", "--category", "resolucoes", "--output", str(root)]
            self.assertEqual(command([*args, "--limit", "1"], client)[0], 0)
            before = snapshot(root)
            client.replies[entries[0].url] += b"<!-- changed -->"
            client.replies[entries[1].url] = FetchError("server error", 503)
            self.assertEqual(command(args, client)[0], 2)
            self.assertEqual(snapshot(root), before)

    def test_invalid_local_catalog_fails_before_fetching(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client, _ = synthetic(root)
            path = root / "catalogo/resolucoes.json"
            path.write_bytes(b"{broken")
            before = snapshot(root)
            self.assertEqual(command(["collect", "--category", "resolucoes", "--output", str(root)], client)[0], 2)
            self.assertEqual(client.calls, [])
            self.assertEqual(snapshot(root), before)

    def test_verify_has_no_network_and_reports_missing_source_bytes(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client, _ = synthetic(root)
            self.assertEqual(command(["collect", "--category", "resolucoes", "--output", str(root)], client)[0], 0)
            client.calls.clear()
            before = snapshot(root)
            code, output, error = command(["verify", "--root", str(root)], client)
            self.assertEqual((code, error), (0, ""))
            self.assertTrue(output["UNVERIFIED"])
            self.assertEqual(client.calls, [])
            self.assertEqual(snapshot(root), before)

    def test_verify_rejects_orphan_and_wrong_front_matter_digest(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client, _ = synthetic(root)
            self.assertEqual(command(["collect", "--category", "resolucoes", "--output", str(root)], client)[0], 0)
            original = next((root / "reguladores").rglob("*.md"))
            (original.parent / "orphan.md").write_bytes(original.read_bytes())
            self.assertEqual(command(["verify", "--root", str(root)])[0], 2)
            (original.parent / "orphan.md").unlink()
            source_hash = json.loads((root / "cobertura/cobertura.json").read_bytes())["documentos"][0]["sha256_fontes"][next(url for url in client.replies if url.endswith(".htm"))]
            original.write_bytes(original.read_bytes().replace(source_hash.encode(), b"0" * 64))
            self.assertEqual(command(["verify", "--root", str(root)])[0], 2)

    def test_bad_arguments_and_interval_fail_without_any_http(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            client = Client()
            base = ["collect", "--category", "resolucoes", "--output", str(root)]
            for extra in (["--limit", "0"], ["--batch", "-1"], ["--min-interval", "4"], ["--min-interval", "nan"], ["--user-agent", "anonymous"]):
                with self.subTest(extra=extra):
                    self.assertEqual(command(base + extra, client)[0], 2)
            self.assertEqual(client.calls, [])


if __name__ == "__main__":
    unittest.main()
