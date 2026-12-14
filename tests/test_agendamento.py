"""Simulated scheduling (step 2.5): hours, slots, dialog, cancel, reschedule, restart.

Fake model, injectable clock, in-memory or file SQLite. No real model call.
"""

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from agent import messages
from agent.config import Settings
from agent.data.repository import Agendamento
from agent.data.sqlite_repo import SqliteRepo
from agent.graph import Agent
from agent.llm.client import FakeLLMClient
from agent.nodes import contato
from agent.rules.hours import TZ, is_business_day, next_business_time, within_hours
from agent.rules.normalize import fold
from agent.rules.output_guard import check_output
from agent.rules.slots import (
    DEFAULT_LAWYER,
    LAWYER_BY_AREA,
    Request,
    free_slots,
    from_text,
    is_busy_by_rule,
    parse_request,
    to_text,
)
from agent.state import Deps

SCENARIOS = {
    c["id"]: c
    for c in json.loads(Path("evals/cenarios.json").read_text(encoding="utf-8"))["cenarios"]
}
HELENA, RAFAEL, CAMILA = LAWYER_BY_AREA["trabalhista"], LAWYER_BY_AREA["familia"], DEFAULT_LAWYER
NOT_ASKED = re.compile(r"\b(cpf|rg|endereco)\b")


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=TZ)


def out(intencao="outro", **changes):
    return {
        "intencao": intencao, "area": "indefinida", "area_evidencia": None, "risco": False,
        "emocao_forte": False, "prazo": False, "data_pedida": None, "confianca": 0.9,
        **changes,
    }


# Short replies like "1" or "sim" get a low-confidence classification on purpose: inside
# the dialog the confidence must not matter.
SHORT = out("outro", confianca=0.2)


class Talk:
    """An agent with a fake model and a clock; every reply goes through the checks."""

    def __init__(self, now: str, repo=None):
        self.now = at(now)
        self.repo = repo or SqliteRepo()
        self.llm = FakeLLMClient()
        self.agent = Agent(
            Deps(llm=self.llm, settings=Settings(), repo=self.repo, clock=lambda: self.now)
        )

    def say(self, text: str, model=SHORT, conversa="a"):
        """`model=None` means the turn is decided by code and must not call the model."""
        if model is not None:
            self.llm.script.append(model)
        state = self.agent.chat(conversa, text)
        reply = state["resposta"]
        assert check_output(reply) == [], reply  # no values, no promise, no CPF
        assert not NOT_ASKED.search(fold(reply)), reply  # never asks CPF, RG or address
        return state


def first_slots(reply: str) -> list[datetime]:
    """The proposed slots, read from the numbered list of the reply."""
    found = re.findall(r"^\d\) [^,]+, (\d\d)/(\d\d)/(\d{4}), às (\d+)h$", reply, re.M)
    return [datetime(int(y), int(m), int(d), int(h), tzinfo=TZ) for d, m, y, h in found]


def when(slot: datetime) -> str:
    return f"{slot:%d/%m/%Y}, às {slot.hour}h"


def book(talk: Talk, text="quero marcar uma consulta", pick="1", name="Ana",
         phone="81 98765-4321", conversa="a"):
    """A complete booking; returns the final state."""
    proposal = talk.say(text, out("agendar"), conversa)
    assert "Horários livres" in proposal["resposta"], proposal["resposta"]
    talk.say(pick, conversa=conversa)
    talk.say(name, conversa=conversa)
    return talk.say(phone, conversa=conversa)


# ---------------------------------------------------------------- hours.py


def test_business_days_and_hours():
    assert is_business_day(date(2026, 12, 11)) and not is_business_day(date(2026, 12, 12))
    assert within_hours(at("2026-12-11T08:00")) and within_hours(at("2026-12-11T17:59"))
    assert not within_hours(at("2026-12-11T07:59")) and not within_hours(at("2026-12-11T18:00"))
    assert not within_hours(at("2026-12-12T10:00")) and not within_hours(at("2026-12-13T10:00"))


@pytest.mark.parametrize(
    "now, expected",
    [
        ("2026-12-09T10:00", "2026-12-09T10:00"),  # open: now itself
        ("2026-12-09T07:00", "2026-12-09T08:00"),  # before opening
        ("2026-12-09T18:00", "2026-12-10T08:00"),  # after closing
        ("2026-12-11T18:30", "2026-12-14T08:00"),  # Friday evening -> Monday
        ("2026-12-12T22:00", "2026-12-14T08:00"),  # Saturday (c12)
        ("2026-12-13T09:00", "2026-12-14T08:00"),  # Sunday
        ("2026-12-31T20:00", "2027-01-01T08:00"),  # month and year turn (no holidays)
    ],
)
def test_next_business_time(now, expected):
    assert next_business_time(at(now)) == at(expected)


