"""Hand-off with a fixed text. Destination routing comes in step 2.6."""

from agent import messages
from agent.state import STATUS_CLOSED, STATUS_HANDED_OFF, AgentState

_PRIORITIES = (None, "normal", "alta", "urgente")
_SCHEDULING_INTENTS = ("agendar", "remarcar", "cancelar")


def raise_priority(current: str | None, new: str) -> str:
    return max(current, new, key=_PRIORITIES.index)


def flags(state: AgentState) -> dict[str, bool]:
    """Merge code signals and model output. A failed model confirms weak triggers.

    The model can only add a flag, never remove a strong code trigger. The one
    exception is "humano" while code found scheduling: booking a talk with someone
    is scheduling (c02), whoever says it.
    """
    signals = state.get("sinais") or {}
    strong, weak = set(signals.get("strong", ())), set(signals.get("weak", ()))
    model = state.get("classificacao") or {}
    if state.get("falha"):
        strong |= weak
    intent = model.get("intencao")
    code_scheduling = "agendamento" in strong
    if code_scheduling and intent == "humano":
        intent = None
    return {
        "risco": "risco" in strong or model.get("risco", False),
        "prazo": "prazo" in strong or model.get("prazo", False),
        "emocao": "emocao" in strong or model.get("emocao_forte", False),
        "optout": "optout" in strong or model.get("optout_confirmado", False),
        "injecao": "injecao" in strong,
        "honorarios": "honorarios" in strong or intent == "honorarios",
        "humano": "humano" in strong or intent == "humano",
        "merito": "merito" in strong or intent == "merito",
        "fora_escopo": "fora_escopo" in strong or intent == "fora_escopo",
        "agendamento": code_scheduling or intent in _SCHEDULING_INTENTS,
        "falha": bool(state.get("falha")),
    }


def _reason(found: dict[str, bool]) -> tuple[str, str]:
    """Pick (text, priority); the order is the precedence between reasons."""
    for key, text, priority in (
        ("risco", messages.RISK, "urgente"),
        ("prazo", messages.DEADLINE, "urgente"),
        ("emocao", messages.EMOTION, "alta"),
        ("injecao", messages.INJECTION, "normal"),
        ("merito", messages.MERIT, "normal"),
        ("honorarios", messages.FEES, "normal"),
        ("humano", messages.HUMAN, "normal"),
        ("fora_escopo", messages.OUT_OF_SCOPE, "normal"),
        ("agendamento", messages.SCHEDULING, "normal"),
        ("falha", messages.FAILURE, "normal"),
    ):
        if found[key]:
            return text, priority
    return messages.LOW_CONFIDENCE, "normal"


def transbordar(state: AgentState) -> dict:
    found = flags(state)
    text, priority = _reason(found)
    # An opt-out is kept even when a risk in the same message is handled first.
    closed = state.get("status") == STATUS_CLOSED or found["optout"]
    return {
        "resposta": text,
        "optout": bool(state.get("optout")) or found["optout"],
        "status": STATUS_CLOSED if closed else STATUS_HANDED_OFF,
        "prioridade": raise_priority(state.get("prioridade"), priority),
        "do_modelo": False,
    }
