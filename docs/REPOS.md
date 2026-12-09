# REPOS: candidatos open source

Projeto com **dados simulados** (escritório fictício). Fonte: `api.github.com/repos/{dono}/{nome}` e `/license`, consultados em 2026-12-09. Nada foi clonado, instalado ou copiado.

Critérios: não arquivado, último push após 2025-12-09, licença MIT, Apache-2.0 ou BSD. Estrelas, tamanho (API, em KB convertido) e push vêm da API. Legenda: **NÃO CONFIRMADO** = não verificado em fonte lida.

Descartados: `devias-io/material-kit-react` (último push 2025-06-10); `langchain-ai/agent-chat-ui` (arquivado); `jakobhoeg/shadcn-chat` (último push 2025-08-12, autor avisa que não mantém mais).

## A. Painel/admin Next.js (lista, detalhe, fila, calendário, relatório)

| Repositório | Licença | Último push | Estrelas | Tamanho | Prós | Contras |
|---|---|---|---|---|---|---|
| https://github.com/shadcnstore/shadcn-dashboard-landing-template (Chronicle, grátis) | MIT | 2026-12-02 | 1.300 | 9,0 MB | README lista telas de usuários (lista e detalhe), calendário e widgets de gráfico; tema e modo escuro; dados fixos e simulados | Templates de negócio e Pro são pagos; calendário e relatório no código: NÃO CONFIRMADO |
| https://github.com/Kiranism/next-shadcn-dashboard-starter | MIT | 2026-12-08 | 7.360 | 5,5 MB | Tabelas com busca, filtro e paginação; kanban com arrastar e soltar (fila) | Auth com Clerk (limite do plano grátis: NÃO CONFIRMADO); calendário não citado no README; visual shadcn padrão, pode ficar genérico |
| https://github.com/TailAdmin/free-nextjs-admin-dashboard | MIT | 2026-11-17 | 2.605 | 17,3 MB | Visual próprio em Tailwind; página de calendário (changelog) | Grátis: 1 dashboard; Pro é pago (7 dashboards); lista e detalhe no grátis: NÃO CONFIRMADO |

**Recomendação:** **adaptar partes** do Chronicle (lista, detalhe, calendário, gráficos), trocando a identidade visual para não ficar genérico. Kiranism serve de referência para a fila (kanban).

## B. Agente LangGraph em Python com transbordo (interrupt e retomada)

| Repositório | Licença | Último push | Estrelas | Tamanho | Prós | Contras |
|---|---|---|---|---|---|---|
| https://github.com/langchain-ai/langgraph (pasta `examples/human_in_the_loop`) | MIT | 2026-12-09 | 46.047 | 523 MB (repo inteiro) | Oficial; padrão de interrupt e retomada | A pasta tem só 1 notebook (`wait-user-input.ipynb`); repositório inteiro é grande |
| https://github.com/vionarion/langgraph-oncall-agent | MIT | 2026-12-03 | 0 | 42 KB | Pausa para aprovação humana antes de ação que altera estado | Projeto de portfólio sem estrelas; testes e execução: NÃO CONFIRMADO |
| https://github.com/MuhammadAhmadRajpoot/langgraph-support-agents | MIT | 2026-10-15 | 0 | 322 KB | Usa Groq; FastAPI; interrupt; CI no README | Sem estrelas; demo de loja com SQLite; como faz transbordo: NÃO CONFIRMADO |

**Recomendação:** **só estudar**. Use a doc e o notebook oficiais como base do interrupt e da retomada; os outros dois são referência de estrutura, não dependência.

## C. Avaliação com juiz LLM (pytest/CI, aceita Groq)

| Repositório | Licença | Último push | Estrelas | Tamanho | Prós | Contras |
|---|---|---|---|---|---|---|
| https://github.com/confident-ai/deepeval | Apache-2.0 | 2026-12-04 | 20.159 | 275 MB | Roda como pytest; métrica G-Eval (juiz LLM); README aponta para modelo customizado | Nuvem Confident AI é opcional, mas a doc pede login para relatórios; Groq: NÃO CONFIRMADO |
| https://github.com/langchain-ai/openevals | MIT | 2026-12-09 | 1.267 | 4,5 MB | Avaliadores prontos com juiz LLM; Python | Doc de pytest passa pelo runner do LangSmith (uso sem chave e cota grátis: NÃO CONFIRMADO); Groq: NÃO CONFIRMADO |
| https://github.com/promptfoo/promptfoo | MIT | 2026-12-09 | 28.193 | 840 MB | Roda em CI; asserções com juiz LLM; configuração declarativa | É CLI em Node, não pytest; Groq não aparece no README: NÃO CONFIRMADO |

**Recomendação:** **usar como dependência** o deepeval (pytest nativo, Apache-2.0), após confirmar que Groq funciona por modelo customizado. Se não funcionar, openevals. Promptfoo fica fora do pytest.

## D. Componente de chat React/Next com API Python própria

| Repositório | Licença | Último push | Estrelas | Tamanho | Prós | Contras |
|---|---|---|---|---|---|---|
| https://github.com/assistant-ui/assistant-ui | MIT | 2026-12-09 | 13.603 | 278 MB | Componentes de chat em React; adaptador LangGraph; aprovação humana inline | Monorepo grande; ligação com API Python própria: NÃO CONFIRMADO |
| https://github.com/ibelick/prompt-kit | MIT | 2026-09-28 | 3.204 | 648 KB | Componentes de chat sem backend; código copiável no estilo shadcn | Só visual; streaming e estado ficam com o projeto |
| https://github.com/vercel/ai | Apache-2.0 | 2026-12-09 | 28.470 | 493 MB | Hook `useChat` com transporte customizável; mantido pela Vercel | Biblioteca de estado, não visual; exige que a API Python gere o formato de stream do SDK: NÃO CONFIRMADO |

**Recomendação:** **adaptar partes** do prompt-kit (visual, MIT, citar a origem no README) e usar `vercel/ai` como dependência para o estado. Se quiser pronto, assistant-ui, mas com mais acoplamento ao backend.

---

Data da consulta: 2026-12-09.

## Escolhas (2026-12-09)

Escolhas do Ewerton. Onde elas divergem das recomendações acima, prevalece esta seção.

- **A. Painel:** adaptar partes do Chronicle (shadcnstore, MIT), na versão Next.js.
- **B. Transbordo:** só estudar a documentação oficial do LangGraph. Nenhum repositório de exemplo vira dependência.
- **C. Avaliação:** juiz LLM próprio com pytest, sem framework. Deepeval e openevals ficam de fora (substitui a recomendação da seção C).
- **D. Chat:** adaptar componentes do prompt-kit (MIT), sem `vercel/ai` (substitui a recomendação da seção D). API em requisição e resposta simples, sem streaming na demo.
- **Cópia de código:** ao copiar código, manter o aviso de licença MIT e citar a origem no README.