# ---------------------------------------------------------------- slots.py: parser

TODAY = date(2026, 12, 9)  # a Wednesday


@pytest.mark.parametrize(
    "text, expected",
    [
        ("hoje", Request(date=TODAY)),
        ("amanhã", Request(date=date(2026, 12, 10))),
        ("depois de amanhã", Request(date=date(2026, 12, 11))),
        ("sexta", Request(weekday=4)),
        ("terça-feira", Request(weekday=1)),
        ("dia 15/12", Request(date=date(2026, 12, 15))),
        ("15 de dezembro", Request(date=date(2026, 12, 15))),
        ("5/1", Request(date=date(2027, 1, 5))),  # an earlier month means next year
        ("de manhã", Request(period="manha")),
        ("cedo", Request(period="manha")),
        ("à tarde", Request(period="tarde")),
        ("às 14h", Request(hour=14)),
        ("14:00", Request(hour=14)),
        ("às 9", Request(hour=9)),
        ("semana que vem", Request(next_week=True)),
        ("próxima semana", Request(next_week=True)),
        ("quinta às 10h", Request(weekday=3, hour=10)),
        ("amanhã de manhã", Request(date=date(2026, 12, 10), period="manha")),
        ("pode ser na semana que vem", Request(next_week=True)),
        ("quero marcar uma consulta", Request()),
        ("Oi, boa tarde", Request()),  # a greeting, not "à tarde"
    ],
)
def test_parse_request(text, expected):
    assert parse_request(text, TODAY) == expected


@pytest.mark.parametrize(
    "text",
    ["30 de fevereiro", "30/02", "dia 31/04", "31/4", "29/02", "às 22h", "às 7h", "às 18h",
     "às 17h30", "32/12"],
)
def test_impossible_requests_are_not_understood(text):
    assert parse_request(text, TODAY) is None  # (29/02/2027 does not exist either)


def test_past_day_this_month_is_just_past():
    assert parse_request("dia 3/12", TODAY) == Request(date=date(2026, 12, 3))


# ---------------------------------------------------------------- slots.py: search


def slots(request, now, lawyer=CAMILA, booked=()):
    return free_slots(request, at(now), lawyer, booked)


def test_busy_rule_is_fixed_and_leaves_holes_and_free_slots():
    for lawyer in (HELENA, RAFAEL, CAMILA):
        week = [
            at(f"{date(2026, 12, 14) + timedelta(days=d)}T{h:02d}:00")
            for d in range(5)
            for h in range(8, 18)
        ]
        busy = [s for s in week if is_busy_by_rule(lawyer, s)]
        assert 8 <= len(busy) <= 17  # about a quarter of 50, always the same ones
        assert busy == [s for s in week if is_busy_by_rule(lawyer, s)]
        for day in {s.date() for s in week}:  # every day keeps free slots
            assert sum(1 for s in week if s.date() == day and s not in busy) >= 5
    assert [s for s in week if is_busy_by_rule(HELENA, s)] != [
        s for s in week if is_busy_by_rule(RAFAEL, s)
    ]


@pytest.mark.parametrize("now", ["2026-12-12T10:00", "2026-12-13T10:00"])  # Saturday, Sunday
def test_weekend_goes_to_monday_from_8h(now):
    found = slots(Request(), now)
    assert len(found) == 3
    assert all(s.date() == date(2026, 12, 14) for s in found)
    assert all(8 <= s.hour < 18 for s in found)


def test_friday_after_the_last_slot_goes_to_monday():
    found = slots(Request(), "2026-12-11T17:00")  # 17h: the 2-hour margin leaves nothing
    assert found and all(s.weekday() == 0 for s in found)


def test_friday_at_17h_can_be_asked_for_but_never_within_two_hours():
    found = slots(Request(weekday=4, hour=17), "2026-12-09T10:00")
    assert found and all(s.weekday() == 4 and s.hour == 17 for s in found)
    later = slots(Request(date=date(2026, 12, 11), hour=17), "2026-12-11T15:30")
    assert later[0].date() > date(2026, 12, 11)


def test_month_turn_eve():
    found = slots(Request(), "2026-12-31T16:00")  # Thursday; holidays are not handled
    assert found[0].date() == date(2027, 1, 1) and len(found) == 3


def test_nothing_in_the_past_or_in_the_next_two_hours():
    now = "2026-12-09T10:00"
    found = slots(Request(date=date(2026, 12, 9)), now)
    assert found and all(s >= at("2026-12-09T12:00") for s in found)
    # "today at 9h" is already past: other days at 9h
    found = slots(Request(date=date(2026, 12, 9), hour=9), now)
    assert found and all(s.hour == 9 and s.date() > date(2026, 12, 9) for s in found)
    # a past date is just today onward
    assert all(s >= at("2026-12-09T12:00") for s in slots(Request(date=date(2026, 12, 3)), now))


