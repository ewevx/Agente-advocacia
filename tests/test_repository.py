"""Storage (step 2.4): restart keeps the status, no PII in the file, 30-day retention."""

import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from agent import api, messages
from agent.config import load_settings
from agent.data.repository import (
    AUTHOR_ASSISTANT,
    AUTHOR_CLIENT,
    Contato,
    Conversa,
    Repositorio,
)
from agent.data.sqlite_repo import SqliteRepo
from agent.graph import Agent
from agent.llm.client import FakeLLMClient
from agent.state import Deps


def out(intencao="saudacao", **changes):
    return {
        "intencao": intencao, "area": "indefinida", "area_evidencia": None, "risco": False,
        "emocao_forte": False, "prazo": False, "data_pedida": None, "confianca": 0.9,
        **changes,
    }


class Clock:
    """A clock the test moves by hand."""

    def __init__(self):
        self.now = datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now

    def advance(self, **kwargs):
        self.now += timedelta(**kwargs)


@pytest.fixture
def db(tmp_path):
    return tmp_path / "runtime" / "agente.db"  # the folder does not exist yet


def agent_on(path, *script, clock=None):
    repo = SqliteRepo(path, clock=clock) if clock else SqliteRepo(path)
    return Agent(Deps(llm=FakeLLMClient(script), repo=repo)), repo


def dump(path) -> str:
    """Every cell of every table, as text."""
    con = sqlite3.connect(path)
    try:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        rows = [r for t in tables for r in con.execute(f"SELECT * FROM {t}")]
    finally:
        con.close()
    return "\n".join(str(cell) for row in rows for cell in row)


def test_the_repository_is_an_interface():
    assert issubclass(SqliteRepo, Repositorio)
    with pytest.raises(TypeError):
        Repositorio()


def test_database_folder_is_created_and_conversation_roundtrip(db):
    repo = SqliteRepo(db)
    assert repo.ler_conversa("c1") is None
    row = Conversa("c1", "transbordado", "alta", "Camila Duarte", True)
    repo.gravar_conversa(row)
    assert repo.ler_conversa("c1") == row
    repo.gravar_conversa(Conversa("c1", "encerrado"))
    assert repo.ler_conversa("c1") == Conversa("c1", "encerrado", None, None, False)
    repo.close()


def test_messages_come_back_in_order_and_limit_keeps_the_last(db):
    repo = SqliteRepo(db)
    for i in range(5):
        repo.gravar_mensagem("c1", AUTHOR_CLIENT, f"m{i}")
    repo.gravar_mensagem("outra", AUTHOR_CLIENT, "x")
    assert [m.texto for m in repo.ler_mensagens("c1")] == ["m0", "m1", "m2", "m3", "m4"]
    assert [m.texto for m in repo.ler_mensagens("c1", limite=2)] == ["m3", "m4"]
    assert repo.ler_mensagens("vazia") == []
    repo.close()


# Step 2: restart keeps the conversation status
def test_restart_does_not_bring_a_handed_off_conversation_back_to_active(db):
    first, repo1 = agent_on(db)
    state = first.chat("a", "quero falar com atendente")  # strong trigger, no model call
    assert (state["status"], state["prioridade"]) == ("transbordado", "normal")
    repo1.close()

    second, repo2 = agent_on(db, out("saudacao"))  # new instance, same database
    state = second.chat("a", "oi")
    assert state["status"] == "transbordado"
    assert state["prioridade"] == "normal"
    assert state["resposta"].endswith(messages.ALREADY_WITH_TEAM)
    repo2.close()


def test_restart_keeps_the_raised_priority(db):
    first, repo1 = agent_on(db, out("saudacao", risco=True))
    assert first.chat("a", "oi")["prioridade"] == "urgente"
    repo1.close()
    second, repo2 = agent_on(db, out("saudacao"))
    assert second.chat("a", "oi")["prioridade"] == "urgente"
    repo2.close()


def test_restart_keeps_an_opt_out(db):
    first, repo1 = agent_on(db)
    state = first.chat("a", "quero parar de receber")
    assert (state["status"], state["optout"]) == ("encerrado", True)
    assert repo1.ler_conversa("a").optout is True
    repo1.close()
    second, repo2 = agent_on(db, out("saudacao"))
    state = second.chat("a", "oi")
    assert state["status"] == "encerrado"
    assert state["resposta"].endswith(messages.CLOSED)
    repo2.close()


def test_the_repository_wins_over_the_graph_memory(db):
    agent, repo = agent_on(db, out("saudacao"))
    repo.gravar_conversa(Conversa("a", "transbordado", "urgente", "Camila Duarte"))
    state = agent.chat("a", "oi")
    assert state["status"] == "transbordado"
    assert (state["prioridade"], state["destino"]) == ("urgente", "Camila Duarte")
    assert repo.ler_conversa("a").destino == "Camila Duarte"  # kept, not erased
    repo.close()


