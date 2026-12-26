"""Footnotes: found by the line above them and placed after the sentence they would cut."""

import unittest
from unittest.mock import patch

from cvm_archive.convert import pdf
from cvm_archive.convert.pdf_notes import place_notes, split_notes
from cvm_archive.normalize.text import reconstruct_pdf_paragraphs


RULE = (85.0, 700.0, 229.0, 700.7)
WORDS = [(85, 650, 120, 662, "Regra"), (122, 650, 160, 662, "geral1"),
         (85, 710, 88, 716, "1"), (91, 711, 120, 721, "Primeira"), (122, 711, 150, 721, "nota."),
         (85, 730, 88, 736, "2"), (91, 731, 120, 741, "Segunda"), (122, 731, 150, 741, "nota.")]
PAGE = "Regra geral1\n  1\n  Primeira nota.\n  2\n  Segunda nota."


class SplitNotesTests(unittest.TestCase):
    def test_notes_below_the_line(self):
        self.assertEqual(split_notes(PAGE, WORDS, [RULE], []), ("Regra geral1", ["1 Primeira nota.", "2 Segunda nota."]))

    def test_page_number_below_the_notes_is_not_part_of_them(self):
        words = [*WORDS, (300, 790, 306, 800, "7")]
        self.assertEqual(split_notes(PAGE, words, [RULE], ["7"])[1], ["1 Primeira nota.", "2 Segunda nota."])
        self.assertEqual(split_notes(PAGE, words, [RULE], []), (PAGE, []))

    def test_page_without_proof_is_left_alone(self):
        full = (85.0, 700.0, 500.0, 700.7)
        large = [(*word[:3], word[1] + 10, word[4]) for word in WORDS]
        skipped = [(*word[:4], "3") if word[4] == "2" else word for word in WORDS]
        for words, lines in ((WORDS, []), (WORDS, [full]), (large, [RULE]), (skipped, [RULE])):
            with self.subTest(lines=lines):
                self.assertEqual(split_notes(PAGE, words, lines, []), (PAGE, []))


class PlaceNotesTests(unittest.TestCase):
    def test_note_goes_after_the_sentence_that_crosses_the_page(self):
        pages = ["Art. 1º A regra vale para o ativo e o seu valor", "residual.\n\nArt. 2º Outra regra."]
        placed = place_notes(reconstruct_pdf_paragraphs(pages), pages, [["1 Nota."], []])
        self.assertEqual(placed, [("Art. 1º A regra vale para o ativo e o seu valor residual.", False), ("1 Nota.", True), ("Art. 2º Outra regra.", False)])

    def test_note_stays_when_the_sentence_ends_on_the_page(self):
        pages = ["Art. 1º Regra.", "Art. 2º Outra regra."]
        self.assertEqual(place_notes(list(pages), pages, [["1 Nota."], []]), [(pages[0], False), ("1 Nota.", True), (pages[1], False)])

    def test_table_that_crosses_the_page_is_not_cut(self):
        pages = ["\x000\x00", "\x001\x00\nFim."]
        self.assertEqual(place_notes(["\x000\x00", "\x001\x00", "Fim."], pages, [["1 Nota."], []]),
                         [("\x000\x00", False), ("\x001\x00", False), ("1 Nota.", True), ("Fim.", False)])

    def test_place_in_the_file_of_each_character(self):
        pages, struck = ["o valor\n1 Nota.", "final.\n\nFim."], [("", [True]), ("", [])]
        with patch.object(pdf, "split_notes", side_effect=[("o valor", ["1 Nota."]), (pages[1], [])]):
            paragraphs, order = pdf._paragraphs(pages, [(), ()], [(), ()], (), struck)
        source = "".join("".join(pages).split())
        self.assertEqual(paragraphs, ["o valor final.", "1 Nota.", "Fim."])
        self.assertEqual("".join(source[place] for place in order), "".join("".join(paragraphs).split()))

    def test_text_that_changed_is_refused(self):
        self.assertIsNone(place_notes(["Outra coisa."], ["Regra."], [["1 Nota."]]))


class FormItemTests(unittest.TestCase):
    def test_numbered_fields_without_punctuation(self):
        page = "5.1.1.2. Demais contas\n5.1.1.3. Total do ativo\na) Valor nominal\nb) Prazo\nc) Taxa"
        self.assertEqual(reconstruct_pdf_paragraphs([page]), page.split("\n"))

    def test_reference_at_the_start_of_a_line_is_not_a_field(self):
        for page in ("conforme o item\n5.1.2. Demais", "nos termos da alínea\nb) deste artigo"):
            with self.subTest(page):
                self.assertEqual(len(reconstruct_pdf_paragraphs([page])), 1)
