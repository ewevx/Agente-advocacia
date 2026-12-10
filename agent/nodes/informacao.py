"""Answer from the retrieved passages only, with a citation built by code."""

from langgraph.runtime import Runtime

from agent import messages
from agent.llm.client import LLMError, LLMQuotaExhausted
from agent.llm.schemas import Chunk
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


def cite(chunks: list[Chunk]) -> str:
    """"Fonte: faq-geral › title", built from the retrieved ids, never from model text."""
    return "Fonte: " + "; ".join(f"{c.id.split('#')[0]} › {c.titulo}" for c in chunks)


def literal_reply(chunk: Chunk) -> str:
    """The passage itself, used when the model cannot be called."""
    return f"{chunk.texto}\n\n{cite([chunk])}\n\n{messages.DEGRADED_NOTICE}"


def _links(chunks: list[Chunk]) -> list[str]:
    return [link for c in chunks for link in extract_links(c.texto)]


def _without_model(state: AgentState, chunks: list[Chunk], high: float) -> dict:
    if chunks[0].score < high:
        return no_answer(state, failed=True)
    return {
        "resposta": literal_reply(chunks[0]),
        "do_modelo": False,
        "links_permitidos": _links(chunks[:1]),
    }


def informar(state: AgentState, runtime: Runtime[TurnContext]) -> dict:
    ctx = runtime.context
    settings = ctx.deps.settings
    chunks = ctx.deps.retriever(ctx.text, state.get("area", "indefinida"))  # best first
    if not chunks or chunks[0].score < settings.rag_low:
        return no_answer(state, failed=state.get("falha", False))  # no model call
    if state.get("degradado"):
        return _without_model(state, chunks, settings.rag_high)
    try:
        answer = ctx.deps.llm.respond(ctx.text, chunks)
    except LLMQuotaExhausted:
        return _without_model(state, chunks, settings.rag_high)
    except LLMError:
        return no_answer(state, failed=True)
    retrieved = {c.id: c for c in chunks}
    sources = list(dict.fromkeys(answer.fontes))
    if not answer.suportada or not answer.resposta.strip():
        return no_answer(state)
    # A source that was not retrieved blocks the whole reply.
    if not sources or not set(sources) <= retrieved.keys():
        return no_answer(state)
    parts = [answer.resposta.strip(), cite([retrieved[i] for i in sources])]
    if chunks[0].score < settings.rag_high and state.get("status") != STATUS_HANDED_OFF:
        parts.append(messages.PARTIAL_OFFER)
    return {
        "resposta": "\n\n".join(parts),
        "do_modelo": True,
        "fontes": sources,
        "fontes_recuperadas": list(retrieved),
        "links_permitidos": _links(chunks),
    }