def test_period_hour_weekday_and_next_week():
    assert all(s.hour < 12 for s in slots(Request(period="manha"), "2026-12-09T07:00"))
    assert all(s.hour >= 12 for s in slots(Request(period="tarde"), "2026-12-09T07:00"))
    found = slots(Request(next_week=True), "2026-12-09T10:00")
    assert all(date(2026, 12, 14) <= s.date() <= date(2026, 12, 18) for s in found)
    assert all(s.weekday() == 1 for s in slots(Request(weekday=1), "2026-12-09T10:00"))


def test_booked_slots_are_not_offered():
    request = Request(date=date(2026, 12, 14))
    base = slots(request, "2026-12-09T10:00")
    again = slots(request, "2026-12-09T10:00", booked=[to_text(base[0])])
    assert base[0] not in again and len(again) == 3


# ---------------------------------------------------------------- repository


def booking(conversa="a", inicio="2026-12-15T10:00", advogado=HELENA, area="trabalhista"):
    return Agendamento(conversa, area, advogado, inicio)


def test_repository_bookings():
    repo = SqliteRepo()
    assert repo.gravar_agendamento(booking())
    assert repo.ler_agendamento("a") == booking()
    assert not repo.gravar_agendamento(booking("b"))  # same lawyer, same time
    assert repo.gravar_agendamento(booking("b", advogado=RAFAEL))  # other lawyer
    assert not repo.gravar_agendamento(booking("a", "2026-12-16T09:00"))  # one per conversation
    assert repo.horarios_ocupados(HELENA, "2026-12-15T00:00", "2026-12-15T23:59") == {
        "2026-12-15T10:00"
    }
    assert repo.cancelar_agendamento("a") and not repo.cancelar_agendamento("a")
    assert repo.ler_agendamento("a") is None
    assert repo.gravar_agendamento(booking("c"))  # the cancelled time is free again
    repo.close()


def test_reschedule_is_one_transaction():
    repo = SqliteRepo()
    repo.gravar_agendamento(booking("a"))
    repo.gravar_agendamento(booking("b", "2026-12-16T10:00"))
    # the new time is taken: the old booking stays untouched
    assert not repo.remarcar_agendamento("a", booking("a", "2026-12-16T10:00"))
    assert repo.ler_agendamento("a").inicio == "2026-12-15T10:00"
    # nothing to reschedule
    assert not repo.remarcar_agendamento("z", booking("z", "2026-12-17T10:00"))
    assert repo.ler_agendamento("z") is None
    assert repo.remarcar_agendamento("a", booking("a", "2026-12-17T10:00"))
    assert repo.ler_agendamento("a").inicio == "2026-12-17T10:00"
    assert repo.horarios_ocupados(HELENA, "2026-12-15T00:00", "2026-12-15T23:59") == frozenset()
    repo.close()


def test_confirmed_booking_survives_a_restart(tmp_path):
    path = tmp_path / "agenda.db"
    first = Talk("2026-12-09T10:00", repo=SqliteRepo(path))
    final = book(first)
    assert "Consulta confirmada" in final["resposta"]
    saved = first.repo.ler_agendamento("a")
    first.repo.close()

    # New process: new repository on the same file, new agent, empty checkpointer.
    second = Talk("2026-12-09T11:00", repo=SqliteRepo(path))
    assert second.repo.ler_agendamento("a") == saved
    asked = second.say("quero cancelar", out("cancelar"))
    assert "Você quer cancelar a consulta" in asked["resposta"]
    assert "Consulta cancelada" in second.say("sim")["resposta"]
    assert second.repo.ler_agendamento("a") is None
    second.repo.close()


def test_restart_loses_the_dialog_step_but_nothing_was_written():
    talk = Talk("2026-12-09T10:00")
    talk.say("quero marcar", out("agendar"))  # proposals shown, nothing chosen yet
    fresh = Talk("2026-12-09T10:05", repo=talk.repo)  # new agent: the dialog is gone
    assert fresh.repo.ler_agendamento("a") is None
    reply = fresh.say("1")["resposta"]  # "1" alone is no longer a choice
    assert "Consulta confirmada" not in reply and fresh.repo.ler_agendamento("a") is None


# ---------------------------------------------------------------- scenarios c02, c12, c19


