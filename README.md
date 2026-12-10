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
