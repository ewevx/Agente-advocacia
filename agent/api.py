"""HTTP API. Local use only in this step: no authentication.

CPF, RG and card numbers are removed in Agent.chat before anything reads the text.
"""

import uuid
from contextlib import asynccontextmanager
from functools import lru_cache

from fastapi import Depends, FastAPI
from pydantic import BaseModel, ConfigDict, Field

from agent.config import Settings, groq_api_key, load_settings
from agent.graph import Agent
from agent.data.sqlite_repo import SqliteRepo
from agent.llm.client import GroqLLMClient
from agent.rag.embedder import OnnxEmbedder
from agent.rag.retriever import Retriever
from agent.rules.triggers import detect
from agent.state import Deps


@asynccontextmanager
async def lifespan(app: FastAPI):
    agent = get_agent()  # load the model and the index at startup, not on the first message
    agent.deps.repo.apagar_antigas()  # retention also runs on every write
    yield


app = FastAPI(title="Maré Alta - assistente virtual (dados simulados)", lifespan=lifespan)


class ChatRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    conversa_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    mensagem: str = Field(min_length=1, max_length=Settings.max_message_chars)


class ChatResponse(BaseModel):
    conversa_id: str
    resposta: str
    status: str


@lru_cache
def get_agent() -> Agent:
    settings = load_settings()
    llm = GroqLLMClient(api_key=groq_api_key(), settings=settings)
    retriever = Retriever(OnnxEmbedder())
    repo = SqliteRepo(settings.db_path)
    return Agent(
        Deps(llm=llm, settings=settings, guard=detect, retriever=retriever, repo=repo)
    )


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest, agent: Agent = Depends(get_agent)) -> ChatResponse:
    conversa_id = request.conversa_id or uuid.uuid4().hex
    state = agent.chat(conversa_id, request.mensagem)
    return ChatResponse(
        conversa_id=conversa_id, resposta=state["resposta"], status=state["status"]
    )
