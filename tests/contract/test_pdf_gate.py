"""The PDF gate must refuse a damaged conversion without trusting the converter."""

import ast
import dataclasses
import unittest
from pathlib import Path
from unittest.mock import patch

from cvm_archive.convert.pdf import convert_pdf
from cvm_archive.gates import pdf as gate
from cvm_archive.gates.fidelity import check_fidelity
from cvm_archive.gates.pdf import check_pdf
from cvm_archive.models import Conversion, DrawnTable, Edit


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

    def test_font_that_loses_letters_is_refused(self):
        lost = {mode: [page.replace("valores mobiliários", "Inves mento", 1) for page in pages] for mode, pages in self.pages.items()}
        self.assertNotEqual(lost, self.pages)
        self.assertIn("pdf-letras-perdidas", self.check(self.good, lost))
        self.assertNotIn("pdf-letras-perdidas", self.check(self.good))

    def test_bar_in_the_subject_of_a_letter_is_not_a_table(self):
        self.assertEqual(check_fidelity("Assunto: Categoria | Resolução", "Assunto: Categoria | Resolução"), ())
        self.assertIn("flattened-table", check_fidelity("Categoria | Resolução", "Categoria | Resolução"))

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

    def test_note_between_the_halves_of_a_sentence(self):
        note = "1 Nota de rodapé."
        for name, pages in (("next page goes on", [["Texto da página1", "que termina.", note], ["continua aqui."]]),
                            ("text stops before the note", [["O texto da norma1 aplica-se à", note], ["Lei nº 6.404."]])):
            with self.subTest(name):
                self.assertTrue(gate._note_inside_sentence(pages))
        for name, pages in (("whole sentences", [["Texto da norma1.", note], ["Outra frase."]]),
                            ("number that is not a note", [["conforme a Resolução", "23 De 2020"], ["Outra frase."]]),
                            ("sentence without a note", [["O texto da norma aplica-se"], ["ao fundo."]])):
            with self.subTest(name):
                self.assertFalse(gate._note_inside_sentence(pages))
        with patch.object(gate, "_note_inside_sentence", return_value=True):
            self.assertEqual(self.check(self.good), ("pdf-nota-no-meio",))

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


