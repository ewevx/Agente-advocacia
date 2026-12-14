"""Minimal contact collection (LGPD): preferred name and ONE way to reach the person.

Tested in step 2.4 and wired in step 2.5: only the scheduling dialog
(nodes/agendamento.py) asks for a contact, through `can_ask_contact`.
Texts reach these functions already without CPF, RG and card numbers.

Rules the caller (step 2.5) relies on:
- Ask only after a confirmed booking or a hand-off, never after an opt-out, and
  never before the emergency numbers when there is risk (`can_ask_contact`).
- A value that arrives as "[dado removido]" (an 11-digit cell phone that passed the
  CPF check) or in a bad format is asked again ONCE; after that the function gives
  up and the caller stops asking (`retried` is kept by the caller).
"""

import re
from dataclasses import dataclass

from agent import messages
from agent.data.repository import Contato, Repositorio
from agent.rules.normalize import fold
from agent.rules.pii import REMOVED

OK, RETRY, GAVE_UP = "ok", "retry", "gave_up"

# Area codes in use in Brazil (11-19, 21-28 ..., see ANATEL).
_VALID_DDD = frozenset(
    {*range(11, 20), 21, 22, 24, 27, 28, *range(31, 36), 37, 38, *range(41, 50), 51, 53, 54,
     55, *range(61, 70), 71, 73, 74, 75, 77, 79, *range(81, 90), *range(91, 100)}
)
_PHONE = re.compile(
    r"(?<!\d)(?:\+?\s*55[\s-]*)?\(?(\d{2})\)?[\s.-]*(\d{4,5})[\s.-]?(\d{4})(?!\d)"
)
_EMAIL = re.compile(
    r"(?<![\w.+%-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?![\w-])"
)
_NAME_PREFIX = re.compile(
    r"^(?:pode\s+me\s+chamar\s+de|me\s+chame\s+de|me\s+chamo|meu\s+nome\s+(?:é|e))\s+",
    re.IGNORECASE,
)
# A name is at most 4 words and is not a sentence ("não quero dar meu nome", "bom dia").
_MAX_NAME_WORDS = 4
_NOT_NAME_WORDS = frozenset(
    {"nao", "quero", "sim", "oi", "ola", "bom", "boa", "obrigado", "obrigada", "tchau",
     "pra", "para", "mensagem"}
)
_NAME = re.compile(r"^[^\W\d_](?:[^\W\d_]|['’ -]){1,59}$")


@dataclass(frozen=True)
class ContactInfo:
    """Exactly one of the two is set."""

    telefone: str | None = None  # digits only, DDD included
    email: str | None = None


@dataclass(frozen=True)
class Capture:
    outcome: str  # OK, RETRY or GAVE_UP
    value: str | ContactInfo | None = None
    reply: str | None = None  # fixed text for RETRY and GAVE_UP


def parse_phone(text: str) -> str | None:
    """First Brazilian phone in the text, as digits with DDD, or None."""
    match = _first_phone(text)
    return match[1] if match else None


def _first_phone(text: str) -> tuple[int, str] | None:
    for match in _PHONE.finditer(text):
        ddd, first, last = match.groups()
        number = first + last
        if int(ddd) not in _VALID_DDD:
            continue
        # Mobile: 9 digits starting with 9. Landline: 8 digits starting with 2-5.
        if (len(number) == 9 and number[0] == "9") or (len(number) == 8 and number[0] in "2345"):
            return match.start(), ddd + number
    return None


def parse_email(text: str) -> str | None:
    match = _first_email(text)
    return match[1] if match else None


def _first_email(text: str) -> tuple[int, str] | None:
    for match in _EMAIL.finditer(text):
        address = match[0]
        local = address.split("@")[0]
        if len(address) <= 254 and len(local) <= 64 and ".." not in address:
            return match.start(), address.lower()
    return None


def parse_contact(text: str) -> ContactInfo | None:
    """ONE contact: when the person writes both, the first one in the text wins."""
    phone, email = _first_phone(text), _first_email(text)
    if phone and (not email or phone[0] < email[0]):
        return ContactInfo(telefone=phone[1])
    if email:
        return ContactInfo(email=email[1])
    return None


def parse_name(text: str) -> str | None:
    """The name as the person wants to be called, without lead-in words."""
    name = _NAME_PREFIX.sub("", text.strip()).strip().rstrip(".!,").strip()
    words = name.split()
    if len(words) > _MAX_NAME_WORDS or _NOT_NAME_WORDS & {fold(w) for w in words}:
        return None
    return name if _NAME.match(name) else None


def _failed(retried: bool, retry_text: str) -> Capture:
    if retried:
        return Capture(GAVE_UP, reply=messages.CONTACT_GAVE_UP)
    return Capture(RETRY, reply=retry_text)


def capture_name(text: str, *, retried: bool = False) -> Capture:
    name = None if REMOVED in text else parse_name(text)
    if name is None:
        return _failed(retried, messages.NAME_RETRY)
    return Capture(OK, value=name)


def capture_contact(text: str, *, retried: bool = False) -> Capture:
    """Validate the format; asks again once if the text is removed or malformed."""
    info = None if REMOVED in text else parse_contact(text)
    if info is None:
        return _failed(retried, messages.CONTACT_RETRY)
    return Capture(OK, value=info)


def register_contact(
    repo: Repositorio, conversa_id: str, name: str, info: ContactInfo
) -> Contato:
    contact = Contato(conversa_id, name, telefone=info.telefone, email=info.email)
    repo.salvar_contato(contact)
    return contact


def can_ask_contact(
    *,
    booking_confirmed: bool,
    handed_off: bool,
    optout: bool,
    risk: bool,
    numbers_shown: bool,
) -> bool:
    """Only after a confirmed booking or a hand-off; never after an opt-out; with
    risk, only once the emergency numbers have been shown."""
    if optout or not (booking_confirmed or handed_off):
        return False
    return numbers_shown or not risk


def with_contact_request(
    reply: str,
    *,
    booking_confirmed: bool,
    handed_off: bool,
    optout: bool,
    risk: bool,
    numbers_shown: bool = False,
) -> str:
    """Append the request AFTER the reply. Numbers in the reply itself count as shown."""
    allowed = can_ask_contact(
        booking_confirmed=booking_confirmed,
        handed_off=handed_off,
        optout=optout,
        risk=risk,
        numbers_shown=numbers_shown or messages.EMERGENCY_NUMBERS in reply,
    )
    return f"{reply}\n\n{messages.CONTACT_REQUEST}" if allowed else reply
