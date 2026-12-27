# Tasks: Publicação de resoluções a partir de PDF

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md)

Testes primeiro em toda tarefa, com a falha mostrada antes da implementação. `blockedBy` é dependência real; `conflictKeys` impede trabalho paralelo no mesmo módulo.

## PR A

- [x] T001 [US3] Nova tentativa em `src/cvm_archive/fetch/client.py` e `tests/unit/test_fetch.py`; blockedBy=[]; conflictKeys=[fetch]; risco=alto. Relógio falso: falha e sucesso; três falhas; nenhuma repetição em 401/403/429/5xx ou robots; intervalo mínimo mantido; causa na mensagem. Atualizar o contrato da CLI.

## PR B

- [x] T002 [US1] Fixtures reais em `tests/fixtures/pdf/` com manifesto; blockedBy=[]; conflictKeys=[fixtures]; risco=baixo. Resolução 249 e ao menos: uma resolução curta, uma com tabela pequena e uma com anexo incorporado. Usar primeiro arquivos locais; o que faltar vem pelo cliente do projeto. Registrar URL, hash e data.
- [x] T003 [US1] Registro de edições e correções do conversor em `models.py`, `convert/pdf.py`, `normalize/text.py`, `tests/integration/test_pdf.py`; blockedBy=[T002]; conflictKeys=[models,pdf,normalize]; risco=alto. Cobre FR-002, FR-005, FR-009 e SC-001.
- [x] T004 [US1] Portão independente em `gates/pdf.py` e `tests/contract/test_pdf_gate.py`; blockedBy=[T003]; conflictKeys=[gates]; risco=alto. Provar recusa de: linha apagada, inserida, duplicada e trocada; cabeçalho no corpo; edição falsa; página sem texto; palavra colada; palavra partida.
- [x] T005 [US1] [US2] Integração em `cli.py`, `publish/markdown.py`, `tests/integration/test_cli.py`; blockedBy=[T004]; conflictKeys=[cli,publish]; risco=alto. Cobre FR-001, FR-006, FR-007, FR-010 e SC-006, incluindo original publicado com consolidada pendente.
- [x] T006 Medição do corpus; blockedBy=[T005]; conflictKeys=[docs]; risco=médio. Rodar conversor e portão nos PDFs locais; registrar aprovados e motivos em `research.md`; conferir SC-002. Comparar o resultado das fixtures no runner.
- [ ] T007 Revisão por agente diferente do autor e documentação; blockedBy=[T006]; conflictKeys=[docs]; risco=alto. Sabotar cada proteção em cópia temporária (SC-003); atualizar `README.md` e `contracts/cli.md`. Sabotagem e documentação feitas; falta a revisão por outro agente.

## Depois do merge do PR B

- [x] T008 Coletar o lote 0 e sortear 10 publicações, registrando a semente; blockedBy=[T001,T007]; conflictKeys=[data]; risco=alto.
- [ ] T009 Revisão humana das 10 contra o PDF oficial (SC-004); blockedBy=[T008]; risco=**critical**. Só o mantenedor libera. Qualquer divergência bloqueia a carga e volta para T003 ou T004.
- [x] T010 Lotes restantes, um por vez, e PR de `data/coleta`; blockedBy=[T009]; conflictKeys=[data]; risco=alto. Conferir SC-005 e SC-006 e registrar as contagens por motivo. Feita antes de T009 por ordem do mantenedor: os textos ficam em `data/coleta`, e o merge do PR continua bloqueado por T009.

## DAG

`T001 → T008; T002 → T003 → T004 → T005 → T006 → T007 → T008 → T009 → T010`

T001 e T002 podem rodar em paralelo. O restante é sequencial.

## Rastreabilidade

| Requisito | Tarefa |
|---|---|
| FR-001, FR-006, FR-007, FR-010, FR-011 | T005 |
| FR-002, FR-005, FR-009 | T003 |
| FR-003, FR-004 | T004 |
| FR-008 | T001 |
| SC-001 | T003 |
| SC-002 | T006 |
| SC-003 | T004, T007 |
| SC-004 | T009 |
| SC-005, SC-006 | T005, T010 |