class TableGateTests(unittest.TestCase):
    """A damaged table must be refused even when every word is still in the text."""

    @classmethod
    def setUpClass(cls):
        cls.data = (FIXTURES / "resol011.pdf").read_bytes()
        cls.good = convert_pdf(cls.data, "https://conteudo.cvm.gov.br/resol011.pdf")

    def refuse(self, **changes):
        self.assertIn("pdf-tabela", check_pdf(self.data, dataclasses.replace(self.good, **changes)))

    def damage(self, old, new):
        self.assertIn(old, self.good.markdown)
        self.refuse(markdown=self.good.markdown.replace(old, new, 1))

    def test_real_tables_pass(self):
        self.assertEqual(check_pdf(self.data, self.good), ())
        split = (FIXTURES / "resol045.pdf").read_bytes()
        self.assertEqual(check_pdf(split, convert_pdf(split, "https://conteudo.cvm.gov.br/resol045.pdf")), ())

    def test_word_in_the_wrong_cell(self):
        self.damage("<td>Parte fixa</td><td></td>", "<td></td><td>Parte fixa</td>")

    def test_changed_word_and_glued_word(self):
        self.damage("<td>Parte fixa</td>", "<td>Parte fica</td>")
        self.damage("<td>Parte fixa</td>", "<td>Partefixa</td>")

    def test_changed_structure(self):
        self.damage('<td colspan="2">DESPESAS', "<td>DESPESAS")
        self.damage("<td>Parte fixa</td><td></td></tr>\n<tr>", "<td>Parte fixa</td><td></td>")

    def test_text_between_cells(self):
        self.damage("<td>Parte fixa</td>", "<td>Parte fixa</td>Nota")

    def test_table_that_the_converter_did_not_report(self):
        self.refuse(tables=())
        self.refuse(markdown=self.good.markdown + "\n<table>\n<tr><td>x</td></tr>\n</table>\n")

    def test_borders_that_the_file_does_not_draw(self):
        cells = self.good.tables[0].cells
        (page, left, top, right, bottom), = cells[0]
        middle, outline = (left + right) / 2, gate._outlines(cells)[page]
        moved = ((page, left, top, middle, bottom),)
        self.refuse(tables=(DrawnTable((moved, *cells[1:])),))
        self.assertFalse(gate._is_drawn(moved[0], gate.rulings(self.data)[page - 1], outline))
        whole = (page, left, top, right, cells[-1][0][4])
        self.assertFalse(gate._is_drawn(whole, gate.rulings(self.data)[page - 1], outline))
        self.assertTrue(gate._is_drawn(cells[0][0], gate.rulings(self.data)[page - 1], outline))

    def test_column_border_in_another_place(self):
        edge = self.good.tables[0].cells[0][0][3]
        shift = {edge: edge + 12}
        cells = tuple(tuple((page, shift.get(left, left), top, shift.get(right, right), bottom)
                            for page, left, top, right, bottom in cell) for cell in self.good.tables[0].cells)
        self.assertNotEqual(cells, self.good.tables[0].cells)
        self.refuse(tables=(DrawnTable(cells), *self.good.tables[1:]))

    def test_border_across_a_reported_cell(self):
        frame = [(0, 0, 100, 0.5), (0, 40, 100, 40.5), (0, 0, 0.5, 40), (100, 0, 100.5, 40)]
        cell = (1, 0, 0, 100, 40)
        outline = (0, 0, 200, 40)
        self.assertTrue(gate._is_drawn(cell, frame, outline))
        self.assertFalse(gate._is_drawn(cell, [*frame, (0, 20, 100, 20.5)], outline))
        self.assertFalse(gate._is_drawn(cell, [*frame, (50, 0, 50.5, 40)], outline))
        # Only the side on the outline of the table may be open.
        self.assertFalse(gate._is_drawn(cell, frame[:3], outline))
        self.assertTrue(gate._is_drawn(cell, frame[:3], (0, 0, 100, 40)))
        self.assertFalse(gate._is_drawn(cell, frame[1:3], (0, 0, 100, 40)))

    def test_corner_without_borders(self):
        cells = [((1, 0, 0, 50, 20),), *(((1, 50 * column, 20 * row, 50 * column + 50, 20 * row + 20),)
                                          for row in range(3) for column in range(3) if row or column)]
        lines = [(50, 0, 150, 0.5), *((0, y, 150, y + 0.5) for y in (20, 40, 60)), (0, 20, 0.5, 60), *((x, 0, x + 0.5, 60) for x in (50, 100, 150))]
        self.assertTrue(gate._corners_are_blank(cells, [lines], [[(60, 5, 90, 15, "Taxa")]]))
        self.assertFalse(gate._corners_are_blank(cells, [lines], [[(10, 5, 40, 15, "Taxa")]]))
        # The same place in the middle of the first row is not a corner.
        lines = [(0, 0, 50, 0.5), (100, 0, 150, 0.5), *((0, y, 150, y + 0.5) for y in (40, 60)), (0, 20, 50, 20.5), (100, 20, 150, 20.5),
                 (0, 0, 0.5, 60), (150, 0, 150.5, 60), (50, 20, 50.5, 60), (100, 20, 100.5, 60)]
        self.assertFalse(gate._corners_are_blank(cells, [lines], [[]]))

    def test_order_inside_a_cell(self):
        old = "PERCENTUAL EM RELAÇÃO AO"
        damaged = self.good.markdown.replace(old, "RELAÇÃO EM PERCENTUAL AO", 1)
        self.assertNotEqual(damaged, self.good.markdown)
        self.assertIn("pdf-ordem-divergente", check_pdf(self.data, dataclasses.replace(self.good, markdown=damaged)))


