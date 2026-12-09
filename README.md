# Agente de Atendimento para Advocacia

Agente de atendimento e painel de gestão para um escritório de advocacia fictício, a **Maré Alta Advocacia**.

> **Aviso:** todos os dados são simulados. O escritório, a equipe e os clientes não existem.

## Como rodar

Etapa 2.1: só uso local (sem autenticação e sem remoção de CPF/RG ainda). Use apenas mensagens fictícias.

Requer Python 3.11 ou mais novo.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest -q          # sem rede e sem chave
if (-not (Test-Path .env)) { Copy-Item .env.example .env }   # preencha GROQ_API_KEY
.venv\Scripts\python -m uvicorn agent.api:app --host 127.0.0.1 --port 8000
```

`POST /chat` recebe `{"mensagem": "...", "conversa_id": "opcional"}` e devolve `conversa_id`, `resposta` e `status`.
Como a busca na base ainda não existe, perguntas de informação são encaminhadas à equipe.
