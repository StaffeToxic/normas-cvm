"""The PDF gate must refuse a damaged conversion without trusting the converter."""

import ast
import dataclasses
import unittest
from pathlib import Path
from unittest.mock import patch

from cvm_archive.convert.pdf import convert_pdf
from cvm_archive.gates import pdf as gate
from cvm_archive.gates.pdf import check_pdf
from cvm_archive.models import Edit


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "pdf"


class PdfGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = (FIXTURES / "resol249.pdf").read_bytes()
        cls.good = convert_pdf(cls.data, "https://conteudo.cvm.gov.br/resol249.pdf")
        cls.pages = {mode: gate.page_texts(cls.data, mode) for mode in ("layout", "raw")}

    def check(self, conversion, pages=None):
        pages = pages or self.pages
        with patch.object(gate, "page_texts", lambda data, mode: list(pages[mode])):
            return check_pdf(self.data, conversion)

    def refuse(self, old, new, failure="pdf-sequencia"):
        """Damage text and source_text alike, as a faulty converter would."""
        self.assertIn(old, self.good.markdown)
        damaged = dataclasses.replace(self.good, markdown=self.good.markdown.replace(old, new, 1),
                                      source_text=self.good.source_text.replace(old, new, 1))
        self.assertIn(failure, self.check(damaged))

    def test_gate_does_not_import_the_converter_or_the_normalizer(self):
        tree = ast.parse(Path(gate.__file__).read_text(encoding="utf-8"))
        modules = [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        modules += [name.name for node in ast.walk(tree) if isinstance(node, ast.Import) for name in node.names]
        self.assertFalse([name for name in modules if "convert" in name or "normalize" in name])

    def test_real_files_pass(self):
        self.assertEqual(check_pdf(self.data, self.good), ())
        short = (FIXTURES / "resol015.pdf").read_bytes()
        self.assertEqual(check_pdf(short, convert_pdf(short, "https://conteudo.cvm.gov.br/resol015.pdf")), ())

    def test_deleted_text(self):
        self.refuse("têm natureza experimental, ", "")

    def test_inserted_text(self):
        self.refuse("têm natureza experimental", "não têm natureza experimental")

    def test_duplicated_text(self):
        self.refuse("têm natureza experimental, ", "têm natureza experimental, têm natureza experimental, ")

    def test_swapped_paragraphs(self):
        blocks = self.good.markdown.split("\n\n")
        blocks[4], blocks[5] = blocks[5], blocks[4]
        self.assertIn("pdf-sequencia", self.check(dataclasses.replace(self.good, markdown="\n\n".join(blocks))))

    def test_glued_word(self):
        self.refuse("natureza experimental", "naturezaexperimental")

    def test_split_word(self):
        self.refuse("natureza experimental", "natu reza experimental")

    def test_dropped_hyphen(self):
        self.refuse("pós-negociação", "pósnegociação")

    def test_header_left_in_the_body(self):
        without = tuple(edit for edit in self.good.edits if edit.kind != "running-title")
        self.assertIn("pdf-cabecalho-no-corpo", self.check(dataclasses.replace(self.good, edits=without)))

    def test_edit_that_hides_legal_text(self):
        for page, kind in ((1, "letterhead"), (2, "running-title"), (2, "page-number"), (2, "other"), (99, "letterhead")):
            text = "I – têm natureza experimental, vedada a participação de investidores reais, a utilização de valores"
            edits = (*self.good.edits, Edit(page, kind, text))
            with self.subTest(page=page, kind=kind):
                self.assertIn("pdf-edicao-nao-justificada", self.check(dataclasses.replace(self.good, edits=edits)))

    def test_edit_cannot_remove_the_first_title(self):
        title = "RESOLUÇÃO CVM Nº 249, DE 13 DE OUTUBRO DE 2026"
        edits = (Edit(1, "running-title", title), *self.good.edits)
        self.assertIn("pdf-edicao-nao-justificada", self.check(dataclasses.replace(self.good, edits=edits)))

    def test_textless_page(self):
        pages = {mode: [*texts[:-1], "\n"] for mode, texts in self.pages.items()}
        self.assertIn("pdf-pagina-sem-texto", self.check(self.good, pages))

    def test_extractions_that_disagree(self):
        less = {**self.pages, "raw": [self.pages["raw"][0].replace("Programa", "", 1), *self.pages["raw"][1:]]}
        self.assertIn("pdf-extracao-divergente", self.check(self.good, less))
        lines = self.pages["raw"][1].split("\n")
        lines[6], lines[9] = lines[9], lines[6]
        moved = {**self.pages, "raw": [self.pages["raw"][0], "\n".join(lines), *self.pages["raw"][2:]]}
        self.assertEqual(self.check(self.good, moved), ("pdf-ordem-divergente",))

    def test_detached_superscript(self):
        pages = {mode: [texts[0] + "o\n", *texts[1:]] for mode, texts in self.pages.items()}
        self.assertIn("pdf-sobrescrito-isolado", self.check(self.good, pages))

    def test_annex_title_inside_a_paragraph(self):
        self.assertIn("\n\n## ANEXO A\n\n", self.good.markdown)
        glued = self.good.markdown.replace("\n\n## ANEXO A\n\n", " ANEXO A\n\n")
        self.assertIn("pdf-anexo-no-paragrafo", self.check(dataclasses.replace(self.good, markdown=glued)))

    def test_document_that_does_not_start_with_the_act_title(self):
        pages = {mode: ["Justificativa de dispensa\n" + texts[0], *texts[1:]] for mode, texts in self.pages.items()}
        self.assertIn("pdf-inicio-inesperado", self.check(self.good, pages))


if __name__ == "__main__":
    unittest.main()
