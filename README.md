# Agente de Atendimento para Advocacia

Agente de atendimento e painel de gestão para um escritório de advocacia fictício, a **Maré Alta Advocacia**.

> **Aviso:** todos os dados são simulados. O escritório, a equipe e os clientes não existem.

## Como rodar

Etapa 2.2: só uso local (sem autenticação e sem remoção de CPF/RG ainda). Use apenas mensagens fictícias.

Requer Python 3.12 ou mais novo.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m agent.rag.download_model   # cerca de 123 MB, uma vez
.venv\Scripts\python -m pytest -q          # sem rede e sem chave
if (-not (Test-Path .env)) { Copy-Item .env.example .env }   # preencha GROQ_API_KEY
.venv\Scripts\python -m uvicorn agent.api:app --host 127.0.0.1 --port 8000
```

`POST /chat` recebe `{"mensagem": "...", "conversa_id": "opcional"}` e devolve `conversa_id`, `resposta` e `status`.
Perguntas de informação são respondidas só com trechos da base, com a fonte; sem base suficiente, vão para a equipe. Os limiares da busca são provisórios (ver `docs/ARQUITETURA.md`, seção e).

## Busca na base

- Um trecho por seção `##` de `knowledge/`. O índice fica em `agent/rag/index/`, versionado.
- Depois de mudar `knowledge/`, regere o índice: `.venv\Scripts\python -m agent.rag.build_index` (um teste falha se esquecer).
- Scores das perguntas de calibração: `.venv\Scripts\python -m agent.rag.calibrate` (local, sem LLM).
- Memória da API: `.venv\Scripts\python -m agent.rag.measure_memory`.

### Modelo de embeddings

[intfloat/multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small), licença MIT, arquivo `onnx/model_qint8_avx512_vnni.onnx`, revisão `614241f622f53c4eeff9890bdc4f31cfecc418b3`. Os arquivos do modelo não vão para o Git: o script de download usa essa revisão e confere o SHA-256. Roda com `onnxruntime` (MIT), `sentencepiece` (Apache-2.0) e `numpy`.

## Agenda simulada (limites)

- **A agenda é simulada:** nenhuma consulta real é marcada, e toda confirmação ao cliente diz isso. Tudo é dado fictício.
- Consulta de 45 minutos, de hora em hora, das 8h às 17h, de segunda a sexta, no fuso de Recife. Não oferece horário no passado nem nas próximas 2 horas.
- **Feriados não são tratados:** um feriado em dia de semana é tratado como dia útil.
- Só há horários nos próximos 30 dias. Alguns horários aparecem ocupados por uma regra fixa (cerca de 1 em 4), só para parecer real; a regra está em `docs/ARQUITETURA.md`, seção c. Não há integração com agenda externa.
- O pedido de data e hora é lido por código (hoje, amanhã, dia da semana, `dd/mm`, "de manhã", "à tarde", "às 14h", "semana que vem"); o que o código não entende é perguntado de novo uma vez e, na segunda falha, vai para a equipe.
- Reiniciar o servidor perde o diálogo em andamento (a memória da conversa é do processo), mas não um agendamento já confirmado, que fica no banco.