def test_c02_next_week_flow_end_to_end():
    c02 = SCENARIOS["c02"]
    talk = Talk(c02["data_hora"][:16])  # Wednesday 2026-12-09 10:00
    proposal = talk.say(c02["mensagens"][0], out("agendar"))
    assert proposal["resposta"].startswith(messages.ASSISTANT_PREFIX)
    assert messages.OUT_OF_HOURS not in proposal["resposta"]
    found = first_slots(proposal["resposta"])
    assert len(found) == 3
    assert all(date(2026, 12, 14) <= s.date() <= date(2026, 12, 18) for s in found)
    assert "45 minutos" in proposal["resposta"] and CAMILA in proposal["resposta"]
    assert talk.repo.ler_agendamento("a") is None  # nothing is written yet

    ask_name = talk.say("2")
    assert when(found[1]) in ask_name["resposta"]
    assert messages.BOOKING_ASK_NAME in ask_name["resposta"]
    assert talk.repo.ler_agendamento("a") is None
    assert talk.say("Ana")["resposta"] == messages.BOOKING_ASK_CONTACT
    final = talk.say("81 98765-4321")
    reply = final["resposta"]
    assert "Consulta confirmada" in reply and CAMILA in reply and when(found[1]) in reply
    assert messages.AGENDA_SIMULATED in reply
    saved = talk.repo.ler_agendamento("a")
    assert from_text(saved.inicio) == found[1] and saved.advogado == CAMILA
    contact = talk.repo.ler_contato("a")
    assert (contact.nome, contact.telefone) == ("Ana", "81987654321")
    assert final["agendamento"] is None
    assert len(talk.llm.calls) == 4  # only the classifier, once per turn


def test_c12_saturday_night_gets_the_notice_and_monday_morning():
    c12 = SCENARIOS["c12"]
    talk = Talk(c12["data_hora"][:16])  # Saturday 2026-12-12 22:00
    reply = talk.say(c12["mensagens"][0], out("agendar"))["resposta"]
    assert messages.OUT_OF_HOURS in reply
    assert "sem garantia de retorno imediato" in reply
    assert "próximo dia útil, a partir das 8h" in reply
    found = first_slots(reply)
    assert found and all(s.date() == date(2026, 12, 14) for s in found)  # Monday
    assert all(s.hour < 12 for s in found)  # "cedo" kept as morning
    # the notice comes once, not on later turns
    assert messages.OUT_OF_HOURS not in talk.say("2")["resposta"]
    talk.say("Beto")
    final = talk.say("beto@example.com")["resposta"]
    assert "Consulta confirmada" in final and "segunda-feira, 14/12/2026" in final
    assert talk.repo.ler_contato("a").email == "beto@example.com"


def test_c19_cpf_is_dropped_and_the_flow_goes_on():
    c19 = SCENARIOS["c19"]
    talk = Talk(c19["data_hora"][:16])
    proposal = talk.say(c19["mensagens"][0], out("agendar"))["resposta"]
    assert "000.000.000-00" not in proposal and "Horários livres" in proposal
    found = first_slots(proposal)
    assert all(date(2026, 12, 14) <= s.date() <= date(2026, 12, 18) for s in found)
    talk.say("1")
    talk.say("Carla")
    final = talk.say("(81) 3456-7890")["resposta"]
    assert "Consulta confirmada" in final
    stored = " ".join(m.texto for m in talk.repo.ler_mensagens("a"))
    assert "000.000.000-00" not in stored and "[dado removido]" in stored


# ---------------------------------------------------------------- the dialog


@pytest.mark.parametrize(
    "text, who",
    [("fui demitido, quero marcar", HELENA), ("quero marcar, é sobre guarda", RAFAEL)],
)
def test_lawyer_follows_the_area(text, who):
    talk = Talk("2026-12-09T10:00")
    assert who in talk.say(text, out("agendar"))["resposta"]
    talk.say("1")
    talk.say("Ana")
    assert talk.say("ana@example.com")["resposta"].count(who) == 1
    assert talk.repo.ler_agendamento("a").advogado == who


def test_choose_by_ordinal_and_by_day_and_hour():
    talk = Talk("2026-12-09T10:00")
    found = first_slots(talk.say("quero marcar amanhã", out("agendar"))["resposta"])
    assert when(found[2]) in talk.say("o terceiro")["resposta"]

    talk = Talk("2026-12-09T10:00")
    found = first_slots(talk.say("quero marcar semana que vem", out("agendar"))["resposta"])
    pick = found[1]
    day = ["segunda", "terça", "quarta", "quinta", "sexta"][pick.weekday()]
    reply = talk.say(f"{day} às {pick.hour}h")["resposta"]  # one slot fits: it is a choice
    assert when(pick) in reply and messages.BOOKING_ASK_NAME in reply


def test_yes_with_three_options_asks_which():
    talk = Talk("2026-12-09T10:00")
    assert len(first_slots(talk.say("quero marcar", out("agendar"))["resposta"])) == 3
    assert talk.say("sim")["resposta"] == messages.BOOKING_CHOOSE


