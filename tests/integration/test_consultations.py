"""Public consultations are drafts: the call, its phase and the act that resulted, never the comments."""

import json
import unittest
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from cvm_archive.cli import verify_tree
from cvm_archive.gates.metadata import confirmed_id
from cvm_archive.models import CatalogEntry
from cvm_archive.publish.markdown import check_identity
from cvm_archive.sources.catalog import catalog_url, parse_catalog
from cvm_archive.sources.consultations import consultation_identity, parse_consultation_page
from tests.integration.test_families import PDF_FIXTURES, Client, collect, report


SITE = "https://conteudo.cvm.gov.br"
PAGE = SITE + "/audiencias_publicas/ap_sdm/2024/sdm0424.html"
FILES = SITE + "/export/sites/cvm/audiencias_publicas/ap_sdm/anexos/2024/"
ACT = SITE + "/export/sites/cvm/legislacao/resolucoes/anexos/200/resol235.pdf"


def link(url, label):
    # The page repeats each link in an icon whose title is the same.
    return f'<tr><td><a class="download" href="{url}" title="{label}" download><span></span></a></td><td><a href="{url}" title="{label}">{label}</a></td></tr>'


def page(phase="Norma publicada", more="", title="Consulta Pública SDM 04/2024"):
    return (f'<article class="contentTextoGeral"><h2>{title}</h2><section class="contentArticle">'
            f'<p><b>Edital</b></p><div><table>{link(FILES + "edital.pdf", "Edital da Consulta Pública SDM 04/2024")}{more}</table></div>'
            "<p><b>Tema</b></p><p>Procedimentos de atuação sancionadora.</p><p> </p>"
            "<p><b>Prazo para Manifestação</b></p><p>Fri Feb 28 10:20:00 BRT 2025</p>"
            f"<p><b>Fase</b></p><p>{phase}</p>"
            f'<p><b>Manifestações recebidas</b></p><table>{link(FILES + "sdm0424_FULANO.pdf", "Fulano de Tal")}</table>'
            f'<p><b>Relatório</b></p><table>{link(FILES + "relatorio.pdf", "Relatório da Consulta Pública SDM 04/2024")}</table>'
            f'<p><b>Norma editada</b></p><table>{link(ACT, "Resolução CVM 235")}</table>'
            '<a href="javaScript:window.print()"></a></section></article>')


def prepare(root, client, html):
    client.replies.update({PAGE: html.encode(), FILES + "edital.pdf": (PDF_FIXTURES / "consulta-sdm-0424.pdf").read_bytes(),
                           FILES + "relatorio.pdf": b"%PDF report that names Fulano de Tal"})
    path = root / "catalogo/audiencias-publicas.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = CatalogEntry(PAGE, "Consulta Pública SDM 04/2024", "audiencias-publicas", None, None)
    path.write_text(json.dumps({"schema_versao": "1.0", "gerado_em": "2026-10-29T12:00:00Z", "metodo": "enumeracao",
                                "contador_divulgado": 1, "total": 1, "registros": [asdict(entry)]}), encoding="utf-8")


