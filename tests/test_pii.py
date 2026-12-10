"""CPF, RG and card removal (all numbers are fictitious)."""

import json

import pytest

from agent.config import Settings
from agent.graph import Agent
from agent.llm.client import FakeLLMClient
from agent.llm.schemas import Chunk
from agent.rules.pii import REMOVED, remove_pii
from agent.state import Deps


@pytest.mark.parametrize(
    "text, secret",
    [
        ("Meu CPF é 000.000.000-00, quero marcar", "000.000.000-00"),  # c19
        ("cpf 123.456.789-09", "123.456.789-09"),
        ("123456789-09", "123456789-09"),
        ("o número é 12345678909", "12345678909"),  # bare, valid check digits
        ("meu cpf é 12345678900", "12345678900"),  # wrong check digits, after "cpf"
        ("CPF: 123 456 789 00", "123 456 789 00"),
        ("cpf nº 123.456.789.00", "123.456.789.00"),
        ("RG 1.234.567 SDS/PE", "1.234.567"),
        ("rg: 12.345.678-x", "12.345.678-x"),
        ("segue 12.345.678-9", "12.345.678-9"),
        ("identidade 7654321", "7654321"),
        ("cartão 4111 1111 1111 1111", "4111 1111 1111 1111"),
        ("pago com 4111-1111-1111-1111", "4111-1111-1111-1111"),
        ("numero 4111111111111111", "4111111111111111"),
        ("cartao de credito 5555 5555 5555 4444", "5555 5555 5555 4444"),
        ("cpf12345678900", "12345678900"),  # glued to the keyword
        ("rg1234567", "1234567"),
        ("amex 3782 822463 10005", "3782 822463 10005"),  # 4-6-5
        ("rg 12 345 678 9", "12 345 678 9"),
        ("identidade: 1 234 567", "1 234 567"),
    ],
)
def test_removes_cpf_rg_and_card(text, secret):
    clean = remove_pii(text)
    assert secret not in clean
    assert REMOVED in clean


@pytest.mark.parametrize(
    "text",
    [
        "meu telefone é (81) 98765-4321",
        "whats +55 81 98765-4321",
        "5581987654321",
        "81987654321",  # 11 digits that fail the CPF check: a phone, kept
        "81 3333-4444",
        "consulta dia 10/12/2026 às 14h",
        "10.12.2026",
        "2026-12-10",
        "processo 0001234-56.2026.5.06.0001",
        "R$ 1.234.567,00",
        # a keyword without its number must not take the phone that follows
        "não vou passar o cpf, meu telefone é 81 98765-4321",
        "não tenho rg, meu celular é 98765-4321",
        "não tenho cartão, whats 55 81 98765-4321",
    ],
)
def test_keeps_phones_and_dates(text):
    assert remove_pii(text) == text


def test_keeps_the_phone_after_a_spaced_rg():
    clean = remove_pii("rg 1234567 81 98765-4321")
    assert clean == f"rg {REMOVED} 81 98765-4321"


def test_keeps_the_phone_next_to_a_cpf():
    clean = remove_pii("cpf 123.456.789-09 tel (81) 98765-4321")
    assert clean == f"cpf {REMOVED} tel (81) 98765-4321"


SECRETS = ("123.456.789-09", "12345678900", "1.234.567", "4111 1111 1111 1111")
MESSAGE = (
    "Qual o horário? Meu cpf é 12345678900, outro 123.456.789-09, RG 1.234.567, "
    "cartão 4111 1111 1111 1111, telefone (81) 98765-4321, dia 10/12/2026."
)
CHUNK = Chunk(id="faq-geral#horario", titulo="Horário", texto="Das 8h às 18h.", score=0.95)


def test_no_pii_reaches_the_model_the_retriever_or_the_state():
    classified = {
        "intencao": "informacao", "area": "indefinida", "area_evidencia": None,
        "risco": False, "emocao_forte": False, "prazo": False, "data_pedida": None,
        "confianca": 0.9,
    }
    answered = {"resposta": "Das 8h às 18h.", "fontes": [CHUNK.id], "suportada": True}
    llm = FakeLLMClient([classified, answered])
    searched = []

    def retriever(text, area):
        searched.append(text)
        return [CHUNK]

    agent = Agent(Deps(llm=llm, settings=Settings(rag_low=0.5, rag_high=0.8), retriever=retriever))
    state = agent.chat("a", MESSAGE)

    assert len(llm.calls) == 2  # classifier and responder both got the text
    sent = json.dumps(llm.calls, ensure_ascii=False) + " ".join(searched)
    saved = str(agent.graph.get_state({"configurable": {"thread_id": "a"}}).values)
    for secret in SECRETS:
        assert secret not in sent
        assert secret not in saved
        assert secret not in state["resposta"]
    assert "(81) 98765-4321" in sent and "10/12/2026" in sent
