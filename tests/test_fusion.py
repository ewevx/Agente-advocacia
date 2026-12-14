"""Code + model fusion with the real guard (fake model, fictitious messages)."""

from agent import messages
from agent.config import Settings
from agent.graph import Agent
from agent.llm.client import FakeLLMClient, LLMTimeout, TokenCounter
from agent.llm.schemas import Chunk
from agent.state import Deps

SETTINGS = Settings(rag_low=0.5, rag_high=0.8)
CHUNK = Chunk(id="faq-geral#horario", titulo="Horário", texto="Das 8h às 18h.", score=0.95)


def out(intencao="informacao", **changes):
    return {
        "intencao": intencao, "area": "indefinida", "area_evidencia": None, "risco": False,
        "emocao_forte": False, "prazo": False, "data_pedida": None, "confianca": 0.9,
        **changes,
    }


def make_agent(*script, llm=None):
    llm = llm or FakeLLMClient(script)
    return Agent(Deps(llm=llm, settings=SETTINGS, retriever=lambda t, a: [CHUNK])), llm


def test_strong_risk_never_waits_for_the_model():
    agent, llm = make_agent()
    state = agent.chat("a", "meu marido me bateu ontem")
    assert state["resposta"].endswith(messages.RISK)
    assert state["prioridade"] == "urgente"
    assert llm.calls == []


def test_model_cannot_drop_a_strong_trigger_after_hand_off():
    agent, _ = make_agent(out("humano"), out(risco=False, prazo=False))
    agent.chat("a", "oi")
    state = agent.chat("a", "a audiência é amanhã")  # prazo strong, model says no
    assert state["prioridade"] == "urgente"


def test_weak_risk_counts_when_the_model_fails():
    agent, _ = make_agent(LLMTimeout("t"))
    assert agent.chat("a", "sinto que não tem saída").get("resposta").endswith(messages.RISK)


def test_negated_risk_counts_when_the_model_fails():
    agent, _ = make_agent(LLMTimeout("t"))
    assert agent.chat("a", "não penso em me matar").get("resposta").endswith(messages.RISK)


def test_weak_risk_denied_by_the_model_is_not_risk():
    agent, _ = make_agent(out("informacao"), {"resposta": "x", "fontes": [CHUNK.id], "suportada": True})
    state = agent.chat("a", "tenho medo dele, qual o horário?")
    assert messages.RISK not in state["resposta"]


def test_model_raises_priority_on_a_weak_trigger():
    agent, _ = make_agent(out(emocao_forte=True))
    state = agent.chat("a", "não consigo parar de chorar")
    assert (state["resposta"], state["prioridade"]) == (
        f"{messages.ASSISTANT_PREFIX} {messages.EMOTION}",
        "alta",
    )


def test_model_adds_risk_the_code_missed():
    agent, _ = make_agent(out(risco=True))
    assert agent.chat("a", "meu namorado me espancou")["resposta"].endswith(messages.RISK)


def test_c02_booking_with_someone_is_scheduling_whatever_the_model_says():
    for model in (out("humano"), out("saudacao"), out("outro", confianca=0.3)):
        agent, llm = make_agent(model)
        text = "Queria marcar um horário para falar com uma pessoa da equipe"
        state = agent.chat("a", text)
        # Step 2.5: the agendamento node proposes slots, by code (the agenda is simulated).
        assert "Horários livres" in state["resposta"]
        assert messages.AGENDA_SIMULATED in state["resposta"]
        assert len(llm.calls) == 1  # the model still runs, to extract the date


def test_code_area_wins_over_the_model():
    model = out("merito", area="familia", area_evidencia="guarda")
    agent, _ = make_agent(model)
    assert agent.chat("a", "fui demitido, e a guarda?")["area"] == "indefinida"  # both
    agent, _ = make_agent(out("merito", area="familia", area_evidencia="demitido"))
    assert agent.chat("a", "fui demitido")["area"] == "trabalhista"


def test_model_fills_the_area_when_the_text_names_none():
    agent, _ = make_agent(out("merito", area="trabalhista", area_evidencia="meu patrão"))
    assert agent.chat("a", "meu patrão não pagou")["area"] == "trabalhista"


def test_area_is_kept_when_the_next_message_names_none():
    answered = {"resposta": "Das 8h às 18h.", "fontes": [CHUNK.id], "suportada": True}
    agent, _ = make_agent(out("humano"), out("informacao"), answered)
    agent.chat("a", "sobre minha pensão")
    assert agent.chat("a", "e o horário?")["area"] == "familia"


def test_degraded_mode_ignores_area_and_scheduling():
    llm = FakeLLMClient(counter=TokenCounter(limit=10, ratio=0.9))
    llm.counter.add(9)
    agent, _ = make_agent(llm=llm)
    state = agent.chat("a", "quero marcar, é sobre demissão")
    assert state["resposta"].startswith(f"{messages.ASSISTANT_PREFIX} {CHUNK.texto}")
    assert llm.calls == []


def test_degraded_mode_with_a_trigger_hands_off():
    llm = FakeLLMClient(counter=TokenCounter(limit=10, ratio=0.9))
    llm.counter.add(9)
    agent, _ = make_agent(llm=llm)
    state = agent.chat("a", "vocês acham que eu ganho?")  # weak merit counts as true
    assert state["status"] == "transbordado"
    assert CHUNK.texto not in state["resposta"]
