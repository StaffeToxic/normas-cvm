"""Real shapes that the gate used to refuse, each one next to a damaged form that it must still refuse."""

import unittest
from unittest.mock import patch

from cvm_archive.convert.pdf_notes import split_notes
from cvm_archive.convert.pdf import _join_wrapped_entry
from cvm_archive.gates import pdf as gate
from cvm_archive.gates.fidelity import check_fidelity
from cvm_archive.models import Conversion, Edit
from cvm_archive.normalize.text import heading_level, strip_page_furniture


TITLE = "DELIBERAÇÃO CVM Nº 575, DE 05 DE JUNHO DE 2009"
OTHER_DAY = "DELIBERAÇÃO CVM Nº 575, DE 08 DE JUNHO DE 2009"
RULE = (85.0, 700.0, 229.0, 700.7)


def removed(*pages):
    return [(edit.page, edit.kind) for edit in strip_page_furniture(list(pages))[1]]


class RunningTitleTests(unittest.TestCase):
    def test_same_title_with_one_other_number_on_every_page(self):
        self.assertEqual(removed(TITLE + "\nUm.", OTHER_DAY + "\nDois.", OTHER_DAY + "\nTrês."), [(2, "running-title"), (3, "running-title")])

    def test_title_of_another_act_stays(self):
        two_numbers = OTHER_DAY.replace("575", "576")
        for name, pages in (("two other numbers", (two_numbers, two_numbers)), ("only one of the pages", (OTHER_DAY, "Texto.")),
                            ("another kind of act", (OTHER_DAY.replace("DELIBERAÇÃO", "INSTRUÇÃO"),) * 2),
                            ("another month", (OTHER_DAY.replace("08 DE JUNHO", "05 DE JULHO"),) * 2),
                            ("another number on one page", (TITLE.replace("575", "576"),))):
            with self.subTest(name):
                self.assertEqual(removed(TITLE + "\nUm.", *(page + "\nMais." for page in pages)), [])

    def test_gate_asks_for_the_title_on_every_page(self):
        self.assertTrue(gate._justified("running-title", OTHER_DAY, 2, 3, TITLE, True, repeated={OTHER_DAY}))
        self.assertTrue(gate._justified("running-title", TITLE, 2, 3, TITLE, True, repeated={TITLE}))
        for text, page, total, leading, repeated in (
                (OTHER_DAY, 2, 3, True, set()), (OTHER_DAY, 1, 3, True, {OTHER_DAY}), (OTHER_DAY, 2, 3, False, {OTHER_DAY}),
                (OTHER_DAY.replace("575", "576"), 2, 3, True, {OTHER_DAY.replace("575", "576")}),
                (TITLE.replace("575", "576"), 2, 2, True, {TITLE.replace("575", "576")})):
            with self.subTest(text=text, page=page, total=total):
                self.assertFalse(gate._justified("running-title", text, page, total, TITLE, leading, repeated=repeated))

    def test_letter_with_its_date_and_page(self):
        title, running = "OFÍCIO-CIRCULAR/CVM/SNC/N° 12/2009", "OFÍCIO-CIRCULAR/CVM/SNC/N° 12/2009, de 02/09/2009 – fls. 2/2."
        self.assertEqual(removed(title + "\nUm.", running + "\nDois."), [(2, "running-title")])
        self.assertTrue(gate._justified("running-title", running, 2, 2, title, True))
        for wrong in (running.replace("2/2", "1/2"), running.replace("2/2", "2/9"), running.replace("12/", "13/")):
            with self.subTest(wrong):
                self.assertEqual(removed(title + "\nUm.", wrong + "\nDois."), [])
                self.assertFalse(gate._justified("running-title", wrong, 2, 2, title, True))

    def test_call_for_comments_with_or_without_its_unit(self):
        title = "Edital de Audiência Pública 02/2020"
        self.assertTrue(gate._justified("running-title", "EDITAL DE AUDIÊNCIA PÚBLICA SNC Nº 02/2020.", 2, 3, title, True))
        self.assertFalse(gate._justified("running-title", "EDITAL DE AUDIÊNCIA PÚBLICA SNC Nº 03/2020.", 2, 3, title, True))

    def test_draft_with_a_blank_year(self):
        title = "EDITAL DE AUDIÊNCIA PÚBLICA SDM Nº 01/18"
        for draft in ("INSTRUÇÃO CVM Nº [●], DE [●] DE [●] DE [●]", "RESOLUÇÃO CVM Nº [•], DE [•] DE [•] DE 202[•]", "RESOLUÇÃO CVM Nº [N], DE [D] DE [MÊS] DE [AAAA]"):
            with self.subTest(draft):
                self.assertEqual(removed(title, draft + "\nArt. 1º", draft + "\nArt. 2º"), [(3, "draft-title")])
                self.assertTrue(gate._justified("draft-title", draft, 3, 3, title, True, {draft}))
                self.assertFalse(gate._justified("draft-title", draft, 3, 3, title, True, set()))
                self.assertFalse(gate._justified("draft-title", draft.replace("[", "[1", 1), 3, 3, title, True, {draft.replace("[", "[1", 1)}))


