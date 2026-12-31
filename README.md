# normas-cvm

[![Tests](https://github.com/StaffeToxic/normas-cvm/actions/workflows/test.yml/badge.svg)](https://github.com/StaffeToxic/normas-cvm/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**As normas da Comissão de Valores Mobiliários (CVM) em Markdown versionado.**

Resoluções, instruções, deliberações, pareceres de orientação, ofícios circulares, notas explicativas, atos conjuntos, portarias normativas e consultas públicas da CVM, um arquivo `.md` por documento, com metadados em YAML, texto original e texto consolidado separados, e histórico de alterações rastreável pelo Git.

> **Status: carga inicial publicada.** As onze famílias do catálogo da CVM foram visitadas: 2.301 atos publicados em 2.494 arquivos Markdown. Cada texto passou por conferência automática com o arquivo da CVM; a comparação humana de amostras ainda não foi registrada. O coletor tem 542 testes automatizados.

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

Situação da coleta em 30/12/2026:

| Família | Catálogo CVM | Publicados | Pendentes | Fora do escopo | Publicados no escopo |
|---|---:|---:|---:|---:|---:|
| **Resoluções** | 254 | 191 | 63 | 0 | 75% |
| **Instruções** | 627 | 547 | 80 | 0 | 87% |
| **Deliberações** | 910 | 822 | 88 | 0 | 90% |
| **Pareceres de Orientação** | 41 | 37 | 4 | 0 | 90% |
| **Ofícios Circulares** | 604 | 434 | 170 | 0 | 72% |
| **Notas Explicativas** | 77 | 73 | 4 | 0 | 95% |
| **Atos Conjuntos** | 34 | 30 | 4 | 0 | 88% |
| **Portarias** | 65 | 2 | 4 | 59 | 33% |
| **Audiências e Consultas Públicas** | 345 | 162 | 183 | 0 | 47% |
| **Perguntas e Respostas** | 4 | 2 | 2 | 0 | 50% |
| **Manuais e Guias** | 11 | 1 | 10 | 0 | 9% |
| **Total** | **2.972** | **2.301** | **612** | **59** | **79%** |

São contadores da busca oficial, não um censo deduplicado de normas vigentes. Um ato só conta como publicado quando todas as suas versões passam na conferência automática. Fora do escopo estão as portarias administrativas.

Cada pendência tem o motivo registrado. Os mais comuns são tabela que não se reproduz com segurança, texto recusado na conferência com o PDF, imagem com conteúdo e página escaneada. Quando a data impressa no ato difere da que a página da CVM informa, vale a do ato, e o relatório registra as duas. O detalhe por ato está em [cobertura/](cobertura).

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
id: "cvm-resolucao-249-2026"
tipo: "Resolução"
titulo: "Resolução CVM 249"
orgao: "Comissão de Valores Mobiliários"
numero: "249"
data: "2026-10-13"
revogada: null
alterada_por: []
versao_texto: "publicação original"
data_publicacao: "2026-10-14"
fonte: "https://conteudo.cvm.gov.br/legislacao/resolucoes/anexos/200/resol249.htm"
fonte_cvm: "https://conteudo.cvm.gov.br/legislacao/resolucoes/resol249.html"
sha256_fonte: "409fccb29e8c06dccbbafef304d4b06ceca5f7889d827c8db59efcf06964194e"
formato_fonte: "html"
baixado_em: "2026-10-30"
---
# Resolução CVM 249

...

**Art. 1º** Fica instituído o Programa Piloto DLT CVM, ...
```

Princípios do formato:

- **`revogada: null`** quando a situação não foi comprovada. O campo só é `true` ou `false` com evidência na fonte oficial.
- **Original e consolidado são arquivos distintos**, identificados por `versao_texto`.
- **Tabelas:** a que tem bordas sai em HTML (`<table>`). A que não tem sai em bloco de largura fixa (`<pre>`), com o alinhamento do PDF e sem divisão em células.
- Outros campos: `ementa`, `revogada_por`, `anexos`, `ocr` e `unidade` (para ofícios de cada superintendência).
- **Commits com a data real da coleta.** O histórico do Git registra quando cada texto foi observado; as datas da norma ficam no cabeçalho.

O exemplo acima traz os campos principais do cabeçalho da [primeira norma publicada](reguladores/cvm/resolucoes/2026/cvm-resolucao-249-2026.md).

## Como usar

Para achar uma norma por número, assunto ou data, abra o [índice](reguladores/cvm/INDICE.md).

Para buscar dentro dos textos, clone o repositório:

```bash
git clone https://github.com/StaffeToxic/normas-cvm.git
cd normas-cvm
git grep -n "fato relevante" -- reguladores/
```

Para conferir a integridade do acervo, sem acessar a rede, use Python 3.12 ou mais novo:

```bash
pip install -e .
python -m cvm_archive.cli verify --root .
```

## Fontes

- Catálogo de legislação da CVM: <https://conteudo.cvm.gov.br/legislacao/index.html>
- Página de normas no gov.br: <https://www.gov.br/cvm/pt-br/assuntos/normas>
- RSS de legislação da CVM: <https://conteudo.cvm.gov.br/feed/legislacao.xml>
- Diário Oficial da União, para a publicação original: <https://www.in.gov.br/>

A coleta respeita o `robots.txt` de cada host, faz uma requisição por vez, identifica-se no User-Agent e não acessa caminhos excluídos. Ela roda sozinha no GitHub Actions às terças e sextas. As coletas novas ficam na branch `data/coleta` até o mantenedor revisá-las e integrá-las à `main`.

## Limites

### Por que nem todos os atos estão aqui

O acervo não cobre 100% do catálogo da CVM: em 30/12/2026 faltavam 612 atos, 21% do escopo. Um ato só é publicado quando o texto convertido pode ser conferido automaticamente com o arquivo oficial. Quando a conferência não é possível, ele fica **pendente**, em vez de sair com texto duvidoso. Os casos principais são:

- **Páginas escaneadas**: o arquivo traz a foto da página, sem texto, e a leitura automática (OCR) pode trocar letras e números.
- **Fluxogramas, fórmulas e imagens com conteúdo**: não há como passá-los para texto sem perder informação.
- **Tabelas complexas**: sem bordas claras, ou com cabeçalhos empilhados, um valor poderia parar na coluna errada.
- **Texto que não confere com o PDF**: ordem de leitura ambígua, texto riscado sem marcação clara ou fonte que perdeu letras.
- **Dados que não batem na fonte**: o número dentro do arquivo não é o da página da CVM, ou a data impressa não pode ser confirmada, como "31 de junho".

Parte dessas pendências deve cair com melhorias no conversor. Outra parte dependeria de transcrição e conferência por uma pessoa, o que ainda não é feito. Se a norma que você procura não está aqui, consulte o portal da CVM: o endereço e o motivo de cada pendência estão em [cobertura/](cobertura).

### Outros limites

- **Este acervo não substitui o Diário Oficial da União nem o portal da CVM.** Conversões de PDF podem conter erros; `formato_fonte: "pdf"` identifica esses textos. Na dúvida, prevalece a fonte oficial indicada em `fonte`.
- Tabelas de PDF são reconstruídas pelas bordas desenhadas no arquivo. Sem bordas, só o alinhamento é preservado. Quando nem isso pode ser conferido, como em fluxogramas e texto em duas colunas, a norma fica pendente.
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

**normas-cvm** versions the rules of the Brazilian securities regulator (CVM) as Markdown, one file per document, with YAML metadata, the source URL and the SHA-256 of the downloaded source. Original and consolidated texts are kept as separate files, and a rule is marked as revoked only with evidence from the official source. 2,247 of the 2,913 acts in scope are published. The rest is pending because the text could not be checked safely: scanned pages, flowcharts, formulas, complex tables or data that differ from the CVM page. Each published text was checked automatically against the CVM file; a human comparison of samples has not been recorded yet. See the [coverage report](cobertura).
