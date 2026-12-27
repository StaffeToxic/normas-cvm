"""Reproduce independently observed losses before publication is allowed."""

from html.parser import HTMLParser
import unittest

from cvm_archive.convert.html import convert_html
from cvm_archive.gates.fidelity import check_fidelity, check_html_structure
from cvm_archive.normalize.text import heading_level

URL = "https://conteudo.cvm.gov.br/legislacao/resolucoes/anexos/999/resol999.htm"
OPEN = "<html><body><div><p>RESOLUÇÃO CVM Nº 999, DE 2026</p><p>Art. 1º Regra.</p>"
CLOSE = "</div></body></html>"


class Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


class PreservationRegressions(unittest.TestCase):
    def test_sibling_annex_is_not_silently_left_out(self):
        html = OPEN + "</div><section><h2>ANEXO A</h2><p>Texto obrigatório.</p></section></body></html>"
        result = convert_html(html, URL)
        self.assertIsNotNone(result.pending_reason)
        self.assertEqual(result.markdown, "")

    def test_unknown_image_is_not_assumed_decorative(self):
        for alt in ["", ' alt="Fórmula"']:
            with self.subTest(alt=alt):
                result = convert_html(OPEN + '<img src="formula.png"' + alt + '>' + CLOSE, URL)
                self.assertIsNotNone(result.pending_reason)
                self.assertEqual(result.markdown, "")

    def test_unsafe_links_cannot_be_published(self):
        for href in ["javascript:alert(1)", "data:text/html,x", "file:///tmp/item"]:
            with self.subTest(href=href):
                result = convert_html(OPEN + f'<p><a href="{href}">Referência</a></p>' + CLOSE, URL)
                self.assertIsNotNone(result.pending_reason)
                self.assertEqual(result.markdown, "")

    def test_literal_angle_brackets_in_html_cells_remain_visible(self):
        result = convert_html(OPEN + '<table><tr><td>&lt;limite&gt; &amp; R$</td><td></td></tr></table>' + CLOSE, URL)
        self.assertIsNone(result.pending_reason)
        plain = Plain()
        plain.feed(result.markdown)
        self.assertIn("<limite> & R$", "".join(plain.parts))
        self.assertIn("&lt;limite&gt;", result.markdown)

    def test_markdown_cells_keep_strike_and_links(self):
        html = '<table><tr><th>Item</th><th>Valor</th></tr><tr><td><del>Revogado</del></td><td><a href="#nota">1</a></td></tr></table>'
        result = convert_html(OPEN + html + CLOSE, URL)
        self.assertIsNone(result.pending_reason)
        self.assertIn("~~Revogado~~", result.markdown)
        self.assertIn(f"[1]({URL}#nota)", result.markdown)

    def test_overlapping_spans_are_pending(self):
        html = '<table><tr><td rowspan="2">A</td><td>B</td><td rowspan="2">C</td></tr><tr><td colspan="2">D</td></tr></table>'
        result = convert_html(OPEN + html + CLOSE, URL)
        self.assertIsNotNone(result.pending_reason)
        self.assertEqual(result.markdown, "")

    def test_cell_paragraph_boundaries_are_preserved(self):
        result = convert_html(OPEN + '<table><tr><td><p>Primeira.</p><p>Segunda.</p></td></tr></table>' + CLOSE, URL)
        self.assertIsNone(result.pending_reason)
        self.assertIn("Primeira.\nSegunda.", result.source_text)
        self.assertIn("Primeira.<br>Segunda.", result.markdown)

    def test_unknown_table_content_is_pending(self):
        html = '<table><tr><td>A</td></tr><div><p>Nota normativa obrigatória.</p></div></table>'
        result = convert_html(OPEN + html + CLOSE, URL)
        self.assertIsNotNone(result.pending_reason)
        self.assertEqual(result.markdown, "")

    def test_unknown_table_wrapper_cannot_hide_an_image(self):
        html = '<table><tr><td>A</td></tr><div><img src="formula.png"></div></table>'
        result = convert_html(OPEN + html + CLOSE, URL)
        self.assertIsNotNone(result.pending_reason)

    def test_inline_css_strike_is_preserved(self):
        result = convert_html(OPEN + '<p><span style="text-decoration: line-through">Revogado</span></p>' + CLOSE, URL)
        self.assertIn("~~Revogado~~", result.markdown)

    def test_link_parentheses_cannot_break_markdown_destination(self):
        result = convert_html(OPEN + '<p><a href="https://a.test/item(x)">Texto</a></p>' + CLOSE, URL)
        self.assertIn("[Texto](https://a.test/item%28x%29)", result.markdown)

    def test_header_spelling_is_preserved_without_assuming_accents(self):
        self.assertEqual(heading_level("CAPITULO I"), 3)
        self.assertEqual(heading_level("SECAO I"), 4)
        result = convert_html(OPEN + '<p>CAPITULO I</p>' + CLOSE, URL)
        self.assertIn("### CAPITULO I", result.markdown)

    def test_unresolved_css_strike_is_pending(self):
        html = OPEN.replace('<body>', '<head><style>.old {text-decoration:line-through}</style></head><body>')
        result = convert_html(html + '<p class="old">Revogado</p>' + CLOSE, URL)
        self.assertIsNotNone(result.pending_reason)
        self.assertEqual(result.markdown, "")

    def test_hidden_content_cannot_be_published_as_visible(self):
        result = convert_html(OPEN + '<p hidden>Texto de outra versão.</p>' + CLOSE, URL)
        self.assertIsNotNone(result.pending_reason)
        self.assertEqual(result.markdown, "")


