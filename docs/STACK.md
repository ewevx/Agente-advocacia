# STACK: confirmação dos planos grátis

Projeto com **dados simulados** (escritório fictício). Pesquisa feita em fontes oficiais em 2026-12-09. Nada foi instalado e a stack não foi alterada.

Legenda: **NÃO CONFIRMADO** = não encontrado em fonte oficial lida. Trechos entre aspas são citações das páginas.

## 1. Tabela de serviços

| Serviço | Uso no projeto | Limite grátis relevante | Exige cartão? | Risco para a demo | URL oficial | Data da consulta |
|---|---|---|---|---|---|---|
| Vercel Hobby | Painel Next.js + cron diário | 1.000.000 invocações de função/mês; 100 GB transferência rápida; cron: até 100 por projeto, no máximo 1x/dia, precisão ±59 min | NÃO CONFIRMADO | Termos: Hobby só para "uso pessoal ou não comercial". Doc de Schedules (pesquisa) cita cron a cada 15 min: conflito com a doc de cron | https://vercel.com/docs/plans/hobby ; https://vercel.com/docs/limits ; https://vercel.com/legal/terms | 2026-12-09 |
| Render (web service) | API Python do agente (LangGraph) | 512 MB RAM, 0,1 CPU; dorme após 15 min sem tráfego (~1 min para acordar); 750 h/workspace/mês; sem disco persistente; pode reiniciar "a qualquer momento" | NÃO CONFIRMADO | Sem ping: acordar a API manualmente antes da demo. Doc diz "Do not use them for production applications": uso só em demo | https://render.com/docs/free ; https://render.com/docs/faq ; https://render.com/pricing | 2026-12-09 |
| Supabase | Banco Postgres + pgvector | Free: banco de 500 MB (CPU compartilhada, 500 MB RAM); 5 GB egress; 1 GB storage; 50.000 MAU; máximo 2 projetos ativos | NÃO CONFIRMADO | Pausa: só no Free, "se um projeto Free recebe pouca atividade no banco por uma semana"; dados são mantidos. pgvector no Free: NÃO CONFIRMADO (doc não cita plano) | https://supabase.com/pricing ; https://supabase.com/kb/faqs/platform/free-project-pausing ; https://supabase.com/docs/guides/database/extensions/pgvector | 2026-12-09 |
| Groq API | Modelo do agente e do juiz | Plano grátis, por modelo (gpt-oss-120b, gpt-oss-20b e qwen3.8-27b): 30 RPM, 1K RPD, 8K TPM, 200K TPD. Fonte: painel Limits da conta | NÃO CONFIRMADO | Gargalo: 8K TPM e 200K TPD (ver seção 3). Limite de gasto só em plano pago | https://console.groq.com/settings/limits (painel, fonte dos números grátis) ; https://console.groq.com/docs/rate-limits ; https://console.groq.com/docs/spend-limits | 2026-12-09 |
| Gemini API | Reserva (provedor alternativo) | 3.8 Flash, 3.5 Flash-Lite e Embedding 2 sem custo no Free Tier. RPM/TPM/RPD: NÃO CONFIRMADO | NÃO CONFIRMADO. Página de limites cita "Set up billing" para subir de nível | Free: conteúdo usado "to provide, improve, and develop Google products" (termos, "Unpaid Services"). Pago: não usado. Usar só dados fictícios. Só reserva: confirmar limites antes de ativar | https://aistudio.google.com/docs/pricing ; https://aistudio.google.com/docs/rate-limits ; https://aistudio.google.com/docs/terms (redireciona de ai.google.dev) | 2026-12-09 |
| GitHub Actions | CI | Repositório público: runners padrão grátis (confirmado) | Não aplicável (repositório público) | Nenhum para o CI atual | https://docs.github.com/en/billing/managing-billing-for-github-actions/about-billing-for-github-actions ; https://github.com/pricing | 2026-12-09 |
| Telegram Bot API | Canal da Fase 5 | ~30 mensagens/s em broadcast; 1 msg/s por chat; 20 msg/min em grupo; excesso gera erro 429. Broadcast pago (até 1.000 msg/s) exige 100 mil Stars e 100 mil MAU | NÃO CONFIRMADO | Baixo para demo | https://core.telegram.org/bots/faq ; https://core.telegram.org/bots/api | 2026-12-09 |
| LangGraph | Orquestração do agente | Biblioteca core: **MIT**, "Copyright (c) 2024 LangChain, Inc." (confirmado). Roda sem serviço pago: NÃO CONFIRMADO. Agent Server: licença NÃO CONFIRMADO (fonte secundária cita Elastic-2.0) | Não aplicável (biblioteca) | Não usar Agent Server/LangSmith sem revisar licença e cota | https://github.com/langchain-ai/langgraph/blob/main/LICENSE ; https://pypi.org/project/langgraph/ | 2026-12-09 |

