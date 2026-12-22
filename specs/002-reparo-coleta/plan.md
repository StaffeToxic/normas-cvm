# Implementation Plan: Reparo da coleta agendada

**Branch**: `002-reparo-coleta` | **Date**: 2026-12-22 | **Spec**: [spec.md](spec.md) | **Research**: [research.md](research.md)

## Summary

Trocar o destino apagado `001-acervo-cvm` por `data/coleta`, preparar essa branch a partir da `main` antes de coletar e rodar os testes em push na `main`.

## Technical Context

**Language/Version**: Python 3.12, biblioteca padrão
**Testing**: `unittest`; Git real em diretórios temporários para a preparação
**Target Platform**: GitHub Actions, `ubuntu-24.04`
**Constraints**: sem dependência nova, sem force push, sem requisição à CVM nos testes

## Constitution Check

| Princípio | Resultado |
|---|---|
| I, II e V (fonte, fidelidade, formato) | Passa: conversão, gates e schema não mudam |
| III (coleta educada) | Passa: intervalo, User-Agent e fila única permanecem |
| IV (verificação executada) | Passa com pendência: SC-003 a SC-005 exigem execução após o merge |
| VI (simplicidade) | Passa: uma função nova no script existente |
| Fluxo (`main` só com merge revisado) | Passa: o bot só envia para `data/coleta` |

## Contrato

### `.github/scripts/collect.py`

- `BRANCH = "data/coleta"`, usada também no push; nenhum outro literal com o nome da branch.
- Nova ação `prepare`:
  1. Exige que a branch atual seja `main`; senão, sai com 2.
  2. Consulta `refs/heads/data/coleta` no remoto. Ausência é caso normal; erro de rede ou de autenticação falha o job e não pode ser tratado como ausência.
  3. Ausente: cria `data/coleta` local a partir da `main`.
  4. Presente: cria a branch local a partir de `origin/data/coleta` e faz merge de `origin/main` com a identidade do bot. Em conflito, aborta o merge e sai com código diferente de zero.
- `run` e `commit` mantêm o comportamento. O push passa a ser `git push origin HEAD:refs/heads/data/coleta`.
- `prepare` não faz push. Se não houver mudança de dados, nada é enviado.

### `.github/workflows/collect.yml`

- Checkout com `ref: main` e `fetch-depth: 0`.
- Passo `Prepare data branch` (`python .github/scripts/collect.py prepare`) depois de `setup-python` e antes de `Install tools`.
- Gatilhos, permissões, concorrência e inputs não mudam.

### `.github/workflows/test.yml`

- `push.branches: [main, 't/**']`.

## Structure Decision

```text
.github/scripts/collect.py
.github/workflows/collect.yml
.github/workflows/test.yml
tests/contract/test_workflow.py
README.md                                   # contagem de testes e fluxo dos dados
CONTRIBUTING.md                             # como integrar data/coleta
specs/001-acervo-cvm/contracts/workflow.md  # nota no topo apontando para esta feature
```

Nenhum arquivo em `src/`, `reguladores/`, `catalogo/` ou `cobertura/` muda neste PR.

## Execução

Um único worker, em série: os arquivos são acoplados.

1. **T001, testes primeiro.** Em `tests/contract/test_workflow.py`, atualizar os literais e cobrir com Git real (remoto bare temporário):
   - `data/coleta` ausente;
   - presente com dados pendentes e código novo na `main`;
   - conflito, sem push e sem merge em andamento;
   - remoto inacessível, que falha em vez de criar a branch;
   - partida fora da `main`;
   - push real que avança só `data/coleta` e mantém o SHA da `main`.

   Mostrar os testes falhando antes da implementação.
2. **T002, implementação.** Alterar script e workflows conforme o contrato. blockedBy=[T001].
3. **T003, documentação.** Atualizar README, CONTRIBUTING e a nota no contrato antigo. blockedBy=[T002].
4. **T004, revisão independente.** Outro agente revisa o diff, remove cada proteção em cópia temporária e confirma que o teste falha. blockedBy=[T003].

### Depois do merge autorizado pelo mantenedor

5. **T005.** Disparar `collect` com `limite=1`; conferir conclusão, autor, arquivos enviados e SHA da `main` (SC-003).
6. **T006.** Disparar os lotes 0 a 4 com `limite=0`, um por vez, conferindo cada resultado antes do seguinte. Bloqueio (código 3) encerra a carga, sem nova tentativa automática (SC-005).
7. **T007.** Abrir PR de `data/coleta` para a `main` e registrar as contagens por motivo de pendência. O mantenedor revisa e integra com merge commit.

## Rollback

Reverter o merge do PR. Isso devolve o estado atual (coleta parada) sem perder dados, porque `data/coleta` não é apagada.
