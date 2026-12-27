# Feature Specification: Audiências e consultas públicas

**Created**: 2026-12-25 | **Status**: Código pronto; carga pendente | **Origem**: T015 da [feature 001](../001-acervo-cvm/tasks.md), FR-017, FR-018 e SC-008

## Problema

A CVM publica 345 audiências e consultas públicas em uma busca separada da legislação. Quem lê a norma final precisa chegar à minuta e ao relatório. As manifestações trazem nomes e textos de participantes, que o acervo não copia.

## Requirements

- **FR-001**: O catálogo MUST ser enumerado pela busca oficial de audiências, em todas as fases.
- **FR-002**: O corpo publicado MUST ser o edital, que contém a minuta, com classe `minuta`, fase e tema da página.
- **FR-003**: A norma editada MUST aparecer em `resultou_em`, com o endereço que a página informa.
- **FR-004**: Relatório e demais arquivos do edital MUST ser citados em `anexos` com endereço e hash. O texto do relatório não é copiado, porque atribui sugestões a participantes.
- **FR-005**: Os arquivos e os nomes da seção "Manifestações recebidas" MUST NOT ser lidos, baixados nem gravados. Fica só o endereço da página oficial.
- **FR-006**: Mudança de fase na página MUST atualizar o documento na coleta seguinte.
- **FR-007**: O título da minuta, repetido no alto de cada página com o número em branco ("Nº [●]"), sai uma vez só. O portão exige que ele já tenha aparecido antes.
- **FR-008**: Edital sem a sigla da área (até 2010) MUST ser aceito só quando a pasta do arquivo na CVM traz a sigla; sigla diferente MUST ser recusada.

## Decisões

- **Ano pelo número oficial.** A página não informa data de abertura, só o prazo. Usar o prazo como data do ato seria inventar.
- **Limite do timbre em 17% da página.** O brasão dos editais termina em 16,5%.

## Resultado na amostra

A Consulta SDM 04/2024, caso de aceite da feature 001, sai como `minuta`, na fase "norma publicada", ligada à Resolução 235. A SNC 01/2026 também passa. Ficam pendentes a SDM 03/2015 e a SNC 01/2024, cujos sinais ou quadros são imagens, e a SDM 01/2005, em `.doc`.

## Tasks

- [x] T001 Catálogo e leitura da página (`sources/consultations.py`).
- [x] T002 Identidade, fase, vínculo e anexos no cabeçalho.
- [x] T003 Teste com armadilha: arquivo e nome de participante não são pedidos nem gravados.
- [x] T004 Carga das 345 consultas.
- [ ] T005 Revisão humana de uma amostra. Só o mantenedor libera.
