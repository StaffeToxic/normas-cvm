# Research: Publicação de resoluções a partir de PDF

## Medição de 22/12/2026

Corpus: 92 PDFs oficiais distintos da CVM, já baixados na pesquisa da feature 001 (`.scratch/`, fora do Git). A maioria é de instruções e deliberações; há poucas resoluções. Não é amostra das 249. Nenhuma requisição foi feita. Extrator: Poppler 26.09.0 no Windows; o runner usa 24.02.0.

| Medida | Resultado |
|---|---:|
| Convertidos sem pendência | 81 |
| Pendentes por tabela | 11 |
| Aprovados pelo `check_fidelity` atual | 42 de 81 |
| Mesmo conjunto de caracteres não brancos entre `-layout` e `-raw` | 91 de 92 |
| Mesma sequência entre os dois modos | 44 de 92 |
| PDFs com alguma página sem texto | 0 |

**Resolução 249, PDF contra o HTML publicado:** todo o texto coincide, exceto por 13 inserções de `RESOLUÇÃO CVM Nº 249, DE 13 DE OUTUBRO DE 2026`, uma por página a partir da segunda. O `check_fidelity` aprovou a saída.

**Causa:** `clean_page_zones` nunca remove linha que pareça título de ato. `convert_pdf` devolve como `source_text` os parágrafos que ele mesmo limpou. `check_identity` recusaria o documento por epígrafe repetida; portanto, só ligar o conversor deixaria pendentes as resoluções com esse cabeçalho.

**Tachado:** os DOCX consolidados oficiais disponíveis têm trechos tachados: 996 de 3.266 blocos na Instrução 400 e 449 de 15.669 na Resolução 175. O `pdftotext` devolve texto sem essa marca.

**Extrator:** no Git Bash desta máquina, `pdftotext` é o Xpdf 4.00. Ele dá outro resultado: 86 convertidos e 6 pendentes. `pdf.py` ainda contém um caminho pessoal do Windows.

**Cobertura após os lotes 0 e 1:** 63 atos com original só em PDF, 31 com original e consolidada em PDF, 6 republicações, 1 com anexo separado e original em PDF, 1 publicado, 147 não processados.

**Conexão, depois do PR A:** a execução 51208419926 ficou 3 minutos sem resposta, com as duas repetições, desde o primeiro pedido; a seguinte (51209459671) processou os 50 atos sem falha. O endereço do runner muda a cada execução, o que é compatível com recusa por endereço, mas não prova. Repetir em série até obter um endereço aceito não é permitido.

**Conexão:** execuções 51203252774 e 51206547488 falharam com `transport-error` cerca de 30 s após o início da coleta, igual ao timeout do cliente. A repetição do lote 1 funcionou. A causa no servidor é desconhecida.

## R-1 Referência independente do portão

- **Decision**: o portão extrai o PDF de novo, em `-layout` e `-raw`. Exige o mesmo conjunto de caracteres não brancos nos dois modos e compara a sequência de `-layout`, descontado o registro de remoções, com o Markdown.
- **Rationale**: é viável em 91 de 92 arquivos e detecta perda, inserção e troca de ordem. `-raw` não serve sozinho porque cola palavras.
- **Alternatives**: manter `source_text` do conversor (circular); comparar só contagem de palavras (não detecta ordem); segunda biblioteca de PDF (dependência nova sem ganho medido).
- **Limite**: os dois modos vêm do mesmo programa. Erro na camada de texto do PDF passaria; por isso existe SC-004.

## R-2 Cabeçalho com título do ato

- **Decision**: manter a primeira ocorrência na página 1 e remover as repetições no topo das páginas seguintes, com registro.
- **Alternatives**: remover pela repetição sem exceção (apagaria a epígrafe); tolerar no corpo (viola o Princípio II).

## R-3 Consolidada em PDF

- **Decision**: não publicar nesta feature. O original aprovado é publicado, e o motivo pendente fica visível.
- **Rationale**: apresentar trecho revogado como vigente é o pior erro possível neste acervo.
- **Alternatives**: aviso no texto (não corrige o conteúdo); detectar linhas vetoriais (sem medição); usar DOCX, que preserva o tachado (candidato à próxima feature).

## R-4 Tabelas e imagens

- **Decision**: em dúvida, pendente. Qualquer linha com vão de coluna (três espaços ou mais no meio, fora o marcador do dispositivo) conta como tabela suspeita. `pdftohtml -xml` dá a posição das imagens, que o `pdfimages -list` não informa; só é aceita imagem inteiramente nos 16% do topo da página.
- **Rationale**: o detector atual exige quatro linhas com três colunas e deixa passar tabela pequena. Falso positivo só mantém a pendência.

## R-5 Reavaliação

