# Feature Specification: Reparo da coleta agendada

**Feature Branch**: `002-reparo-coleta`

**Created**: 2026-12-22

**Status**: Planejada

**Input**: "Consertar a coleta do normas-cvm, que falha em toda execução agendada."

**Classificação**: pequena. Dois workflows, um script de orquestração e seu teste; nenhum conversor, schema ou dado publicado muda.

## Problema

As 16 execuções agendadas entre 30/10 e 22/12/2026 falharam. O log da
[última](https://github.com/StaffeToxic/normas-cvm/actions/runs/51082381851) mostra o checkout
buscando `001-acervo-cvm`, branch que não existe mais no remoto. O job para antes de coletar.

O mesmo nome está fixo em `collect.yml` (checkout), em `collect.py` (guarda e push) e em
`test.yml` (gatilho de push). Por isso os testes também não rodam em push na `main`.

## Clarifications

### Session 2026-12-22

- Q: Onde o bot grava os dados, se a branch antiga foi apagada? → A: em `data/coleta`; a `main` continua recebendo apenas merge revisado pelo mantenedor.

## User Scenarios & Testing

### User Story 1 - Coleta agendada volta a funcionar (P1)

O mantenedor quer que a coleta rode no agendamento e grave o resultado sem tocar na `main`.

**Independent Test**: em repositórios Git temporários, preparar a branch, simular mudança de dados e conferir o push; depois, um dispatch real com `limite=1`.

**Acceptance Scenarios**:

1. **Given** que `data/coleta` não existe no remoto, **When** a coleta roda, **Then** a branch é criada a partir da `main`.
2. **Given** dados ainda não integrados em `data/coleta` e código novo na `main`, **When** a coleta roda, **Then** ela usa o código novo e mantém os dados.
3. **Given** conflito entre `main` e `data/coleta`, **When** a preparação roda, **Then** o job falha antes de coletar e nada é enviado.
4. **Given** uma coleta com mudança, **When** o commit roda, **Then** só `data/coleta` avança, sem force, com autoria do bot.
5. **Given** a branch atual diferente de `data/coleta` ou HEAD destacado, **When** `run` ou `commit` é chamado, **Then** o script recusa.

### User Story 2 - Testes protegem a main (P2)

**Independent Test**: um push na `main` aciona o workflow `test`.

**Acceptance Scenarios**:

1. **Given** um merge na `main`, **When** o push chega ao GitHub, **Then** a suíte completa roda.
2. **Given** um PR de `data/coleta` aberto pelo mantenedor, **When** ele é criado, **Then** a suíte completa roda.

### User Story 3 - Primeira passagem pelo catálogo (P3)

Das 249 resoluções catalogadas, 247 nunca foram processadas. O mantenedor quer que todas tenham
resultado: publicada ou pendente com motivo específico.

**Independent Test**: após os cinco lotes manuais, `cobertura/cobertura.json` não contém `nao-processado`.

**Acceptance Scenarios**:

1. **Given** os lotes 0 a 4 concluídos, **When** a cobertura é lida, **Then** cada resolução está publicada ou traz um motivo diferente de `nao-processado`.

### Edge Cases

- A CLI termina com 2 (erro) ou 3 (bloqueio): o job falha e nada é gravado, como hoje.
- Uma resolução some do catálogo oficial: a CLI já exige conciliação manual e preserva a cobertura.
- `data/coleta` foi apagada após o merge: volta ao cenário 1.

## Requirements

- **FR-001**: O checkout da coleta MUST partir da `main`, com histórico completo.
- **FR-002**: Antes de coletar, o workflow MUST criar `data/coleta` a partir da `main` ou incorporar a `main` à branch existente.
- **FR-003**: Conflito na incorporação MUST falhar o job, sem resolução automática.
- **FR-004**: O único destino de push MUST ser `refs/heads/data/coleta`, sem force.
- **FR-005**: As guardas atuais MUST continuar: branch esperada, somente árvores de dados, nenhum commit vazio, códigos 2/3 preservados.
- **FR-006**: `test.yml` MUST rodar em push na `main` e em `t/**`, além de PR e dispatch.
- **FR-007**: Nenhuma referência operacional a `001-acervo-cvm` MUST restar em `.github/` e `tests/`. O caminho `specs/001-acervo-cvm/` é histórico e permanece.
- **FR-008**: A documentação MUST explicar como integrar `data/coleta` à `main`.
- **FR-009**: Os arquivos baixados por um lote MUST ficar guardados por 3 dias no GitHub Actions, para corrigir o conversor sem um segundo pedido à CVM. A falta deles não derruba o lote.

## Success Criteria

- **SC-001**: A suíte completa passa no commit limpo, em Python 3.12 no runner.
- **SC-002**: Cada teste novo de preparação falha quando a proteção correspondente é removida.
- **SC-003**: Um dispatch real com `limite=1` termina com sucesso, e o SHA da `main` não muda.
- **SC-004**: A primeira execução agendada depois do merge termina com sucesso.
- **SC-005**: Depois da carga inicial, há zero entradas `nao-processado`.

SC-003 a SC-005 só podem ser medidos depois do merge na `main`. Até lá são UNVERIFIED.

## Fora de escopo

- Ligar os conversores de PDF, Word e OCR à CLI. Eles existem e têm testes, mas `cli.py` só converte HTML e marca os demais como `pdf-conversor-pendente` ou `conversor-pendente`. A US3 mede quantas normas dependem disso e orienta a próxima feature.
- Outras famílias de normas (T013 a T015 da feature 001).
- Merge automático na `main`, abertura automática de PR e alertas de falha.
