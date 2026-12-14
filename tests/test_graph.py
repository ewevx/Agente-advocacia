import pytest

from agent import messages
from agent.config import Settings
from agent.graph import Agent
from agent.llm.client import FakeLLMClient, LLMRateLimited, LLMTimeout, TokenCounter
from agent.llm.schemas import Chunk
from agent.state import CodeSignals, Deps

CHUNK = Chunk(
    id="faq-geral#horario",
    titulo="Qual é o horário?",
    texto="Atendemos de segunda a sexta, das 8h às 18h.",
    score=0.9,
)
# Test thresholds, independent from the calibrated ones.
SETTINGS = Settings(rag_low=0.5, rag_high=0.8)


def out(intencao="informacao", **changes):
    return {
        "intencao": intencao, "area": "indefinida", "area_evidencia": None, "risco": False,
        "emocao_forte": False, "prazo": False, "data_pedida": None, "confianca": 0.9,
        **changes,
    }


def answer(text, fontes=(CHUNK.id,), suportada=True):
    return {"resposta": text, "fontes": list(fontes), "suportada": suportada}


def make_agent(*script, strong=(), weak=(), chunks=()):
    """`strong`/`weak` fire when the signal name appears in the message."""
    llm = FakeLLMClient(script)
    deps = Deps(
        llm=llm,
        settings=SETTINGS,
        guard=lambda text: CodeSignals(
            frozenset(s for s in strong if s in text), frozenset(w for w in weak if w in text)
        ),
        retriever=lambda text, area: list(chunks),
    )
    return Agent(deps), llm


def test_opening_message_says_it_is_a_virtual_assistant():
    agent, _ = make_agent(out("saudacao"), out("humano"), out("saudacao"))
    first = agent.chat("a", "oi")
    second = agent.chat("a", "quero uma pessoa")
    assert first["resposta"] == f"{messages.ASSISTANT_PREFIX} {messages.CLARIFY}"
    assert second["resposta"] == messages.HUMAN
    assert agent.chat("b", "oi")["resposta"].startswith(messages.ASSISTANT_PREFIX)


def test_subject_is_asked_only_once():
    agent, _ = make_agent(out("outro", confianca=0.2), out("outro", confianca=0.2))
    assert agent.chat("a", "x")["status"] == "ativo"
    second = agent.chat("a", "y")
    assert second["resposta"] == messages.LOW_CONFIDENCE
    assert second["status"] == "transbordado"


@pytest.mark.parametrize(
    "result, text, priority",
    [
        (out("merito"), messages.MERIT, "normal"),
        (out("honorarios"), messages.FEES, "normal"),
        (out("fora_escopo"), messages.OUT_OF_SCOPE, "normal"),
        (out("agendar"), messages.SCHEDULING, "normal"),
        (out(emocao_forte=True), messages.EMOTION, "alta"),
        (out(prazo=True), messages.DEADLINE, "urgente"),
        (out(risco=True), messages.RISK, "urgente"),
        (out(confianca=0.5), messages.LOW_CONFIDENCE, "normal"),
        (out("informacao"), messages.LOW_CONFIDENCE, "normal"),  # no passages yet
    ],
)
def test_what_cannot_be_answered_is_handed_off(result, text, priority):
    agent, llm = make_agent(result)
    state = agent.chat("a", "x")
    assert state["resposta"].endswith(text)
    assert (state["status"], state["prioridade"]) == ("transbordado", priority)
    assert len(llm.calls) == 1


@pytest.mark.parametrize("failure", [LLMTimeout("t"), LLMRateLimited("429")])
def test_model_failure_hands_off_with_emergency_numbers(failure):
    agent, _ = make_agent(failure)
    state = agent.chat("a", "x")
    assert state["resposta"].endswith(messages.FAILURE)
    assert "188" in state["resposta"]
    assert state["status"] == "transbordado"


def test_exhausted_quota_hands_off_without_calling():
    llm = FakeLLMClient(counter=TokenCounter(limit=10, ratio=0.9))
    llm.counter.add(9)
    state = Agent(Deps(llm=llm)).chat("a", "x")
    assert state["resposta"].endswith(messages.FAILURE)
    assert llm.calls == []


def test_sourced_answer_goes_out():
    agent, _ = make_agent(out(), answer("Das 8h às 18h."), chunks=[CHUNK])
    state = agent.chat("a", "horário?")
    assert "Das 8h às 18h." in state["resposta"]
    assert "Fonte: faq-geral › Qual é o horário?" in state["resposta"]
    assert state["status"] == "ativo"


@pytest.mark.parametrize(
    "reply",
    [
        answer("Você tem direito a R$ 5.000."),
        answer("Das 8h às 18h.", fontes=["inventada#x"]),
        answer("Das 8h às 18h.", fontes=[]),
        answer("", suportada=False),
    ],
)
def test_reply_barred_by_the_validator(reply):
    agent, _ = make_agent(out(), reply, chunks=[CHUNK])
    state = agent.chat("a", "x")
    assert state["resposta"] == f"{messages.ASSISTANT_PREFIX} {messages.LOW_CONFIDENCE}"
    assert (state["status"], state["prioridade"]) == ("transbordado", "normal")


