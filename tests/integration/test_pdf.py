"""Integration tests for textual PDF extraction and zone normalization (T010 / US3).

Verifies Poppler layout extraction, repeating header/footer stripping,
hyphenation resolution, URL preservation across line breaks, bolding of legal
devices (Art., §, Parágrafo único, items, subitems), structural headings,
detection of scanned PDFs (ocr-pendente) and complex tables (tabela-nao-reproduzida).
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import os
import unittest
from unittest.mock import patch

from cvm_archive.convert.pdf import _has_complex_table, convert_pdf, find_pdftotext
from cvm_archive.gates.fidelity import _markdown_parts, _tokens, read_html_text
from cvm_archive.normalize.text import (
    clean_page_zones,
    format_pdf_blocks,
    join_pdf_lines,
    reconstruct_pdf_paragraphs,
    strip_page_furniture,
)
from cvm_archive.poppler import PopplerError, find_tool

FIXTURES = pathlib.Path(__file__).resolve().parents[1] / "fixtures" / "pdf"


def read_fixture_bytes(name: str) -> bytes:
    """Read a fixture as raw bytes."""
    return (FIXTURES / name).read_bytes()


class ManifestTests(unittest.TestCase):
    """The PDF fixtures carry their own provenance manifest and valid digests."""

    def setUp(self):
        self.raw = (FIXTURES / "manifest.json").read_text(encoding="utf-8")
        self.manifest = json.loads(self.raw)
        self.entries = {
            entry["arquivo"]: entry for entry in self.manifest["fixtures"]
        }

    def test_every_file_matches_its_manifest_digest(self):
        for name, entry in self.entries.items():
            content = read_fixture_bytes(name)
            self.assertEqual(
                hashlib.sha256(content).hexdigest(),
                entry["sha256"],
                f"digest mismatch for fixture {name}",
            )


class PopplerDiscoveryTests(unittest.TestCase):
    """The Poppler binary is discovered from PATH or environment."""

    def test_pdftotext_is_found(self):
        exe = find_pdftotext()
        self.assertIsNotNone(exe, "pdftotext must be discoverable in test environment")


class PageZoneNormalizationTests(unittest.TestCase):
    """Headers and footers are identified by frequency in top/bottom zones."""

    def test_strip_repeated_headers_and_page_numbers(self):
        page1 = (
            "COMISSÃO DE VALORES MOBILIÁRIOS\n"
            "Rua Sete de Setembro, 111\n"
            "www.cvm.gov.br\n"
            "PARECER DE ORIENTAÇÃO CVM Nº 40, DE 11 DE OUTUBRO DE 2022\n"
            "Corpo da página 1.\n"
            "1\n"
        )
        page2 = (
            "COMISSÃO DE VALORES MOBILIÁRIOS\n"
            "Rua Sete de Setembro, 111\n"
            "www.cvm.gov.br\n"
            "Corpo da página 2 com dispositivo Art. 1º.\n"
            "2\n"
        )
        cleaned = clean_page_zones([page1, page2])
        self.assertEqual(len(cleaned), 2)
        # Repeated institutional header is stripped from both pages
        self.assertNotIn("Rua Sete de Setembro", cleaned[0])
        self.assertNotIn("Rua Sete de Setembro", cleaned[1])
        # Epigraph of the act on page 1 is preserved
        self.assertIn("PARECER DE ORIENTAÇÃO CVM Nº 40", cleaned[0])
        # Body text is preserved
        self.assertIn("Corpo da página 1.", cleaned[0])
        self.assertIn("Corpo da página 2 com dispositivo Art. 1º.", cleaned[1])
        # Standalone page numbers in footer are stripped
        lines_p1 = [ln.strip() for ln in cleaned[0].split("\n") if ln.strip()]
        lines_p2 = [ln.strip() for ln in cleaned[1].split("\n") if ln.strip()]
        self.assertNotEqual(lines_p1[-1], "1")
        self.assertNotEqual(lines_p2[-1], "2")

    def test_single_page_removes_standalone_page_number_only(self):
        page = "RESOLUÇÃO CVM Nº 999\nArt. 1º Texto.\n1\n"
        cleaned = clean_page_zones([page])
        self.assertEqual(len(cleaned), 1)
        self.assertIn("RESOLUÇÃO CVM Nº 999", cleaned[0])
        self.assertIn("Art. 1º Texto.", cleaned[0])
        lines = [ln.strip() for ln in cleaned[0].split("\n") if ln.strip()]
        self.assertNotEqual(lines[-1], "1")


class HyphenationAndUrlTests(unittest.TestCase):
    """Line-break hyphens and split URLs are resolved correctly."""

    def test_line_end_hyphen_is_never_dropped(self):
        self.assertEqual(join_pdf_lines(["para incorporá-", "lo ao fundo"]), "para incorporá-lo ao fundo")
        self.assertEqual(join_pdf_lines(["regra econômico-", "financeira"]), "regra econômico-financeira")

    def test_dash_after_a_space_stays_apart(self):
        self.assertEqual(join_pdf_lines(["Seção I -", "Regras"]), "Seção I - Regras")

    def test_broken_url_across_lines_is_preserved_without_space(self):
        lines = [
            "disponível em https://www.oecd.org/daf/fin/financial-",
            "markets/Why-Decentralised-Finance-DeFi-Matters-and-the-Policy-Implications.pdf, último acesso",
        ]
        joined = join_pdf_lines(lines)
        expected_url = (
            "https://www.oecd.org/daf/fin/financial-markets/Why-Decentralised-"
            "Finance-DeFi-Matters-and-the-Policy-Implications.pdf"
        )
        self.assertIn(expected_url, joined)
        self.assertNotIn("financial- markets", joined)


class LegalBlockFormattingTests(unittest.TestCase):
    """Devices and headings are properly recognized and formatted."""

    def test_devices_and_headings_formatting(self):
        pages = [
            (
                "PARECER DE ORIENTAÇÃO CVM Nº 40, DE 11 DE OUTUBRO DE 2022\n\n"
                "1. Objeto deste Parecer de Orientação\n\n"
                "Art. 1º O Colegiado aprova as regras.\n\n"
                "I - primeiro inciso;\n\n"
                "§ 1º Primeiro parágrafo.\n\n"
                "Parágrafo único. Regra única.\n\n"
                "a) primeira alínea."
            )
        ]
        paras = reconstruct_pdf_paragraphs(pages)
        md = format_pdf_blocks(paras)
        self.assertTrue(md.startswith("PARECER DE ORIENTAÇÃO CVM Nº 40, DE 11 DE OUTUBRO DE 2022\n\n"))
        self.assertIn("## 1. Objeto deste Parecer de Orientação", md)
        self.assertIn("**Art. 1º** O Colegiado aprova as regras.", md)
        self.assertIn("I - primeiro inciso;", md)
        self.assertIn("**§ 1º** Primeiro parágrafo.", md)
        self.assertIn("**Parágrafo único.** Regra única.", md)
        self.assertIn("a) primeira alínea.", md)


class PdfConversionIntegrationTests(unittest.TestCase):
    """Full conversion of sample PDF fixture."""

    def setUp(self):
        self.pdf_bytes = read_fixture_bytes("pare040-sample.pdf")

    def test_sample_parecer_conversion(self):
        conv = convert_pdf(self.pdf_bytes, "https://conteudo.cvm.gov.br/pare040.pdf")
        self.assertIsNone(conv.pending_reason)
        md = conv.markdown
        # The publisher writes the document heading, so the body has no other one
        self.assertTrue(md.startswith("PARECER DE ORIENTAÇÃO CVM Nº 40, DE 11 DE OUTUBRO DE 2022\n\n"))
        # Topics
        self.assertIn("## 1. Objeto deste Parecer de Orientação", md)
        self.assertIn("## 2. Mercado de Valores Mobiliários e Criptoativos", md)
        # Legal devices bolded
        self.assertIn("**Art. 1º**", md)
        self.assertIn("**§ 1º**", md)
        self.assertIn("**§ 2º**", md)
        self.assertIn("**Parágrafo único.**", md)
        self.assertIn("I - aos participantes do mercado;", md)
        self.assertIn("a) relativamente aos emissores registrados;", md)
        # Institutional header not repeated
        self.assertNotIn("Rua Sete de Setembro", md)
        # Footnotes preserved
        self.assertIn("1 Essa definição cumpre o fim de delinear o objeto", md)
        # Broken OECD URL joined cleanly
        self.assertIn(
            "https://www.oecd.org/daf/fin/financial-markets/Why-Decentralised-Finance-DeFi-Matters-and-the-Policy-Implications.pdf",
            md,
        )


class PdfPendingReasonTests(unittest.TestCase):
    """Fidelity gates: failure to extract or complex tables yield explicit pending states."""

    def test_empty_bytes_is_arquivo_vazio(self):
        conv = convert_pdf(b"", "https://example.com/vazio.pdf")
        self.assertEqual(conv.pending_reason, "arquivo-vazio")

    def test_scanned_pdf_triggers_ocr_pendente(self):
        empty_pdf = read_fixture_bytes("sem-texto.pdf")
        conv = convert_pdf(empty_pdf, "https://example.com/scanned.pdf")
        self.assertEqual(conv.pending_reason, "ocr-pendente")

    def test_complex_table_triggers_tabela_nao_reproduzida(self):
        table_pdf = read_fixture_bytes("tabela-complexa.pdf")
        conv = convert_pdf(table_pdf, "https://example.com/table.pdf")
        self.assertEqual(conv.pending_reason, "tabela-nao-reproduzida")

    def test_missing_poppler_is_an_environment_error(self):
        with patch.dict(os.environ, {"PATH": "", "POPPLER_PATH": ""}), self.assertRaises(PopplerError):
            convert_pdf(read_fixture_bytes("pare040-sample.pdf"), "https://example.com/doc.pdf")

    def test_program_that_is_not_poppler_is_refused(self):
        with patch("cvm_archive.poppler._is_poppler", return_value=False):
            self.assertIsNone(find_tool("pdftotext"))

    def test_corrupt_file_is_pending(self):
        self.assertEqual(convert_pdf(b"not a pdf", "https://example.com/doc.pdf").pending_reason, "pdf-conversor-falha")

    def test_image_below_the_letterhead_is_pending(self):
        with patch("cvm_archive.convert.pdf.image_boxes", return_value=[(1, 0.02, 0.1), (1, 0.4, 0.6)]):
            conv = convert_pdf(read_fixture_bytes("resol015.pdf"), "https://example.com/doc.pdf")
        self.assertEqual(conv.pending_reason, "imagem-nao-verificada")

    def test_one_textless_page_stops_the_whole_document(self):
        pages = ["RESOLUÇÃO CVM Nº 1, DE 1º DE JANEIRO DE 2021\nArt. 1º Texto.\n", "\n"]
        with patch("cvm_archive.convert.pdf.page_texts", return_value=pages):
            conv = convert_pdf(read_fixture_bytes("resol015.pdf"), "https://example.com/doc.pdf")
        self.assertEqual(conv.pending_reason, "ocr-pendente")


class OfficialResolutionTests(unittest.TestCase):
    """Real CVM files, not files produced for these tests."""

    def test_pdf_has_the_same_words_as_the_official_html(self):
        conv = convert_pdf(read_fixture_bytes("resol249.pdf"), "https://example.com/doc.pdf")
        html = (FIXTURES.parent / "html" / "resol249.htm").read_text(encoding="utf-8")
        self.assertIsNone(conv.pending_reason)
        self.assertEqual(_tokens(_markdown_parts(conv.markdown)[0]), _tokens(read_html_text(html)))
        self.assertIn("\n\n## ANEXO A\n\n", conv.markdown)

    def test_short_resolution(self):
        conv = convert_pdf(read_fixture_bytes("resol015.pdf"), "https://example.com/doc.pdf")
        self.assertIsNone(conv.pending_reason)
        self.assertNotIn("Rua Sete de Setembro", conv.markdown)
        self.assertIn("\n\n**Art. 2º** Esta Resolução entra em vigor na data de sua publicação.\n\n", conv.markdown)
        self.assertTrue(conv.markdown.endswith("\n\nGUSTAVO MACHADO GONZALEZ\n\nPresidente em exercício\n"))

    def test_table_is_pending(self):
        conv = convert_pdf(read_fixture_bytes("resol200.pdf"), "https://example.com/doc.pdf")
        self.assertEqual((conv.pending_reason, conv.markdown), ("tabela-nao-reproduzida", ""))


class PageFurnitureTests(unittest.TestCase):
    TITLE = "RESOLUÇÃO CVM Nº 1, DE 1º DE JANEIRO DE 2021"

    def test_removed_lines_are_reported_and_the_first_title_stays(self):
        pages = [f"www.cvm.gov.br\n{self.TITLE}\nArt. 1º Texto\n", f"www.cvm.gov.br\n{self.TITLE}   2\ncontinua.\n2\n"]
        cleaned, edits = strip_page_furniture(pages)
        self.assertEqual(cleaned[0].splitlines(), [self.TITLE, "Art. 1º Texto"])
        self.assertEqual(cleaned[1].splitlines(), ["continua."])
        self.assertEqual([(e.page, e.kind) for e in edits],
                         [(1, "letterhead"), (2, "letterhead"), (2, "running-title"), (2, "page-number")])

    def test_unknown_repeated_line_is_kept(self):
        cleaned, edits = strip_page_furniture(["Minuta\nTexto um.", "Minuta\nTexto dois."])
        self.assertEqual((cleaned[1], edits), ("Minuta\nTexto dois.", ()))

    def test_reference_at_the_start_of_a_line_does_not_open_a_paragraph(self):
        page = "Art. 1º Aplica-se o disposto nos arts. 2º e\n3º, na forma do\n§ 2º do art. 4º."
        self.assertEqual(len(reconstruct_pdf_paragraphs([page])), 1)

    def test_annex_after_a_page_break_opens_a_block(self):
        pages = ["RESOLUÇÃO CVM Nº 20, DE 1º DE JANEIRO DE 2021\nArt. 1º Vale em 2021.\nAssinado eletronicamente por\nMarcelo Barbosa\nPresidente",
                 "ANEXO A À RESOLUÇÃO CVM Nº 20, DE 1º DE JANEIRO DE 2021\nDispõe sobre."]
        self.assertEqual(reconstruct_pdf_paragraphs(pages)[1:6],
                         ["Art. 1º Vale em 2021.", "Assinado eletronicamente por", "Marcelo Barbosa", "Presidente",
                          "ANEXO A À RESOLUÇÃO CVM Nº 20, DE 1º DE JANEIRO DE 2021 Dispõe sobre."])

    def test_justified_summary_is_not_a_table_but_the_same_gap_later_is(self):
        head = "RESOLUÇÃO CVM Nº 1, DE 1º DE JANEIRO DE 2021\n"
        gap = "Dispõe    sobre    a    emissão\n"
        clause = "O PRESIDENTE DA COMISSÃO torna público\n"
        self.assertFalse(_has_complex_table([head + gap + clause]))
        self.assertTrue(_has_complex_table([head + clause + gap]))
        self.assertTrue(_has_complex_table([head + gap]))
        self.assertTrue(_has_complex_table([head + clause, gap]))

    def test_masked_digits_survive_markdown(self):
        text = "Fulano, CPF nº ***.976.807-**, foi_intimado."
        self.assertEqual(_tokens(_markdown_parts(format_pdf_blocks([text]))[0]), _tokens(text))


if __name__ == "__main__":
    unittest.main()
