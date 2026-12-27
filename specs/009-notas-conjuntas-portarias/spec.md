# Feature Specification: Notas explicativas, decisões conjuntas e portarias

**Created**: 2026-12-25 | **Status**: Código pronto; carga pendente | **Origem**: T013 e T014 da [feature 001](../001-acervo-cvm/tasks.md)

## Problema

Três famílias do catálogo da CVM ainda não eram coletadas: 77 notas explicativas, 34 atos conjuntos e 65 portarias. Cada uma tem identidade própria, e só algumas portarias são normas.

## Requirements

- **FR-001**: O catálogo das três famílias MUST ser enumerado pela mesma busca oficial das demais.
- **FR-002**: A nota explicativa sem número MUST ser identificada pelo ato que explica. O ato conjunto MUST levar a sigla do outro órgão.
- **FR-003**: Título cujo ano não coincide com a data da página fica sem identidade. É o caso da "Decisão Conjunta BACEN/CVM 09/01", datada de 2011 na página.
- **FR-004**: O link citado na ementa ("204/93") MUST NOT ser tomado pelo texto do ato.
- **FR-005**: Só portaria normativa MUST ser baixada. As administrativas ficam `fora-de-escopo`, sem requisição.
- **FR-006**: Duas assinaturas lado a lado MUST sair uma pessoa por vez, com o cargo junto do nome. O portão refaz essa leitura pela posição das palavras.

## Decisões

- **Lista de portarias escolhida ato a ato** (`sources/scope.py`), pela ementa oficial, conforme D-U9. Normativas: 104/2020, 108/2020, 102/2022, 103/2022, 123/2022 e 138/2023. As de número 101/2021 e 103/2022 tocam em processos da CVM, e o mantenedor decidiu em 27/12/2026: entra a 103/2022, que aprova a norma geral de processos administrativos; fica fora a 101/2021, que organiza um comitê interno. Portaria nova espera revisão (`revisao-de-escopo`).
- **Assinaturas em colunas só no fim da última página**, em até seis linhas, sem números, com um vão que nenhuma palavra cruza e um cargo em cada lado. Qualquer outra disposição em colunas continua sendo suspeita de tabela.

## Resultado na amostra

As nove notas testadas passam em todas as conferências, assim como sete de nove atos conjuntos. Ficam pendentes a Decisão Conjunta SPC/CVM 1/1996, escrita em duas colunas, e a 09/01, pela data. Das cinco portarias normativas, duas passam. A 104/2020 e a 102/2022 têm tabela que não se reproduz, e a 108/2020 tem "Art. 3ºAs" sem espaço no original. A 103/2022 tem páginas só com imagem (9 e 21 na consolidada, 21 na original) e espera OCR.

## Tasks

- [x] T001 Catálogo, identidade e escopo das três famílias.
- [x] T002 Assinaturas lado a lado (`convert/pdf_signers.py`) e conferência no portão.
- [x] T003 Testes com uma nota, um ato conjunto e uma portaria oficiais.
- [x] T004 Carga das três famílias.
- [ ] T005 Revisão humana de uma amostra por família. Só o mantenedor libera.