class RecentActs(unittest.TestCase):
    """Patterns of the acts of 2024 to 2026, which the CVM publishes as Word pages."""

    def accepted(self, body, head=""):
        html = f"<html><head>{head}</head><body>{body}</body></html>"
        result = convert_html(html, URL)
        self.assertIsNone(result.pending_reason)
        self.assertEqual((*check_fidelity(result.source_text, result.markdown), *check_html_structure(html, result.markdown, URL)), ())
        return result.markdown

    def test_act_without_articles_has_its_items(self):
        title, end = "<p><b>DELIBERAÇÃO CVM nº 1, de 2 de julho de 2024</b></p>", "<p>I – alertar o mercado;</p><p>II - determinar.</p>"
        for decision in ("<p><b>DELIBEROU:</b></p>", "<p>O PRESIDENTE torna público que o Colegiado DELIBEROU:</p>"):
            with self.subTest(decision=decision):
                self.assertIn("I – alertar o mercado;", self.accepted(f"<div>{title}{decision}{end}</div>"))
        for decision in ("", "<p>DELIBEROU:</p><p>RESOLVE:</p>"):
            with self.subTest(decision=decision):
                self.assertIsNotNone(convert_html(f"<body><div>{title}{decision}{end}</div></body>", URL).pending_reason)

    def test_space_alone_in_an_inline_element(self):
        title = "RESOLUÇÃO<span> </span>CVM<span> </span>Nº<span> </span>1,<span> </span>DE<span> </span>2026"
        self.assertIn("RESOLUÇÃO CVM Nº 1, DE 2026", self.accepted(f"<div><h2>{title}</h2><p>Art. 1º Regra.</p></div>"))

    def test_asterisks_of_a_hidden_number(self):
        markdown = self.accepted(OPEN[12:] + "<p>CPF: ***.493.808-**, e outro</p><table><tr><td><b>* Nota</b></td><td>a * b</td></tr></table></div>")
        self.assertIn(r"CPF: \*\*\*.493.808-\*\*, e outro", markdown)
        self.assertIn("<strong>* Nota</strong>", markdown)

    def test_style_sheet_counts_only_when_an_element_uses_it(self):
        head = "<style><!-- span.msoDel {text-decoration:line-through;} p.x {text-line-through:none;} --></style>"
        body = OPEN[12:] + "<p class=msoDel>Texto</p></div>"
        self.accepted(OPEN[12:] + "</div>", head)
        self.assertIsNotNone(convert_html(f"<head>{head.replace('span', 'p')}</head>" + body, URL).pending_reason)
        for rule in ("p {display:none}", r"p.a\00E1 {display:none}", ".msoDel, .outra {visibility:hidden}"):
            with self.subTest(rule=rule):
                self.assertIsNotNone(convert_html(f"<head><style>{rule}</style></head>" + body, URL).pending_reason)

    def test_sections_and_notes_beside_the_body(self):
        body = '<div class=WordSection1><p>RESOLUÇÃO CVM Nº 1, DE 2026</p><p>Art. 1º Regra.<a href="#_ftn1">[1]</a></p></div>'
        notes = '<div><hr><div id=ftn1><p><a href="#_ftnref1">[1]</a> Texto da nota.</p></div></div>'
        markdown = self.accepted(body + "<div class=WordSection2><p>Apêndice A</p></div>" + notes)
        self.assertIn(rf"[\[1\]]({URL}#_ftn1)", markdown)
        self.assertIn("Texto da nota.", markdown)
        self.assertEqual(convert_html(f"<body>{body}<div class=menu><p>Outro texto</p></div>{notes}</body>", URL).pending_reason,
                         "conteudo-fora-do-corpo-selecionado")

    def test_line_break_before_an_item(self):
        markdown = self.accepted(OPEN[12:] + "<p>VIII – manter;<br>IX – REVOGADO;<br>e mais</p></div>")
        self.assertIn("VIII – manter;\n\nIX – REVOGADO; e mais", markdown)

    def test_cell_that_opens_with_a_paragraph(self):
        self.accepted(OPEN[12:] + "<table><tr><td> <p>Participante</p></td><td> <p>I – R$ 500,00;</p><p>II – R$ 200,00.</p></td></tr></table></div>")

    def test_header_image_and_annex_title(self):
        annex = "Anexo A à Resolução CVM nº 206, de 4 de julho de 2024"
        for title in (annex, annex + ", COM A ALTERAÇÃO INTRODUZIDA PELA RESOLUÇÃO CVM Nº 230/25"):
            with self.subTest(title=title):
                markdown = self.accepted(f'<div><p><img src="Anexos_HTML/cabecalho.png"></p>{OPEN[17:]}<p>{title}</p></div>')
                self.assertIn(f"## {title}", markdown)

    def test_strike_split_by_the_font_is_one_strike(self):
        html = OPEN + "<p><s><b>Art. 5</b>º O</s> texto</p>" + CLOSE
        good = convert_html(html, URL).markdown
        self.assertEqual(check_html_structure(html, good, URL), ())
        for bad in (good.replace("~~º O~~", "º O"), good.replace(" texto", " ~~texto~~")):
            self.assertNotEqual(bad, good)
            self.assertIn("strike-text", check_html_structure(html, bad, URL))


if __name__ == "__main__":
    unittest.main()
