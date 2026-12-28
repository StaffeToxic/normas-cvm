"""Images, raised marks and page edges that only their place in the file explains."""

import unittest

from cvm_archive.convert.pdf import _attach_marks, _is_known_image, _join_wrapped_entry, _separate_entries
from cvm_archive.convert.pdf_signers import split_signers
from cvm_archive.gates import pdf as gate
from cvm_archive.models import Conversion, Edit
from cvm_archive.normalize.text import bold_device_markers, strip_page_furniture
from cvm_archive.sources.document import letter_identity


def line(top, text, left=50, height=10):
    words, position = [], left
    for word in text.split():
        words.append((position, top, position + 5 * len(word), top + height, word))
        position += 5 * len(word) + 5
    return words


class ImagePlaceTests(unittest.TestCase):
    def signature(self, closing="Atenciosamente,", name="Ana da Silva", office="Superintendente de Registro"):
        return line(500, "Texto do ofício.") + line(550, closing) + line(620, name) + line(632, office)

    def test_drawing_between_the_closing_and_the_signer_is_known(self):
        self.assertTrue(_is_known_image(self.signature(), 842, 560 / 842, 618 / 842))

    def test_any_other_drawing_is_refused(self):
        for words, top, bottom in ((self.signature(closing="Segue o gráfico:"), 560, 618), (self.signature(name="FIGURA 1"), 560, 618),
                                   (self.signature(office="Fonte: CVM"), 560, 618), (self.signature(), 505, 618), (self.signature(), 560, 700)):
            with self.subTest(top=top, bottom=bottom):
                self.assertFalse(_is_known_image(words, 842, top / 842, bottom / 842))

    def test_band_at_the_bottom_needs_all_the_text_above(self):
        self.assertTrue(_is_known_image(line(700, "Texto."), 842, 0.93, 0.99))
        self.assertFalse(_is_known_image(line(800, "Texto."), 842, 0.93, 0.99))
        self.assertFalse(_is_known_image(line(600, "Texto."), 842, 0.85, 0.99))


class RaisedMarkTests(unittest.TestCase):
    WORDS = [*line(100, "conforme a Instrução CVM"), (50, 112, 55, 122, "n"), (55, 110, 59, 117, "o"), *line(112, "134, de 1990", left=64)]
    PAGE = "conforme a Instrução CVM\no\nn 134, de 1990"

    def test_mark_goes_after_the_word_it_touches(self):
        self.assertEqual(_attach_marks(self.PAGE, self.WORDS), "conforme a Instrução CVM\nno 134, de 1990")

    def test_mark_that_touches_nothing_stays(self):
        words = [(80, 110, 84, 117, "o") if word[4] == "o" else word for word in self.WORDS]
        self.assertEqual(_attach_marks(self.PAGE, words), self.PAGE)

    def test_gate_joins_it_only_where_the_other_extraction_does(self):
        lines = self.PAGE.split("\n")
        self.assertEqual(gate._attach_marks(lines, "conforme a Instrução CVM\nno 134, de 1990"), [lines[0], "no 134, de 1990"])
        self.assertEqual(gate._attach_marks(lines, "conforme a Instrução CVM\nn 134, de 1990\no"), lines)
        self.assertEqual(gate._attach_marks(["o", "n 134 e n 135"], "no 134 e n 135"), ["no 134 e n 135"])

    def test_number_of_an_act_alone_in_a_line_is_text(self):
        words = [*line(100, "da Resolução CVM"), *line(112, "178"), *line(124, "e aos diretores")]
        self.assertTrue(gate._is_whole_line("178", words))
        self.assertFalse(gate._is_whole_line("178", [*words[:3], (50, 112, 58, 118, "178"), *words[4:]]))
        self.assertFalse(gate._is_whole_line("178", [*words, (90, 112, 120, 122, "texto")]))


class ReadingOrderTests(unittest.TestCase):
    LINES = ["Primeira linha do texto", "Segunda linha do texto", "Terceira linha", "Sede: endereço"]
    WORDS = [word for number, text in enumerate(LINES) for word in line(100 + 12 * number, text)]

    def test_footer_stored_first_does_not_change_the_order(self):
        self.assertTrue(gate._top_down(self.LINES, " ".join([self.LINES[3], *self.LINES[:3]]), self.WORDS))

    def test_columns_and_scattered_lines_are_refused(self):
        first, second, third, last = self.LINES
        # Two columns with the lines at different heights overlap from one line to the next.
        beside = [word for number, text in enumerate(self.LINES) for word in line(100 + 6 * number, text, left=50 + 250 * (number % 2))]
        self.assertFalse(gate._top_down(self.LINES, " ".join([first, third, second, last]), beside))
        self.assertFalse(gate._top_down(self.LINES, " ".join([last, third, second, first]), self.WORDS))
        self.assertFalse(gate._top_down(self.LINES, " ".join([last, first, "outra linha", third]), self.WORDS))


