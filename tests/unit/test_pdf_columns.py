"""Columns without borders are published in fixed width, or not at all."""

import unittest

from cvm_archive.convert.pdf import _flowing_lines, _headings
from cvm_archive.convert.pdf_columns import lift_columns, render_columns
from cvm_archive.convert.pdf_signers import split_signers
from cvm_archive.convert.pdf_tables import UnreadableTable
from cvm_archive.gates.pdf_columns import columns_match

PAGE = ("O quadro a seguir resume os valores.\n\n"
        "                      20X1       20X2\n"
        "Caixa                  230        160\n"
        "Contas a receber     1.900      1.200\n\n"
        "Fim do texto.")


def row(top, *items):
    """Build the words of a line: ``(left, text)`` pairs, five points per character."""
    words = []
    for left, text in items:
        for part in text.split():
            words.append((left, top, left + 5 * len(part), top + 10, part))
            left += 5 * len(part) + 3
    return words


WORDS = [*row(100, (50, "O quadro a seguir resume os valores.")), *row(130, (200, "20X1"), (300, "20X2")),
         *row(145, (50, "Caixa"), (205, "230"), (305, "160")),
         *row(160, (50, "Contas a receber"), (195, "1.900"), (295, "1.200")), *row(200, (50, "Fim do texto."))]
SUSPECTS = {"20X120X2", "Caixa230160", "Contasareceber1.9001.200"}


def lift(page=PAGE, suspects=SUSPECTS, words=WORDS, drawn=(), struck=("", [])):
    blocks = []
    return lift_columns(page, set(suspects), set(suspects), words, drawn, struck, lambda index: f"\x00{index}\x00", blocks), blocks


class ColumnBlockTests(unittest.TestCase):
    def test_rows_leave_the_text_as_one_block(self):
        page, blocks = lift()
        self.assertEqual([line for line in page.split("\n") if line], ["O quadro a seguir resume os valores.", "\x000\x00", "Fim do texto."])
        self.assertEqual(blocks[0].split(), "20X1 20X2 Caixa 230 160 Contas a receber 1.900 1.200".split())
        self.assertTrue(columns_match(render_columns(blocks[0]), [WORDS], [[]]))

    def test_no_character_is_markdown(self):
        self.assertEqual(render_columns("a*b  <c> & [d]"), "<pre>\na&#42;b  &lt;c&gt; &amp; &#91;d&#93;\n</pre>")

    def test_what_fixed_width_would_lose_is_refused(self):
        border = [(180, 120, 180.5, 175)]
        text = "".join("".join(word[4] for word in WORDS))
        flags = [False] * len(text)
        flags[text.index("230")] = True
        lone = "Texto.\nseguinte documento que deve acompanhar o pedido     apresentado\nFim."
        for name, options in (("border", {"drawn": border}), ("strike", {"struck": (text, flags)}), ("no position", {"words": WORDS[:-6]}),
                              ("sentence", {"page": lone, "suspects": {"seguintedocumentoquedeveacompanharopedidoapresentado"}})):
            with self.subTest(name), self.assertRaises(UnreadableTable):
                lift(**options)
        lift(struck=(text, [False] * len(text)))

    def test_two_columns_of_text_are_refused(self):
        left, right = "entidades fechadas de previdência privada", "Secretaria da Previdência Complementar resolveu"
        page = f"Título\n{left}     {right}\n{left}     {right}\nFim"
        with self.assertRaises(UnreadableTable):
            lift(page, {"".join((left + right).split())})

    def test_lost_letters_are_refused(self):
        with self.assertRaises(UnreadableTable):
            lift("Título\nn     v p     q\nz n     x     5\nFim", {"nvpq", "znx5"})