- **Decision**: tratar `pdf-conversor-pendente` como trabalho pendente, igual ao que a CLI já faz com `reconciliacao-de-metadados`.
- **Alternatives**: apagar hashes da cobertura (perde proveniência); nova flag (o agendamento não a usaria).

## R-6 Nova tentativa

- **Decision**: até duas repetições, com 30 e 60 s, só quando não há resposta HTTP.
- **Rationale**: não contorna bloqueio, porque 401, 403, 429 e 5xx continuam parando. Mantém o Princípio III.

## R-8 Justificativa de dispensa de AIR

- **Decision**: não contar como texto integral o arquivo cujo rótulo começa com "Justificativa" e cita a análise de impacto regulatório. Norma parada por `integra-ambigua` é reavaliada quando a escolha fica única.
- **Rationale**: é uma nota sobre o processo, não o ato. Na página da Resolução 202, era o único motivo da ambiguidade. O portão ainda exige que o arquivo escolhido comece pelo título do ato.
- **UNVERIFIED**: se essa é a causa em todas as 24 normas com `integra-ambigua`; a coleta dirá.
- **Alternatives**: escolher pelo nome do arquivo (varia); ficar com o primeiro link (sem garantia).

## R-7 Hífen no fim da linha

- **Decision**: nunca remover. A junção de linhas só omite o espaço.
- **Rationale**: há 56 hífens no fim de linha em 19 dos 92 PDFs. Os casos listados são palavras compostas, ênclises (`incorporá-lo`), códigos ou artefato de tabela; nenhum é separação silábica clara. Remover trocaria `incorporá-lo` por `incorporálo`.
- **Alternatives**: remover por lista de prefixos, como antes (alterava texto legal).

## Medição após a implementação (T006)

Mesmo corpus e mesmo Poppler 26.09.0, com conversor e portão novos:

| Resultado | PDFs |
|---|---:|
| Aprovados | 39 |
| `tabela-nao-reproduzida` | 34 |
| Recusados pelos portões | 16 |
| `imagem-nao-verificada` | 2 |
| `ocr-pendente` | 1 |

O PDF da Resolução 249 gera os mesmos 5.034 tokens do HTML oficial, nos mesmos 175 blocos. A diferença de formatação encontrada foi o itálico, que o PDF não informa.

SC-002 é imposto pelo portão: `pdf-cabecalho-no-corpo` recusou documentos com cabeçalho não reconhecido. Um cabeçalho que apareça só na minoria das páginas não seria detectado por essa regra.

Sabotagem (T007): 19 proteções desligadas uma a uma em cópia temporária. Na primeira rodada, 18 foram detectadas; a chamada do portão em `render_document` não tinha teste. O teste foi criado e a sabotagem passou a ser detectada. O controle sem alteração passou.

**Não feito:** a revisão por agente diferente do autor, prevista em T007. A revisão humana de T009 continua obrigatória.

## Primeira carga com PDF (T008, 23/12/2026)

Lotes 4 e 0: execuções 51264708794 e 51266255636, sem falha HTTP. Nenhuma das 249 ficou `nao-processado`. `data/coleta` ficou em `8a5b464`, com 23 textos publicados a partir de PDF.

**Comparação com o Word oficial.** É uma fonte independente da camada de texto do PDF. Das publicações, 8 tinham `.docx`; todas coincidiram palavra por palavra, ignorando maiúsculas, que o Word guarda como formatação. As demais só têm `.doc` ou nenhum arquivo Word na página.

**Defeito encontrado.** Em 3 de 10 textos sorteados, o título do anexo iniciado em página nova ficou no fim do parágrafo da assinatura e, por isso, faltou em `anexos`. As palavras estavam corretas. Correção no conversor, e nova recusa no portão: `pdf-anexo-no-paragrafo`.

**Falsa tabela.** Dos 25 PDFs do lote 0 parados por tabela, 10 só tinham vãos na ementa, justificada em coluna estreita. A ementa, entre o título e "O PRESIDENTE…", saiu do detector; o resto do documento continua sujeito a ele. Marcadores `•` e `2.1.` também deixaram de contar como coluna.

**Reavaliação.** PDF inalterado é refeito quando o conversor atual dá outro resultado, seja texto publicado ou pendência do conversor. Se o resultado é igual, nada muda.

Nos 48 PDFs desta carga, a correção leva a 29 aprovados, 13 por tabela e 6 recusados pelos portões. Os 11 aprovados com `.docx` coincidem com o Word.

## UNVERIFIED

1. Quantas das 249 serão publicadas.
2. Se Poppler 24.02 e 26.09 dão o mesmo resultado no corpus. Vale o resultado do runner.
3. Se fórmulas desenhadas como vetor aparecem em resoluções; não seriam detectadas por `pdfimages`.
4. Se o cabeçalho corrido segue um padrão único em todas as resoluções.
