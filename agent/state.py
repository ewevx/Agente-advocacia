"""Graph state and the per-turn context.

Everything in `AgentState` is kept by the checkpointer. The client text is NOT
part of it: it only travels in `TurnContext`, which is never persisted, and it
is already without CPF, RG and card numbers (rules/pii.py runs in Agent.chat).
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TypedDict

from agent.config import Settings
from agent.data.repository import Repositorio
from agent.data.sqlite_repo import SqliteRepo
from agent.llm.client import LLMClient
from agent.llm.schemas import Chunk
from agent.rules.hours import Clock, recife_now
from agent.rules.triggers import CodeSignals, detect

__all__ = ["AgentState", "CodeSignals", "Deps", "TurnContext"]

STATUS_ACTIVE = "ativo"
STATUS_HANDED_OFF = "transbordado"
STATUS_CLOSED = "encerrado"


def no_chunks(text: str, area: str) -> list[Chunk]:
    # Default for tests; the API plugs in rag/retriever.py.
    return []


@dataclass(frozen=True)
class Deps:
    llm: LLMClient
    settings: Settings = field(default_factory=Settings)
    # The real guard by default, so a missing argument cannot turn risk detection off.
    guard: Callable[[str], CodeSignals] = detect
    retriever: Callable[[str, str], list[Chunk]] = no_chunks
    # In memory by default, so tests never create files; the API plugs in the file.
    repo: Repositorio = field(default_factory=SqliteRepo)
    # "Now" for scheduling: injectable, so tests choose the date. Aware datetime.
    clock: Clock = recife_now


@dataclass(frozen=True)
class TurnContext:
    text: str
    deps: Deps


class AgentState(TypedDict, total=False):
    # Conversation
    conversa_id: str
    turno: int
    status: str
    mensagens: list  # last 6 messages without PII; not filled yet (nothing reads them)
    area: str
    prioridade: str | None
    destino: str | None  # filled by rules/routing.py (step 2.6)
    optout: bool  # set on opt-out; read from the Repositorio before every turn
    perguntou_assunto: bool
    agendamento: dict | None  # scheduling dialog (nodes/agendamento.py); holds the name for one turn
    risco_visto: bool  # a risk was found in this conversation
    numeros_mostrados: bool  # a reply already carried the emergency numbers
    # Current turn only (reset on every message)
    sinais: dict  # {"strong": [...], "weak": [...]}; area is not a trigger
    area_do_codigo: bool  # the lexicon named an area this turn: the model cannot change it
    classificacao: dict | None  # model flags only, never excerpts of the text
    falha: bool
    degradado: bool  # daily quota exhausted: code only
    resposta: str
    do_modelo: bool
    fontes: list[str]
    fontes_recuperadas: list[str]
    links_permitidos: list[str]
