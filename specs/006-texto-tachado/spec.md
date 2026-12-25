# Feature Specification: Texto riscado das consolidadas em PDF

**Created**: 2026-12-25 | **Status**: Código pronto; carga pendente | **Origem**: FR-006 da [feature 003](../003-conversor-pdf/spec.md)

As versões consolidadas mantêm a redação revogada no texto, riscada. O `pdftotext` não mostra o risco, e a redação revogada pareceria vigente. Por isso, toda consolidada só em PDF ficava pendente (`tachado-nao-verificavel`).

## Requirements

- **FR-001**: Palavra riscada no PDF MUST sair riscada no Markdown (`~~…~~`, ou `<del>` em célula de tabela e quando o risco encosta numa letra).
- **FR-002**: Palavra riscada só em parte MUST ter riscadas apenas as letras sob a linha. Se elas não puderem ser lidas no arquivo, ou se o risco não puder ser localizado no texto, o conversor MUST deixar o ato pendente (`tachado-ambiguo`).
- **FR-003**: O portão MUST recalcular os riscos a partir do PDF, sem usar código do conversor, e comparar com o texto publicado caractere a caractere. Diferença é `pdf-tachado`.
- **FR-004**: Risco sobre célula MUST NOT ser lido como borda de tabela.
- **FR-005**: Consolidada pendente por `tachado-nao-verificavel` MUST ser processada de novo.

## Decisões

- **O risco é uma linha desenhada** na faixa central da palavra. O sublinhado fica abaixo dela, por isso não se confunde.
- **Conferência com o Word oficial.** Na Resolução 135, das 33.292 palavras pareadas entre o Word e o PDF, nenhuma diverge quanto a estar riscada, e 1.733 estão riscadas. Nas Resoluções 141 e 151, sem riscos, também não há divergência.
- **Originais também têm riscos.** As Resoluções 58, 91, 104 e 176 trazem trechos riscados na publicação original. Antes eles sairiam como texto comum.
- **Exceções medidas.** O "º" elevado de "Nº" tem sublinhado na altura do risco, e sinais de fontes de símbolos também. Linha só sob eles não é risco.
- **Parágrafos são riscados um a um.** Uma marca não atravessa parágrafo no Markdown.
- **Título corrido.** A primeira página traz "COM AS ALTERAÇÕES INTRODUZIDAS…" depois da data; as demais trazem só o título. Os dois são retirados do alto das páginas seguintes.

Alternativa descartada: usar o Word no lugar do PDF. Nem todo ato tem o arquivo, e ele também precisaria de conversor e portão próprios. Ele serviu como prova independente.

## Tasks

- [x] T001 Medição dos riscos e comparação com o Word.
- [x] T002 Conversor, portão e testes com texto adulterado.
- [ ] T003 Nova passada pelas resoluções e conferência das consolidadas publicadas.
- [ ] T004 Revisão humana de uma amostra. Só o mantenedor libera.
