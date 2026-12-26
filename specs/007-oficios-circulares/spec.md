# Feature Specification: Ofícios circulares

**Created**: 2026-12-25 | **Status**: Código pronto; carga pendente | **Origem**: User Story 3 da [feature 001](../001-acervo-cvm/spec.md)

## Requirements

- **FR-001**: O ofício circular MUST ser identificado por unidade, número e ano, porque a numeração recomeça a cada ano em cada unidade. O ofício anual, sem número, usa unidade e ano.
- **FR-002**: Título que não permita ler unidade e ano com certeza MUST deixar o ofício pendente.
- **FR-003**: Unidade, número e ano do cabeçalho do arquivo, e a data escrita no início dele, MUST coincidir com a página da CVM.
- **FR-004**: Cabeçalho e rodapé impressos pelo sistema de documentos (SEI) MUST ser retirados só quando trouxerem o padrão do sistema e o número da página certa.
- **FR-005**: Só três imagens fora do timbre MUST NOT bloquear a publicação, e cada uma é reconhecida pelo lugar: o selo e o código ao lado do texto da assinatura eletrônica; o desenho da assinatura entre a despedida ("Atenciosamente,") e o nome com o cargo do signatário; e a faixa de endereços no pé da página, abaixo de todo o texto. Qualquer outra imagem continua bloqueando.
- **FR-006**: Documento listado junto do ato que não é o texto dele (nota explicativa, ato declaratório, dispensa de AIR) MUST NOT tornar a escolha ambígua. Anexo e manual continuam ambíguos.

## Decisões

- **Hífen opcional (U+00AD).** Alguns PDFs gravam assim o hífen que desenham. Ele sai como "-", que é o que se vê no arquivo.
- **Lacuna não é sempre tabela.** Deixam de bloquear: linha justificada com vãos iguais, marcador de lista "o", "(NR)" no fim da linha e uma linha isolada de prosa com um único vão. Duas ou mais linhas com colunas continuam pendentes.
- **Assinatura desenhada não bloqueia mais (revista em 26/12/2026).** O nome e o cargo do signatário estão em texto logo abaixo, então o desenho não acrescenta palavra ao ato. Sem a despedida acima ou sem nome e cargo abaixo, a imagem continua bloqueando. Telas e fluxogramas também.
- **Assinaturas em duas colunas saem uma por vez**, pela regra da [feature 009](../009-notas-conjuntas-portarias/spec.md). Provadas as colunas pela posição das palavras, o arquivo pode guardar as partes em qualquer ordem.
- **Sinal sobrescrito em linha própria** ("n" + "o") volta para a palavra que ele toca. O conversor usa a posição no arquivo; o portão usa a segunda extração e aceita só um lugar possível.
- **Rodapé ou timbre guardado fora de lugar no arquivo** não muda a ordem de leitura se cada linha estiver inteira na segunda extração e nenhuma ficar ao lado de outra.
- **Data do ofício diferente da data da página da CVM continua pendente.** São duas fontes oficiais em desacordo.

## Base

No catálogo de 29/10/2026, 596 dos 600 ofícios têm identidade única, 3 não têm e 1 número está repetido na fonte. Na amostra de 30 ofícios de 1996 a 2026, os 30 têm identidade confirmada e 18 passam em todos os portões.

## Tasks

- [x] T001 Identidade por unidade, número e ano.
- [x] T002 Conversão, portão e testes com três ofícios oficiais.
- [ ] T003 Carga.
- [ ] T004 Revisão humana de uma amostra. Só o mantenedor libera.
