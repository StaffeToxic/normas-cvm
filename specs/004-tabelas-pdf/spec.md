# Feature Specification: Tabelas de resoluções em PDF

**Created**: 2026-12-25 | **Status**: Implementada; carga pendente | **Research**: [research.md](research.md) | **Tasks**: [tasks.md](tasks.md)

## Problema

Depois da carga da feature 003, 57 das 249 resoluções estavam publicadas. O maior motivo de pendência era `tabela-nao-reproduzida`. Parte eram tabelas de verdade; parte eram linhas justificadas, marcadores de item, índices e campos de formulário tomados por colunas. Na Resolução 9, o contrário: uma tabela com bordas saiu como texto corrido.

## Requirements

- **FR-001**: O conversor MUST reconstruir tabelas somente a partir das bordas desenhadas no PDF, nunca da posição do texto.
- **FR-002**: Borda incompleta, lado aberto, célula não retangular, tabelas lado a lado, texto sobre a borda ou ao lado da tabela MUST deixar o documento pendente. Exceções, todas conferidas pelo portão no próprio arquivo: canto da grade sem bordas e **sem nenhuma palavra** é célula vazia; célula fechada nos outros três lados pode não ter o seu trecho do contorno externo; dois traços a até 5 pontos são uma borda dupla; traço parcial dentro de quadro de uma coluna não divide nada.
- **FR-003**: Partes de uma tabela separadas só pela quebra de página MUST formar uma tabela. Duas linhas só podem virar uma quando todas as colunas permitem; sinal ambíguo MUST deixar o documento pendente. Célula que para em preposição, artigo, vírgula ou parêntese aberto continua na página seguinte. Número de item abre linha nova quando cada linha da tabela é um item.
- **FR-004**: O portão MUST conferir por conta própria as bordas, o texto, a ordem e as mesclagens de cada célula, e recusar com `pdf-tabela`.
- **FR-005**: Coluna sem borda MUST NOT virar célula. Ela sai em bloco de largura fixa (FR-008) ou continua pendente. Só deixam de contar como coluna: linha justificada com vãos uniformes, rótulo de item, linha de índice, linha de campos de formulário, título numerado e vão dentro de parágrafo que as linhas vizinhas atravessam. Número de item de índice ao lado de título com mais de uma linha vai para depois do título inteiro, e o portão só aceita a mudança que a segunda extração confirma. Quando a segunda extração guarda o número fora de lugar, a página de índice só passa se a posição de cada palavra provar, linha a linha, que nenhuma coluna de texto foi misturada. "* * *" é separador, não tabela.
- **FR-006**: Norma parada por `portao-fidelidade` MUST ser reavaliada quando o conversor atual passar no portão.
- **FR-007**: Nota de rodapé entre as duas metades de uma frase MUST ser recusada com `pdf-nota-no-meio`.
- **FR-008**: O bloco de largura fixa (`<pre>`) MUST trazer as linhas do arquivo, na ordem, com cada parte na posição em que o arquivo a imprime, sem dizer onde começa ou termina uma célula. O conversor MUST recusar traço vertical junto do bloco, tachado, texto corrido em duas colunas, frase com vão, letras perdidas e linha isolada que pareça cabeçalho. O portão MUST localizar as linhas no arquivo e conferir posição, vãos e ausência de traços por conta própria, e recusar com `pdf-colunas`.
- **FR-009**: Cabeçalho e rodapé do SEI MUST ser retirados só na borda da página e, quando trazem número de página, só com o número certo.

## Success Criteria

- **SC-001**: Nas resoluções com Word oficial, as células publicadas são iguais às do Word.
- **SC-002**: Cada proteção nova falha em teste quando removida.
- **SC-003**: Nenhum texto já publicado da amostra local deixa de passar.

## Fora de escopo

Dividir em células as tabelas sem borda, fluxogramas, notas de rodapé, consolidada em PDF e identificação de cabeçalho de tabela (o PDF não a informa; todas as células saem como `<td>`).