## 2. Embeddings (decidido)

- **Modelo ONNX rodando na própria API** (Render), para a base e para a pergunta.
- **Carga inicial** da base gerada localmente.
- **Modelo:** `intfloat/multilingual-e5-small`, int8, revisão `614241f`. **Licença MIT**, conforme a [página do modelo](https://huggingface.co/intfloat/multilingual-e5-small) (consulta em 2026-12-10).
- **Bibliotecas:** `onnxruntime` (MIT), `sentencepiece` (Apache-2.0), `numpy`.
- **Memória nos 512 MB:** medida em 2026-12-10 no Windows 11 (não no Linux do Render): processo do `uvicorn` com 278 MiB residentes, pico de 329 MiB.

## 3. Orçamento de tokens (medido, 2026-12-10)

Modelos propostos (Groq, plano grátis):
- **Agente:** `openai/gpt-oss-120b`.
- **Juiz (menor):** `openai/gpt-oss-20b`.
- **Reserva:** Gemini (a confirmar; ver seção 5).
- `qwen3.8-27b` tem o mesmo limite, sem papel definido.

### Medido

`scripts/measure_tokens.py` em 2026-12-10, `openai/gpt-oss-120b`, esforço de raciocínio baixo, mensagens fictícias, uma amostra de cada chamada, com trechos recuperados pela busca. Todas terminaram com `finish_reason=stop`.

| chamada | entrada | saída (inclui raciocínio) | raciocínio | total |
|---|---|---|---|---|
| classificador, mensagem curta | 543 | 113 | 45 | 656 |
| classificador, mensagem longa | 568 | 152 | 60 | 720 |
| respondedor, top-3 recuperado (horário) | 533 | 88 | 15 | 621 |
| respondedor, 3 maiores trechos da base | 618 | 147 | 88 | 765 |

### Por turno

| turno | chamadas | tokens |
|---|---|---|
| resolvido só pelo código | 0 | 0 (pelo desenho) |
| só classificação | 1 | 656 a 720 |
| informação (classificador + respondedor), 3 turnos completos | 2 | 1.207 a 1.309 |
| informação com os 3 maiores trechos (soma de 720 + 765) | 2 | até 1.485 |

Não medido: nova tentativa por JSON inválido e pós-transbordo.

### Contas (calculadas das medidas)

Cota de 200.000 tokens/dia (TPD):
- Conversa de 6 turnos: 6 × 656 a 1.309 ≈ 3.900 a 7.900 tokens ≈ **25 a 50 conversas/dia**. Com os maiores trechos (1.485 por turno), cerca de **22**.
- Cenário de avaliação e juiz: **não medidos**. O agente e as conversas consomem a mesma cota.
- Limite por minuto (8K TPM): com o maior turno completo medido (1.309), cerca de **6 turnos de informação** (5 com os maiores trechos, 1.485) ou **11 turnos só de classificação** (720) por minuto. A avaliação precisa de pausas.

## 4. Como contornar (só soluções grátis e permitidas)

- **Render dormindo:** sem ping automático. Acordar a API manualmente antes da demo e avisar que pode haver ~1 min de cold start.
- **Pausa do Supabase:** o KB diz que "poucas requisições por dia costumam bastar", sem garantia. Uma requisição real do app por dia (cron) cobre o caso. Ping sintético: NÃO CONFIRMADO se conta como atividade.
- **Cron diário da Vercel:** 1x/dia é o limite do Hobby pela doc de cron, então cabe. Evitar frequência maior até resolver o conflito de docs.
- **Limite diário do LLM:** cache de respostas (CLAUDE.md: testar com cache), teto de requisições no código, reserva Gemini, e avaliação com LLM só com confirmação (CLAUDE.md: cota).

## 5. Decisões pendentes

1. **Limites do Gemini** (RPM/TPM/RPD) antes de ativar a reserva.
2. **Conferir no Linux do Render** a memória e os scores da busca antes da demo (etapa 6.1).