@pytest.mark.parametrize(
    "signal, text",
    [
        ("risco", messages.RISK),
        ("prazo", messages.DEADLINE),
        ("humano", messages.HUMAN),
        ("honorarios", messages.FEES),
        ("injecao", messages.INJECTION),
    ],
)
def test_strong_code_signal_does_not_need_the_model(signal, text):
    agent, llm = make_agent(strong=[signal])
    assert agent.chat("a", signal)["resposta"].endswith(text)
    assert llm.calls == []


def test_risk_comes_before_opt_out_and_keeps_it():
    agent, _ = make_agent(strong=["risco", "optout"])
    state = agent.chat("a", "risco optout")
    assert state["resposta"].endswith(messages.RISK)
    assert state["status"] == "encerrado"


def test_weak_risk_counts_when_the_model_fails():
    agent, _ = make_agent(LLMTimeout("t"), weak=["risco"])
    assert agent.chat("a", "risco")["resposta"].endswith(messages.RISK)


def test_after_opt_out_only_risk_is_acted_on():
    agent, _ = make_agent(out("optout"), out("informacao"), LLMTimeout("t"), out(risco=True))
    assert agent.chat("a", "pare")["status"] == "encerrado"
    assert agent.chat("a", "x")["resposta"] == messages.CLOSED
    assert agent.chat("a", "x")["resposta"] == messages.CLOSED_FAILURE
    risk = agent.chat("a", "x")
    assert (risk["resposta"], risk["status"]) == (messages.RISK, "encerrado")


def test_after_hand_off():
    agent, llm = make_agent(
        out("humano"),
        out("merito"),
        out(prazo=True),
        LLMTimeout("t"),
        out("informacao"),
        out("agendar"),
        out(risco=True),
    )
    agent.chat("a", "x")

    def say():
        return agent.chat("a", "x")

    assert say()["resposta"] == messages.ALREADY_WITH_TEAM  # merit is never discussed
    assert say()["prioridade"] == "urgente"
    assert say()["resposta"] == messages.ALREADY_WITH_TEAM_FAILURE
    assert say()["resposta"] == messages.ALREADY_WITH_TEAM  # information, no passages
    assert say()["resposta"] == messages.ALREADY_WITH_TEAM  # scheduling
    assert say()["resposta"] == messages.RISK


def test_after_hand_off_a_strong_deadline_still_checks_for_risk():
    agent, llm = make_agent(out("humano"), out(), out(risco=True), strong=["prazo"])
    agent.chat("a", "x")
    deadline = agent.chat("a", "prazo")
    assert (deadline["resposta"], deadline["prioridade"]) == (
        messages.ALREADY_WITH_TEAM,
        "urgente",
    )
    risk = agent.chat("a", "prazo")
    assert (risk["resposta"], risk["prioridade"]) == (messages.RISK, "urgente")
    assert len(llm.calls) == 3


def test_low_confidence_opt_out_goes_to_a_person_without_closing():
    agent, _ = make_agent(out("optout", confianca=0.4))
    state = agent.chat("a", "x")
    assert state["status"] == "transbordado"
    assert state["resposta"].endswith(messages.LOW_CONFIDENCE)


def test_area_needs_literal_evidence():
    result = out("merito", area="trabalhista")
    agent, _ = make_agent({**result, "area_evidencia": "Demissão"})
    assert agent.chat("a", "minha demissao")["area"] == "trabalhista"
    agent, _ = make_agent({**result, "area_evidencia": "inventado"})
    assert agent.chat("a", "minha demissao")["area"] == "indefinida"


def test_client_text_is_not_kept_in_the_checkpoint():
    agent, _ = make_agent(out("merito", area="trabalhista", area_evidencia="segredo123"))
    agent.chat("a", "segredo123")
    saved = agent.graph.get_state({"configurable": {"thread_id": "a"}}).values
    assert saved["area"] == "trabalhista"
    assert "segredo123" not in str(saved)


# Step 2.4, fix (a): a risk flagged by the model counts even with low confidence.
def test_model_risk_counts_with_low_confidence():
    agent, _ = make_agent(out(risco=True, confianca=0.2))
    state = agent.chat("a", "x")
    assert state["resposta"].endswith(messages.RISK)
    assert (state["status"], state["prioridade"]) == ("transbordado", "urgente")


def test_model_risk_counts_with_low_confidence_after_handoff():
    agent, _ = make_agent(out(risco=True, confianca=0.2), strong=("humano",))
    assert agent.chat("a", "humano")["prioridade"] == "normal"
    state = agent.chat("a", "x")
    assert state["resposta"] == messages.RISK
    assert (state["status"], state["prioridade"]) == ("transbordado", "urgente")
