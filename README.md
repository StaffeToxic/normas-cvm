# normas-cvm

[![Tests](https://github.com/StaffeToxic/normas-cvm/actions/workflows/test.yml/badge.svg)](https://github.com/StaffeToxic/normas-cvm/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**As normas da Comissão de Valores Mobiliários (CVM) em Markdown versionado.**

Resoluções, instruções, deliberações, pareceres de orientação, ofícios circulares, notas explicativas, atos conjuntos, portarias normativas e consultas públicas da CVM, um arquivo `.md` por documento, com metadados em YAML, texto original e texto consolidado separados, e histórico de alterações rastreável pelo Git.

> **Status: carga inicial feita, em revisão.** As onze famílias do catálogo da CVM foram visitadas: 2.088 atos publicados em 2.265 arquivos Markdown. Os textos estão na branch [`data/coleta`](https://github.com/StaffeToxic/normas-cvm/tree/data/coleta) e entram na `main` depois da comparação de amostras com o texto oficial. O coletor tem 479 testes automatizados.

---

## Por que este repositório existe

O Diário Oficial da União traz cada ato **como foi publicado**. Para saber **qual regra vale hoje**, é preciso o que só o portal da CVM oferece:

| Informação | Onde está |
|---|---|
| Texto **consolidado**, com as alterações posteriores incorporadas | páginas de cada norma no portal da CVM |
| **Instruções CVM** anteriores a 2021, muitas ainda citadas | `conteudo.cvm.gov.br/legislacao/instrucoes/` |
| **Pareceres de Orientação** e **Ofícios Circulares** | catálogo de legislação da CVM |
| Relações **"altera" / "revoga"** entre normas | bloco de alterações de cada página |
| **Anexos** normativos e suplementos | links de download de cada norma |

Este repositório reúne essas informações a partir da fonte oficial da CVM, em um formato legível por pessoas e por máquinas.

## Cobertura

Situação da coleta em 27/12/2026, na branch `data/coleta`:

| Família | Catálogo CVM | Publicados | Pendentes | Fora do escopo | Publicados no escopo |
|---|---:|---:|---:|---:|---:|
| **Resoluções** | 254 | 162 | 92 | 0 | 64% |
| **Instruções** | 627 | 521 | 106 | 0 | 83% |
| **Deliberações** | 910 | 789 | 121 | 0 | 87% |
| **Pareceres de Orientação** | 41 | 34 | 7 | 0 | 83% |
| **Ofícios Circulares** | 604 | 367 | 237 | 0 | 61% |
| **Notas Explicativas** | 77 | 66 | 11 | 0 | 86% |
| **Atos Conjuntos** | 34 | 22 | 12 | 0 | 65% |
| **Portarias** | 65 | 2 | 5 | 58 | 29% |
| **Audiências e Consultas Públicas** | 345 | 122 | 223 | 0 | 35% |
| **Perguntas e Respostas** | 4 | 2 | 2 | 0 | 50% |
| **Manuais e Guias** | 11 | 1 | 10 | 0 | 9% |
| **Total** | **2.972** | **2.088** | **826** | **58** | **72%** |

São contadores da busca oficial, não um censo deduplicado de normas vigentes. Um ato só conta como publicado quando todas as suas versões passam na conferência automática. Fora do escopo estão as portarias administrativas.

Cada pendência tem o motivo registrado. Os mais comuns são tabela sem bordas, imagem com conteúdo, mais de um arquivo para a mesma versão, republicação e data diferente da que a CVM informa. O detalhe por ato está em [cobertura/](https://github.com/StaffeToxic/normas-cvm/tree/data/coleta/cobertura).

## Formato

Estrutura de pastas:

```text
reguladores/cvm/
├── resolucoes/<ano>/
├── instrucoes/<ano>/
├── deliberacoes/<ano>/
├── pareceres-orientacao/<ano>/
├── oficios-circulares/<ano>/
├── notas-explicativas/<ano>/
├── decisoes-conjuntas/<ano>/
├── portarias/<ano>/
├── audiencias-publicas/<ano>/
├── perguntas-e-respostas/
└── manuais/
```

Cada documento é um `.md` com cabeçalho YAML, título e corpo:

```markdown
---
titulo: "RESOLUÇÃO CVM Nº 249, DE 13 DE OUTUBRO DE 2026"
orgao: "Comissão de Valores Mobiliários"
tipo: "Resolução"
numero: "249"
data: 2026-10-13
revogada: null
versao_texto: "publicação original"
fonte: "https://conteudo.cvm.gov.br/legislacao/resolucoes/resol249.html"
baixado_em: 2026-10-21
sha256_fonte: "24eb8b5a0808c547b8ca78c80b6c79d95509a8dbef63334715e08a642d3f71ef"
---
# RESOLUÇÃO CVM Nº 249, DE 13 DE OUTUBRO DE 2026

**Art. 1º** ...
```

Princípios do formato:

- **`revogada: null`** quando a situação não foi comprovada. O campo só é `true` ou `false` com evidência na fonte oficial.
- **Original e consolidado são arquivos distintos**, identificados por `versao_texto`.
- Campos adicionais: `sha256_fonte`, `alterada_por`, `revogada_por`, `anexos` e `unidade` (para ofícios de cada superintendência).
- **Commits com a data real da coleta.** O histórico do Git registra quando cada texto foi observado; as datas da norma ficam no cabeçalho.

O exemplo acima é o cabeçalho da [primeira norma publicada](reguladores/cvm/resolucoes/2026/cvm-resolucao-249-2026.md).

## Fontes

- Catálogo de legislação da CVM: <https://conteudo.cvm.gov.br/legislacao/index.html>
- Página de normas no gov.br: <https://www.gov.br/cvm/pt-br/assuntos/normas>
- RSS de legislação da CVM: <https://conteudo.cvm.gov.br/feed/legislacao.xml>
- Diário Oficial da União, para a publicação original: <https://www.in.gov.br/>

A coleta respeita o `robots.txt` de cada host, faz uma requisição por vez, identifica-se no User-Agent e não acessa caminhos excluídos. O resultado fica na branch `data/coleta` até o mantenedor revisá-lo e integrá-lo à `main`.

## Limites

- **Este acervo não substitui o Diário Oficial da União nem o portal da CVM.** Conversões de PDF podem conter erros; `formato_fonte: "pdf"` identifica esses textos. Na dúvida, prevalece a fonte oficial indicada em `fonte`.
- Tabelas de PDF são reconstruídas pelas bordas desenhadas no arquivo. Tabela sem borda completa deixa a norma pendente.
- Um texto consolidado reflete o que a CVM publicava na data de `baixado_em`; ele não prova qual redação vigorava em data passada.
- Vigência por dispositivo não é informada.

## Licença

- **Código** (coletor e conversores): [MIT](LICENSE).
- **Textos normativos**: atos oficiais não são protegidos por direito autoral (Lei nº 9.610/1998, art. 8º, IV).
- Anexos e materiais de terceiros eventualmente reproduzidos mantêm a titularidade original.

O arquivo [LICENSE](LICENSE) cobre apenas o código. Avisos de código de terceiros estão em [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Contribuindo

Encontrou uma norma faltando ou um erro de conversão? Abra uma [issue](https://github.com/StaffeToxic/normas-cvm/issues/new/choose).

## English

**normas-cvm** versions the rules of the Brazilian securities regulator (CVM) as Markdown, one file per document, with YAML metadata, the source URL and the SHA-256 of the downloaded source. Original and consolidated texts are kept as separate files, and a rule is marked as revoked only with evidence from the official source. This is under review: 2,088 of the 2,914 acts in scope are published in the `data/coleta` branch and will be merged after a human comparison of samples, so `main` has only Resolution 249. See the [coverage report](https://github.com/StaffeToxic/normas-cvm/tree/data/coleta/cobertura).
