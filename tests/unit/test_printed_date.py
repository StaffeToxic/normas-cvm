"""The act tells its own date; the page of the CVM often lists the day it was published or posted."""

import unittest

from cvm_archive.publish.markdown import check_identity, printed_date

ACT = {"tipo": "Deliberação", "titulo": "Deliberação CVM 648", "numero": "648", "unidade": None, "data": "2010-12-16", "data_publicacao": "2010-12-17"}
LETTER = {"tipo": "Ofício Circular", "titulo": "Ofício Circular CVM/SMI 02/20", "numero": "2", "unidade": "SMI", "data": "2020-03-13", "data_publicacao": None}


def act(date, **fields):
    text = f"DELIBERAÇÃO CVM Nº 648{date}\n\nAprova o pronunciamento."
    return printed_date(text, {**ACT, **fields}), check_identity(text, {**ACT, **fields})


def letter(opening, **fields):
    text = f"Ofício-Circular nº 2/2020-CVM/SMI {opening}\n\nPrezados Senhores,"
    return printed_date(text, {**LETTER, **fields}), check_identity(text, {**LETTER, **fields})


CONFLICT = ("artifact-act-date",)


class PrintedDateTests(unittest.TestCase):
    def test_the_date_of_the_title_is_the_date_of_the_act(self):
        self.assertEqual(act(", DE 14 DE DEZEMBRO DE 2010"), ("2010-12-14", CONFLICT))
        self.assertEqual(act(", DE 1º DE DEZEMBRO DE 2010"), ("2010-12-01", CONFLICT))

    def test_the_same_date_is_no_conflict(self):
        for date in (", DE 16 DE DEZEMBRO DE 2010", ", 16 DE DEZEMBRO DE 2010. Altera a Instrução CVM nº 306, de 5 de maio de 1999"):
            self.assertEqual(act(date), (None, ()))

    def test_a_date_that_does_not_fit_leaves_the_act_waiting(self):
        for date in (", DE 31 DE JUNHO DE 2010", ", DE 14 DE DEZEMBRO DE 2011", ", DE 18 DE DEZEMBRO DE 2010"):
            with self.subTest(date=date):
                self.assertEqual(act(date), (None, CONFLICT))

    def test_another_doubt_leaves_the_act_waiting(self):
        self.assertIsNone(act(", DE 14 DE DEZEMBRO DE 2010", numero="649")[0])
        text = "DELIBERAÇÃO CVM Nº 648, DE 14 DE DEZEMBRO DE 2010\nDELIBERAÇÃO CVM Nº 648, DE 15 DE DEZEMBRO DE 2010"
        self.assertIsNone(printed_date(text, ACT))

    def test_the_date_of_a_cited_act_is_not_the_date_of_the_act(self):
        self.assertEqual(act(". EMENTA: Inteligência do parágrafo 1º do artigo 100 da Lei nº 6.404, de 15 de dezembro de 2010"), (None, ()))

    def test_the_date_after_the_place_is_the_date_of_a_letter(self):
        self.assertEqual(letter("Rio de Janeiro, 12 de março de 2020."), ("2020-03-12", CONFLICT))
        self.assertEqual(letter("\n\nSão Paulo, 12/03/2020"), ("2020-03-12", CONFLICT))
        self.assertEqual(letter("Rio de Janeiro, 13 de março 2020.\n\nAssunto: Instrução CVM nº 505, de 27 de setembro de 2011"), (None, ()))

    def test_a_date_without_the_place_is_not_the_date_of_a_letter(self):
        self.assertEqual(letter("\n\nAssunto: Ofício de 12 de março de 2020"), (None, CONFLICT))


if __name__ == "__main__":
    unittest.main()
