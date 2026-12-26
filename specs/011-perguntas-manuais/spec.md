# Feature Specification: Perguntas e respostas, manuais e guias

**Created**: 2026-12-26 | **Status**: Código pronto; carga pendente | **Origem**: T014 da [feature 001](../001-acervo-cvm/tasks.md), FR-016

## Problema

A CVM não oferece busca nem índice para este material, espalhado por várias pastas. Também não há número nem data que sirvam de identidade.

## Requirements

- **FR-001**: O catálogo MUST ser uma lista revisada à mão (`sources/orientations.py`), sem contador declarado, porque a fonte não publica nenhum.
- **FR-002**: A identidade MUST ser o título impresso no documento, conferido na abertura do texto. Sem título próprio, fica pendente.
- **FR-003**: Cada pergunta sai como título, com a resposta e os links na ordem da página. Um portão independente confere perguntas, texto e links.
- **FR-004**: O tempo de busca que a página imprime muda a cada visita e MUST NOT gerar nova versão.

## Decisões

- **Material no gov.br fica pendente, sem requisição** (`fonte-gov-br-revisao-manual`). A página de taxas carrega as respostas por script, e os PDFs de lá abrem dentro de outra página. São cinco itens.
- **Orientação da Comissão de Ética sobre nepotismo fica fora.** É dirigida a servidores e não trata do mercado.
- **A lista não prova que o acervo está completo.** O total de manuais e guias da CVM é desconhecido.

## Resultado na amostra

Passam a FAQ de atendimento (23 perguntas), a do Fundo 157 e o Manual de Envio de Informações Periódicas e Eventuais. Os guias testados são sequências de capturas de tela e ficam pendentes por imagem ou por falta de texto. Dois não têm título.

## Tasks

- [x] T001 Identidade sem número no contrato.
- [x] T002 Lista revisada, conversão das perguntas e portão.
- [ ] T003 Carga das duas famílias.
- [ ] T004 Revisão humana de uma amostra. Só o mantenedor libera.