class PageEdgeTests(unittest.TestCase):
    FOOTER = "Sede: Rua Sete de Setembro, 111/2º Andar – Centro – CEP: 20050-901 – Brasil – Tel.: (21) 3554-8686"

    def test_addresses_at_the_bottom_are_taken_off(self):
        pages, edits = strip_page_furniture([f"INSTRUÇÃO CVM Nº 1, DE 2 DE MAIO DE 1980\nTexto\n{self.FOOTER}\n"])
        self.assertEqual((pages[0].split("\n")[-1], [edit.kind for edit in edits]), ("Texto", ["address-footer"]))
        self.assertTrue(gate._justified("address-footer", self.FOOTER, 1, 1, "", False))
        for text, leading in ((self.FOOTER, True), ("O interessado comparece à Rua Sete de Setembro, 111", False)):
            self.assertFalse(gate._justified("address-footer", text, 1, 1, "", leading))

    def test_rest_of_an_address_line_belongs_to_the_letterhead(self):
        for text in ("(21) 3554-8686", "2146-2000", "(61) 3327-2030/2031", "901 – Brasil", "Telefone: (21)3554-8201 - www.cvm.gov.br"):
            with self.subTest(text):
                pages, edits = strip_page_furniture([f"{text}\nOfício-Circular nº 4/2019-CVM/SEP"])
                self.assertEqual((pages, [edit.kind for edit in edits]), (["Ofício-Circular nº 4/2019-CVM/SEP"], ["letterhead"]))
                self.assertTrue(gate._justified("letterhead", text, 1, 1, "", True))
        self.assertFalse(gate._justified("letterhead", "(21) 3554-8686 para dúvidas", 1, 1, "", True))

    def test_dash_after_the_article_number(self):
        self.assertEqual(bold_device_markers("Art. 1°- As companhias"), "**Art. 1°**- As companhias")
        self.assertEqual(bold_device_markers("Art. 65-A. As companhias"), "**Art. 65-A.** As companhias")

    def test_running_title_without_a_space(self):
        title = "DELIBERAÇÃO CVM Nº 170, DE 12 DE JULHO DE 1994."
        self.assertTrue(gate._justified("running-title", title.replace("12 DE", "12DE"), 2, 3, title, True))
        for other in ("DELIBERAÇÃO CVM Nº 170, DE 1 2DE JULHO DE 1994.", title.replace("12 DE", "13DE")):
            self.assertFalse(gate._justified("running-title", other, 2, 3, title, True))

    def test_running_title_of_a_call(self):
        title = "EDITAL DE AUDIÊNCIA PÚBLICA SDM Nº 02/2012"
        for text, expected in (("EDITAL DE AUDIÊNCIA PÚBLICA No 02/12", True), ("EDITAL DE AUDIÊNCIA PÚBLICA SDM Nº 2/12", True),
                               ("EDITAL DE AUDIÊNCIA PÚBLICA No 03/12", False), ("EDITAL DE AUDIÊNCIA PÚBLICA No 02/13", False)):
            with self.subTest(text=text):
                self.assertIs(gate._justified("running-title", text, 2, 2, title, True), expected)
                edits = strip_page_furniture([f"{title}\nTexto.", f"{text}\nMais."])[1]
                self.assertEqual([edit.kind for edit in edits], ["running-title"] if expected else [])

    def test_running_title_of_a_deliberation_with_and_without_the_agency(self):
        title = "DELIBERAÇÃO Nº 784, DE 29 DE NOVEMBRO DE 2017"
        for text, expected in (("DELIBERAÇÃO CVM Nº 784, DE 29 DE NOVEMBRO DE 2017 2", True), ("DELIBERAÇÃO CVM Nº 785, DE 29 DE NOVEMBRO DE 2017 2", False)):
            with self.subTest(text):
                self.assertIs(gate._justified("running-title", text, 2, 2, title, True), expected)
                self.assertEqual(bool(strip_page_furniture([f"{title}\nTexto.", f"{text}\nMais."])[1]), expected)

    def test_edges_of_the_document_system(self):
        for text, kind in (("1 of 2 17/1/2020 16:16", "system-footer"), ("1 de 2 20/10/2016 16:39", "system-footer"), ("1 of 2 11/10/2024, 15:02", "system-footer"),
                           ("Ofício-Circular 2 Conjunto SMI / SIN (2497696) SEI 19957.016203/2025-11 / pg. 1", "system-footer"),
                           ("https://super.cvm.gov.br/sei/controlador.php?acao=documento&infra_si… 1", "system-footer"),
                           (":: SEI / CVM - 0343049 - Ofício-Circular :: Página 1 de 2", "system-header"),
                           ("SEI/CVM - 1084483 - Ofício-Circular https://sei.cvm.gov.br/sei/controlador.php?acao=x...", "system-header")):
            with self.subTest(text):
                leading = kind == "system-header"
                pages = [f"{text}\nTexto." if leading else f"Texto.\n{text}", "Mais."]
                self.assertEqual([edit.kind for edit in strip_page_furniture(pages)[1]], [kind])
                self.assertTrue(gate._justified(kind, text, 1, 2, "", leading))
                self.assertFalse(gate._justified(kind, text, 1, 2, "", not leading))
                if "SEI/CVM" not in text:
                    self.assertFalse(gate._justified(kind, text, 2, 2, "", leading))

    def test_running_title_in_spaced_letters(self):
        title, spaced = "DELIBERAÇÃO CVM No 465, DE 22 DE DEZEMBRO DE 2003.", "D E L I B E R A Ç Ã O C V M N o 4 6 5 , D E 2 2 D E D E ZE M B R O D E 2 0 0 3"
        self.assertTrue(gate._justified("running-title", spaced, 2, 2, title, True))
        self.assertFalse(gate._justified("running-title", spaced.replace("6 5", "6 4"), 2, 2, title, True))

    def test_letter_title_with_slashes(self):
        self.assertEqual(letter_identity("OFÍCIO/CIRCULAR/CVM/SEP/Nº 01/00"), ("SEP", "01", "2000"))
        self.assertEqual(letter_identity("Ofício\u00adCircular nº 1/2017/CVM/SMI"), ("SMI", "1", "2017"))