class OldActGateTests(unittest.TestCase):
    """Acts from 1978 on write the title in more than one way."""

    def test_real_files_pass(self):
        for name in ("inst001.pdf", "inst040consolid.pdf"):
            with self.subTest(name):
                data = (FIXTURES / name).read_bytes()
                conversion = convert_pdf(data, "https://conteudo.cvm.gov.br/" + name)
                self.assertEqual(check_pdf(data, conversion) + check_fidelity(conversion.source_text, conversion.markdown), ())

    def test_only_the_same_title_is_taken_off_a_page(self):
        title = "INSTRUÇÃO CVM Nº 8, DE 8 DE JANEIRO DE 1980."
        for text, expected in (("INSTRUÇÃO CVM No 08, DE 08 DE JANEIRO DE 1980 2", True), ("INSTRUÇÃO CVM Nº 8, DE 8 DE JANEIRO DE 1980", True),
                               ("INSTRUÇÃO CVM Nº 80, DE 8 DE JANEIRO DE 1980.", False), ("INSTRUÇÃO CVM Nº 8, DE 9 DE JANEIRO DE 1980.", False),
                               ("DELIBERAÇÃO CVM Nº 8, DE 8 DE JANEIRO DE 1980.", False), (title + " Revogada", False)):
            with self.subTest(text):
                self.assertIs(gate._justified("running-title", text, 2, 3, title, True), expected)


class NoteGateTests(unittest.TestCase):
    """Notes may only be where the file, or the end of the sentence they would cut, puts them."""

    @classmethod
    def setUpClass(cls):
        cls.data = (FIXTURES / "resol232.pdf").read_bytes()
        cls.good = convert_pdf(cls.data, "https://conteudo.cvm.gov.br/resol232.pdf")
        cls.blocks = cls.good.markdown.split("\n\n")
        cls.note = next(index for index, block in enumerate(cls.blocks) if block.startswith("2 A identificação"))

    def refuse(self, blocks, failure="pdf-sequencia"):
        self.assertIn(failure, check_pdf(self.data, dataclasses.replace(self.good, markdown="\n\n".join(blocks))))

    def test_real_file_passes(self):
        self.assertEqual(check_pdf(self.data, self.good), ())

    def test_note_moved_or_lost(self):
        rest = [block for index, block in enumerate(self.blocks) if index != self.note]
        self.refuse(rest)
        for place in (self.note - 1, self.note + 1, self.note + 4):
            with self.subTest(place - self.note):
                self.refuse([*rest[:place], self.blocks[self.note], *rest[place:]])

    def test_note_with_another_number(self):
        self.refuse([*self.blocks[:self.note], "3" + self.blocks[self.note][1:], *self.blocks[self.note + 1:]])

    def test_marks_without_the_line_above_them_are_refused(self):
        with patch.object(gate, "rulings", lambda data: tuple(() for _ in gate.word_boxes(data))):
            self.refuse(self.blocks, "pdf-sobrescrito-isolado")

    def test_mark_that_nothing_calls_is_refused(self):
        pages = [["Regra geral", "1", "Nota."]]
        words = (((85, 650, 120, 662, "Regra"), (122, 650, 160, 662, "geral"), (85, 710, 88, 716, "1"), (91, 711, 120, 721, "Nota.")),)
        with patch.object(gate, "rulings", lambda data: (((85, 700, 229, 700.7),),)), patch.object(gate, "word_boxes", lambda data: words):
            self.assertEqual(gate._join_notes(b"", pages), (pages, [None]))
            self.assertEqual(gate._join_notes(b"", [["Regra geral1", "1", "Nota."]]), ([["Regra geral1", "1 Nota."]], [1]))

    def test_note_placed_after_the_sentence_it_would_cut(self):
        pages = [["o seu valor", "1 Nota."], ["residual.", "Art. 2º Outra."]]
        moved, moves = gate._place_notes(pages, [1, None], "o seu valor residual.\n1 Nota.\nArt. 2º Outra.")
        self.assertEqual(moved, [["o seu valor"], ["residual.", "1 Nota.", "Art. 2º Outra."]])
        self.assertEqual(gate._place_notes(pages, [1, None], "o seu valor\n1 Nota.\nresidual."), (pages, []))
        self.assertEqual(moves, [(0, 1, 1)])

    def test_strikes_follow_the_note_that_moved(self):
        pages, words = [["valor", "1 Nota."], ["residual.", "Fim."]], []
        for rows in (("valor", "1", "Nota."), ("residual.", "Fim.")):
            words.append(tuple((50, 100 + 20 * row, 90, 110 + 20 * row, text) for row, text in enumerate(rows)))
        strike = (((45, 144.8, 95, 145.2),), ())
        with patch.object(gate, "rulings", lambda data: strike), patch.object(gate, "word_boxes", lambda data: tuple(words)):
            for text, expected in (("valor residual.\n\n1 ~~Nota.~~\n\nFim.", True), ("valor ~~resid~~ual.\n\n1 Nota.\n\nFim.", False),
                                   ("valor residual.\n\n1 Nota.\n\nFim.", False)):
                with self.subTest(text=text):
                    self.assertEqual(gate._strikes_match(b"", pages, Conversion("", text), [(0, 5, 9)]), expected)
            self.assertFalse(gate._strikes_match(b"", pages, Conversion("", "valor residual.\n\n1 ~~Nota.~~\n\nFim.")))


