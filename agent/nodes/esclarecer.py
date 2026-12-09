"""Ask for the subject, once per conversation."""

from agent import messages
from agent.state import AgentState


def esclarecer(state: AgentState) -> dict:
    return {"resposta": messages.CLARIFY, "perguntou_assunto": True, "do_modelo": False}
