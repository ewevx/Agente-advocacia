"""Scheduling comes in step 2.5; until then the request goes to the team."""

from agent import messages
from agent.nodes.transbordo import transbordar
from agent.state import STATUS_HANDED_OFF, AgentState


def agendar(state: AgentState) -> dict:
    if state.get("status") == STATUS_HANDED_OFF:
        return {"resposta": messages.ALREADY_WITH_TEAM, "do_modelo": False}
    return transbordar(state)