class SignerGateTests(unittest.TestCase):
    """Two signatures side by side may only be read one signer at a time."""

    @classmethod
    def setUpClass(cls):
        cls.data = (FIXTURES / "dcspcvm12.pdf").read_bytes()
        cls.good = convert_pdf(cls.data, "https://conteudo.cvm.gov.br/dcspcvm12.pdf")

    def refuse(self, before, after):
        self.assertIn(before, self.good.markdown)
        changed = dataclasses.replace(self.good, markdown=self.good.markdown.replace(before, after))
        self.assertIn("pdf-sequencia", check_pdf(self.data, changed))

    def test_real_file_passes(self):
        self.assertEqual(check_pdf(self.data, self.good), ())

    def test_offices_exchanged_or_names_read_across(self):
        cvm, spc = "Presidente da Comissão de Valores Mobiliários", "Secretário de Previdência Complementar"
        first, second = "MARIA HELENA DOS SANTOS FERNANDES DE SANTANA", "RICARDO PENA PINHEIRO"
        self.refuse(f"{first}\n\n{cvm}", f"{first}\n\n{spc}")
        self.refuse(f"{first}\n\n{cvm}\n\nOriginal assinado por\n\n{second}", f"Original assinado por\n\n{first}\n\n{second}\n\n{cvm}")

    def test_columns_without_two_offices_stay_in_lines(self):
        words = ((50, 700, 90, 710, "Ana"), (300, 700, 340, 710, "Bia"), (50, 712, 100, 722, "Presidente"), (300, 712, 340, 722, "Analista"))
        self.assertEqual(gate._signer_columns(["Ana Bia", "Presidente Analista"], words, []), ["Ana Bia", "Presidente Analista"])
        signed = (*words[:3], (300, 712, 340, 722, "Diretora"))
        self.assertEqual(gate._signer_columns(["Ana Bia", "Presidente Diretora"], signed, []), ["Ana Presidente", "Bia Diretora"])


class DraftTitleTests(unittest.TestCase):
    """The title of a draft may leave the pages after the one that keeps it, and only inside a call for comments."""

    def test_only_a_repeated_blank_title_of_a_call(self):
        text, call = "RESOLUÇÃO CVM Nº [●], DE [●] DE [●] DE 2025", "EDITAL DE CONSULTA PÚBLICA SDM Nº 04/24"
        self.assertTrue(gate._justified("draft-title", text, 3, 9, call, True, {text}))
        numbered = "RESOLUÇÃO CVM Nº 45, DE 31 DE AGOSTO DE 2021"
        for line, title, leading, kept in ((text, call, True, set()), (text, call, False, {text}), (text, "RESOLUÇÃO CVM Nº 45", True, {text}),
                                           (numbered, call, True, {numbered})):
            with self.subTest(line=line, title=title, leading=leading):
                self.assertFalse(gate._justified("draft-title", line, 3, 9, title, leading, kept))


