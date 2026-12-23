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

- **Decision**: em dúvida, pendente. Duas ou mais linhas seguidas alinhadas em duas ou mais colunas contam como tabela suspeita. `pdfimages -list` identifica imagens; só o brasão ou logotipo no topo da página 1, ou repetido na mesma posição, é aceito.
- **Rationale**: o detector atual exige quatro linhas com três colunas e deixa passar tabela pequena. Falso positivo só mantém a pendência.

## R-5 Reavaliação

- **Decision**: tratar `pdf-conversor-pendente` como trabalho pendente, igual ao que a CLI já faz com `reconciliacao-de-metadados`.
- **Alternatives**: apagar hashes da cobertura (perde proveniência); nova flag (o agendamento não a usaria).

## R-6 Nova tentativa

- **Decision**: até duas repetições, com 30 e 60 s, só quando não há resposta HTTP.
- **Rationale**: não contorna bloqueio, porque 401, 403, 429 e 5xx continuam parando. Mantém o Princípio III.

## UNVERIFIED

1. Quantas das 249 serão publicadas.
2. Se Poppler 24.02 e 26.09 dão o mesmo resultado no corpus. Vale o resultado do runner.
3. Se fórmulas desenhadas como vetor aparecem em resoluções; não seriam detectadas por `pdfimages`.
4. Se o cabeçalho corrido segue um padrão único em todas as resoluções.
