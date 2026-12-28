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

from cvm_archive.convert.pdf import _has_complex_table, _is_signature_seal, _separate_entries, convert_pdf, find_pdftotext
from cvm_archive.convert.pdf_tables import UnreadableTable, find_tables, join_pages, render_table, table_cells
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

    def test_table_with_merged_cells(self):
        conv = convert_pdf(read_fixture_bytes("resol011.pdf"), "https://example.com/doc.pdf")
        self.assertIsNone(conv.pending_reason)
        self.assertIn('<tr><td colspan="2">DESPESAS DO CLUBE</td>', conv.markdown)
        self.assertIn('<tr><td rowspan="2">Taxa de administração<br>', conv.markdown)
        self.assertIn("<tr><td>Parte variável (taxa de performance)</td><td></td></tr>", conv.markdown)

    def test_table_split_by_page_breaks_is_one_table_with_whole_rows(self):
        conv = convert_pdf(read_fixture_bytes("resol045.pdf"), "https://example.com/doc.pdf")
        self.assertIsNone(conv.pending_reason)
        rows = [line for line in conv.markdown.splitlines() if line.startswith("<tr>")]
        self.assertEqual(conv.markdown.count("<table>"), 1)
        self.assertEqual([row.split("</td>")[0][8:] for row in rows],
                         ["GRUPO", "GRUPO I", "GRUPO II", "GRUPO III", "GRUPO IV", "GRUPO V"])
        self.assertTrue(all(row.count("<td>") == 3 for row in rows))
        self.assertIn("<br>II – não elaboração ou elaboração de informações periódicas", rows[2])


    def test_new_row_that_starts_in_lowercase_after_a_page_break(self):
        conv = convert_pdf(read_fixture_bytes("resol070.pdf"), "https://example.com/doc.pdf")
        self.assertIn("<tr><td>75.000.001 a 100.000.000</td><td>6</td></tr>\n"
                      "<tr><td>acima de 100.000.001</td><td>5</td></tr>\n</table>", conv.markdown)