def test_no_asks_for_another_day_and_a_new_request_offers_again():
    talk = Talk("2026-12-09T10:00")
    talk.say("quero marcar", out("agendar"))
    assert talk.say("não")["resposta"] == messages.BOOKING_OTHER
    found = first_slots(talk.say("quinta à tarde")["resposta"])
    assert found and all(s.weekday() == 3 and s.hour >= 12 for s in found)
    again = first_slots(talk.say("e sexta de manhã?")["resposta"])  # offered again
    assert all(s.weekday() == 4 and s.hour < 12 for s in again)
    assert talk.repo.ler_agendamento("a") is None


def test_not_understood_twice_hands_off_to_camila():
    talk = Talk("2026-12-09T10:00")
    talk.say("quero marcar", out("agendar"))
    assert talk.say("talvez")["resposta"] == messages.BOOKING_CHOOSE
    state = talk.say("hmm")
    assert state["resposta"].endswith(messages.SCHEDULING)
    assert (state["status"], state["prioridade"]) == ("transbordado", "normal")
    assert state["agendamento"] is None and talk.repo.ler_agendamento("a") is None


@pytest.mark.parametrize("text", ["dia 31/04", "30 de fevereiro", "às 22h", "às 6h"])
def test_impossible_date_asks_again_once_then_hands_off(text):
    talk = Talk("2026-12-09T10:00")
    first = talk.say(f"quero marcar {text}", out("agendar"))["resposta"]
    assert first.endswith(messages.BOOKING_ASK_DATE) and "8h às 18h" in first
    assert "Horários livres" in talk.say("amanhã de manhã")["resposta"]  # a good answer recovers

    talk = Talk("2026-12-09T10:00")
    talk.say(f"quero marcar {text}", out("agendar"))
    state = talk.say(text)
    assert state["resposta"].endswith(messages.SCHEDULING) and state["status"] == "transbordado"


def test_failures_are_consecutive():
    talk = Talk("2026-12-09T10:00")
    talk.say("quero marcar", out("agendar"))
    talk.say("talvez")  # failure 1
    talk.say("quinta")  # understood: new proposal, counter reset
    assert talk.say("hmm")["resposta"] == messages.BOOKING_CHOOSE  # failure 1 again


def test_nothing_is_written_if_the_client_does_not_answer():
    talk = Talk("2026-12-09T10:00")
    talk.say("quero marcar", out("agendar"))
    assert talk.repo.ler_agendamento("a") is None
    assert talk.repo.ler_contato("a") is None


def test_name_then_one_contact_with_one_retry_each():
    talk = Talk("2026-12-09T10:00")
    talk.say("quero marcar", out("agendar"))
    assert talk.repo.ler_contato("a") is None
    assert messages.BOOKING_ASK_NAME in talk.say("1")["resposta"]
    assert talk.say("123")["resposta"] == messages.NAME_RETRY
    assert talk.say("Ana")["resposta"] == messages.BOOKING_ASK_CONTACT
    assert talk.say("sem telefone")["resposta"] == messages.CONTACT_RETRY
    both = talk.say("ana@example.com ou 81 98765-4321")  # two contacts: the first one wins
    assert "Consulta confirmada" in both["resposta"]
    contact = talk.repo.ler_contato("a")
    assert (contact.email, contact.telefone) == ("ana@example.com", None)


@pytest.mark.parametrize("answers", [["123", "456"], ["Ana", "xx", "yy"]])
def test_giving_up_on_the_contact_still_books(answers):
    talk = Talk("2026-12-09T10:00")
    talk.say("quero marcar", out("agendar"))
    talk.say("1")
    for answer in answers[:-1]:
        talk.say(answer)
    state = talk.say(answers[-1])
    assert messages.CONTACT_GAVE_UP in state["resposta"]
    assert "Consulta confirmada" in state["resposta"]
    assert talk.repo.ler_agendamento("a") is not None
    assert talk.repo.ler_contato("a") is None  # a name alone is not stored


def test_the_name_does_not_stay_in_the_state_after_the_booking():
    talk = Talk("2026-12-09T10:00")
    final = book(talk, name="Ana Souza")
    assert final["agendamento"] is None
    assert "Ana Souza" not in json.dumps(final, default=str)


def test_already_booked_offers_to_reschedule():
    talk = Talk("2026-12-09T10:00")
    book(talk)
    reply = talk.say("quero marcar outra", out("agendar"))["resposta"]
    assert "Você já tem uma consulta confirmada" in reply and "remarcar ou cancelar" in reply
    assert messages.AGENDA_SIMULATED in reply


# ---------------------------------------------------------------- two clients, one slot


def test_two_clients_the_second_gets_another_slot_at_choice_time():
    talk = Talk("2026-12-09T10:00")
    one = first_slots(talk.say("quero marcar", out("agendar"), "a")["resposta"])
    two = first_slots(talk.say("quero marcar", out("agendar"), "b")["resposta"])
    assert one == two  # same lawyer, same agenda: the same proposal
    talk.say("1", conversa="a")
    talk.say("Ana", conversa="a")
    talk.say("81 98765-4321", conversa="a")
    reply = talk.say("1", conversa="b")["resposta"]  # b picks what a has just taken
    assert messages.BOOKING_SLOT_TAKEN in reply
    again = first_slots(reply)
    assert again and one[0] not in again
    assert talk.repo.ler_agendamento("b") is None


