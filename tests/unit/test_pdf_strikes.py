"""Struck words of a PDF become struck text in Markdown."""

import unittest

from cvm_archive.convert.pdf_strikes import UnclearStrike, mark_struck, struck_characters, without_strikes
from cvm_archive.convert.pdf_tables import find_tables, render_table


def word(left, right, text, top=0):
    return (left, top, right, top + 10, text)


class StruckWordTests(unittest.TestCase):
    def test_only_a_line_along_the_middle_strikes_a_word(self):
        cases = {"middle": ((0, 5, 30, 5.3), True), "underline": ((0, 9.5, 30, 9.8), False), "above": ((0, 0.5, 30, 0.8), False),
                 "vertical": ((15, 0, 15.3, 10), False), "beside": ((40, 5, 70, 5.3), False)}
        for name, (line, struck) in cases.items():
            with self.subTest(name):
                self.assertEqual(struck_characters([word(0, 30, "abc")], [line]), ("abc", [struck] * 3))

    def test_pieces_of_a_line_add_up(self):
        self.assertEqual(struck_characters([word(0, 30, "ab")], [(0, 5, 15, 5.3), (15, 5, 30, 5.3)])[1], [True, True])

    def test_word_struck_in_part_is_read_letter_by_letter(self):
        line = [(10, 5, 30, 5.3)]
        parts = {(1, 9): "a", (11, 29): "bc"}
        self.assertEqual(struck_characters([word(0, 30, "abc")], line, lambda word, left, right: parts[left, right]),
                         ("abc", [False, True, True]))
        for read in (None, lambda word, left, right: "a"):
            with self.assertRaises(UnclearStrike):
                struck_characters([word(0, 30, "abc")], line, read)

    def test_underlined_ordinal_and_symbol_are_not_struck(self):
        for text, line in (("Nº", (5, 5, 10, 5.3)), ("3º,", (5, 5, 10, 5.3)), ("\uf02d", (0, 5, 10, 5.3))):
            with self.subTest(text):
                self.assertFalse(any(struck_characters([word(0, 10, text)], [line])[1]))
        self.assertEqual(struck_characters([word(0, 10, "2º")], [(0, 5, 5, 5.3), (5, 5, 10, 5.3)])[1], [True, True])
        for text in ("Nº", "\uf02d"):
            self.assertTrue(all(struck_characters([word(0, 10, text)], [(-20, 5, 40, 5.3)])[1]))

    def test_strikes_are_not_table_borders(self):
        strike, border = (0, 5, 30, 5.3), (0, 20, 200, 20.3)
        self.assertEqual(without_strikes([strike, border], [word(0, 30, "abc")]), [border])


class MarkTests(unittest.TestCase):
    def mark(self, markup, struck, **options):
        """Mark ``struck``, a string with x under each struck character of the visible text."""
        text = "".join(markup.replace("**", "").replace("\\", "").removeprefix("## ").split())
        return mark_struck(markup, text, [flag == "x" for flag in struck], **options)

    def test_whole_and_partial_runs(self):
        self.assertEqual(self.mark("um dois tres", "..xxxx...."), "um ~~dois~~ tres")
        self.assertEqual(self.mark("um dois tres", "..xxxxxxxx"), "um ~~dois tres~~")
        self.assertEqual(self.mark("um dois", "......"), "um dois")

    def test_bold_stays_whole_inside_the_strike(self):
        self.assertEqual(self.mark("**Art. 1º** Fica", "xxxxxxxxxx"), "~~**Art. 1º** Fica~~")
        self.assertEqual(self.mark("**Art. 1º** Fica", "......xxxx"), "**Art. 1º** ~~Fica~~")

    def test_heading_mark_stays_outside(self):
        self.assertEqual(self.mark("## Anexo", "xxxxx"), "## ~~Anexo~~")

    def test_escaped_character_counts_once(self):
        self.assertEqual(self.mark("a \\* b", ".x."), "a ~~\\*~~ b")

    def test_paragraphs_are_struck_separately(self):
        self.assertEqual(self.mark("um\n\ndois", "xxxxxx"), "~~um~~\n\n~~dois~~")

    def test_strike_glued_to_a_letter_uses_a_tag(self):
        self.assertEqual(self.mark("fim; e", "...x."), "fim<del>;</del> e")

    def test_text_that_does_not_match_is_refused(self):
        for text in ("um", "umdoisx", "umdxis"):
            with self.subTest(text), self.assertRaises(UnclearStrike):
                mark_struck("um dois", text, [True] * len(text))

    def test_cell_with_entity_and_line_break(self):
        frame = [(0, y, 200, y + 0.5) for y in (0, 40)] + [(x, 0, x + 0.5, 40) for x in (0, 100, 200)]
        table = find_tables(1, frame)[0]
        strikes = [("a*b", [False, True, True]), ("c", [False])]
        self.assertEqual(render_table(table, ["a *\nb", "c"], strikes),
                         "<table>\n<tr><td>a <del>&#42;</del><br><del>b</del></td><td>c</td></tr>\n</table>")


if __name__ == "__main__":
    unittest.main()