class DrawnTableTests(unittest.TestCase):
    """Cells come from the borders alone; any doubt about them stops the conversion."""

    @staticmethod
    def lines(xs=(0, 100, 200), ys=(0, 20, 40)):
        return [(xs[0], y, xs[-1], y + 0.5) for y in ys] + [(x, ys[0], x + 0.5, ys[-1]) for x in xs]

    @staticmethod
    def words(*items):
        return [(x, y, x + 30, y + 10, text) for x, y, text in items]

    def test_cells_are_read_row_by_row(self):
        tables = find_tables(1, self.lines())
        texts = table_cells(tables, self.words((10, 5, "a"), (110, 5, "b*"), (10, 25, "c"), (110, 25, "<d>")))
        self.assertEqual(texts, [["a", "b*", "c", "<d>"]])
        self.assertEqual(render_table(tables[0], texts[0]),
                         "<table>\n<tr><td>a</td><td>b&#42;</td></tr>\n<tr><td>c</td><td>&lt;d&gt;</td></tr>\n</table>")

    def test_missing_border_inside_merges_cells(self):
        lines = [(0, 0, 200, 0.5), (0, 20, 200, 20.5), (0, 40, 200, 40.5), (0, 0, 0.5, 40), (200, 0, 200.5, 40), (100, 20, 100.5, 40)]
        self.assertEqual([cell[0][1:] for cell in find_tables(1, lines)[0].cells][0][::2], (0.25, 200.25))

    def test_doubtful_borders_are_refused(self):
        open_side = [line for line in self.lines() if line != (200, 0, 200.5, 40)] + [(200, 0, 200.5, 20)]
        open_side = [line for line in open_side if line != (0, 40, 200, 40.5)] + [(0, 40, 100, 40.5)]
        middle = [(0, 0, 100, 0.5), (200, 0, 300, 0.5), (0, 20, 100, 20.5), (200, 20, 300, 20.5), (0, 40, 300, 40.5), (0, 60, 300, 60.5),
                  (0, 0, 0.5, 60), (300, 0, 300.5, 60), (100, 20, 100.5, 60), (200, 20, 200.5, 60)]
        partial = [line for line in self.lines() if line != (100, 0, 100.5, 40)] + [(100, 0, 100.5, 30)]
        corner = [(0, 0, 200, 0.5), (0, 40, 200, 40.5), (0, 0, 0.5, 40), (200, 0, 200.5, 40), (100, 0, 100.5, 20), (100, 20, 200, 20.5)]
        for name, lines in (("open side", open_side), ("open middle", middle), ("partial border", partial), ("not a rectangle", corner)):
            with self.subTest(name), self.assertRaises(UnreadableTable):
                find_tables(1, lines)
        with self.assertRaises(UnreadableTable):
            find_tables(1, self.lines() + self.lines(xs=(300, 400, 500)))

    def test_corner_without_borders_is_an_empty_cell(self):
        lines = [(100, 0, 300, 0.5), *((0, y, 300, y + 0.5) for y in (20, 40, 60)), (0, 20, 0.5, 60), *((x, 0, x + 0.5, 60) for x in (100, 200, 300))]
        # Two sides of the corner are open; a table of two rows of boxes does not prove a grid.
        tables = find_tables(1, lines)
        texts = table_cells(tables, self.words((110, 5, "2020"), (210, 5, "2021"), (10, 25, "Taxa"), (110, 25, "1"), (210, 25, "2")))
        self.assertEqual(texts, [["", "2020", "2021", "Taxa", "1", "2", "", "", ""]])
        with self.assertRaises(UnreadableTable):
            table_cells(tables, self.words((10, 5, "Nota")))
        with self.assertRaises(UnreadableTable):
            find_tables(1, [(100, 0, 200, 0.5), (0, 20, 200, 20.5), (0, 40, 200, 40.5), (0, 20, 0.5, 40), (100, 0, 100.5, 20), (200, 0, 200.5, 40)])

    def test_missing_part_of_the_outline(self):
        lines = [(100, 0, 200, 0.5), (0, 20, 200, 20.5), (0, 40, 200, 40.5), *((x, 0, x + 0.5, 40) for x in (0, 100, 200))]
        self.assertEqual([len(table.cells) for table in find_tables(1, lines)], [4])

    def test_double_border_is_one(self):
        lines = self.lines() + [(0, 24, 200, 24.5)]
        self.assertEqual([len(table.cells) for table in find_tables(1, lines)], [4])

    def test_frame_and_underline_are_not_tables(self):
        self.assertEqual(find_tables(1, self.lines(xs=(0, 200), ys=(0, 40))), [])
        self.assertEqual(find_tables(1, [(0, 0, 90, 0.5), (0, 30, 90, 30.5)]), [])

    def test_text_across_a_border_or_beside_the_table_is_refused(self):
        tables = find_tables(1, self.lines())
        for word in ((80, 5, "across"), (250, 5, "beside")):
            with self.subTest(word), self.assertRaises(UnreadableTable):
                table_cells(tables, self.words(word))

    def test_parts_with_other_columns_are_two_tables(self):
        above, below = find_tables(1, self.lines())[0], find_tables(2, self.lines(xs=(0, 60, 200)))[0]
        self.assertIsNone(join_pages(above, list("abcd"), below, list("efgh")))

    def test_new_row_after_the_page_break_stays_a_row(self):
        above, below = find_tables(1, self.lines())[0], find_tables(2, self.lines())[0]
        table, texts = join_pages(above, ["A", "B", "C", "D"], below, ["E", "F", "G", "H"])
        self.assertEqual((len(table.cells), texts), (8, list("ABCDEFGH")))
        table, texts = join_pages(above, ["A", "B", "C", "valor em"], below, ["", "reais", "G", "H"])
        with self.assertRaises(UnreadableTable):
            join_pages(above, ["", "B", "C", "valor"], below, ["", "reais", "", "H"])
        # "Taxa de" cannot end a cell, whatever the other rows are like.
        self.assertEqual(len(join_pages(above, ["x", "y", "Taxa de", "Z"], below, ["custódia", "", "outra", "K"])[1]), 6)
        # An item number opens a row when every row is one item.
        self.assertEqual(len(join_pages(above, ["i. um", "B", "ii. dois", ""], below, ["iii. três", "", "iv. quatro", "K"])[1]), 8)
        for cells, more in ((["x", "y", "Taxa", "Z"], ["custódia", "", "outra", "K"]),
                            (["A", "B", "C", "D"], ["E", "", "G", "H"])):
            with self.subTest(cells), self.assertRaises(UnreadableTable):
                join_pages(above, cells, below, more)
        self.assertEqual((len(table.cells), texts), (6, ["A", "B", "C", "valor em reais", "G", "H"]))