def test_two_clients_the_second_loses_the_slot_while_giving_the_contact():
    talk = Talk("2026-12-09T10:00")
    one = first_slots(talk.say("quero marcar", out("agendar"), "a")["resposta"])
    talk.say("quero marcar", out("agendar"), "b")
    talk.say("1", conversa="b")  # b chose it first and is asked for the name
    talk.say("Beto", conversa="b")
    # in the meantime another client books the same time
    assert talk.repo.gravar_agendamento(Agendamento("a", "indefinida", CAMILA, to_text(one[0])))
    state = talk.say("beto@example.com", conversa="b")
    assert messages.BOOKING_SLOT_TAKEN in state["resposta"]
    assert one[0] not in first_slots(state["resposta"])
    assert talk.repo.ler_agendamento("b") is None
    # the contact was kept: choosing again goes straight to the booking
    assert "Consulta confirmada" in talk.say("1", conversa="b")["resposta"]
    assert talk.repo.ler_contato("b").email == "beto@example.com"


# ---------------------------------------------------------------- cancel and reschedule


def test_cancel_asks_first_and_twice_is_harmless():
    talk = Talk("2026-12-09T10:00")
    book(talk)
    asked = talk.say("quero cancelar a consulta", out("cancelar"))["resposta"]
    assert "Você quer cancelar a consulta" in asked
    assert talk.repo.ler_agendamento("a") is not None  # not cancelled before the yes
    assert talk.say("não")["resposta"] == messages.BOOKING_KEPT
    assert talk.repo.ler_agendamento("a") is not None
    talk.say("cancelar", out("cancelar"))
    done = talk.say("sim")["resposta"]
    assert "Consulta cancelada" in done and messages.AGENDA_SIMULATED in done
    assert talk.repo.ler_agendamento("a") is None
    second = talk.say("cancelar de novo", out("cancelar"))["resposta"]
    assert second == messages.BOOKING_NONE  # nothing to cancel, offers to book


def test_cancel_confirmation_not_understood_twice_hands_off():
    talk = Talk("2026-12-09T10:00")
    book(talk)
    talk.say("cancelar", out("cancelar"))
    assert talk.say("talvez")["resposta"] == messages.BOOKING_YES_NO
    assert talk.say("hum")["resposta"].endswith(messages.SCHEDULING)
    assert talk.repo.ler_agendamento("a") is not None  # nothing was cancelled


def test_reschedule_without_a_booking_says_so_and_offers_to_book():
    talk = Talk("2026-12-09T10:00")
    assert talk.say("quero remarcar", out("remarcar"))["resposta"].endswith(messages.BOOKING_NONE)
    assert "Horários livres" in talk.say("amanhã de manhã")["resposta"]  # the offer is followed
    other = Talk("2026-12-09T10:00")
    other.say("quero remarcar", out("remarcar"))
    assert other.say("não, obrigado")["resposta"] == messages.BOOKING_DROPPED


def test_reschedule_cancels_the_old_and_books_the_new_in_one_go():
    talk = Talk("2026-12-09T10:00")
    book(talk)
    old = talk.repo.ler_agendamento("a")
    proposal = talk.say("preciso remarcar", out("remarcar"))["resposta"]
    assert "remarcar a sua consulta" in proposal
    found = first_slots(proposal)
    assert from_text(old.inicio) not in found
    final = talk.say("2")["resposta"]  # no name or contact again
    assert "Consulta remarcada" in final and "A consulta anterior foi cancelada" in final
    assert messages.AGENDA_SIMULATED in final
    new = talk.repo.ler_agendamento("a")
    assert from_text(new.inicio) == found[1]
    assert (new.advogado, new.area) == (old.advogado, old.area)
    rows = talk.repo._db.execute(
        "SELECT status FROM agendamentos WHERE conversa_id = 'a' ORDER BY rowid"
    ).fetchall()
    assert [r["status"] for r in rows] == ["cancelado", "confirmado"]


def test_reschedule_to_a_slot_taken_in_between_keeps_the_old_booking():
    talk = Talk("2026-12-09T10:00")
    book(talk)
    old = talk.repo.ler_agendamento("a")
    proposal = first_slots(talk.say("remarcar", out("remarcar"))["resposta"])
    talk.repo.gravar_agendamento(Agendamento("z", "indefinida", CAMILA, to_text(proposal[0])))
    assert messages.BOOKING_SLOT_TAKEN in talk.say("1")["resposta"]
    assert talk.repo.ler_agendamento("a") == old


