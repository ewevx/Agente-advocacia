import pytest
from fastapi.testclient import TestClient

from agent import messages
from agent.api import app, get_agent
from agent.graph import Agent
from agent.llm.client import FakeLLMClient, LLMTimeout
from agent.state import Deps


@pytest.fixture
def client():
    agent = Agent(Deps(llm=FakeLLMClient([LLMTimeout("t"), LLMTimeout("t")])))
    app.dependency_overrides[get_agent] = lambda: agent
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_chat_keeps_the_conversation(client):
    first = client.post("/chat", json={"mensagem": "oi"}).json()
    assert first["resposta"].startswith(messages.ASSISTANT_PREFIX)
    assert first["status"] == "transbordado"
    body = {"conversa_id": first["conversa_id"], "mensagem": "oi"}
    second = client.post("/chat", json=body).json()
    assert second["resposta"] == messages.ALREADY_WITH_TEAM_FAILURE


@pytest.mark.parametrize(
    "body",
    [{"mensagem": "   "}, {"mensagem": "a" * 2001}, {"mensagem": "oi", "conversa_id": "a b"}],
)
def test_chat_rejects_bad_input(client, body):
    assert client.post("/chat", json=body).status_code == 422
