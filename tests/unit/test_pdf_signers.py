"""Side-by-side signatures become one signer after the other, only with proof."""

import unittest

from cvm_archive.convert.pdf_signers import split_signers


WORDS = [(50, 600, 540, 610, "Texto."), (50, 700, 90, 710, "Ana"), (300, 700, 340, 710, "Bia"),
         (50, 712, 100, 722, "Presidente"), (300, 712, 350, 722, "Diretora"), (110, 712, 120, 722, "da"), (50, 724, 90, 734, "CVM")]
PAGE = "Texto.\n\n  Ana          Bia\n  Presidente da   Diretora\n  CVM\n"


class SplitSignersTests(unittest.TestCase):
    def test_each_signer_keeps_the_office(self):
        self.assertEqual(split_signers(PAGE, WORDS), "Texto.\n\n\nAna\n\nPresidente da CVM\n\nBia\n\nDiretora")

    def test_page_number_below_is_ignored_only_if_it_was_taken_off(self):
        words = [*WORDS, (555, 770, 560, 780, "1")]
        self.assertNotEqual(split_signers(PAGE, words, ["1"]), PAGE)
        self.assertEqual(split_signers(PAGE, words), PAGE)

    def test_number_of_a_department_is_not_a_value(self):
        words = [(*word[:4], "Empresas") if word[4] == "da" else (*word[:4], "5") if word[4] == "CVM" else word for word in WORDS]
        self.assertEqual(split_signers(PAGE.replace("da ", "Empresas ").replace("CVM", "5"), words), PAGE.replace("da ", "Empresas ").replace("CVM", "5"))
        words = [(125, 712, 130, 722, "5") if word[4] == "5" else word for word in words]
        page = PAGE.replace("Presidente da ", "Presidente Empresas 5").replace("\n  CVM", "")
        self.assertIn("Presidente Empresas 5\n\nBia", split_signers(page, words))

    def test_other_columns_are_left_alone(self):
        numbers = [(*word[:4], "10") if word[4] == "CVM" else word for word in WORDS]
        no_office = [(*word[:4], "Analista") if word[4] == "Diretora" else word for word in WORDS]
        crossed = [(50, 712, 320, 722, "Presidente") if word[4] == "Presidente" else word for word in WORDS]
        for words in (numbers, no_office, crossed):
            with self.subTest(words=words):
                self.assertEqual(split_signers(PAGE, words), PAGE)


if __name__ == "__main__":
    unittest.main()