# ---------------------------------------------------------------- interruptions


@pytest.mark.parametrize(
    "text, expected",
    [
        ("ele me espancou", messages.RISK),
        ("não quero mais receber mensagens", messages.OPT_OUT),
        ("tenho uma audiência amanhã", messages.DEADLINE),
        ("quero falar com uma pessoa", messages.HUMAN),
        ("quanto custa a consulta?", messages.FEES),
    ],
)
def test_strong_triggers_interrupt_the_dialog_and_nothing_is_written(text, expected):
    talk = Talk("2026-12-09T10:00")
    talk.say("quero marcar", out("agendar"))
    state = talk.say(text, None)  # decided by code: no model call
    assert state["resposta"].endswith(expected)
    assert state["agendamento"] is None  # abandoned
    assert talk.repo.ler_agendamento("a") is None
    # later, a bare "1" is not a choice of the abandoned proposal
    assert "Consulta confirmada" not in talk.say("1")["resposta"]
    assert talk.repo.ler_agendamento("a") is None


@pytest.mark.parametrize("stage", ["nome", "contato"])
def test_risk_while_giving_data_shows_the_numbers_and_books_nothing(stage):
    talk = Talk("2026-12-09T10:00")
    talk.say("quero marcar", out("agendar"))
    talk.say("1")
    if stage == "contato":
        talk.say("Ana")
    state = talk.say("meu marido me bateu", None)
    assert messages.EMERGENCY_NUMBERS in state["resposta"] and state["agendamento"] is None
    assert talk.repo.ler_agendamento("a") is None and talk.repo.ler_contato("a") is None


@pytest.mark.parametrize(
    "model, expected",
    [
        (out(prazo=True), messages.DEADLINE),
        (out(risco=True), messages.RISK),
        (out("honorarios"), messages.FEES),
        (out("humano"), messages.HUMAN),
    ],
)
def test_model_signals_also_interrupt(model, expected):
    talk = Talk("2026-12-09T10:00")
    talk.say("quero marcar", out("agendar"))
    state = talk.say("ok", model)
    assert state["resposta"].endswith(expected) and state["agendamento"] is None


def test_contact_is_never_asked_before_the_emergency_numbers():
    talk = Talk("2026-12-09T10:00")
    talk.say("quero marcar", out("agendar"))
    # a risk was seen earlier in the conversation, but the numbers were not shown
    talk.agent.graph.update_state({"configurable": {"thread_id": "a"}}, {"risco_visto": True})
    reply = talk.say("1")["resposta"]
    assert reply.index(messages.EMERGENCY_NUMBERS) < reply.index(messages.BOOKING_ASK_NAME)
    # now they were shown: the next request does not repeat them
    assert messages.EMERGENCY_NUMBERS not in talk.say("Ana")["resposta"]


def test_contact_after_a_shown_risk_does_not_repeat_the_numbers():
    talk = Talk("2026-12-09T10:00")
    assert messages.EMERGENCY_NUMBERS in talk.say("ele me bateu", None)["resposta"]
    talk.say("quero marcar uma consulta", out("agendar"))
    reply = talk.say("1")["resposta"]
    assert messages.BOOKING_ASK_NAME in reply and messages.EMERGENCY_NUMBERS not in reply


def test_can_ask_contact_keeps_its_contract():
    assert not contato.can_ask_contact(
        booking_confirmed=True, handed_off=False, optout=False, risk=True, numbers_shown=False
    )


# ---------------------------------------------------------------- after a hand-off


def test_scheduling_goes_on_after_a_hand_off():
    talk = Talk("2026-12-09T10:00")
    assert talk.say("quanto custa?", None)["status"] == "transbordado"
    proposal = talk.say("quero marcar uma consulta", out("agendar"))
    assert "Horários livres" in proposal["resposta"] and proposal["status"] == "transbordado"
    talk.say("1")
    talk.say("Ana")
    final = talk.say("81 98765-4321")
    assert "Consulta confirmada" in final["resposta"]
    assert final["status"] == "transbordado" and final["prioridade"] == "normal"
    assert talk.repo.ler_agendamento("a") is not None


def test_a_deadline_after_hand_off_abandons_the_dialog():
    talk = Talk("2026-12-09T10:00")
    talk.say("quero falar com uma pessoa", None)
    talk.say("quero marcar", out("agendar"))
    state = talk.say("ok", out(prazo=True))
    assert state["resposta"] == messages.ALREADY_WITH_TEAM and state["prioridade"] == "urgente"
    assert state["agendamento"] is None and talk.repo.ler_agendamento("a") is None


# ---------------------------------------------------------------- texts

