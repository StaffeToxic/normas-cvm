"""Titles as the older files print them, and signs of fonts that no other font can draw."""

import unittest

from cvm_archive.gates.pdf import _ACT_TITLE, _justified, _repeated_edges
from cvm_archive.normalize.text import format_pdf_blocks, reconstruct_pdf_paragraphs, strip_page_furniture
from cvm_archive.poppler import _visible
from cvm_archive.publish.markdown import check_identity


def act(kind, number, date):
    return {"tipo": kind, "numero": number, "data": date, "titulo": f"{kind} {number}", "unidade": None}


class OldTitleTests(unittest.TestCase):
    def test_month_misspelled_by_one_letter_is_the_same_date(self):
        for month, date in (("DEZMBRO", "1981-12-11"), ("OUTUBR0", "1981-10-11"), ("MARÇ0", "1981-03-11")):
            with self.subTest(month):
                self.assertEqual(check_identity(f"INSTRUÇÃO CVM Nº 19, DE 11 DE {month} DE 1981.", act("Instrução", "19", date)), ())

    def test_another_date_is_still_refused(self):
        for text, date in (("11 DE NOVEMBRO DE 1981", "1981-12-11"), ("11 DE MAIO DE 1981", "1981-03-11"), ("12 DE DEZMBRO DE 1981", "1981-12-11"),
                           ("11 DE DEZMBRO DE 1982", "1981-12-11"), ("11 DE DZMBRO DE 1981", "1981-12-11"), ("11 DE JULHO DE 1981", "1981-06-11")):
            with self.subTest(text):
                self.assertEqual(check_identity(f"INSTRUÇÃO CVM Nº 19, DE {text}.", act("Instrução", "19", date)), ("artifact-act-date",))

    def test_title_without_cedilla_or_without_cvm(self):
        self.assertEqual(check_identity("INSTRUCÃO CVM Nº 93, DE 26 DE DEZEMBRO DE 1988.", act("Instrução", "93", "1988-12-26")), ())
        self.assertEqual(check_identity("INSTRUCÃO CVM Nº 94, DE 26 DE DEZEMBRO DE 1988.", act("Instrução", "93", "1988-12-26")), ("artifact-identity",))
        first, running = "PARECER DE ORIENTAÇÃO CVM nº 40, DE 11 DE OUTUBRO DE 2022", "PARECER DE ORIENTAÇÃO Nº 40, DE 11 DE OUTUBRO DE 2022"
        pages, edits = strip_page_furniture([first + "\nTexto", running + "\nMais"])
        self.assertEqual((pages, [edit.kind for edit in edits]), ([first + "\nTexto", "Mais"], ["running-title"]))
        self.assertTrue(_ACT_TITLE.match(running))
        self.assertTrue(_justified("running-title", running, 2, 2, first, True))
        self.assertFalse(_justified("running-title", running.replace("40", "41"), 2, 2, first, True))

    def test_other_forms_of_the_number(self):
        for title in ("INSTRUÇÃO CVM N.º 287, DE 7 DE AGOSTO DE 1998.", "INSTRUÇÃO Nº 287, DE 7 DE AGOSTO DE 1998.",
                      "INSTRUÇÃO CVM Nº 287, DE 7 DE AGOSTO DE 1998\n\nINSTRUÇÃO CVM Nº 287, DE 07 DE AGOSTO DE 1998"):
            with self.subTest(title):
                self.assertEqual(check_identity(title, act("Instrução", "287", "1998-08-07")), ())
                self.assertEqual(check_identity(title, act("Instrução", "288", "1998-08-07")), ("artifact-identity",))
        cited = "Disposição\n\nInstrução CVM n.º 287, de 7 de agosto de 1998"
        self.assertEqual(check_identity(cited, act("Instrução", "287", "1998-08-07")), ("artifact-identity",))
        joint = {"tipo": "Decisão Conjunta", "numero": "10", "data": "2002-05-02", "titulo": "Decisão Conjunta BACEN 10", "unidade": "BACEN"}
        for title in ("DECISÃO-CONJUNTA 10", "DECISÃO - CONJUNTA CVM/BACEN Nº 010, DE 2 DE MAIO DE 2002"):
            self.assertEqual(check_identity(title, joint), ())
        for title in ("DECISÃO-CONJUNTA 11", "DECISÃO-CONJUNTA CVM/SPC Nº 10"):
            self.assertEqual(check_identity(title, joint), ("artifact-identity",))
        self.assertTrue(_ACT_TITLE.match("INSTRUÇÃOCVM Nº 249, DE 11 DE ABRIL DE 1996"))

    def test_header_repeats_on_the_same_side_of_the_page(self):
        body = ["a", "b", "c", "d", "e", "f"]
        self.assertTrue(_repeated_edges([["Boletim", *body], ["Boletim", *body[::-1]]]))
        self.assertFalse(_repeated_edges([["x", "y", "z", "Art. 32 – Pessoa"], ["Art. 32 – Pessoa", "u", "v", "w"]]))
        self.assertFalse(_repeated_edges([["x", "y", "z", "“Art. 12......"], ["u", "v", "w", "“Art. 13......"]]))

    def test_unnumbered_annexes_and_omitted_paragraph(self):
        text = format_pdf_blocks(["ANEXO REGULAMENTAÇÃO MÍNIMA DO MERCADO", "ANEXO À INSTRUÇÃO CVM Nº 103, DE 25.10.89", "Anexo II",
                                  "Parágrafo único..........", "Art. 10, inciso II: contrato", "ANEXO é o que segue"])
        self.assertEqual(text.split("\n\n")[:3], ["## ANEXO REGULAMENTAÇÃO MÍNIMA DO MERCADO", "## ANEXO À INSTRUÇÃO CVM Nº 103, DE 25.10.89", "## Anexo II"])
        self.assertEqual(text.strip().split("\n\n")[3:], ["**Parágrafo único**..........", "**Art. 10**, inciso II: contrato", "ANEXO é o que segue"])
        self.assertEqual(len(reconstruct_pdf_paragraphs(["Presidente", "ANEXO NORMATIVO I – FINANCIAMENTO"])), 2)

    def test_signs_of_symbol_fonts_become_readable(self):
        self.assertEqual(_visible("\uf0b7 a \uf0a7 b \uf02d c \uf0fc d \uf0e0\uf020e \uf06d".encode()), "• a ▪ b − c ✓ d → e \uf06d")


if __name__ == "__main__":
    unittest.main()
