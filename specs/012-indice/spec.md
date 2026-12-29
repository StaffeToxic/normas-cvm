# Feature Specification: Índice das normas publicadas

**Created**: 2026-12-28 | **Status**: Pronto | **Origem**: [issue 12](https://github.com/StaffeToxic/normas-cvm/issues/12)

## Problema

Para achar uma norma é preciso abrir as pastas por ano ou clonar o repositório.

## Requirements

- **FR-001**: `python -m cvm_archive.cli index --root .` MUST gerar `INDICE.md` e uma lista por família, com número, título, data, revogação, ementa e link, só a partir dos cabeçalhos.
- **FR-002**: O mesmo acervo MUST gerar os mesmos bytes.
- **FR-003**: Original e consolidado do mesmo ato ficam na mesma linha.
- **FR-004**: `revogada: null` MUST aparecer como "não comprovada", nunca como norma em vigor.
- **FR-005**: A coleta agendada atualiza o índice no mesmo commit dos dados.

## Decisões

- **Uma lista por família, e não um arquivo só.** Com as ementas, a lista única passaria de 650 KB e o GitHub deixaria de exibi-la formatada.
- **Sem portão de índice atualizado.** Um PR de dados aberto antes desta feature falharia sem ter erro; a coleta seguinte corrige a diferença.