class HeadingTests(unittest.TestCase):
    def test_note_about_an_annex_is_not_its_title(self):
        note = "Anexo I acrescentado pela Instrução CVM nº 10, de 2 de maio de 1999."
        self.assertEqual(check_fidelity(note, note), ())
        self.assertIn("heading-format", check_fidelity("ANEXO I", "ANEXO I"))

    def test_annex_numbered_after_its_article(self):
        self.assertEqual(heading_level("Anexo 30-XLIV"), 2)
        self.assertIsNone(heading_level("Anexo 30-XLIV da Instrução trata do tema."))


class IndexTests(unittest.TestCase):
    LINES = ["Objetivo do relatório contábil-financeiro   OB2 – OB11", "Com propósito geral"]
    RAW = "Objetivo do relatório contábil-financeiro\nCom propósito geral\nOB2 – OB11"

    def test_number_with_letters_goes_after_the_title(self):
        self.assertEqual(_join_wrapped_entry(self.LINES[0], self.LINES[1:], "".join(self.RAW.split()))[1], 1)
        self.assertEqual(" ".join(gate._join_index_entries([" ".join(line.split()) for line in self.LINES], self.RAW)), " ".join(self.RAW.split()))

    def test_number_with_letters_on_a_line_of_its_own(self):
        rows, raw = ["Classe subordinada a todas as outras", "AG14A – AG14D", "classes"], "Classe subordinada a todas as outras\nclasses\nAG14A – AG14D"
        self.assertEqual(_join_wrapped_entry(rows[1], rows[2:], "".join(raw.split()))[0].split(), ["classes", "AG14A", "–", "AG14D"])
        self.assertEqual(gate._join_index_entries(rows, raw), [rows[0], "classes AG14A – AG14D"])
        self.assertEqual(gate._join_index_entries(rows, raw.replace("AG14D", "AG14E")), rows)

    def test_another_number_is_refused(self):
        lines = [" ".join(line.split()) for line in self.LINES]
        self.assertEqual(gate._join_index_entries(lines, self.RAW.replace("OB2", "OB3")), lines)