def test_opt_out_together_with_risk_is_recorded(db):
    agent, repo = agent_on(db)
    state = agent.chat("a", "quero me matar, parar de receber")
    assert state["resposta"].endswith(messages.RISK)
    assert repo.ler_conversa("a") == Conversa("a", "encerrado", "urgente", None, True)
    repo.close()


def test_a_conversation_without_opt_out_is_not_marked(db):
    agent, repo = agent_on(db)
    agent.chat("a", "quero falar com atendente")
    assert repo.ler_conversa("a").optout is False
    repo.close()


# Step 3: PII never reaches the database
PII_TEXTS = [
    "meu cpf é 123.456.789-09 e quero marcar",
    "rg 12.345.678-9, quero marcar",
    "cartão 4111 1111 1111 1111, quero marcar",
    "cpf 12345678909, quero marcar",
    "o número 529.982.247-25 é meu, quero marcar",
]
RAW_PII = ["12345678909", "12.345.678-9", "123456789", "4111", "52998224725"]


def test_database_never_holds_cpf_rg_or_card(db):
    script = [out("agendar")] * len(PII_TEXTS)
    agent, repo = agent_on(db, *script)
    for text in PII_TEXTS:
        agent.chat("a", text)
    repo.close()
    stored = dump(db)
    raw_file = db.read_bytes().decode("latin-1")
    digits = "".join(c for c in stored if c.isdigit())
    for raw in ("12345678909", "123456789", "52998224725", "41111111", "1234567890"):
        assert raw not in digits
    for needle in ("123.456.789", "12.345.678", "529.982", "4111", "4111 1111"):
        assert needle not in stored and needle not in raw_file
    assert stored.count("[dado removido]") >= len(PII_TEXTS)


def test_client_message_is_stored_after_removal_with_the_marker(db):
    agent, repo = agent_on(db, out("agendar"))
    agent.chat("a", "meu cpf é 123.456.789-09 e quero marcar")
    stored = repo.ler_mensagens("a")
    assert [m.autor for m in stored] == [AUTHOR_CLIENT, AUTHOR_ASSISTANT]
    assert stored[0].texto == "meu cpf é [dado removido] e quero marcar"
    assert stored[1].texto.endswith(messages.SCHEDULING)
    repo.close()


# Step 4: retention, with an injectable clock
def test_messages_past_30_days_are_deleted_on_the_next_write(db):
    clock = Clock()
    repo = SqliteRepo(db, clock=clock)
    repo.gravar_mensagem("c1", AUTHOR_CLIENT, "antiga")
    clock.advance(days=29, hours=23)
    repo.gravar_mensagem("c1", AUTHOR_CLIENT, "nova")
    assert [m.texto for m in repo.ler_mensagens("c1")] == ["antiga", "nova"]
    clock.advance(hours=1, seconds=1)  # the first one is now 30 days + 1 s old
    repo.gravar_conversa(Conversa("c1", "ativo"))  # any write purges
    assert [m.texto for m in repo.ler_mensagens("c1")] == ["nova"]
    repo.close()


def test_exactly_30_days_is_kept_and_apagar_antigas_counts(db):
    clock = Clock()
    repo = SqliteRepo(db, clock=clock)
    repo.gravar_mensagem("c1", AUTHOR_CLIENT, "a")
    clock.advance(days=30)
    assert repo.apagar_antigas() == 0
    clock.advance(seconds=1)
    assert repo.apagar_antigas() == 1
    assert repo.ler_mensagens("c1") == []
    repo.close()


def test_purge_runs_when_the_repository_is_opened(db):
    clock = Clock()
    repo = SqliteRepo(db, clock=clock)
    repo.gravar_mensagem("c1", AUTHOR_CLIENT, "antiga")
    repo.close()
    clock.advance(days=31)
    reopened = SqliteRepo(db, clock=clock)
    assert reopened.ler_mensagens("c1") == []
    reopened.close()


def test_purge_keeps_the_conversation_row_and_the_contact(db):
    clock = Clock()
    repo = SqliteRepo(db, clock=clock)
    repo.gravar_conversa(Conversa("c1", "encerrado", optout=True))
    repo.gravar_mensagem("c1", AUTHOR_CLIENT, "x")
    clock.advance(days=40)
    repo.apagar_antigas()
    assert repo.ler_conversa("c1").optout is True  # the opt-out must keep being honored
    repo.close()


def test_deleted_text_leaves_the_file(db):
    clock = Clock()
    repo = SqliteRepo(db, clock=clock)
    repo.gravar_mensagem("c1", AUTHOR_CLIENT, "texto-que-sera-apagado-xyz")
    clock.advance(days=31)
    repo.apagar_antigas()
    repo.close()
    assert b"texto-que-sera-apagado-xyz" not in db.read_bytes()


def test_retention_through_the_agent(db):
    clock = Clock()
    first, repo = agent_on(db, out("saudacao"), clock=clock)
    first.chat("a", "oi")
    clock.advance(days=31)
    first.chat("b", "quero falar com atendente")
    assert repo.ler_mensagens("a") == []
    assert len(repo.ler_mensagens("b")) == 2
    repo.close()


