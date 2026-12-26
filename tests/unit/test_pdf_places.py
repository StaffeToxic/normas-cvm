"""Images, raised marks and page edges that only their place in the file explains."""

import unittest

from cvm_archive.convert.pdf import _attach_marks, _is_known_image
from cvm_archive.convert.pdf_signers import split_signers
from cvm_archive.gates import pdf as gate
from cvm_archive.models import Conversion
from cvm_archive.normalize.text import strip_page_furniture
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

    def test_letter_title_with_slashes(self):
        self.assertEqual(letter_identity("OFÍCIO/CIRCULAR/CVM/SEP/Nº 01/00"), ("SEP", "01", "2000"))
        self.assertEqual(letter_identity("Ofício\u00adCircular nº 1/2017/CVM/SMI"), ("SMI", "1", "2017"))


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
