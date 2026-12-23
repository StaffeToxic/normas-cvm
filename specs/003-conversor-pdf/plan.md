# Implementation Plan: Publicação de resoluções a partir de PDF

**Branch**: `003-conversor-pdf` | **Date**: 2026-12-22 | **Spec**: [spec.md](spec.md) | **Research**: [research.md](research.md) | **Tasks**: [tasks.md](tasks.md)

## Summary

Corrigir o conversor, criar um portão que relê o PDF por conta própria e só então ligar a conversão à CLI. Antes disso, tornar o transporte tolerante a falha passageira.

## Technical Context

**Language/Version**: Python 3.12, biblioteca padrão
**Dependencies**: Poppler (`pdftotext`, `pdftohtml`), já instalado no runner
**Testing**: `unittest`, com PDFs oficiais versionados e corrupções propositais
**Constraints**: sem dependência nova; sem rede nos testes; intervalo mínimo de 5 s na coleta

## Constitution Check

| Princípio | Resultado |
|---|---|
| I. Fonte oficial | Passa: URL, hash e formato do PDF no front matter |
| II. Fidelidade | Passa: portão independente; dúvida vira pendência |
| III. Coleta educada | Passa: só repete falha sem resposta HTTP |
| IV. Verificação executada | Passa: fixture real, sabotagem e revisão por amostra |
| V. Formato estável | Passa: schema 1.0, campos já existentes |
| VI. Simplicidade | Passa: Poppler já é a ferramenta padrão |

## Contratos

### Registro do conversor (`models.py`)

```python
@dataclass(frozen=True, slots=True)
class Edit:
    page: int   # 1-based
    kind: str   # "letterhead" | "running-title" | "page-number"
    text: str   # the source line, with runs of spaces collapsed
```

`Conversion` recebe `edits: tuple[Edit, ...] = ()`. Conversores existentes não mudam.

### Conversor (`convert/pdf.py`, `normalize/text.py`)

- Só saem linhas reconhecidas: papel timbrado da CVM, título repetido no topo e número de página. Linha repetida desconhecida fica no texto, e o portão recusa.
- Nenhum hífen é removido (R-7).
- Página sem texto: `ocr-pendente` para o documento inteiro.
- Título do ato: conforme R-2. O corpo não recebe título `#`; `render_document` já o escreve.
- Tabela suspeita: `tabela-nao-reproduzida`. Imagem não identificada: `imagem-nao-verificada`.
- Localização do Poppler por PATH ou `POPPLER_PATH`, conferindo a identificação do programa. Sem Poppler, a CLI sai com 2 antes de qualquer requisição; nunca registra isso como pendência da norma.

### Portão (`gates/pdf.py`)

`check_pdf(data: bytes, conversion: Conversion) -> tuple[str, ...]`, sem importar `convert/` nem `normalize/`:

1. Extrai `-layout` e `-raw`; conjuntos diferentes de caracteres não brancos: `pdf-extracao-divergente`.
2. Página sem texto: `pdf-pagina-sem-texto`.
3. Cada edição precisa ser a linha da borda da página indicada e atender ao tipo: texto do papel timbrado, título igual ao da página 1 (nunca na própria página 1) ou número da página. Caso contrário: `pdf-edicao-nao-justificada`.
4. Palavras e pontuação de `-layout`, sem as edições, iguais e na mesma ordem do Markdown sem marcação: `pdf-sequencia`. Cobre também palavra colada ou partida.
5. Mesma ordem de caracteres entre `-layout` e `-raw`, página a página: `pdf-ordem-divergente`.
6. Linha igual no topo ou no fim de mais da metade das páginas: `pdf-cabecalho-no-corpo`.
7. Linha só com ordinal ou número solto: `pdf-sobrescrito-isolado`.
8. Primeira linha que não seja o título do ato: `pdf-inicio-inesperado`.
9. Título de anexo que não abra um bloco do Markdown: `pdf-anexo-no-paragrafo`.

`render_document` chama o portão quando `formato_fonte == "pdf"` e também confere os anexos incorporados. `check_fidelity` e `check_identity` continuam ativos.

### CLI (`cli.py`)

- HTML oficial continua preferido (FR-006 da feature 001).
- Original só em PDF: baixar, converter, validar e publicar.
- Consolidada só em PDF: `tachado-nao-verificavel`, sem baixar.
- Mais de um PDF para a mesma versão: `integra-ambigua`.
- `_metadata` recebe o formato em vez do valor fixo `html`.
- Reavaliação conforme R-5; `verify_tree` conforme FR-010.

### Transporte (`fetch/client.py`)

- Repetição conforme R-6, contada em `requests` e registrada no log.
- `FetchError` mantém o código `transport-error` e acrescenta a causa à mensagem.

## Structure Decision

```text
src/cvm_archive/models.py
src/cvm_archive/convert/pdf.py
src/cvm_archive/normalize/text.py
src/cvm_archive/gates/pdf.py          # novo
src/cvm_archive/publish/markdown.py
src/cvm_archive/cli.py
src/cvm_archive/fetch/client.py
tests/unit/test_fetch.py
tests/contract/test_pdf_gate.py       # novo
tests/integration/test_pdf.py
tests/integration/test_cli.py
tests/fixtures/pdf/                   # PDFs oficiais e manifesto
specs/001-acervo-cvm/contracts/cli.md # comportamento de PDF e nova tentativa
README.md
```

O PR de código não altera `reguladores/`, `catalogo/` nem `cobertura/`. Os dados chegam por `data/coleta`.

## Entrega

1. **PR A:** T001, transporte. Independente; permite terminar os lotes 2 a 4.
2. **PR B:** T002 a T007, conversão e publicação.
3. **Carga controlada:** T008 a T010, depois do merge do PR B.

## Rollback

Reverter o PR B interrompe novas publicações de PDF. Arquivos já publicados são preservados; remover algum exige decisão do mantenedor.
