# Contribuindo

Obrigado pelo interesse. O jeito mais útil de ajudar agora é apontar problemas no acervo.

## Reportar

- **Norma faltando:** use o modelo [Norma faltando](https://github.com/StaffeToxic/normas-cvm/issues/new?template=norma-faltando.yml) e informe o link oficial.
- **Erro de conversão:** use o modelo [Erro de conversão](https://github.com/StaffeToxic/normas-cvm/issues/new?template=erro-de-conversao.yml) com o trecho da fonte oficial e o trecho do `.md`.

## Regras do acervo

- A fonte oficial (portal da CVM ou DOU) sempre prevalece. Toda correção precisa citar o link oficial.
- Não preencha `revogada` ou relações `alterada_por`/`revogada_por` sem evidência na fonte oficial.
- Não edite à mão os `.md` gerados pelo coletor: corrija o conversor ou abra uma issue, para que a correção valha nas próximas coletas.

## Integração dos dados coletados

A coleta agendada grava somente na branch `data/coleta`. Para publicar o resultado, o mantenedor:

1. abre um PR de `data/coleta` para a `main`;
2. revisa os textos e a [cobertura](cobertura/COBERTURA.md), com os testes aprovados;
3. integra com **merge commit**. Squash e rebase descartam a ancestralidade e podem causar conflito na coleta seguinte.

A branch pode ser apagada depois do merge: a próxima coleta a recria a partir da `main`. Se a preparação falhar por conflito, resolva-o em `data/coleta` antes de repetir a coleta.

## Commits

Use [Conventional Commits](https://www.conventionalcommits.org/pt-br/) (`feat:`, `fix:`, `docs:`...), em inglês.