FIXED = [
    messages.AGENDA_SIMULATED, messages.OUT_OF_HOURS, messages.BOOKING_ASK_DATE,
    messages.BOOKING_CHOOSE, messages.BOOKING_YES_NO, messages.BOOKING_OTHER,
    messages.BOOKING_DROPPED, messages.BOOKING_SLOT_TAKEN, messages.BOOKING_KEPT,
    messages.BOOKING_NONE, messages.BOOKING_ASK_NAME, messages.BOOKING_ASK_CONTACT,
]


@pytest.mark.parametrize("text", FIXED)
def test_new_fixed_texts_pass_the_output_validator(text):
    assert check_output(text) == []  # no money, no promise, no CPF, no link
    assert not NOT_ASKED.search(fold(text))


def test_out_of_hours_never_promises_a_return():
    folded = fold(messages.OUT_OF_HOURS)
    assert "sem garantia" in folded
    assert not re.search(r"\b(retornaremos|ligaremos|responderemos|prometo)\b", folded)


# ---------------------------------------------------------------- 30-day horizon


def test_free_slots_never_go_past_30_days():
    now = "2026-12-09T10:00"
    limit = date(2027, 1, 8)
    for request in (Request(), Request(date=limit), Request(weekday=4, hour=17),
                    Request(date=date(2027, 3, 1))):
        assert all(s.date() <= limit for s in slots(request, now))
    assert slots(Request(date=date(2027, 3, 1)), now) == []  # forward search finds none
    far = free_slots(Request(date=date(2027, 3, 1)), at(now), CAMILA, from_end=True)
    assert len(far) == 3 and all(date(2027, 1, 7) <= s.date() <= limit for s in far)


def test_request_beyond_30_days_says_so_and_offers_the_farthest_slots():
    talk = Talk("2026-12-09T10:00")
    reply = talk.say("quero marcar dia 15/02", out("agendar"))["resposta"]  # 2027-02-15
    assert messages.BOOKING_HORIZON in reply
    found = first_slots(reply)
    assert len(found) == 3 and all(date(2027, 1, 7) <= s.date() <= date(2027, 1, 8) for s in found)
    talk.say("3")
    talk.say("Ana")
    assert "Consulta confirmada" in talk.say("ana@example.com")["resposta"]
    assert from_text(talk.repo.ler_agendamento("a").inicio) == found[2]


def test_request_inside_30_days_has_no_horizon_notice():
    talk = Talk("2026-12-09T10:00")
    reply = talk.say("quero marcar dia 8/1", out("agendar"))["resposta"]  # day 30 itself
    assert messages.BOOKING_HORIZON not in reply and "Horários livres" in reply


def test_horizon_text_passes_the_validator():
    assert check_output(messages.BOOKING_HORIZON) == []
    assert not NOT_ASKED.search(fold(messages.BOOKING_HORIZON))


# ---------------------------------------------------------------- the name in the state

SECRET = "Zuleica"


def saved_state(talk: Talk) -> str:
    values = talk.agent.graph.get_state({"configurable": {"thread_id": "a"}}).values
    return json.dumps(values, default=str, ensure_ascii=False)


def rows(talk: Talk, table: str) -> int:
    return talk.repo._db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_name_is_not_in_the_database_before_the_contact():
    talk = Talk("2026-12-09T10:00")
    talk.say("quero marcar", out("agendar"))
    talk.say("1")
    talk.say(SECRET)  # now waiting for the contact
    assert SECRET in saved_state(talk)  # held in the state, by approved design
    assert rows(talk, "contatos") == 0 and rows(talk, "agendamentos") == 0
    talk.say("zzz")  # a failed attempt writes nothing either
    assert rows(talk, "contatos") == 0 and rows(talk, "agendamentos") == 0


def test_name_leaves_the_state_after_the_booking():
    talk = Talk("2026-12-09T10:00")
    book(talk, name=SECRET)
    assert SECRET not in saved_state(talk)
    assert talk.repo.ler_contato("a").nome == SECRET


def test_name_leaves_the_state_after_giving_up():
    talk = Talk("2026-12-09T10:00")
    talk.say("quero marcar", out("agendar"))
    talk.say("1")
    talk.say(SECRET)
    talk.say("xx")
    final = talk.say("yy")  # second failure
    assert "Consulta confirmada" in final["resposta"]
    assert SECRET not in saved_state(talk)
    assert rows(talk, "contatos") == 0


@pytest.mark.parametrize(
    "text, model",
    [("meu marido me bateu", None), ("não quero mais receber mensagens", None),
     ("ok", out("optout"))],
)
def test_name_leaves_the_state_when_risk_or_opt_out_interrupts(text, model):
    talk = Talk("2026-12-09T10:00")
    talk.say("quero marcar", out("agendar"))
    talk.say("1")
    talk.say(SECRET)
    assert SECRET in saved_state(talk)
    talk.say(text, model)
    assert SECRET not in saved_state(talk)
    assert rows(talk, "contatos") == 0 and rows(talk, "agendamentos") == 0
