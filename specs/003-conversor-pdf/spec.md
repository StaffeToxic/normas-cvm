# Feature Specification: Publicação de resoluções a partir de PDF

**Feature Branch**: `003-conversor-pdf`

**Created**: 2026-12-22

**Status**: Planejada

**Input**: "Planejar a feature do conversor de PDF."

**Classificação**: grande. Altera portões de fidelidade, conversor, CLI e transporte, com risco de publicar texto normativo errado.

## Problema

Nos lotes 0 e 1, 94 das 100 resoluções examinadas têm a publicação original apenas em PDF; as outras 6 são republicações. O conversor existe desde T010, mas a CLI não o chama. Ligá-lo como está não resolve, porque a medição em arquivos oficiais mostrou quatro defeitos ([research.md](research.md)):

1. O cabeçalho corrido com o título do ato entra no meio do texto.
2. O portão de fidelidade compara o conversor com a própria saída, então não percebe texto perdido ou intruso.
3. Página sem texto é descartada em silêncio.
4. O PDF não informa o tachado. Numa versão consolidada, trecho revogado pareceria vigente.

## User Scenarios & Testing

### User Story 1 - Ler o texto original de resoluções que só existem em PDF (P1)

**Independent Test**: converter o PDF da Resolução 249 e comparar com o texto já publicado a partir do HTML oficial.

**Acceptance Scenarios**:

1. **Given** um PDF textual sem tabela nem imagem relevante, **When** a coleta roda, **Then** o original é publicado com `formato_fonte: "pdf"`, `ocr: false`, URL e hash do PDF.
2. **Given** título do ato repetido no topo das páginas, **When** convertido, **Then** ele aparece uma vez, e cada remoção fica registrada.
3. **Given** conteúdo removido, inserido, duplicado ou trocado de ordem, **When** o portão roda, **Then** a publicação é recusada com motivo.
4. **Given** página sem texto, tabela suspeita ou imagem não identificada, **When** convertido, **Then** o documento inteiro fica pendente com motivo específico.
5. **Given** original e consolidada em PDF, **When** a coleta roda, **Then** só o original é publicado; o ato continua pendente por `consolidada: tachado-nao-verificavel`.

### User Story 2 - Reavaliar o que ficou pendente (P1)

**Independent Test**: coletar duas vezes uma cobertura com `pdf-conversor-pendente` e hashes inalterados.

**Acceptance Scenarios**:

1. **Given** pendência por `pdf-conversor-pendente` e página inalterada, **When** a coleta roda, **Then** a norma é reavaliada e consome o limite.
2. **Given** norma reavaliada que continua pendente por outro motivo, **When** a coleta roda de novo, **Then** ela não é reconvertida sem mudança na fonte.

### User Story 3 - Sobreviver a falha passageira de conexão (P1)

Dois dos cinco disparos manuais de 22/12 caíram com `transport-error` cerca de 30 segundos após o início. Uma falha descarta o lote inteiro, e a leitura de PDFs aumenta o número de requisições.

**Independent Test**: servidor falso que falha sem resposta HTTP e depois responde.

**Acceptance Scenarios**:

1. **Given** falha sem resposta HTTP, **When** a requisição é feita, **Then** há até duas novas tentativas, após 30 e 60 segundos.
2. **Given** 401, 403, 429, 5xx ou proibição do `robots.txt`, **When** recebidos, **Then** o comportamento atual não muda e não há nova tentativa.
3. **Given** três falhas seguidas, **When** a última ocorre, **Then** a CLI sai com 2 e a mensagem informa a causa.

### Edge Cases

- Hífen de fim de linha, em palavra partida ou composta: a decisão é registrada e conferida.
- Nota de rodapé que quebra a sequência: pendente.
- `pdftotext` do Xpdf no PATH: recusado, porque extrai texto diferente do Poppler.
- PDF cujo título não corresponde ao ato: recusado pelo portão de identidade atual.

## Requirements

- **FR-001**: A CLI MUST converter o PDF da publicação original quando não houver HTML oficial da mesma versão.
- **FR-002**: O conversor MUST registrar toda linha removida, com página, texto e tipo, e MUST NOT remover hífen.
- **FR-003**: O portão MUST extrair o texto do PDF por conta própria, a partir dos bytes do artefato, sem usar o texto do conversor como referência.
- **FR-004**: O portão MUST recusar diferença não explicada pelo registro e remoção que não atenda ao critério do seu tipo.
- **FR-005**: Página sem texto, tabela suspeita e imagem não identificada MUST deixar o documento pendente.
- **FR-006**: Consolidada disponível só em PDF MUST ficar pendente com `tachado-nao-verificavel`. Substituído pela [feature 006](../006-texto-tachado/spec.md).
- **FR-007**: Pendência por `pdf-conversor-pendente` MUST ser reavaliada mesmo com hashes inalterados.
- **FR-008**: O cliente MUST repetir somente falhas sem resposta HTTP, conforme a US3.
- **FR-009**: A CLI MUST exigir Poppler e recusar outro `pdftotext`; nenhum caminho pessoal pode ficar no código.
- **FR-010**: `verify` MUST aplicar o portão de PDF quando os bytes estiverem no cache e marcar UNVERIFIED quando não estiverem.
- **FR-011**: O schema do front matter MUST continuar 1.0; os campos necessários já existem.
- **FR-012**: Arquivo cuja fonte perde letras ("Inves mento") MUST ser recusado com `pdf-letras-perdidas`.

## Success Criteria

- **SC-001**: O PDF da Resolução 249 gera a mesma sequência de tokens do texto publicado a partir do HTML.
- **SC-002**: Nos PDFs reais do corpus local, nenhum documento aprovado contém cabeçalho ou rodapé corrido no corpo.
- **SC-003**: Cada proteção nova falha em teste quando removida, e cada corrupção da US1 é recusada.
- **SC-004**: O mantenedor compara 10 publicações, escolhidas por sorteio registrado, com o PDF oficial e não encontra divergência antes da carga completa.
- **SC-005**: Após a carga, nenhuma das 249 resoluções está como `nao-processado` ou `pdf-conversor-pendente`.
- **SC-006**: Repetir a coleta sem mudança na fonte gera zero diferenças.

Não há meta de quantidade publicada: o número depende de tabelas e imagens e será medido. Baixar o rigor para aumentá-lo viola o Princípio II.

## Fora de escopo

- Publicar consolidada a partir de PDF, DOC ou DOCX.
- OCR, reconstrução de tabelas e notas de rodapé.
- Republicações e anexos separados, que continuam em revisão manual.
- Outras famílias de normas.
