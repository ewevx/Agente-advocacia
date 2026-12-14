"""Router and graph. The order of the checks follows ARQUITETURA.md:

risk (any state) > opt-out > already handed off > other strong triggers > classifier
"""

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from agent import messages
from agent.data.repository import AUTHOR_ASSISTANT, AUTHOR_CLIENT, Conversa
from agent.nodes.agendamento import agendar
from agent.nodes.classificador import classificar
from agent.nodes.encerramento import apos_encerramento, encerrar
from agent.nodes.esclarecer import esclarecer
from agent.nodes.informacao import informar
from agent.nodes.pos_transbordo import ja_com_a_equipe
from agent.nodes.transbordo import flags, raise_priority, transbordar
from agent.rules.output_guard import check_output
from agent.rules.pii import remove_pii
from agent.state import (
    STATUS_ACTIVE,
    STATUS_CLOSED,
    STATUS_HANDED_OFF,
    AgentState,
    Deps,
    TurnContext,
)

_STRONG_HANDOFF = ("prazo", "humano", "honorarios", "injecao")
_MODEL_HANDOFF = ("prazo", "emocao", "merito", "honorarios", "humano", "fora_escopo")


def guarda(state: AgentState, runtime: Runtime[TurnContext]) -> dict:
    """Start the turn: clear the previous turn's data and run the code triggers.

    The area named in the text replaces the previous one; both areas named
    leaves it undefined. With no area word, the previous area is kept.
    """
    found = runtime.context.deps.guard(runtime.context.text)
    area = found.area if found.areas else state.get("area", "indefinida")
    # Status, priority, destination and opt-out come from the Repositorio, not only
    # from the checkpointer, which is empty after a restart.
    stored = runtime.context.deps.repo.ler_conversa(state["conversa_id"])
    if stored is not None:
        status = STATUS_CLOSED if stored.optout else stored.status
        persisted = {
            "prioridade": stored.prioridade,
            "destino": stored.destino,
            "optout": stored.optout,
        }
    else:
        status = state.get("status", STATUS_ACTIVE)
        persisted = {
            "prioridade": state.get("prioridade"),
            "destino": state.get("destino"),
            "optout": bool(state.get("optout")),
        }
    return {
        "turno": state.get("turno", 0) + 1,
        "status": status,
        **persisted,
        "area": area,
        "area_do_codigo": bool(found.areas),
        "sinais": {"strong": sorted(found.strong), "weak": sorted(found.weak)},
        "classificacao": None,
        "falha": False,
        "degradado": False,
        "resposta": "",
        "do_modelo": False,
        "fontes": [],
        "fontes_recuperadas": [],
        "links_permitidos": [],
    }


def route_by_code(state: AgentState) -> str:
    strong = set(state["sinais"]["strong"])
    if "risco" in strong:
        return "transbordo"
    if "optout" in strong:
        return "encerramento"
    # Closed and handed-off conversations still go to the classifier to detect risk.
    if state["status"] in (STATUS_CLOSED, STATUS_HANDED_OFF):
        return "classificador"
    if strong.intersection(_STRONG_HANDOFF):
        return "transbordo"
    return "classificador"


def route_by_model(state: AgentState, runtime: Runtime[TurnContext]) -> str:
    found = flags(state)
    model = state.get("classificacao")
    status = state["status"]

    if found["risco"]:
        return "transbordo"
    if status == STATUS_CLOSED:
        return "apos_encerramento"
    if model is None:  # model failure
        # Out of quota and no trigger at all: try a literal passage from the base.
        # Area and scheduling are not triggers here.
        triggers = set(state["sinais"]["strong"]) | set(state["sinais"]["weak"])
        if state.get("degradado") and not triggers - {"agendamento"}:
            return "informacao"
        return "pos_transbordo" if status == STATUS_HANDED_OFF else "transbordo"

    confident = model["confianca"] >= runtime.context.deps.settings.min_confidence
    intent = model["intencao"]
    if found["optout"]:
        return "encerramento"

    # A scheduling dialog in progress: the answer is part of it, whatever the model
    # thinks of a short reply ("sim", "terça"). Only the interruptions below leave it.
    if (state.get("agendamento") or {}).get("etapa") and not any(
        found[key] for key in _MODEL_HANDOFF
    ):
        return "agendamento"

    if status == STATUS_HANDED_OFF:
        if found["prazo"] or found["emocao"] or not confident:
            return "pos_transbordo"
        if intent == "informacao":
            return "informacao"
        return "agendamento" if found["agendamento"] else "pos_transbordo"

    if any(found[key] for key in _MODEL_HANDOFF):
        return "transbordo"
    # Scheduling found by code wins over the model's intent and confidence (c02).
    if "agendamento" in state["sinais"]["strong"]:
        return "agendamento"
    if (
        intent in ("saudacao", "outro")
        and state["area"] == "indefinida"
        and not state.get("perguntou_assunto")
    ):
        return "esclarecer"
    if not confident:
        return "transbordo"
    # A weak merit trigger denied by the model: only a sourced answer, never free text.
    if intent == "informacao" or "merito" in state["sinais"]["weak"]:
        return "informacao"
    if found["agendamento"]:
        return "agendamento"
    return "transbordo"