class ColumnGateTests(unittest.TestCase):
    def setUp(self):
        self.block = render_columns(lift()[1][0])

    def refuse(self, block, words=WORDS, drawn=()):
        self.assertFalse(columns_match(block, [words], [list(drawn)]))

    def test_value_under_another_column(self):
        line = next(line for line in self.block.split("\n") if line.startswith("Caixa"))
        self.assertIn("230", line)
        self.refuse(self.block.replace(line, line.replace("230", " " * 3).rstrip()[:-3].rstrip() + "  230  160"))

    def test_gap_that_became_a_space(self):
        line = next(line for line in self.block.split("\n") if line.startswith("Contas"))
        self.refuse(self.block.replace(line, " ".join(line.split())))

    def test_changed_missing_or_reordered_rows(self):
        rows = self.block.split("\n")
        self.refuse(self.block.replace("1.900", "1.800"))
        self.refuse("\n".join([*rows[:2], *rows[3:]]))
        self.refuse("\n".join([*rows[:2], rows[3], rows[2], *rows[4:]]))

    def test_border_beside_the_block(self):
        self.refuse(self.block, drawn=[(180, 120, 180.5, 175)])
        self.assertTrue(columns_match(self.block, [WORDS], [[(50, 142, 330, 142.5)]]))

    def test_same_block_twice(self):
        self.refuse(self.block + "\n\n" + self.block)


class SpacingTests(unittest.TestCase):
    """Gaps inside running text, proved by the lines beside them."""

    LONG = "os administradores devem manter atualizados os registros de todas as operações"

    def test_gap_that_the_next_lines_cross(self):
        gap = row(112, (50, "conforme previsto"), (170, "nesta norma e nos demais atos em vigor"))
        self.assertIn("conformeprevistonestanormaenosdemaisatosemvigor", _flowing_lines([*row(100, (50, self.LONG)), *gap, *row(124, (50, self.LONG))]))

    def test_gap_that_goes_on_is_a_column(self):
        rows = [row(top, (50, "conforme previsto"), (170, "nesta norma")) for top in (100, 112, 124)]
        self.assertNotIn("conformeprevistonestanorma", _flowing_lines([word for line in rows for word in line]))

    def test_value_after_a_gap_is_a_column(self):
        self.assertNotIn("saldo2.000", _flowing_lines([*row(100, (50, self.LONG)), *row(112, (50, "saldo"), (170, "2.000")), *row(124, (50, self.LONG))]))

    def test_heading_with_a_number(self):
        around = [*row(80, (50, self.LONG)), *row(140, (50, self.LONG))]
        self.assertEqual(_headings([*around, *row(110, (50, "2"), (80, "Alterações propostas"))]), {"2Alteraçõespropostas"})
        for title in ("Alterações de 2000", "2.000"):
            with self.subTest(title):
                self.assertFalse(_headings([*around, *row(110, (50, "2"), (80, title))]))
        # Rows of a table have a number and a gap too.
        self.assertFalse(_headings([*around, *row(110, (50, "2"), (80, "Juros")), *row(122, (50, "3"), (80, "Multa"))]))


class SignatureNoteTests(unittest.TestCase):
    def test_note_of_publication_stays_below_both_signatures(self):
        lines = [((50, "Arminio Fraga"), (300, "Luiz Cantidiano")), ((50, "Presidente do Banco"), (300, "Presidente da Comissão")),
                 ((50, "Publicada no D.O.U. de 23/09/2002, Seção 1"),)]
        words = [word for number, line in enumerate(lines) for word in row(100 + 15 * number, *line)]
        page = "Art. 2º Entra em vigor.\nArminio Fraga      Luiz Cantidiano\nPresidente do Banco     Presidente da Comissão\nPublicada no D.O.U. de 23/09/2002, Seção 1"
        self.assertEqual([line for line in split_signers(page, words).split("\n") if line][1:],
                         ["Arminio Fraga", "Presidente do Banco", "Luiz Cantidiano", "Presidente da Comissão", "Publicada no D.O.U. de 23/09/2002, Seção 1"])


if __name__ == "__main__":
    unittest.main()