# Step 9: the API and the database path
def test_database_path_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("AGENTE_DB_PATH", "outra/pasta/x.db")
    assert load_settings().db_path == "outra/pasta/x.db"
    monkeypatch.setenv("AGENTE_DB_PATH", "")
    assert load_settings().db_path == "runtime/agente.db"


def test_api_stores_the_conversation_in_the_file(db):
    repo = SqliteRepo(db)
    agent = Agent(Deps(llm=FakeLLMClient(), repo=repo))
    api.app.dependency_overrides[api.get_agent] = lambda: agent
    try:
        body = TestClient(api.app).post(
            "/chat", json={"mensagem": "quero falar com atendente, meu cpf 123.456.789-09"}
        ).json()  # the sync handler runs in another thread
    finally:
        api.app.dependency_overrides.clear()
    assert repo.ler_conversa(body["conversa_id"]).status == "transbordado"
    assert "123.456.789" not in dump(db)
    repo.close()


def test_api_startup_purges_old_messages(db, monkeypatch):
    clock = Clock()
    repo = SqliteRepo(db, clock=clock)
    repo.gravar_mensagem("c1", AUTHOR_CLIENT, "antiga")
    clock.advance(days=31)
    fake = SimpleNamespace(deps=SimpleNamespace(repo=repo))
    monkeypatch.setattr(api, "get_agent", lambda: fake)  # not the real model and index
    with TestClient(api.app):
        pass  # runs the lifespan
    assert repo.ler_mensagens("c1") == []
    repo.close()


# Decisions of 2026-12-14: contact erased on opt-out and with the last message
def _contact(repo, cid="c1"):
    repo.salvar_contato(Contato(cid, "Ana", telefone="81987654321"))


def test_opt_out_erases_the_contact_and_keeps_the_row(db):
    agent, repo = agent_on(db, out("saudacao"))
    agent.chat("a", "oi")
    _contact(repo, "a")
    state = agent.chat("a", "quero parar de receber")
    assert state["status"] == "encerrado"
    assert repo.ler_contato("a") is None
    assert repo.ler_conversa("a") == Conversa("a", "encerrado", None, None, True)
    repo.close()


def test_opt_out_together_with_risk_erases_the_contact(db):
    agent, repo = agent_on(db, out("saudacao"))
    agent.chat("a", "oi")
    _contact(repo, "a")
    agent.chat("a", "quero me matar, parar de receber")
    assert repo.ler_contato("a") is None
    assert repo.ler_conversa("a").optout is True
    repo.close()


def test_contact_is_kept_without_opt_out(db):
    agent, repo = agent_on(db, out("saudacao"))
    agent.chat("a", "oi")
    _contact(repo, "a")
    agent.chat("a", "quero falar com atendente")
    assert repo.ler_contato("a") is not None
    repo.close()


def test_contact_goes_with_the_last_message_at_30_days_and_1_second(db):
    clock = Clock()
    repo = SqliteRepo(db, clock=clock)
    repo.gravar_mensagem("c1", AUTHOR_CLIENT, "oi")
    _contact(repo)
    clock.advance(days=30)
    repo.apagar_antigas()
    assert repo.ler_contato("c1") is not None
    clock.advance(seconds=1)
    repo.apagar_antigas()
    assert repo.ler_mensagens("c1") == []
    assert repo.ler_contato("c1") is None
    repo.close()


def test_contact_stays_while_a_recent_message_exists(db):
    clock = Clock()
    repo = SqliteRepo(db, clock=clock)
    repo.gravar_mensagem("c1", AUTHOR_CLIENT, "antiga")
    _contact(repo)
    clock.advance(days=31)
    repo.gravar_mensagem("c1", AUTHOR_CLIENT, "recente")  # the write purges the old one
    assert [m.texto for m in repo.ler_mensagens("c1")] == ["recente"]
    assert repo.ler_contato("c1") is not None
    repo.close()


def test_deleted_contact_leaves_the_file(db):
    clock = Clock()
    repo = SqliteRepo(db, clock=clock)
    repo.gravar_mensagem("c1", AUTHOR_CLIENT, "oi")
    repo.salvar_contato(Contato("c1", "NomeSecretoQwz", email="segredo-qwz@exemplo.org"))
    clock.advance(days=31)
    repo.apagar_antigas()
    repo.close()
    data = db.read_bytes()
    assert b"NomeSecretoQwz" not in data and b"segredo-qwz" not in data


def test_opt_out_erased_contact_leaves_the_file(db):
    agent, repo = agent_on(db, out("saudacao"))
    agent.chat("a", "oi")
    repo.salvar_contato(Contato("a", "NomeSecretoQwz", telefone="81987654321"))
    agent.chat("a", "parar de receber")
    repo.close()
    data = db.read_bytes()
    assert b"NomeSecretoQwz" not in data and b"81987654321" not in data