class StrayLetterTests(unittest.TestCase):
    TITLE = "DELIBERAÇÃO Nº 116, DE 26 DE ABRIL DE 1991."

    def test_only_a_lone_v_above_the_title_is_taken_off(self):
        pages, edits = strip_page_furniture([f"   v\n\n   {self.TITLE}\nTexto."])
        self.assertEqual(([edit.kind for edit in edits], pages[0].strip().split("\n")[0]), (["stray-letter"], self.TITLE))
        for text in (f"x\n{self.TITLE}", "v\nTexto.", f"{self.TITLE}\nv"):
            with self.subTest(text=text):
                self.assertNotIn("stray-letter", [edit.kind for edit in strip_page_furniture([text])[1]])

    def test_gate_checks_the_line_below(self):
        def apply(lines, text="v", page=1):
            pages = [["Texto."]] * (page - 1) + [lines]
            return gate._apply_edits(pages, Conversion("", "", edits=(Edit(page, "stray-letter", text),)))

        self.assertEqual(apply(["v", self.TITLE]), [[self.TITLE]])
        self.assertEqual(apply(["v", self.TITLE], page=2), [["Texto."], [self.TITLE]])
        for arguments in ((["v", "Texto."],), (["x", self.TITLE], "x"), (["v"],)):
            with self.subTest(arguments=arguments):
                self.assertIsNone(apply(*arguments))