class SystemStampTests(unittest.TestCase):
    """Only the stamps of the document system, with the right page, may be taken off a letter."""

    def test_stamps(self):
        footer = "Ofício-Circular 2 (1684101) SEI 19957.009383/2021-43 / pg. 2"
        address = "https://sei.cvm.gov.br/sei/controlador.php?acao=documento_imprimir_web&id=1… 2/3"
        header = "04/08/2020 SEI/CVM - 1068365 - Ofício-Circular"
        for kind, text, page, leading, expected in (
                ("system-footer", footer, 2, False, True), ("system-footer", footer, 3, False, False),
                ("system-footer", footer, 2, True, False), ("system-footer", address, 2, False, True),
                ("system-footer", address, 1, False, False), ("system-footer", "Fica revogado 2", 2, False, False),
                ("system-footer", "2 of 3 21/12/2022 16:24", 2, False, True), ("system-footer", "1 of 3 21/12/2022 16:24", 2, False, False),
                ("system-header", "26/03/26, 17:22 SEI/CVM - 2632939 - Ofício-Circular", 2, True, True),
                ("system-header", "24/01/2017 :: SEI / CVM \u00ad 0213027 \u00ad Ofício\u00adCircular ::", 2, True, True),
                ("system-header", "SEI/CVM - 1665530 - Ofício-Circular https://super.cvm.gov.br/sei/x", 2, True, True),
                ("system-header", "SEI/CVM - 1665530 - Ofício-Circular revoga outro", 2, True, False),
                ("system-header", header, 2, True, True), ("system-header", header + " revoga 5", 2, True, False)):
            with self.subTest(text=text, page=page, leading=leading):
                self.assertIs(gate._justified(kind, text, page, 3, "", leading), expected)


class StrikeGateTests(unittest.TestCase):
    """Revoked wording must never look like wording in force, nor the reverse."""

    @classmethod
    def setUpClass(cls):
        cls.data = (FIXTURES / "resol193consolid.pdf").read_bytes()
        cls.good = convert_pdf(cls.data, "https://conteudo.cvm.gov.br/resol193consolid.pdf")

    def refuse(self, markdown):
        self.assertNotEqual(markdown, self.good.markdown)
        self.assertIn("pdf-tachado", check_pdf(self.data, dataclasses.replace(self.good, markdown=markdown)))

    def test_real_file_passes(self):
        self.assertEqual(check_pdf(self.data, self.good), ())
        self.assertEqual(self.good.markdown.count("~~") % 2, 0)

    def test_lost_strikes(self):
        self.refuse(self.good.markdown.replace("~~", ""))
        first = self.good.markdown.index("~~")
        end = self.good.markdown.index("~~", first + 2)
        self.refuse(self.good.markdown[:first] + self.good.markdown[first + 2:end] + self.good.markdown[end + 2:])

    def test_strike_on_text_in_force(self):
        self.assertIn("**Art. 1º**", self.good.markdown)
        self.refuse(self.good.markdown.replace("**Art. 1º**", "~~**Art. 1º**~~", 1))

    def test_strike_that_ends_one_word_early(self):
        block = next(block for block in self.good.markdown.split("\n\n") if block.startswith("~~") and block.endswith("~~"))
        words = block[:-2].rsplit(" ", 1)
        self.refuse(self.good.markdown.replace(block, f"{words[0]}~~ {words[1]}", 1))

    def test_struck_text_in_a_file_without_strikes(self):
        data = (FIXTURES / "resol015.pdf").read_bytes()
        good = convert_pdf(data, "https://conteudo.cvm.gov.br/resol015.pdf")
        damaged = dataclasses.replace(good, markdown=good.markdown.replace("**Art. 1º**", "~~**Art. 1º**~~", 1))
        self.assertIn("pdf-tachado", check_pdf(data, damaged))

    def test_word_struck_only_in_part_is_read_from_the_file(self):
        word = (0, 0, 100, 10, "palavra")
        for read, expected in (("pala", [True] * 4 + [False] * 3), ("pale", None)):
            with self.subTest(read), patch.object(gate, "box_text", lambda *box: read):
                marks = gate._struck(b"", 1, word, [(0, 5, 50, 5.3)])
                self.assertEqual(marks and [struck for _, struck in marks], expected)
        self.assertFalse(gate._bands(word, [(0, 9.5, 100, 9.8)]))

    def test_underlined_ordinal_and_symbol(self):
        for text, line in (("Nº", (5, 5, 10, 5.3)), ("\uf02d", (0, 5, 10, 5.3))):
            self.assertFalse(gate._bands((0, 0, 10, 10, text), [line]))
            self.assertTrue(gate._bands((0, 0, 10, 10, text), [(-20, 5, 40, 5.3)]))
        # An ordinal struck in two pieces is struck.
        self.assertEqual(gate._bands((0, 0, 10, 10, "2º"), [(0, 5, 5, 5.3), (5, 5, 10, 5.3)]), [(0, 10)])


if __name__ == "__main__":
    unittest.main()