class ConsultationTests(unittest.TestCase):
    def test_official_call_is_a_draft_linked_to_the_act_without_any_comment(self):
        with TemporaryDirectory() as temporary:
            root, client = Path(temporary), Client()
            prepare(root, client, page())
            self.assertEqual(collect(root, client, "audiencias-publicas")[0], 0)
            record = report(root, "audiencias-publicas")["documentos"][0]
            self.assertEqual((record["id"], record["estado"], record["motivo"]), ("cvm-consulta-publica-sdm-4-2024", "publicado", None))
            self.assertEqual(record["arquivos"], ["reguladores/cvm/audiencias-publicas/2024/cvm-consulta-publica-sdm-4-2024.md"])
            text = (root / record["arquivos"][0]).read_text(encoding="utf-8")
            for expected in ('classe: "minuta"', 'fase: "norma publicada"', f'"titulo": "Resolução CVM 235", "url": "{ACT}"', "relatorio.pdf",
                             f'manifestacoes_url: "{PAGE}"', 'data: null'):
                self.assertIn(expected, text)
            self.assertEqual(text.count("RESOLUÇÃO CVM Nº [●], DE [●] DE [●] DE 2025"), 1)
            self.assertIn("\n\nRESOLUÇÃO CVM Nº [●], DE [●] DE [●] DE 2025\n\n", text)
            self.assertEqual(verify_tree(root, "audiencias-publicas")["violacoes"], [])
            # The trap: the file and the name of a participant are neither requested nor kept anywhere.
            self.assertNotIn(FILES + "sdm0424_FULANO.pdf", client.calls)
            kept = "".join(path.read_text(encoding="utf-8") for path in root.rglob("*") if path.suffix in (".md", ".json") and "cache" not in path.parts)
            self.assertNotIn("Fulano", kept)
            self.assertNotIn("FULANO", kept)

    def test_a_new_phase_updates_the_draft(self):
        with TemporaryDirectory() as temporary:
            root, client = Path(temporary), Client()
            for phase, expected in (("Em análise", "em análise"), ("Encerrada sem edição de norma", "encerrada sem norma")):
                prepare(root, client, page(phase))
                self.assertEqual(collect(root, client, "audiencias-publicas")[0], 0)
                name = report(root, "audiencias-publicas")["documentos"][0]["arquivos"][0]
                self.assertIn(f'fase: "{expected}"', (root / name).read_text(encoding="utf-8"))

    def test_unknown_phase_and_missing_annex_stay_pending(self):
        for html, reason in ((page("Suspensa"), "consultation-phase"),
                             (page(more=link(FILES + "outro.pdf", "Edital da Consulta Pública SDM 04/2024 retificado")), "integra-ambigua")):
            with self.subTest(reason), TemporaryDirectory() as temporary:
                root, client = Path(temporary), Client()
                prepare(root, client, html)
                self.assertEqual(collect(root, client, "audiencias-publicas")[0], 0)
                record = report(root, "audiencias-publicas")["documentos"][0]
                self.assertEqual((record["estado"], record["arquivos"]), ("pendente", []))
                self.assertIn(reason, record["motivo"])

    def test_other_files_of_the_call_are_annexes(self):
        found = parse_consultation_page(page(more=link(FILES + "anexo.pdf", "Anexo Normativo I")), PAGE)
        self.assertEqual([item["url"] for item in found["artifacts"]], [FILES + "edital.pdf"])
        self.assertEqual([item["label"] for item in found["annexes"]], ["Anexo Normativo I", "Relatório da Consulta Pública SDM 04/2024"])

    def test_identity(self):
        for title, expected in (("Consulta Pública SDM 04/2024", ("consulta-publica", "SDM", "4", "2024")),
                                ("Audiência Pública SNC 01/09", ("audiencia-publica", "SNC", "1", "2009")),
                                ("Audiência Pública sobre fundos", (None, None, None, None))):
            with self.subTest(title):
                self.assertEqual(consultation_identity(title), expected)
        self.assertEqual(confirmed_id("Audiência Pública", "1", None, "SNC", "Audiência Pública SNC 01/09"), "cvm-audiencia-publica-snc-1-2009")
        for number, unit, title in ((None, "SNC", "Audiência Pública SNC 01/09"), ("1", None, "Audiência Pública 01/09"), ("1", "SNC", "Audiência Pública")):
            with self.subTest(title), self.assertRaises(ValueError):
                confirmed_id("Audiência Pública", number, None, unit, title)
        fields = {"classe": "minuta", "tipo": "Consulta Pública", "unidade": "SDM", "numero": "4", "id": "cvm-consulta-publica-sdm-4-2024"}
        self.assertEqual(check_identity("EDITAL DE CONSULTA PÚBLICA SDM Nº 04/24\n\nPrazo", fields), ())
        for line in ("EDITAL DE CONSULTA PÚBLICA SDM Nº 05/24", "EDITAL DE CONSULTA PÚBLICA SNC Nº 04/24", "EDITAL DE CONSULTA PÚBLICA SDM Nº 04/23",
                     "EDITAL DE AUDIÊNCIA PÚBLICA SDM Nº 04/24"):
            with self.subTest(line):
                self.assertEqual(check_identity(line, fields), ("artifact-identity",))
        # The calls up to 2010 do not name the unit. The address of the file must.
        line = "EDITAL DE CONSULTA PÚBLICA Nº 04/2024"
        for folder, expected in (("ap_sdm", ()), ("ap_snc", ("artifact-identity",))):
            with self.subTest(folder):
                fonte = f"https://conteudo.cvm.gov.br/export/sites/cvm/audiencias_publicas/{folder}/anexos/2024/edital.pdf"
                self.assertEqual(check_identity(line, {**fields, "fonte": fonte}), expected)
                self.assertEqual(check_identity(line.replace("PÚBLICA", "PÚBLICA SNC"), {**fields, "fonte": fonte}), ("artifact-identity",))
        self.assertEqual(check_identity(line, fields), ("artifact-identity",))


class ConsultationCatalogTests(unittest.TestCase):
    def test_search_covers_every_phase(self):
        url = catalog_url("audiencias-publicas", 2)
        self.assertIn("searchPage=2&", url)
        for phase in ("Aberta+para", "Em+an", "Norma+publicada", "Encerrada+sem"):
            self.assertIn(phase, url)

    def test_result_table(self):
        html = ("<p>2 resultados encontrados</p><table>"
                '<tr><td><a href="/audiencias_publicas/ap_snc/2026/edsnc0526.html" title="x" class="link" >Consulta Pública SNC 05/26</a></td><td>Tema</td></tr>'
                '<tr><td><a href="/audiencias_publicas/ap_sdm/2005/sdm0105.html" class="link">Audiência Pública SDM 01/05</a></td></tr></table>'
                '<a href="/audiencias_publicas/index.html">Voltar</a>')
        entries, declared = parse_catalog(html, SITE + "/system/x.jsp", "audiencias-publicas")
        self.assertEqual((declared, [entry.title for entry in entries]), (2, ["Consulta Pública SNC 05/26", "Audiência Pública SDM 01/05"]))
        self.assertEqual(entries[0].url, SITE + "/audiencias_publicas/ap_snc/2026/edsnc0526.html")


if __name__ == "__main__":
    unittest.main()