class IndexEntryTests(unittest.TestCase):
    def test_number_goes_after_the_whole_title(self):
        self.assertEqual(_join_wrapped_entry("  Liquidação da   14", ["  obrigação", "Apresentação   15 – 17"]), ("  Liquidação da obrigação   14", 1))
        self.assertEqual(_join_wrapped_entry("      44 – 48", ["investimento", ""]), (" investimento   44 – 48", 1))
        for line, below in (("Alcance   1", "Definições   2"), ("Alcance   1", "definições   2"), ("Alcance", "definições"), ("45   48", "definições")):
            with self.subTest(line=line, below=below):
                self.assertEqual(_join_wrapped_entry(line, [below]), (line, 0))

    def test_text_far_from_the_index_is_not_an_entry(self):
        page = "Índice   Item\nAlcance   1\n" + "Texto do item.\n" * 5 + "segundo o Pronunciamento 15\na partir de janeiro"
        self.assertIn("segundo o Pronunciamento 15\na partir de janeiro", _separate_entries([page])[0][0])

    def test_title_in_capitals_needs_the_order_of_the_file(self):
        line, below = "APRESENTAÇÃO DAS DEMONSTRAÇÕES   9 - 37", ["", "CONSOLIDADAS", "DIVULGAÇÃO   41"]
        for raw, expected in (("APRESENTAÇÃODASDEMONSTRAÇÕESCONSOLIDADAS9-37DIVULGAÇÃO41", ("APRESENTAÇÃO DAS DEMONSTRAÇÕES CONSOLIDADAS   9 - 37", 2)),
                              ("APRESENTAÇÃODASDEMONSTRAÇÕES9-37CONSOLIDADASDIVULGAÇÃO41", (line, 0)), ("", (line, 0))):
            with self.subTest(raw=raw):
                self.assertEqual(_join_wrapped_entry(line, below, raw), expected)

    def test_other_headings_of_an_index(self):
        for head in ("Conteúdo     Itens", " " * 30 + "Item", "Descrição     Item", "Índice"):
            with self.subTest(head=head):
                self.assertEqual(len(_separate_entries([f"{head}\nOBJETIVO     1\nALCANCE DAS REGRAS 2 – 4\nAJUSTES     27 –- 29"])[1] - {"ConteúdoItens", "DescriçãoItem"}), 3)

    def test_page_number_is_not_an_index_entry(self):
        lines = ["2", "DELIBERAÇÃO CVM Nº 1", "Texto."]
        self.assertEqual(gate._join_index_entries(lines, "DELIBERAÇÃO CVM Nº 1\n2\nTexto."), lines)

    def test_page_of_an_index_is_proved_row_by_row(self):
        rows = [("OBJETIVO", "1"), ("ALCANCE", "2 – 4"), ("DIVULGAÇÃO", "5"), ("TRANSIÇÃO", "6")]
        words = [word for index, (title, number) in enumerate(rows) for word in line(100 + 20 * index, title) + line(100 + 20 * index, number, left=400)]
        lines = [f"{title} {number}" for title, number in rows]
        self.assertTrue(gate._is_index_page(lines, words, []))
        self.assertTrue(gate._is_index_page(lines, words + line(60, "2", left=500), ["2"]))
        self.assertFalse(gate._is_index_page(lines, words + line(60, "2", left=500), []))
        self.assertFalse(gate._is_index_page([lines[1], lines[0], *lines[2:]], words, []))
        # A second column of text is not a number.
        mixed = words + line(200, "texto da esquerda") + line(200, "texto da direita", left=400)
        self.assertFalse(gate._is_index_page([*lines, "texto da esquerda texto da direita"], mixed, []))

    def test_gate_moves_the_number_only_as_the_other_extraction_does(self):
        lines = ["Liquidação da 14", "obrigação", "Apresentação 15"]
        moved = ["Liquidação da", "obrigação 14", "Apresentação 15"]
        self.assertEqual(gate._join_index_entries(lines, "Liquidação da\nobrigação\n14\nApresentação 15"), moved)
        self.assertEqual(gate._join_index_entries(lines, "Liquidação da 14\nobrigação\nApresentação 15"), lines)
        self.assertEqual(gate._join_index_entries(lines, "Liquidação da\nobrigação\n41\nApresentação 15"), lines)


class StoredSignerTests(unittest.TestCase):
    WORDS = [*line(600, "Texto."), (50, 700, 56, 710, "A"), (56, 701, 66, 710, "NA"), *line(700, "BIA", left=300),
             *line(712, "Presidente"), *line(712, "Diretora", left=300), *line(724, "Interina"), *line(724, "Adjunta", left=300)]
    PAGE = "Texto.\n\nANA       BIA\nPresidente     Diretora\nInterina     Adjunta"
    ROWS = ["Texto.", "ANA BIA", "Presidente Diretora", "Interina Adjunta"]

    def test_small_capitals_do_not_split_a_name(self):
        self.assertIn("\nANA\n\nPresidente Interina\n\nBIA\n\nDiretora Adjunta", split_signers(self.PAGE, self.WORDS))
        self.assertEqual(gate._signer_columns(self.ROWS, self.WORDS, ()), ["Texto.", "ANA Presidente Interina", "BIA Diretora Adjunta"])

    def test_parts_stored_in_any_order_need_the_same_text(self):
        read, empty = [gate._signer_columns(self.ROWS, self.WORDS, ())], Conversion("", "")
        stored = "Texto.\nANA\nBIA\nPresidente\nInterina\nDiretora\nAdjunta"
        self.assertTrue(gate._same_order_above_signers([self.ROWS], read, [stored], empty, [self.WORDS]))
        for changed in (stored.replace("Interina", "Interino"), stored.replace("Texto.\nANA", "ANA\nTexto.")):
            self.assertFalse(gate._same_order_above_signers([self.ROWS], read, [changed], empty, [self.WORDS]))
        self.assertFalse(gate._same_order_above_signers([self.ROWS], [self.ROWS], [stored], empty, [self.WORDS]))


if __name__ == "__main__":
    unittest.main()
