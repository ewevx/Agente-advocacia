"""Storage interface used by the graph (ARQUITETURA.md, section c).

The graph only knows this interface. Phase 2 plugs in SQLite; Supabase comes
later without touching the nodes. Everything stored here is simulated data and
every text reaches this layer already without CPF, RG and card numbers.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass

RETENTION_DAYS = 30
AUTHOR_CLIENT = "cliente"
AUTHOR_ASSISTANT = "assistente"


@dataclass(frozen=True)
class Conversa:
    conversa_id: str
    status: str  # ativo, transbordado, encerrado
    prioridade: str | None = None  # normal, alta, urgente
    destino: str | None = None  # filled by rules/routing.py (step 2.6)
    optout: bool = False


@dataclass(frozen=True)
class Mensagem:
    conversa_id: str
    autor: str  # AUTHOR_CLIENT or AUTHOR_ASSISTANT
    texto: str  # already without PII
    criado_em: str  # UTC, "YYYY-MM-DDTHH:MM:SS"


@dataclass(frozen=True)
class Contato:
    """Preferred name and exactly one way to reach the person."""

    conversa_id: str
    nome: str
    telefone: str | None = None  # digits only, DDD included
    email: str | None = None


class Repositorio(ABC):
    @abstractmethod
    def ler_conversa(self, conversa_id: str) -> Conversa | None:
        """The stored row, or None for a conversation never seen."""

    @abstractmethod
    def gravar_conversa(self, conversa: Conversa) -> None:
        """Insert or replace the row of the conversation."""

    @abstractmethod
    def gravar_mensagem(self, conversa_id: str, autor: str, texto: str) -> None:
        """Append a message. Implementations also delete what is past retention."""

    @abstractmethod
    def ler_mensagens(self, conversa_id: str, limite: int | None = None) -> list[Mensagem]:
        """Oldest first; with `limite`, the last `limite` messages."""

    @abstractmethod
    def salvar_contato(self, contato: Contato) -> None:
        """One contact per conversation; a new one replaces the old."""

    @abstractmethod
    def ler_contato(self, conversa_id: str) -> Contato | None: ...

    @abstractmethod
    def apagar_contato(self, conversa_id: str) -> None:
        """Delete name, phone and e-mail of the conversation (used on opt-out)."""

    @abstractmethod
    def apagar_antigas(self) -> int:
        """Delete messages older than the retention period, then the contacts whose
        conversation has no message left, in one transaction. Return the messages
        deleted."""