class ColumnGapTests(unittest.TestCase):
    """Wide gaps that are not columns."""

    CLAUSE = "RESOLUÇÃO CVM Nº 1, DE 1º DE JANEIRO DE 2021\nO PRESIDENTE torna público\n"

    def test_item_labels_are_not_columns(self):
        for label in ("vii.", "(f)", "A1.", "39AG.", "•", "▪"):
            with self.subTest(label):
                self.assertFalse(_has_complex_table([self.CLAUSE + f"{label}     A entidade deve"]))
        self.assertFalse(_has_complex_table([self.CLAUSE + "B3.3.6     Para a finalidade do item 3.3.2, os termos são diferentes se o valor"]))
        for text in ("3.3     Desreconhecimento de passivo financeiro", "A)     Em São Paulo:", "a-     em Brasília - DF:", "- Gerência de Credenciamento     e", "*     *     *", "(*)     Aplicam-se a estes o exposto",
                     "7-A.     Este Pronunciamento", "20     Compreendem:", "II.     Dispositivos legais",
                     "6.1     execução de plano de estabilização;", "..........     ” (NR)"):
            self.assertFalse(_has_complex_table([self.CLAUSE + text]))
        for text in ("3.3     Passivo de 2000", "3.3     Juros", "3.3     juros", "Total     ” (NR)", "A     Em São Paulo:"):
            self.assertTrue(_has_complex_table([self.CLAUSE + text]))
        self.assertTrue(_has_complex_table([self.CLAUSE + "1     Superintendente     FCPE 101 4"]))
        self.assertTrue(_has_complex_table([self.CLAUSE + "Caixa     3.587     1.828"]))
        long = "toda informação divulgada por qualquer meio,          na qual seja incluída referência à taxa"
        self.assertFalse(_has_complex_table([self.CLAUSE + long]))
        self.assertTrue(_has_complex_table([self.CLAUSE + long + "\n" + long.replace("toda", "outra")]))
        self.assertTrue(_has_complex_table([self.CLAUSE + "Nome do participante     Taxa"]))

    def test_signature_seal_is_recognized_by_the_text_beside_it(self):
        text = [(60, 100, 90, 110, "Documento"), (92, 100, 120, 110, "assinado"), (122, 100, 180, 110, "eletronicamente"), (182, 100, 200, 110, "por")]
        self.assertTrue(_is_signature_seal(text, 90, 150))
        self.assertFalse(_is_signature_seal(text, 200, 250))
        self.assertFalse(_is_signature_seal(text, 90, 400))
        self.assertFalse(_is_signature_seal([(60, 100, 90, 110, "Gráfico")], 90, 150))

    def test_evenly_spread_line_is_justified_text(self):
        page = [self.CLAUSE + "um    dois    três    quatro    cinco    seis"]
        texts = ("um", "dois", "três", "quatro", "cinco", "seis")
        even = [(index * 40, 0, index * 40 + 20, 10, text) for index, text in enumerate(texts)]
        uneven = [(index * 40 + (60 if index > 2 else 0), 0, index * 40 + 20 + (60 if index > 2 else 0), 10, text) for index, text in enumerate(texts)]
        self.assertFalse(_has_complex_table(page, [even]))
        self.assertTrue(_has_complex_table(page, [uneven]))

    def test_index_and_form_fields_keep_one_paragraph_per_line(self):
        page = "Sumário     Item\nOBJETIVO     1\nALCANCE     2 – 5\n\nCPF:     RG:\nNome:     Data:"
        pages, known = _separate_entries([page])
        self.assertEqual(reconstruct_pdf_paragraphs(pages)[1:3], ["OBJETIVO     1", "ALCANCE     2 – 5"])
        self.assertEqual(len(known), 5)
        self.assertEqual(_separate_entries(["Caixa     100\nContas     200"])[1], set())


