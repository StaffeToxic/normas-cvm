# Research: Tabelas de resoluções em PDF

## R-1 De onde vem a grade

- **Decision**: ler as linhas desenhadas com `pdftocairo -svg` e as palavras com `pdftotext -bbox`.
- **Rationale**: as duas ferramentas são do Poppler, já exigido. A borda é um fato do arquivo; o alinhamento do texto é interpretação.
- **Alternatives**: inferir colunas pelo espaçamento (erra em célula vazia ou com várias linhas); biblioteca de PDF (dependência nova); tabelas do Word (só parte das normas tem `.docx`).

## R-2 Conferência independente

- **Decision**: o conversor informa a caixa de cada célula. O portão confere que as quatro bordas existem e que nenhuma outra cruza a célula, relê as palavras de cada caixa e compara a ordem da página com `pdftotext -raw`.
- **Limite**: as leituras vêm do mesmo programa. Por isso existe a comparação com o Word.

## R-3 Linha partida pela quebra de página

- **Decision**: unir duas linhas só se todas as colunas permitirem. Se a própria tabela mostra que o sinal é comum entre linhas distintas, o documento fica pendente.
- **Rationale**: a primeira versão unia quando uma célula começava com minúscula. Na Resolução 70, juntou "75.000.001 a 100.000.000 | 6" com "acima de 100.000.001 | 5". O portão não percebeu, porque as palavras e a ordem estavam certas; a comparação com o Word percebeu. O caso virou fixture.
- **Limite conhecido**: uma célula de largura total partida entre dois parágrafos completos sai como duas linhas (Resolução 56). Nenhuma palavra muda.

## Medição de 25/12/2026

149 PDFs oficiais: a maioria dos pendentes e parte dos já publicados. Poppler 24.04 no Windows.

| Resultado | Resoluções |
|---|---:|
| Aprovadas | 74 |
| das quais, com original já publicado | 33 |
| das quais, passam a publicadas | 33 |
| das quais, ganham o original e seguem pendentes pela consolidada | 8 |
| Pendentes | 75 |

Das 74, 31 têm tabela. Nenhuma das 33 já publicadas na amostra deixou de passar.

**Comparação com o Word oficial.** 25 das 31 têm `.docx`. Em 23, todas as células são iguais. As exceções são a 114, cujo Word guarda um texto oculto em inglês, e a 56 (ver R-3). As demais diferenças conferidas são numeração automática e notas, que o Word guarda fora do texto.

**Nota de rodapé no meio da frase.** A comparação levou a três documentos (97, 116 e 139) em que uma nota separava as duas metades de uma frase na quebra de página. O portão agora recusa com `pdf-nota-no-meio`.

**Sabotagem.** 20 proteções desligadas uma a uma; 19 detectadas. A restante, a contagem de caracteres por célula, repete a conferência de palavras e só localiza melhor o erro.

**O que ainda bloqueia:** tabela sem borda ou com lado aberto, marca de nota em linha própria, índice com linha partida e imagem.

## UNVERIFIED

1. Resultado das 249 no runner: depende da carga.
2. Textos já publicados cujo PDF não estava na amostra local; a coleta os reavalia.
