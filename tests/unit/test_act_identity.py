"""Real titles that were refused, each one beside another act that must still be refused."""

import unittest

from cvm_archive.normalize.text import reconstruct_pdf_paragraphs
from cvm_archive.publish.markdown import check_identity
from cvm_archive.sources.consultations import parse_consultation_page
from cvm_archive.sources.document import letter_identity

PAGE = "https://conteudo.cvm.gov.br/audiencias_publicas/ap_snc/2020/snc0520.html"
CALL = {"tipo": "Audiência Pública", "classe": "minuta", "id": "cvm-audiencia-publica-snc-5-2020", "numero": "5", "unidade": "SNC",
        "data": None, "fonte": "https://conteudo.cvm.gov.br/export/sites/cvm/audiencias_publicas/ap_snc/anexos/2020/edSNC052020.pdf"}
JOINT = {"tipo": "Decisão Conjunta", "titulo": "Decisão Conjunta BACEN/CVM 12/02", "numero": "12", "unidade": "BACEN", "data": "2002-08-07"}


def page(phase, act="Resolução CVM 18/2021"):
    return (f'<article class="contentTextoGeral"><h2>Audiência Pública SNC 05/20</h2><p><b>Fase</b></p><p>{phase}</p>'
            f'<p><b>Norma proposta</b></p><table><tr><td><a href="/resol018.pdf">{act}</a></td></tr></table></article>')


class ActIdentityTests(unittest.TestCase):
    def test_the_proposed_act_is_not_part_of_the_phase(self):
        parsed = parse_consultation_page(page("Norma publicada"), PAGE)
        self.assertEqual(parsed["phase"], "norma publicada")
        self.assertEqual(parsed["resulted_in"], [{"title": "Resolução CVM 18/2021", "url": "https://conteudo.cvm.gov.br/resol018.pdf",
                                                  "context": "Norma proposta: Resolução CVM 18/2021"}])

    def test_a_proposal_still_open_resulted_in_nothing(self):
        parsed = parse_consultation_page(page("Em análise", "Minuta"), PAGE)
        self.assertEqual((parsed["phase"], parsed["resulted_in"]), ("em análise", []))

    def test_a_call_without_the_number_sign(self):
        self.assertEqual(check_identity("Edital de Audiência Pública 05/2020\n", CALL), ())
        self.assertEqual(check_identity("Edital de Audiência Pública SNC 05/2020\n", CALL), ())
        for other in ("Edital de Audiência Pública 06/2020", "Edital de Audiência Pública 05/2019", "Edital de Audiência Pública SDM 05/2020"):
            self.assertEqual(check_identity(other, CALL), ("artifact-identity",))

    def test_a_joint_act_written_without_accents(self):
        self.assertEqual(check_identity("DECISAO-CONJUNTA Nº 12\n", JOINT), ())
        self.assertEqual(check_identity("DECISAO-CONJUNTA 12\n", JOINT), ())
        for other in ("DECISAO-CONJUNTA Nº 13", "RESOLUCAO-CONJUNTA Nº 12"):
            self.assertEqual(check_identity(other, JOINT), ("artifact-identity",))

    def test_a_yearly_letter_with_hyphens(self):
        self.assertEqual(letter_identity("Ofício-Circular/ANUAL-2026-CVM/SRE"), ("SRE", None, "2026"))
        self.assertEqual(letter_identity("Ofício-Circular/SEMESTRAL-2026-CVM/SRE"), (None, None, None))

    def test_the_index_below_the_title_of_a_letter(self):
        lines = ["OFÍCIO-CIRCULAR/CVM/SIN/Nº 5/2014", "ÍNDICE"]
        self.assertEqual(reconstruct_pdf_paragraphs(["\n".join(lines)]), lines)


if __name__ == "__main__":
    unittest.main()
