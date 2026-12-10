"""Graph state and the per-turn context.

Everything in `AgentState` is kept by the checkpointer. The client text is NOT
part of it: PII removal (rules/pii.py) does not exist yet, so the text only
travels in `TurnContext`, which is never persisted.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TypedDict

from agent.config import Settings
from agent.llm.client import LLMClient
from agent.llm.schemas import Chunk

STATUS_ACTIVE = "ativo"
STATUS_HANDED_OFF = "transbordado"
STATUS_CLOSED = "encerrado"


@dataclass(frozen=True)
class CodeSignals:
    """Triggers found by code. Strong ones are final; weak ones need the model."""

    strong: frozenset[str] = frozenset()
    weak: frozenset[str] = frozenset()


def no_signals(text: str) -> CodeSignals:
    # Placeholder until the deterministic triggers of step 2.3.
    return CodeSignals()


def no_chunks(text: str, area: str) -> list[Chunk]:
    # Default for tests; the API plugs in rag/retriever.py.
    return []


@dataclass(frozen=True)
class Deps:
    llm: LLMClient
    settings: Settings = field(default_factory=Settings)
    guard: Callable[[str], CodeSignals] = no_signals
    retriever: Callable[[str, str], list[Chunk]] = no_chunks


@dataclass(frozen=True)
class TurnContext:
    text: str
    deps: Deps


class AgentState(TypedDict, total=False):
    # Conversation
    conversa_id: str
    turno: int
    status: str
    mensagens: list  # last 6 messages without PII; stays empty until rules/pii.py
    area: str
    prioridade: str | None
    destino: str | None  # filled by rules/routing.py (step 2.6)
    perguntou_assunto: bool
    agendamento: dict | None
    # Current turn only (reset on every message)
    sinais: dict
    classificacao: dict | None  # model flags only, never excerpts of the text
    falha: bool
    degradado: bool  # daily quota exhausted: code only
    resposta: str
    do_modelo: bool
    fontes: list[str]
    fontes_recuperadas: list[str]
    links_permitidos: list[str]
