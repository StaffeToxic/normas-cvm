import unittest

from cvm_archive.normalize.text import reconstruct_pdf_paragraphs


class NumberInSentenceTest(unittest.TestCase):
    def test_a_date_or_an_amount_that_opens_a_line_stays_in_its_sentence(self):
        for first, second in (
            ("Demonstrações Financeiras Extraordinárias de", "28.02.86. Inteligência de dispositivos das Instruções"),
            ("uma receita de vendas brutas, a valor presente, de $", "1.315.364. De outro lado, haverá o registro"),
            ("os prazos que terminam em", "08.10.79. Ainda assim impõe-se repeti-las"),
        ):
            with self.subTest(second=second):
                self.assertEqual(reconstruct_pdf_paragraphs([f"{first}\n{second}"]), [f"{first} {second}"])

    def test_the_number_of_a_form_field_still_opens_a_paragraph(self):
        page = "3.1. Nome do responsável\n3.2. Cargo do responsável"
        self.assertEqual(reconstruct_pdf_paragraphs([page]), page.split("\n"))


if __name__ == "__main__":
    unittest.main()
