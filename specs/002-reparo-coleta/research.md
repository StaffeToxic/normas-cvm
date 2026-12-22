# Research: Reparo da coleta agendada

## R-1 Destino dos dados

- **Decision**: branch permanente `data/coleta`, integrada à `main` por PR do mantenedor (decisão do mantenedor, 2026-12-22).
- **Rationale**: a constituição diz que a `main` recebe apenas merges revisados. A opção mantém a regra e separa dados de código.
- **Alternatives**: push direto na `main` (atualização automática, mas exige emenda à constituição); PR aberto pelo bot (o repositório hoje não permite que o Actions crie PRs); recriar `001-acervo-cvm` (perpetua uma branch de feature já integrada).

## R-2 Preparação da branch

- **Decision**: checkout da `main`; se `origin/data/coleta` existir, criar a branch local a partir dela e fazer merge de `origin/main`; senão, criar a partir da `main`.
- **Rationale**: o código executado é o da `main`, os dados pendentes são mantidos e o push continua fast-forward.
- **Alternatives**: checkout direto de `data/coleta` (rodaria código velho); branch nova por execução (repetiria as mesmas normas até o merge); rebase com force push (proibido pela constituição).

## R-3 Integração na main

- **Decision**: usar merge commit, nunca squash ou rebase, no PR de `data/coleta`.
- **Rationale**: squash ou rebase descarta a ancestralidade e pode gerar conflito nos JSONs da coleta seguinte. Apagar a branch após o merge também é seguro, porque ela é recriada.

## R-4 Evidências

- Falha: log da execução 51082381851, passo de checkout, `git fetch` com código 1 para `001-acervo-cvm`.
- Suíte no commit `db7341e`: 264 testes passaram localmente (52 de contrato, 126 unitários, 86 de integração), em Windows com Python 3.14.3.
- Cobertura no mesmo commit: 1 publicada, 247 `nao-processado`, 1 pendente por anexo e PDF.

## UNVERIFIED

1. Se o `GITHUB_TOKEN` pode enviar a `data/coleta` um merge que traz alterações em `.github/workflows/` já presentes na `main`. O dispatch real responde. Se for recusado, parar e reportar; não criar token pessoal.
2. Duração de um lote de 50 no runner.
3. Quantas resoluções têm HTML conversível.
4. Se a CVM mudou páginas ou catálogo desde outubro de modo que afete a CLI.
5. O GitHub desativa agendamentos em repositório público após 60 dias sem atividade. O último commit na `main` é de 30/10/2026, então o prazo pode vencer perto de 29/12/2026.