class NoteTests(unittest.TestCase):
    #: The last note of the page before goes on above the first mark of this one.
    WORDS = [(85, 650, 120, 662, "Regra"), (122, 650, 160, 662, "geral2"),
             (85, 706, 120, 716, "fim"), (122, 706, 150, 716, "dela."),
             (85, 720, 88, 726, "2"), (91, 721, 120, 731, "Segunda"), (122, 721, 150, 731, "nota.")]
    PAGE = "Regra geral2\nfim dela.\n2\nSegunda nota."

    def join(self, pages, words):
        with patch.object(gate, "word_boxes", return_value=words), patch.object(gate, "rulings", return_value=[[RULE]] * len(words)):
            return gate._join_notes(b"", pages)

    def test_note_that_goes_on_from_the_page_before(self):
        self.assertEqual(split_notes(self.PAGE, self.WORDS, [RULE], []), ("Regra geral2", ["fim dela.", "2 Segunda nota."]))
        body = [(*word[:1], word[1] - 60, word[2], word[3] - 60, word[4]) if word[4] in ("fim", "dela.") else word for word in self.WORDS]
        self.assertEqual(split_notes(self.PAGE, body, [RULE], []), ("Regra geral2\nfim dela.", ["2 Segunda nota."]))

    def test_gate_starts_the_notes_where_the_line_is(self):
        first = [(85, 650, 120, 662, "Texto1"), (85, 710, 88, 716, "1"), (91, 711, 120, 721, "Primeira")]
        pages = [["Texto1", "1", "Primeira"], self.PAGE.split("\n")]
        joined, starts = self.join(pages, [first, self.WORDS])
        self.assertEqual((joined[1], starts), (["Regra geral2", "fim dela.", "2 Segunda nota."], [1, 1]))

    def test_note_without_a_call_must_follow_the_last_one(self):
        words = [(*word[:4], "geral") if word[4] == "geral2" else word for word in self.WORDS]
        first = [(85, 650, 120, 662, "Texto1"), (85, 710, 88, 716, "1"), (91, 711, 120, 721, "Primeira")]
        page = self.PAGE.replace("geral2", "geral").split("\n")
        self.assertIsNotNone(self.join([["Texto1", "1", "Primeira"], page], [first, words])[1][1])
        self.assertIsNone(self.join([page], [words])[1][0])

    def test_address_below_its_mark(self):
        words = [(85, 650, 160, 662, "geral1"), (85, 710, 88, 716, "1"), (85, 722, 300, 732, "https://www.gov.br/cvm")]
        self.assertEqual(split_notes("geral1\n1\nhttps://www.gov.br/cvm", words, [RULE], []), ("geral1", ["1 https://www.gov.br/cvm"]))
        text = [(*word[:4], "Texto") if word[4].startswith("https") else word for word in words]
        self.assertEqual(split_notes("geral1\n1\nTexto", text, [RULE], [])[1], [])

    def test_each_note_needs_its_own_paragraph(self):
        pages = [["Regra1 geral2", "1 Primeira.", "2 Segunda."]]
        self.assertTrue(gate._notes_apart(pages, [1], "Regra1 geral2\n\n1 Primeira.\n\n2 Segunda."))
        self.assertFalse(gate._notes_apart(pages, [1], "Regra1 geral2\n\n1 Primeira. 2 Segunda."))
        self.assertFalse(gate._notes_apart(pages, [1], "Regra1 geral2 1 Primeira.\n\n2 Segunda."))
        self.assertTrue(gate._notes_apart(pages, [None], "Qualquer texto."))

    def test_proved_note_before_another_does_not_cut_a_sentence(self):
        pages = [["Regra1 geral2.", "1 Ver www.gov.br", "2 Outra nota."], ["Outra regra."]]
        self.assertTrue(gate._note_inside_sentence(pages))
        self.assertFalse(gate._note_inside_sentence(pages, {"1 Ver www.gov.br", "2 Outra nota."}))


class SystemHeaderTests(unittest.TestCase):
    def test_header_stored_in_two_parts(self):
        edit = Edit(1, "system-header", "::SEI/CVM - 1 - Ofício-Circular:: Página 1 de 4")
        conversion = Conversion(markdown="", source_text="", edits=(edit,))
        self.assertTrue(gate._same_order([["Texto."]], ["::SEI/CVM - 1 - Ofício-Circular::\nTexto.\nPágina 1 de 4"], conversion, []))
        self.assertFalse(gate._same_order([["Texto."]], ["::SEI/CVM - 1 - Ofício-Circular::\nTexto.\nPágina 2 de 4"], conversion, []))


if __name__ == "__main__":
    unittest.main()
