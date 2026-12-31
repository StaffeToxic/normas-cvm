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

## R-4 Tabela sem borda (28/12/2026)

- **Decision**: publicar em bloco de largura fixa, com o espaçamento calculado pela posição das palavras. Nada vira célula.
- **Rationale**: era o maior motivo de pendência. O alinhamento impresso é um fato do arquivo; o limite entre colunas, não. O bloco guarda o primeiro sem afirmar o segundo. O espaçamento do `pdftotext -layout` não serve direto: quando a linha é densa, ele escreve "110 510 450" com um espaço só, e o portão recusava.
- **Alternatives**: inferir colunas (erra em célula vazia); manter pendente (o texto fica fora do acervo por causa de um quadro); imagem do trecho (não é texto).
- **Limite**: quem lê por programa não recebe as células, só o alinhamento.

## R-5 Grades com canto aberto (28/12/2026)

- **Decision**: aceitar canto sem bordas só se estiver vazio e se o resto da grade se provar sozinho (uma linha completa com três células ou duas com duas).
- **Rationale**: é o canto acima dos rótulos ou ao lado do total. Caixas de fluxograma também deixam lugares abertos, mas não formam essa grade e continuam pendentes.

## Medição de 28/12/2026

416 arquivos com `tabela-nao-reproduzida` e 352 já publicados, no Windows.

| Resultado | Arquivos |
|---|---:|
| Pendentes que passam a sair | 102 |
| Publicados que deixam de sair | 0 |
| Publicados cujo texto muda | 1 |

O único texto que muda é uma tabela que perdeu uma coluna falsa, criada por uma borda dupla. A comparação também pegou um erro durante o trabalho: um título em letras espaçadas voltou ao meio de uma frase e o portão não viu. O portão agora recusa esse caso.

**O que ainda bloqueia:** fluxogramas, vão isolado em frase, cabeçalho de duas alturas em que as extrações leem ordens diferentes e fontes que perderam letras.

## R-6 Recusas do portão que eram falsas (28/12/2026)

- **Título de corrida com erro da CVM.** Alguns arquivos repetem, da página 2 em diante, o título com um número trocado ("DE 05 DE JUNHO" e "DE 08 DE JUNHO"). **Decision**: tirar a linha como cabeçalho só se ela for um título do mesmo tipo de ato, estiver no alto de todas as páginas a partir da 2 e diferir em um único número. Em arquivo de duas páginas, o número do ato tem de ser igual. **Alternativa descartada**: aceitar dois números diferentes, porque pode ser outro ato.
- **Outros cabeçalhos**: ofício com data e "fls. 2/5" ou "página 02", com a página certa; edital sem a sigla ou o "Nº"; minuta com o ano em branco; cabeçalho do SEI que a outra extração guarda em duas partes.
- **Notas de rodapé**: a nota que continua da página anterior, abaixo do filete, faz parte das notas; número sem chamada legível só é aceito se seguir o da última nota provada; endereço que não coube ao lado da marca é lido na linha de baixo. O portão passou a exigir um parágrafo para cada nota, porque duas notas grudadas passavam sem aviso.
- **Índices**: números com letras ("OB1 – OB21") e com pontos ("4.37 – 4.53") vão para depois do título inteiro, se a outra extração os mostrar ali.
- **Anexos**: "Anexo I acrescentado pela Instrução…" é nota, não título; "Anexo 30-XLIV" é título.

| Resultado em 28/12/2026 | Arquivos |
|---|---:|
| Recusados que passam a sair (de 337, com relatórios e outros anexos) | 45 |
| Publicados que deixam de sair (de 453) | 0 |
| Publicados cujo texto muda | 19 |

Nos textos que mudam, o título da minuta ou do edital sai do meio de um parágrafo, ou uma nota grudada ganha o seu.

**Continuam pendentes**: cabeçalho de tabela empilhado, fórmulas, assinaturas lado a lado no meio do texto, notas em algarismo romano e notas sem marca.

## R-7 Títulos e fases escritos de outro jeito

- **Decision**: reconhecer a seção "Norma proposta" das consultas, "DECISAO-CONJUNTA" sem acento, "ANUAL-2026" com hífen, o edital sem "Nº" e o "ÍNDICE" logo abaixo do título de um ofício. Com a fase "norma publicada", o ato listado em "Norma proposta" entra em `resultou_em`, com esse rótulo no contexto.
- **Rationale**: número, ano, tipo e unidade continuam iguais nas duas fontes; só a grafia muda. Nas páginas com fase "Norma publicada", os links de "Norma proposta" levam às normas já editadas.
- **Alternatives**: aceitar qualquer título com o mesmo número. Descartado: a Deliberação 168/1994 tem um arquivo que se intitula "Instrução", o Ofício SNC/SEP 1/2024 traz "SNC/GNC" e o Ofício SMI 7/2020 não traz a unidade. Os três seguem pendentes.

## R-8 Data da página e data do ato (29/12/2026)

- **Decision**: quando só a data difere, publicar a data impressa no ato e registrar as duas em `divergencias`. Decisão do mantenedor, que substitui a regra da spec 005.
- **Rationale**: o texto do ato é a fonte primária da sua data; a página muitas vezes traz o dia da publicação ou da postagem.
- **Condições**: a data vem logo depois do número do título ou, nos ofícios, do nome da cidade; existe no calendário; é do mesmo ano; não é posterior ao Diário Oficial; as versões do ato concordam. Fora disso, o ato continua pendente. Duas páginas do mesmo ato são comparadas por essa data, e não pela de cada página.
- **Alternatives**: aceitar qualquer data do texto. Descartado: na medição, a Deliberação 527/2007 e a Nota Explicativa 73/1987 sairiam com a data de um ato citado.
- **Medição nos 66 atos recusados por data**: a data impressa resolve 47, e 7 não tinham conflito, só uma data citada mais adiante. Continuam pendentes, entre outros, a Deliberação 128/1991 ("31 de junho"), a Deliberação 86/1990 e a Instrução 21/1982 (data posterior ao Diário Oficial) e a Instrução 134/1990 (versões com datas diferentes).

## UNVERIFIED

1. Resultado das 249 no runner: depende da carga.
2. Textos já publicados cujo PDF não estava na amostra local; a coleta os reavalia.