def saida(state: AgentState) -> dict:
    """Validate the reply and add the virtual-assistant notice to the first one."""
    update: dict = {}
    reply = state["resposta"]
    # A dialog not touched this turn was interrupted (risk, deadline, human, fees...):
    # it is abandoned and nothing was written.
    dialog = state.get("agendamento")
    if dialog and dialog.get("turno") != state["turno"]:
        update["agendamento"] = None
    violations = check_output(
        reply,
        from_model=state["do_modelo"],
        sources=state["fontes"],
        retrieved_ids=state["fontes_recuperadas"],
        allowed_links=state["links_permitidos"],
    )
    if violations:
        reply = messages.FAILURE if state.get("falha") else messages.LOW_CONFIDENCE
        if state["status"] == STATUS_ACTIVE:
            update["status"] = STATUS_HANDED_OFF
            update["prioridade"] = raise_priority(state.get("prioridade"), "normal")
    if state["turno"] == 1:
        reply = f"{messages.ASSISTANT_PREFIX} {reply}"
    update["resposta"] = reply
    # Kept for can_ask_contact: contact is never asked before the emergency numbers.
    update["risco_visto"] = bool(state.get("risco_visto")) or flags(state)["risco"]
    if messages.EMERGENCY_NUMBERS in reply:
        update["numeros_mostrados"] = True
    return update


def gravar(state: AgentState, runtime: Runtime[TurnContext]) -> dict:
    """Last step: store the conversation row and both messages of the turn.

    The client text is already without PII (Agent.chat); the reply goes through
    the same removal, so the database never holds CPF, RG or card numbers.
    """
    repo = runtime.context.deps.repo
    conversa_id = state["conversa_id"]
    repo.gravar_conversa(
        Conversa(
            conversa_id=conversa_id,
            status=state["status"],
            prioridade=state.get("prioridade"),
            destino=state.get("destino"),
            optout=bool(state.get("optout")),
        )
    )
    if state.get("optout"):  # approved 2026-12-14: opt-out erases the contact
        repo.apagar_contato(conversa_id)
    repo.gravar_mensagem(conversa_id, AUTHOR_CLIENT, runtime.context.text)
    repo.gravar_mensagem(conversa_id, AUTHOR_ASSISTANT, remove_pii(state["resposta"]))
    return {}


def build_graph():
    replies = {
        "transbordo": transbordar,
        "encerramento": encerrar,
        "apos_encerramento": apos_encerramento,
        "pos_transbordo": ja_com_a_equipe,
        "informacao": informar,
        "agendamento": agendar,
        "esclarecer": esclarecer,
    }
    graph = StateGraph(AgentState, context_schema=TurnContext)
    graph.add_node("guarda", guarda)
    graph.add_node("classificador", classificar)
    graph.add_node("saida", saida)
    graph.add_node("gravar", gravar)
    for name, node in replies.items():
        graph.add_node(name, node)
        graph.add_edge(name, "saida")

    graph.add_edge(START, "guarda")
    graph.add_conditional_edges(
        "guarda",
        route_by_code,
        ["transbordo", "encerramento", "pos_transbordo", "classificador"],
    )
    graph.add_conditional_edges("classificador", route_by_model, list(replies))
    graph.add_edge("saida", "gravar")
    graph.add_edge("gravar", END)
    return graph.compile(checkpointer=InMemorySaver())


class Agent:
    """One compiled graph; conversations are kept in memory by `conversa_id`."""

    def __init__(self, deps: Deps):
        self.deps = deps
        self.graph = build_graph()

    def chat(self, conversa_id: str, text: str) -> AgentState:
        # PII goes first: guard, model, retriever and state only see the clean text.
        clean = remove_pii(text)
        return self.graph.invoke(
            {"conversa_id": conversa_id},
            config={"configurable": {"thread_id": conversa_id}},
            context=TurnContext(text=clean, deps=self.deps),
        )
