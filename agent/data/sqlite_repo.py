"""SQLite implementation of `Repositorio` (standard library only).

One connection guarded by a lock: FastAPI runs the sync handler in worker
threads. The clock is injectable so retention is tested without waiting.
"""

import sqlite3
import threading
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from agent.rules.hours import TZ
from agent.data.repository import (
    BOOKING_CANCELLED,
    BOOKING_CONFIRMED,
    RETENTION_DAYS,
    Agendamento,
    Contato,
    Conversa,
    Mensagem,
    Repositorio,
)

Clock = Callable[[], datetime]
_TIME_FORMAT = "%Y-%m-%dT%H:%M:%S"  # fixed width, so text order is time order

_SCHEMA = """
CREATE TABLE IF NOT EXISTS conversas (
    conversa_id TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('ativo', 'transbordado', 'encerrado')),
    prioridade TEXT CHECK (prioridade IS NULL OR prioridade IN ('normal', 'alta', 'urgente')),
    destino TEXT,
    optout INTEGER NOT NULL DEFAULT 0 CHECK (optout IN (0, 1))
);
CREATE TABLE IF NOT EXISTS mensagens (
    conversa_id TEXT NOT NULL,
    autor TEXT NOT NULL CHECK (autor IN ('cliente', 'assistente')),
    texto TEXT NOT NULL,
    criado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_mensagens_conversa ON mensagens (conversa_id);
CREATE INDEX IF NOT EXISTS ix_mensagens_criado_em ON mensagens (criado_em);
CREATE TABLE IF NOT EXISTS contatos (
    conversa_id TEXT PRIMARY KEY,
    nome TEXT NOT NULL,
    telefone TEXT,
    email TEXT,
    CHECK ((telefone IS NULL) <> (email IS NULL))
);
CREATE TABLE IF NOT EXISTS agendamentos (
    conversa_id TEXT NOT NULL,
    area TEXT NOT NULL,
    advogado TEXT NOT NULL,
    inicio TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('confirmado', 'cancelado'))
);
-- The database itself refuses a double booking, so two clients can never get the
-- same lawyer at the same time, and a conversation has one confirmed booking.
CREATE UNIQUE INDEX IF NOT EXISTS ux_agendamento_horario
    ON agendamentos (advogado, inicio) WHERE status = 'confirmado';
CREATE UNIQUE INDEX IF NOT EXISTS ux_agendamento_conversa
    ON agendamentos (conversa_id) WHERE status = 'confirmado';
"""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class SqliteRepo(Repositorio):
    def __init__(
        self,
        path: str | Path = ":memory:",
        clock: Clock = utc_now,
        retention_days: int = RETENTION_DAYS,
    ):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._clock = clock
        self._retention = timedelta(days=retention_days)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        # Deleted rows must leave the file too, not only the index.
        self._db.execute("PRAGMA secure_delete = ON")
        self._db.executescript(_SCHEMA)
        self.apagar_antigas()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _now(self) -> str:
        return self._clock().astimezone(timezone.utc).strftime(_TIME_FORMAT)

    def _purge(self) -> int:
        limit = (self._clock().astimezone(timezone.utc) - self._retention).strftime(_TIME_FORMAT)
        cursor = self._db.execute("DELETE FROM mensagens WHERE criado_em < ?", (limit,))
        # Bookings are stored in local Recife time, so "now" is compared in local time too.
        local = self._clock().astimezone(TZ)
        local_now = local.strftime("%Y-%m-%dT%H:%M:%S")
        # A booking goes 30 days after the day of the consultation, cancelled ones too.
        booking_limit = (local - self._retention).strftime(_TIME_FORMAT)
        self._db.execute("DELETE FROM agendamentos WHERE inicio || ':00' < ?", (booking_limit,))
        # A contact lives while its conversation has some message OR a confirmed booking
        # that has not happened yet; it goes on the first cleaning after the consultation.
        self._db.execute(
            "DELETE FROM contatos WHERE conversa_id NOT IN (SELECT conversa_id FROM mensagens) "
            "AND conversa_id NOT IN (SELECT conversa_id FROM agendamentos "
            "WHERE status = 'confirmado' AND inicio || ':00' >= ?)",
            (local_now,),
        )
        return cursor.rowcount

    def apagar_antigas(self) -> int:
        with self._lock, self._db:
            return self._purge()

    def ler_conversa(self, conversa_id: str) -> Conversa | None:
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM conversas WHERE conversa_id = ?", (conversa_id,)
            ).fetchone()
        if row is None:
            return None
        return Conversa(
            conversa_id=row["conversa_id"],
            status=row["status"],
            prioridade=row["prioridade"],
            destino=row["destino"],
            optout=bool(row["optout"]),
        )

    def gravar_conversa(self, conversa: Conversa) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO conversas "
                "(conversa_id, status, prioridade, destino, optout) VALUES (?, ?, ?, ?, ?)",
                (
                    conversa.conversa_id,
                    conversa.status,
                    conversa.prioridade,
                    conversa.destino,
                    int(conversa.optout),
                ),
            )
            self._purge()

    def gravar_mensagem(self, conversa_id: str, autor: str, texto: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO mensagens (conversa_id, autor, texto, criado_em) VALUES (?, ?, ?, ?)",
                (conversa_id, autor, texto, self._now()),
            )
            self._purge()

    def ler_mensagens(self, conversa_id: str, limite: int | None = None) -> list[Mensagem]:
        # rowid is the insertion order; it breaks ties between equal timestamps.
        query = "SELECT * FROM mensagens WHERE conversa_id = ? ORDER BY rowid"
        if limite is not None:
            query = (
                "SELECT * FROM (SELECT rowid AS r, * FROM mensagens WHERE conversa_id = ? "
                f"ORDER BY rowid DESC LIMIT {int(limite)}) ORDER BY r"
            )
        with self._lock:
            rows = self._db.execute(query, (conversa_id,)).fetchall()
        return [
            Mensagem(r["conversa_id"], r["autor"], r["texto"], r["criado_em"]) for r in rows
        ]

    def salvar_contato(self, contato: Contato) -> None:
        if (contato.telefone is None) == (contato.email is None):
            raise ValueError("a contact has exactly one of telefone and email")
        with self._lock, self._db:
            self._purge()  # before the insert: the new contact is not judged by old messages
            self._db.execute(
                "INSERT OR REPLACE INTO contatos (conversa_id, nome, telefone, email) "
                "VALUES (?, ?, ?, ?)",
                (contato.conversa_id, contato.nome, contato.telefone, contato.email),
            )

    def apagar_contato(self, conversa_id: str) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM contatos WHERE conversa_id = ?", (conversa_id,))

    def ler_contato(self, conversa_id: str) -> Contato | None:
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM contatos WHERE conversa_id = ?", (conversa_id,)
            ).fetchone()
        if row is None:
            return None
        return Contato(row["conversa_id"], row["nome"], row["telefone"], row["email"])

    def _insert_booking(self, a: Agendamento) -> None:
        self._db.execute(
            "INSERT INTO agendamentos (conversa_id, area, advogado, inicio, status) "
            "VALUES (?, ?, ?, ?, ?)",
            (a.conversa_id, a.area, a.advogado, a.inicio, a.status),
        )

    def gravar_agendamento(self, agendamento: Agendamento) -> bool:
        if agendamento.status != BOOKING_CONFIRMED:
            raise ValueError("only a confirmed booking is stored")
        try:
            with self._lock, self._db:
                self._insert_booking(agendamento)
        except sqlite3.IntegrityError:
            return False
        return True

    def ler_agendamento(self, conversa_id: str) -> Agendamento | None:
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM agendamentos WHERE conversa_id = ? AND status = ?",
                (conversa_id, BOOKING_CONFIRMED),
            ).fetchone()
        if row is None:
            return None
        return Agendamento(
            row["conversa_id"], row["area"], row["advogado"], row["inicio"], row["status"]
        )

    def cancelar_agendamento(self, conversa_id: str) -> bool:
        with self._lock, self._db:
            cursor = self._db.execute(
                "UPDATE agendamentos SET status = ? WHERE conversa_id = ? AND status = ?",
                (BOOKING_CANCELLED, conversa_id, BOOKING_CONFIRMED),
            )
        return cursor.rowcount > 0

    def remarcar_agendamento(self, conversa_id: str, novo: Agendamento) -> bool:
        if novo.status != BOOKING_CONFIRMED or novo.conversa_id != conversa_id:
            raise ValueError("the new booking must be confirmed and of the same conversation")

        class _NoBooking(Exception):
            pass

        try:
            # One transaction: an error in the insert undoes the cancellation.
            with self._lock, self._db:
                cursor = self._db.execute(
                    "UPDATE agendamentos SET status = ? WHERE conversa_id = ? AND status = ?",
                    (BOOKING_CANCELLED, conversa_id, BOOKING_CONFIRMED),
                )
                if cursor.rowcount == 0:
                    raise _NoBooking
                self._insert_booking(novo)
        except (sqlite3.IntegrityError, _NoBooking):
            return False
        return True

    def horarios_ocupados(self, advogado: str, de: str, ate: str) -> frozenset[str]:
        with self._lock:
            rows = self._db.execute(
                "SELECT inicio FROM agendamentos WHERE advogado = ? AND status = ? "
                "AND inicio BETWEEN ? AND ?",
                (advogado, BOOKING_CONFIRMED, de, ate),
            ).fetchall()
        return frozenset(r["inicio"] for r in rows)
