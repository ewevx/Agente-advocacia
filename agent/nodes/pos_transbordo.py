"""Short reply after a hand-off: raise the priority if needed, never discuss merit."""

from agent import messages
from agent.nodes.transbordo import flags, raise_priority
from agent.state import AgentState


def ja_com_a_equipe(state: AgentState) -> dict:
    found = flags(state)
    priority = state.get("prioridade")
    if found["prazo"]:
        priority = raise_priority(priority, "urgente")
    elif found["emocao"]:
        priority = raise_priority(priority, "alta")
    text = messages.ALREADY_WITH_TEAM_FAILURE if found["falha"] else messages.ALREADY_WITH_TEAM
    return {"resposta": text, "prioridade": priority, "do_modelo": False}
