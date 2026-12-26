"""Questions, manuals and guides of the CVM, which no official search lists.

Each address and title was checked by hand on the portal. A file without a
title of its own has no identity, and what is on gov.br waits for a review:
its pages load the text by script or show the file inside another page.
"""

from __future__ import annotations

from cvm_archive.models import CatalogEntry

__all__ = ["ORIENTATIONS", "orientation_entries", "orientation_page"]

_REGULATED = "https://conteudo.cvm.gov.br/export/sites/cvm/menu/regulados/"
_GOV = "https://www.gov.br/cvm/pt-br/"
_AUDITORS = _GOV + "assuntos/regulados/consultas-por-participante/auditores-independentes/"

#: category -> (address, title, type or ``None`` when the file names itself in no way)
ORIENTATIONS = {
    "perguntas-e-respostas": (
        ("https://conteudo.cvm.gov.br/perguntas_frequentes/atendimento/q01.html", "Atendimento CVM", "perguntas-e-respostas"),
        ("https://conteudo.cvm.gov.br/export/sites/cvm/menu/investidor/fundo157/Fundo157-FAQ.pdf",
         "FUNDO 157 – PERGUNTAS FREQUENTES", "perguntas-e-respostas"),
        (_GOV + "acesso-a-informacao-cvm/perguntas-frequentes-da-cvm", "Perguntas Frequentes da CVM", None),
        (_GOV + "assuntos/regulados/taxa-de-fiscalizacao/perguntas-frequentes", "Perguntas Frequentes: Taxa de Fiscalização", None),
    ),
    "manuais": (
        (_REGULATED + "companhias/Manual-Sistema-de-Envio-de-Informacoes-Periodicas-e-Eventuais.pdf",
         "Manual de Envio de Informações Periódicas e Eventuais", "manual"),
        (_REGULATED + "administradores/guia-acvm-credenciamento.pdf",
         "GUIA PARA CREDENCIAMENTO DE ADMINISTRADOR DE CARTEIRA (PESSOA JURÍDICA)", "guia"),
        (_REGULATED + "administradores/Guia_administradores_de_carteira__Envio_do_Formulario_de_Referencia.pdf",
         "Guia (administradores de carteira) – Envio do Formulário de Referência", "guia"),
        (_REGULATED + "consultores/Guia_2consultor__Envio_do_Formulario_de_Referencia.pdf",
         "Guia (consultor) – Envio do Formulário de Referência", "guia"),
        (_REGULATED + "administradores/Guia__Envio_da_Declaracao_Eletronica_de_Conformidade.pdf",
         "Guia – Envio da Declaração Eletrônica de Conformidade", "guia"),
        (_REGULATED + "consultores/Guia__Envio_da_Declaracao_Eletronica_de_Conformidade.pdf",
         "Guia – Envio da Declaração Eletrônica de Conformidade", "guia"),
        (_REGULATED + "corretoras/guiacvmatualizacaocadastralintermediarios.pdf",
         "Guia Para atualização cadastral de intermediários na CVM, na forma da Instrução CVM 510", "guia"),
        (_REGULATED + "administradores/guia-administradores-de-carteira-envio-informe-cadastral-cvmweb.pdf",
         "Guia sem título: envio do informe cadastral no CVMWeb", None),
        (_REGULATED + "administradores/guia-adminsitradores-de-carteira-envio-fr-cvmweb.pdf",
         "Guia sem título: envio do formulário de referência no CVMWeb", None),
        (_AUDITORS + "copy_of_ManualInfoAudiSolicitanteNovoRegistrov2.pdf", "Manual InfoAudi (Solicitante Novo Registro)", None),
        (_AUDITORS + "copy_of_ManualInfoAudiAuditorRegistradov2.pdf", "Manual InfoAudi (Auditor Registrado)", None),
        (_AUDITORS + "resumo-comentado-das-normas-de-registro-e-atuacao-dos-auditores-independentes",
         "Resumo comentado das normas de registro e atuação dos auditores independentes", None),
    ),
}


def orientation_entries(category: str) -> list[CatalogEntry]:
    return [CatalogEntry(url=url, title=title, category=category, number=None, date=None) for url, title, _ in ORIENTATIONS[category]]


def orientation_page(entry: CatalogEntry, final_url: str) -> dict[str, object]:
    """Describe a file that has no page of its own in the same fields as the page of an act."""
    kind = next(kind for url, _, kind in ORIENTATIONS[entry.category] if url == entry.url)
    source_format = "pdf" if final_url.lower().endswith(".pdf") else "html"
    return {
        "title": entry.title, "type": kind, "number": None, "unit": None, "date": None, "revoked": None, "revocation_evidence": None,
        "artifacts": [{"url": final_url, "format": source_format, "version": "publicação original", "label": entry.title}],
        "relations": {"altered_by": [], "revoked_by": []},
        "document_metadata": {"ementa": None, "publication": None, "data_publication": None, "edition": None},
    }
