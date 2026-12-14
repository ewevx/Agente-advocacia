"""Opt-out and messages that arrive after it."""

from agent import messages
from agent.state import STATUS_CLOSED, AgentState


def encerrar(state: AgentState) -> dict:
    return {
        "resposta": messages.OPT_OUT,
        "status": STATUS_CLOSED,
        "optout": True,
        "do_modelo": False,
    }


def apos_encerramento(state: AgentState) -> dict:
    text = messages.CLOSED_FAILURE if state.get("falha") else messages.CLOSED
    return {"resposta": text, "do_modelo": False}
