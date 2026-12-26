"""Questions, manuals and guides come from a reviewed list and are identified by the title they print."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from cvm_archive.cli import verify_tree
from cvm_archive.convert.faq import convert_faq
from cvm_archive.gates.faq import check_faq
from cvm_archive.gates.metadata import confirmed_id
from cvm_archive.publish.markdown import check_identity
from cvm_archive.sources.orientations import ORIENTATIONS
from tests.integration.test_families import PDF_FIXTURES, Client, collect, report


FAQ, FUND = (url for url, _, _ in ORIENTATIONS["perguntas-e-respostas"][:2])


def faq(seconds="0.03", answer="Leia a <a href=\"/legislacao/index.html\">legislação</a>."):
    return (f'<article class="contentTextoGeral"><h2>??? Titulo ???</h2><section class="form"><form>Buscar</form><span>2 resultados encontrados ({seconds} segundos)</span>'
            '<section><article><p>Atendimento CVM</p><div><p class="pergunta"><span class="link">O que faz a CVM?</span></p>'
            '<div class="contentDicas"><p><p>- Fiscaliza;</p><p>- Orienta &amp; educa.</p></p></div></div></article>'
            f'<article><p>Atendimento CVM</p><div><p class="pergunta"><span>Onde ler as normas?</span></p><div class="contentDicas"><p>{answer}</p></div></div></article>'
            "</section></section></article>")


def files(client, html):
    client.replies.update({FAQ: html.encode(), FUND: (PDF_FIXTURES / "Fundo157-FAQ.pdf").read_bytes()})


class OrientationTests(unittest.TestCase):
    def test_questions_are_published_and_gov_br_waits_without_a_request(self):
        with TemporaryDirectory() as temporary:
            root, client = Path(temporary), Client()
            files(client, faq())
            self.assertEqual(collect(root, client, "perguntas-e-respostas")[0], 0)
            records = {record["fonte_cvm"]: record for record in report(root, "perguntas-e-respostas")["documentos"]}
            self.assertEqual((records[FAQ]["id"], records[FAQ]["estado"]), ("cvm-perguntas-e-respostas-atendimento-cvm", "publicado"))
            self.assertEqual((records[FUND]["id"], records[FUND]["estado"]), ("cvm-perguntas-e-respostas-fundo-157-perguntas-frequentes", "publicado"))
            others = [record for url, record in records.items() if url not in (FAQ, FUND)]
            self.assertEqual({(record["estado"], record["motivo"]) for record in others}, {("pendente", "fonte-gov-br-revisao-manual")})
            self.assertFalse([url for url in client.calls if "gov.br/cvm/pt-br" in url])
            text = (root / records[FAQ]["arquivos"][0]).read_text(encoding="utf-8")
            self.assertTrue(text.endswith("# Atendimento CVM\n\n## O que faz a CVM?\n\n\\- Fiscaliza;\n\n\\- Orienta & educa.\n\n## Onde ler as normas?\n\n"
                                          "Leia a [legislação](<https://conteudo.cvm.gov.br/legislacao/index.html>).\n"))
            self.assertEqual(verify_tree(root, "perguntas-e-respostas", cache_dir=root / "cache")["violacoes"], [])

    def test_only_a_change_in_the_answers_changes_the_files(self):
        with TemporaryDirectory() as temporary:
            root, client = Path(temporary), Client()
            def tree():
                return {path: path.read_bytes() for folder in ("reguladores", "cobertura") for path in (root / folder).rglob("*") if path.is_file()}
            files(client, faq())
            collect(root, client, "perguntas-e-respostas")
            before = tree()
            files(client, faq(seconds="0.71"))
            self.assertEqual(collect(root, client, "perguntas-e-respostas")[0], 0)
            self.assertEqual(tree(), before)
            files(client, faq(answer="No portal."))
            self.assertEqual(collect(root, client, "perguntas-e-respostas")[0], 0)
            self.assertNotEqual(tree(), before)

    def test_gate_refuses_a_changed_answer_link_or_question(self):
        html = faq()
        good = convert_faq(html, FAQ).markdown
        self.assertEqual(check_faq(html, good, FAQ), ())
        for before, after, failure in (("Orienta", "Multa", "faq-text"), ("legislacao/index", "outra/index", "faq-links"),
                                       ("## Onde", "Onde", "faq-questions"), ("\n\n\\- Fiscaliza;", "", "faq-text")):
            with self.subTest(after):
                self.assertIn(before, good)
                self.assertIn(failure, check_faq(html, good.replace(before, after), FAQ))
        self.assertEqual(convert_faq(faq(answer="<table><tr><td>1</td></tr></table>"), FAQ).pending_reason, "revisao-manual-perguntas")
        self.assertEqual(convert_faq("<section>Nada</section>", FAQ).pending_reason, "perguntas-nao-encontradas")

    def test_identity_is_the_printed_title(self):
        self.assertEqual(confirmed_id("Manual", None, None, None, "Manual de Envio"), "cvm-manual-de-envio")
        with self.assertRaises(ValueError):
            confirmed_id("Guia", "1", None, None, "Guia de Envio")
        fields = {"tipo": "Guia", "classe": "orientação", "titulo": "Guia Para atualização cadastral"}
        self.assertEqual(check_identity("Guia\n\nPara atualização\n\ncadastral de todos", fields), ())
        self.assertEqual(check_identity("Outro texto\n\nGuia para atualização cadastral", fields), ("artifact-identity",))


if __name__ == "__main__":
    unittest.main()
