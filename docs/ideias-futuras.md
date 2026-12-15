# Ideias futuras

Ideias registradas para depois do acervo. **Nenhuma tem spec nem está na fila.** Uma ideia só vira
trabalho por decisão do mantenedor e com uma spec própria (`specs/NNN-*/`).

## IF-01 — Assistente de consulta às normas da CVM

- **Registrada em**: 2026-12-15, a pedido do mantenedor.
- **Estado**: ideia, sem spec.

### O que é

Um assistente que responde perguntas sobre as normas da CVM usando este acervo como fonte. Ele
cita o artigo exato e o link oficial de cada trecho usado. Funções previstas:

- busca semântica nas normas, além da busca por número e palavra;
- respostas com citação do dispositivo (artigo, parágrafo, inciso) e da `fonte` oficial;
- "o que mudou": diferença entre versões de uma norma (original × consolidado, coleta × coleta),
  usando o histórico do Git;
- conjunto de perguntas com resposta conhecida, para medir a precisão a cada versão;
- deploy público.

### Decisões já tomadas

| decisão | escolha | motivo |
|---|---|---|
| onde fica | **repositório separado**, que lê o Markdown deste acervo | a constituição deste repositório (Princípio VI) proíbe serviço e banco sem necessidade; o acervo continua puro e auditável |
| cobertura mínima para lançar | **as 249 Resoluções CVM** | é o regime atual, o mais consultado, e é a família que o coletor já trata |

### Pré-requisito

O acervo precisa ter as 249 resoluções **publicadas**, não só catalogadas. Em 2026-10-30 eram 1 publicada
e 248 pendentes (`cobertura/COBERTURA.md`). Isso é trabalho da spec `001-acervo-cvm`, e não do assistente.

### Regras que o assistente herda deste acervo

- **A fonte oficial prevalece** (Princípio I): toda resposta aponta o `fonte` da norma. Sem trecho que
  sustente a resposta, o assistente diz que não sabe, em vez de inventar.
- Mostrar a data de `baixado_em` de cada norma citada, porque o consolidado reflete a data da coleta,
  não a redação vigente em data passada.
- Aviso visível: não substitui o Diário Oficial, o portal da CVM nem orientação jurídica.

### Panorama (pesquisa de 2026-12-15)

Não foi encontrado projeto público de busca ou assistente sobre o **texto das normas** da CVM. O mais
próximo é um servidor MCP de dados abertos da CVM (DFP/ITR, FRE, fundos), que trata de dados
financeiros, e não de normas. A CVM também não oferece API de normas, o que torna o acervo o diferencial.

### Em aberto

- stack (busca vetorial, modelo de linguagem, hospedagem) e custo por consulta;
- nome e licença do novo repositório;
- como o assistente acompanha novas coletas do acervo.