class PageFurnitureTests(unittest.TestCase):
    TITLE = "RESOLUÇÃO CVM Nº 1, DE 1º DE JANEIRO DE 2021"

    def test_removed_lines_are_reported_and_the_first_title_stays(self):
        pages = [f"www.cvm.gov.br\n{self.TITLE}\nArt. 1º Texto\n", f"www.cvm.gov.br\n{self.TITLE}   2\ncontinua.\n2\n"]
        cleaned, edits = strip_page_furniture(pages)
        self.assertEqual(cleaned[0].splitlines(), [self.TITLE, "Art. 1º Texto"])
        self.assertEqual(cleaned[1].splitlines(), ["continua."])
        self.assertEqual([(e.page, e.kind) for e in edits],
                         [(1, "letterhead"), (2, "letterhead"), (2, "running-title"), (2, "page-number")])

    def test_running_title_written_in_another_way(self):
        for first, later in (("INSTRUÇÃO CVM Nº 8, DE 8 DE JANEIRO DE 1980.", "INSTRUÇÃO CVM No 08, DE 08 DE JANEIRO DE 1980"),
                             ("TEXTO INTEGRAL DA INSTRUÇÃO CVM No 8, DE 8 DE JANEIRO DE 1980, COM AS\nALTERAÇÕES DA INSTRUÇÃO CVM Nº 9/81.",
                              "INSTRUÇÃO CVM Nº 8, DE 8 DE JANEIRO DE 1980.")):
            with self.subTest(first):
                cleaned, edits = strip_page_furniture([first + "\nTexto", later + "\ncontinua."])
                self.assertEqual((cleaned[0], cleaned[1]), (first + "\nTexto", "continua."))
                self.assertEqual([edit.kind for edit in edits], ["running-title"])
        cleaned, edits = strip_page_furniture(["INSTRUÇÃO CVM Nº 8, DE 8 DE JANEIRO DE 1980.\nTexto",
                                               "INSTRUÇÃO CVM Nº 80, DE 8 DE JANEIRO DE 1980.\ncontinua."])
        self.assertEqual(edits, ())

    def test_banner_and_title_are_separate_paragraphs(self):
        page = ("TEXTO INTEGRAL DA INSTRUÇÃO CVM No 8, DE 8 DE JANEIRO DE 1980, COM AS\nALTERAÇÕES DA INSTRUÇÃO CVM Nº 9/81.\n"
                "INSTRUÇÃO CVM Nº 8, DE 8 DE JANEIRO DE 1980.\nDispõe sobre ações.\nO PRESIDENTE DA COMISSÃO torna público")
        self.assertEqual([text.split()[0] for text in reconstruct_pdf_paragraphs([page])], ["TEXTO", "INSTRUÇÃO", "Dispõe", "O"])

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

    def test_committee_name_is_not_part_of_the_annex_title(self):
        page = "ANEXO “A”\nCOMITÊ DE PRONUNCIAMENTOS CONTÁBEIS\nPRONUNCIAMENTO TÉCNICO CPC 23"
        self.assertEqual(reconstruct_pdf_paragraphs([page])[0], "ANEXO “A”")

    def test_sentence_goes_on_after_a_parenthesis_at_the_page_break(self):
        pages = ["Art. 1º O ativo (por exemplo, uma aeronave)", "pode ser inspecionado."]
        self.assertEqual(len(reconstruct_pdf_paragraphs(pages)), 1)

    def test_word_bullets_open_a_paragraph(self):
        page = "Referências\n\uf0b7 CPC 15 – Combinação\n\uf0b7 CPC 31 – Ativo"
        self.assertEqual(len(reconstruct_pdf_paragraphs([page])), 3)

    def test_inserted_devices_and_quoted_annexes_are_formatted(self):
        markdown = format_pdf_blocks(["Art. 42-A. Compete", "§ 1º-B Texto", "Art. 1º.....", "ANEXO “B” À RESOLUÇÃO"])
        self.assertEqual(markdown, "**Art. 42-A.** Compete\n\n**§ 1º-B** Texto\n\n**Art. 1º.**....\n\n## ANEXO “B” À RESOLUÇÃO\n")

    def test_masked_digits_survive_markdown(self):
        text = "Fulano, CPF nº ***.976.807-**, foi_intimado."
        self.assertEqual(_tokens(_markdown_parts(format_pdf_blocks([text]))[0]), _tokens(text))


if __name__ == "__main__":
    unittest.main()
