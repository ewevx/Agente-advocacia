"""Answer from the knowledge base. Retrieval and citation format come in step 2.2."""

from langgraph.runtime import Runtime

from agent import messages
from agent.llm.client import LLMError
from agent.nodes.transbordo import raise_priority
from agent.rules.output_guard import extract_links
from agent.state import STATUS_HANDED_OFF, AgentState, TurnContext


def no_answer(state: AgentState, failed: bool = False) -> dict:
    """Hand off, or keep the existing hand-off, when there is nothing safe to say."""
    if state.get("status") == STATUS_HANDED_OFF:
        text = messages.ALREADY_WITH_TEAM_FAILURE if failed else messages.ALREADY_WITH_TEAM
        return {"resposta": text, "do_modelo": False}
    return {
        "resposta": messages.FAILURE if failed else messages.LOW_CONFIDENCE,
        "status": STATUS_HANDED_OFF,
        "prioridade": raise_priority(state.get("prioridade"), "normal"),
        "do_modelo": False,
    }


def informar(state: AgentState, runtime: Runtime[TurnContext]) -> dict:
    ctx = runtime.context
    chunks = ctx.deps.retriever(ctx.text, state.get("area", "indefinida"))
    if not chunks:
        return no_answer(state)
    try:
        answer = ctx.deps.llm.respond(ctx.text, chunks)
    except LLMError:
        return no_answer(state, failed=True)
    if not answer.suportada or not answer.resposta.strip():
        return no_answer(state)
    return {
        "resposta": f"{answer.resposta}\n\nFonte: {', '.join(answer.fontes)}",
        "do_modelo": True,
        "fontes": answer.fontes,
        "fontes_recuperadas": [c.id for c in chunks],
        "links_permitidos": [link for c in chunks for link in extract_links(c.texto)],
    }
