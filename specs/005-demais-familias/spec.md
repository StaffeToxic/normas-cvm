# Feature Specification: Instruções, deliberações e pareceres

**Created**: 2026-12-25 | **Status**: Código pronto; carga pendente | **Origem**: User Story 3 da [feature 001](../001-acervo-cvm/spec.md)

## Requirements

- **FR-001**: `catalog` e `collect` MUST aceitar `instrucoes`, `deliberacoes` e `pareceres-orientacao`, com os mesmos conversores e portões das resoluções.
- **FR-002**: Cada família MUST ter catálogo, relatório de cobertura e pasta próprios. Problema em uma família MUST NOT impedir a coleta de outra.
- **FR-003**: `verify` MUST conferir todas as famílias coletadas e recusar pasta de família desconhecida.
- **FR-004**: Ato cujo tipo não corresponde à família do catálogo MUST ficar pendente.
- **FR-005**: Endereço excluído pelo `robots.txt` MUST NOT ser requisitado; o ato fica pendente com `excluida-por-robots` e o lote continua. Recusa do servidor (401, 403, 429) MUST continuar parando a coleta.
- **FR-006**: A coleta agendada MUST percorrer as famílias uma por vez.
- **FR-007**: O "v" solto que algumas deliberações trazem ao lado do brasão MUST ser retirado só quando estiver sozinho na linha e logo acima do título do ato. A retirada fica registrada e o portão a confere.

## Decisões

- **Relatório por família** em vez de um só com várias categorias. O relatório único faria a falha de uma família travar as outras. `cobertura/cobertura.json` continua sendo o das resoluções; as demais usam `cobertura/<família>.json`.
- **Sem conversor novo nesta feature.** O que os atos antigos exigirem sai da medição da carga.
- **Atos antigos, medidos em 131 PDFs oficiais.** O mesmo conversor serve desde 1978, com estes ajustes: ordinal digitado como letra ("Art. 1o"), faixa "TEXTO INTEGRAL DA…" antes do título das consolidadas e título repetido com outra grafia ("Nº 8" e "No 08"). O texto sai como está no arquivo; "1o" não vira "1º".
- **Data divergente: vale a impressa no ato** (decisão do mantenedor em 29/12/2026, no lugar de "o coletor não escolhe entre as duas"). A página da CVM muitas vezes traz o dia da publicação. O ato sai com a data do próprio texto, e o relatório registra as duas. As condições estão na R-8 de `specs/004-tabelas-pdf/research.md`.

## Base

No catálogo capturado em 29/10/2026: 627 instruções, 907 deliberações e 41 pareceres, todos com número e data. Os 600 ofícios circulares não trazem número simples no título e dependem de identidade por unidade, número e ano.

## Tasks

- [x] T001 Catálogo, coleta, relatório e `verify` por família.
- [x] T002 Exclusão por `robots.txt` sem parar o lote.
- [x] T003 Workflow com as quatro famílias.
- [x] T004 Lote piloto de cada família, com leitura dos textos e contagem por motivo.
- [x] T005 Lotes restantes.
- [ ] T006 Revisão humana de uma amostra por família. Só o mantenedor libera.
