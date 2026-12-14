"""Contact collection (step 2.4): format checks, one retry and the order rules."""

import pytest

from agent import messages
from agent.data.repository import Contato
from agent.data.sqlite_repo import SqliteRepo
from agent.nodes.contato import (
    GAVE_UP,
    OK,
    RETRY,
    ContactInfo,
    can_ask_contact,
    capture_contact,
    capture_name,
    parse_contact,
    parse_email,
    parse_name,
    parse_phone,
    register_contact,
    with_contact_request,
)
from agent.rules.pii import remove_pii

ASK = dict(booking_confirmed=False, handed_off=True, optout=False, risk=False)


@pytest.mark.parametrize(
    "text, digits",
    [
        ("81 98765-4321", "81987654321"),
        ("(81) 98765-4321", "81987654321"),
        ("meu telefone é 81987654321", "81987654321"),
        ("+55 81 98765-4321", "81987654321"),
        ("55 81 98765 4321", "81987654321"),
        ("55 98765-4321", "55987654321"),  # DDD 55, not the country code
        ("(11) 3456-7890", "1134567890"),
        ("11-3456-7890", "1134567890"),
    ],
)
def test_valid_phones(text, digits):
    assert parse_phone(text) == digits


@pytest.mark.parametrize(
    "text",
    [
        "98765-4321",  # no DDD
        "3456-7890",
        "81 88765-4321",  # mobile must start with 9
        "81 18765-4321",
        "20 98765-4321",  # no such DDD
        "01 98765-4321",
        "81 6456-7890",  # landline starts with 2-5
        "81 98765-432",
        "819876543210",  # 12 digits
        "oi, tudo bem?",
    ],
)
def test_invalid_phones(text):
    assert parse_phone(text) is None


@pytest.mark.parametrize(
    "text, address",
    [
        ("ana@exemplo.org", "ana@exemplo.org"),
        ("meu e-mail: Ana.Silva+x@Exemplo.com.br.", "ana.silva+x@exemplo.com.br"),
    ],
)
def test_valid_emails(text, address):
    assert parse_email(text) == address


@pytest.mark.parametrize("text", ["ana@", "ana@exemplo", "@exemplo.org", "ana@@exemplo.org",
                                  "ana..x@exemplo.org", "ana exemplo.org"])
def test_invalid_emails(text):
    assert parse_email(text) is None


def test_only_one_contact_is_kept():
    assert parse_contact("ana@exemplo.org ou 81 98765-4321") == ContactInfo(email="ana@exemplo.org")
    assert parse_contact("81 98765-4321 ou ana@exemplo.org") == ContactInfo(telefone="81987654321")
    assert parse_contact("nada aqui") is None


@pytest.mark.parametrize(
    "text, name",
    [
        ("Ana", "Ana"),
        ("me chamo Ana Souza.", "Ana Souza"),
        ("Pode me chamar de Zé!", "Zé"),
        ("meu nome é João-Pedro", "João-Pedro"),
        ("D'Ávila", "D'Ávila"),
    ],
)
def test_names(text, name):
    assert parse_name(text) == name


@pytest.mark.parametrize(
    "text", ["", "A", "81 98765-4321", "ana@exemplo.org", "Ana 2", "[dado removido]", "x" * 61]
)
def test_bad_names(text):
    assert parse_name(text) is None


def test_capture_contact_ok():
    result = capture_contact("81 98765-4321")
    assert (result.outcome, result.value) == (OK, ContactInfo(telefone="81987654321"))


@pytest.mark.parametrize("text", ["[dado removido]", "meu cel é [dado removido]", "sem número"])
def test_bad_contact_is_asked_again_once_then_dropped(text):
    first = capture_contact(text)
    assert (first.outcome, first.reply) == (RETRY, messages.CONTACT_RETRY)
    second = capture_contact(text, retried=True)
    assert (second.outcome, second.reply) == (GAVE_UP, messages.CONTACT_GAVE_UP)


def test_retry_text_gives_a_format_that_survives_pii_removal():
    # The cell phone was removed because the 11 digits passed the CPF check.
    cell = "81987650000"  # a valid cell phone whose digits also pass the CPF check
    assert remove_pii(f"meu cel {cell}") == "meu cel [dado removido]"
    assert capture_contact(remove_pii(f"meu cel {cell}")).outcome == RETRY
    spaced = "81 98765-0000"
    assert remove_pii(spaced) == spaced
    assert capture_contact(spaced).outcome == OK


def test_capture_name():
    assert capture_name("Ana").value == "Ana"
    assert capture_name("[dado removido]").reply == messages.NAME_RETRY
    assert capture_name("Ana 2", retried=True).outcome == GAVE_UP


def test_register_contact_saves_one_contact(tmp_path):
    repo = SqliteRepo(tmp_path / "t.db")
    repo.gravar_mensagem("c1", "cliente", "oi")  # a contact lives with its conversation
    register_contact(repo, "c1", "Ana", ContactInfo(telefone="81987654321"))
    assert repo.ler_contato("c1") == Contato("c1", "Ana", telefone="81987654321")
    register_contact(repo, "c1", "Ana", ContactInfo(email="ana@exemplo.org"))
    assert repo.ler_contato("c1") == Contato("c1", "Ana", email="ana@exemplo.org")
    assert repo.ler_contato("outra") is None
    for bad in (Contato("c1", "Ana"), Contato("c1", "Ana", "81987654321", "ana@exemplo.org")):
        with pytest.raises(ValueError):
            repo.salvar_contato(bad)
    repo.close()


# When to ask
def test_asks_only_after_booking_or_handoff():
    base = dict(optout=False, risk=False, numbers_shown=False)
    assert not can_ask_contact(booking_confirmed=False, handed_off=False, **base)
    assert can_ask_contact(booking_confirmed=True, handed_off=False, **base)
    assert can_ask_contact(booking_confirmed=False, handed_off=True, **base)


def test_never_asks_after_opt_out():
    assert not can_ask_contact(
        booking_confirmed=True, handed_off=True, optout=True, risk=False, numbers_shown=True
    )


def test_with_risk_asks_only_after_the_emergency_numbers():
    base = dict(booking_confirmed=False, handed_off=True, optout=False, risk=True)
    assert not can_ask_contact(numbers_shown=False, **base)
    assert can_ask_contact(numbers_shown=True, **base)
    assert with_contact_request("Encaminhei a conversa.", **base) == "Encaminhei a conversa."
    full = with_contact_request(messages.RISK, **base)
    assert full.startswith(messages.RISK)
    assert full.index(messages.EMERGENCY_NUMBERS) < full.index(messages.CONTACT_REQUEST)
    # Numbers shown earlier in the conversation, reported by the caller.
    assert with_contact_request("ok", numbers_shown=True, **base).endswith(messages.CONTACT_REQUEST)


def test_request_is_appended_without_risk():
    assert with_contact_request("Encaminhei.", **ASK, numbers_shown=False) == (
        f"Encaminhei.\n\n{messages.CONTACT_REQUEST}"
    )
    assert with_contact_request("Encaminhei.", **{**ASK, "handed_off": False}) == "Encaminhei."
