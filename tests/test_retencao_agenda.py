"""Retention of contacts and bookings with an injectable clock (decisions of 2026-12-14)."""

from datetime import datetime, timedelta, timezone

import pytest

from agent.data.repository import Agendamento, Contato
from agent.data.sqlite_repo import SqliteRepo

START = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
# 2027-01-23 10:00 in Recife (UTC-3) is 13:00:00 UTC.
CONSULTA_UTC = datetime(2027, 1, 23, 13, 0, 0, tzinfo=timezone.utc)
CONSULTA = "2027-01-23T10:00"


class Clock:
    def __init__(self, now=START):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def db(tmp_path):
    return tmp_path / "agente.db"


def setup(db, *, booking=True, status="confirmado"):
    clock = Clock()
    repo = SqliteRepo(db, clock=clock)
    repo.gravar_mensagem("c1", "cliente", "oi")
    repo.salvar_contato(Contato("c1", "NomeSecretoQwz", email="segredo-qwz@exemplo.org"))
    if booking:
        repo.gravar_agendamento(Agendamento("c1", "indefinida", "Camila Duarte", CONSULTA))
        if status == "cancelado":
            repo.cancelar_agendamento("c1")
    return clock, repo


def test_contact_stays_after_31_days_without_messages_if_a_consultation_is_ahead(db):
    clock, repo = setup(db)
    clock.now = START + timedelta(days=31)  # 2027-01-14
    repo.apagar_antigas()
    assert repo.ler_mensagens("c1") == []
    assert repo.ler_contato("c1") is not None
    repo.close()


def test_contact_goes_one_second_after_the_consultation(db):
    clock, repo = setup(db)
    clock.now = START + timedelta(days=31)
    repo.apagar_antigas()
    clock.now = CONSULTA_UTC  # exactly at the start: still held
    repo.apagar_antigas()
    assert repo.ler_contato("c1") is not None
    clock.now = CONSULTA_UTC + timedelta(seconds=1)
    repo.apagar_antigas()
    assert repo.ler_contato("c1") is None
    repo.close()
    data = db.read_bytes()  # secure_delete: it left the file too
    assert b"NomeSecretoQwz" not in data and b"segredo-qwz" not in data


def test_contact_goes_with_the_messages_when_there_is_no_consultation(db):
    clock, repo = setup(db, booking=False)
    clock.now = START + timedelta(days=31)
    repo.apagar_antigas()
    assert repo.ler_mensagens("c1") == [] and repo.ler_contato("c1") is None
    repo.close()
    data = db.read_bytes()
    assert b"NomeSecretoQwz" not in data and b"segredo-qwz" not in data


def test_a_cancelled_consultation_does_not_hold_the_contact(db):
    clock, repo = setup(db, status="cancelado")
    clock.now = START + timedelta(days=31)
    repo.apagar_antigas()
    assert repo.ler_contato("c1") is None
    repo.close()


def test_a_past_consultation_does_not_hold_the_contact_while_messages_exist(db):
    clock, repo = setup(db)
    clock.now = CONSULTA_UTC + timedelta(seconds=1)  # messages are old too: both go
    repo.apagar_antigas()
    assert repo.ler_contato("c1") is None
    repo.close()


@pytest.mark.parametrize("status", ["confirmado", "cancelado"])
def test_booking_is_deleted_30_days_after_the_consultation_day(db, status):
    clock, repo = setup(db, status=status)
    raw = lambda: repo._db.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0]
    clock.now = CONSULTA_UTC + timedelta(days=30)  # 2027-02-22 10:00 local: still kept
    repo.apagar_antigas()
    assert raw() == 1
    clock.now = CONSULTA_UTC + timedelta(days=30, minutes=1)
    repo.apagar_antigas()
    assert raw() == 0
    repo.close()
    assert b"Camila Duarte" not in db.read_bytes()  # secure_delete


def test_deletion_also_runs_on_every_write(db):
    clock, repo = setup(db)
    clock.now = CONSULTA_UTC + timedelta(days=31)
    repo.gravar_mensagem("outra", "cliente", "oi")  # a write triggers the cleaning
    assert repo.ler_agendamento("c1") is None and repo.ler_contato("c1") is None
    repo.close()
