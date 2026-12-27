# Feature Specification: Notas de rodapé em PDF

**Created**: 2026-12-25 | **Status**: Código pronto; carga pendente | **Origem**: bloqueios `pdf-sobrescrito-isolado` e `pdf-nota-no-meio` da [feature 003](../003-conversor-pdf/spec.md)

## Problema

A marca da nota ("1") sai do PDF em linha própria, acima do texto da nota. Além disso, a nota fica no pé da página e corta a frase que continua na página seguinte. Vinte das 150 resoluções da amostra estavam pendentes por isso.

## Requirements

- **FR-001**: Só é nota o texto abaixo do filete de duas polegadas que o Word desenha, com marcas pequenas, à esquerda e em sequência.
- **FR-002**: A marca MUST sair junto do texto da sua nota. Cada nota é um parágrafo.
- **FR-003**: Nota que cortaria uma frase MUST ir para depois do parágrafo que continua na página seguinte. As outras ficam onde o arquivo as mostra.
- **FR-004**: O portão MUST conferir por conta própria o filete, o tamanho e a sequência das marcas, a chamada de cada nota no texto e a posição final. Sem essas provas, o documento fica pendente.
- **FR-005**: Quando a nota muda de lugar em ato com texto tachado, as marcas de tachado MUST acompanhar cada caractere, e o portão MUST refazer a mudança e conferi-las uma a uma.

## Decisões

- **Marca com até 85% da altura do texto.** Era 80%; a Resolução 116 usa 82%. O filete, a sequência e a chamada no texto continuam obrigatórios.
- **Numeração sem pontuação abre parágrafo.** Em formulários, "5.1.1.3." e "b)" depois de "a)" começam um item mesmo que a linha anterior não termine com ponto.
- **Tabela com canto vazio: não implementada.** O protótipo aceitou o canto sem borda, mas nenhuma das 13 resoluções testadas passou a ser publicada: todas têm também outra tabela sem borda ou um fluxograma.

## Tasks

- [x] T001 Separar e posicionar as notas (`convert/pdf_notes.py`).
- [x] T002 Conferência no portão e testes de dano com a Resolução 232.
- [x] T003 Nova carga das resoluções.
- [ ] T004 Revisão humana de uma norma com notas. Só o mantenedor libera.
