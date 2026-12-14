"""Request parsing and free-slot search for the simulated agenda (step 2.5).

Everything here is code: the model never reads or writes a date. Slots are 45-minute
consultations that start on the hour, 8h to 17h, Monday to Friday (Recife time).

Simulated occupancy rule: a slot is busy when
    (date.toordinal() + start hour + lawyer offset) % 4 == 0
with offsets Helena 0, Rafael 1, Camila 2. So about one slot in four is taken, the
same way every run, and the pattern differs from one lawyer to another.
"""

import re
from collections.abc import Collection
from dataclasses import dataclass, replace
import datetime as dt
from datetime import date, datetime, time, timedelta

from agent.rules.hours import CLOSE_HOUR, OPEN_HOUR, TZ, is_business_day, to_recife
from agent.rules.normalize import fold

SLOT_MINUTES = 45
MIN_LEAD = timedelta(hours=2)
MAX_OFFERED = 3
HORIZON_DAYS = 14  # how far one search looks
MAX_DAYS_AHEAD = 30  # nothing is offered beyond this, counted from today
TIME_FORMAT = "%Y-%m-%dT%H:%M"  # how a slot is stored: local time, fixed width

LAWYER_BY_AREA = {"trabalhista": "Dra. Helena Siqueira", "familia": "Dr. Rafael Monteiro"}
DEFAULT_LAWYER = "Camila Duarte"  # area not defined
_OFFSET = {"Dra. Helena Siqueira": 0, "Dr. Rafael Monteiro": 1, DEFAULT_LAWYER: 2}

MORNING, AFTERNOON = "manha", "tarde"
_PERIOD_HOURS = {MORNING: range(OPEN_HOUR, 12), AFTERNOON: range(12, CLOSE_HOUR)}
_WEEKDAYS = ("segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo")
_WEEKDAY_LABEL = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
                  "sexta-feira", "sábado", "domingo")
_MONTHS = ("janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto",
           "setembro", "outubro", "novembro", "dezembro")

_DATE = re.compile(rf"\b(\d{{1,2}})\s*(?:/|de\s+)\s*(\d{{1,2}}|{'|'.join(_MONTHS)})\b")
_HOUR = re.compile(r"\b(?:as\s+)?(\d{1,2})\s*(?::|h(?![a-z])|hs\b|horas?\b)\s*(\d{2})?|\bas\s+(\d{1,2})\b")
_WEEKDAY = re.compile(rf"\b({'|'.join(_WEEKDAYS)})\b")
_NEXT_WEEK = re.compile(r"\b(semana que vem|proxima semana|semana seguinte)\b")
_MORNING = re.compile(r"\b(manha|cedo)\b")
_AFTERNOON = re.compile(r"(?<!boa )\btarde\b")  # "boa tarde" is a greeting


@dataclass(frozen=True)
class Request:
    """What the client asked for. Every field is optional; empty means "any time"."""

    date: dt.date | None = None  # hoje, amanhã, dd/mm
    weekday: int | None = None  # 0 = Monday
    next_week: bool = False
    hour: int | None = None
    period: str | None = None  # MORNING or AFTERNOON

    def is_empty(self) -> bool:
        return self == Request()

    def matches(self, slot: datetime) -> bool:
        """Does a proposed slot fit this request? (used to read a choice)"""
        return (
            (self.date is None or slot.date() == self.date)
            and (self.weekday is None or slot.weekday() == self.weekday)
            and (self.hour is None or slot.hour == self.hour)
            and (self.period is None or slot.hour in _PERIOD_HOURS[self.period])
        )


def parse_request(text: str, today: date) -> Request | None:
    """Read hoje, amanhã, weekday, dd/mm, "de manhã", "à tarde", "às 14h", "semana que vem".

    Returns an empty Request when the text names nothing, and None when it names
    something impossible (31/04, 30 de fevereiro, 17h30, an hour outside 8h-17h).
    """
    t = fold(text)
    day = weekday = hour = period = None
    if m := _DATE.search(t):
        month = int(m[2]) if m[2].isdigit() else _MONTHS.index(m[2]) + 1
        try:  # an earlier month means next year; an earlier day this month is just past
            day = date(today.year + (month < today.month), month, int(m[1]))
        except ValueError:
            return None
    elif "depois de amanha" in t:
        day = today + timedelta(days=2)
    elif re.search(r"\bamanha\b", t):
        day = today + timedelta(days=1)
    elif re.search(r"\bhoje\b", t):
        day = today
    if m := _WEEKDAY.search(t):
        weekday = _WEEKDAYS.index(m[1])
    if m := _HOUR.search(t):
        hour, minutes = int(m[1] or m[3]), int(m[2] or 0)
        if minutes or not OPEN_HOUR <= hour < CLOSE_HOUR:
            return None
    if _MORNING.search(t):
        period = MORNING
    elif _AFTERNOON.search(t):
        period = AFTERNOON
    return Request(day, weekday, bool(_NEXT_WEEK.search(t)), hour, period)


def lawyer_for(area: str) -> str:
    return LAWYER_BY_AREA.get(area, DEFAULT_LAWYER)


def is_busy_by_rule(lawyer: str, slot: datetime) -> bool:
    return (slot.date().toordinal() + slot.hour + _OFFSET[lawyer]) % 4 == 0


def to_text(slot: datetime) -> str:
    return slot.strftime(TIME_FORMAT)


def from_text(value: str) -> datetime:
    return datetime.strptime(value, TIME_FORMAT).replace(tzinfo=TZ)


def describe(slot: datetime) -> str:
    """"terça-feira, 15/12/2026, às 10h" """
    return f"{_WEEKDAY_LABEL[slot.weekday()]}, {slot:%d/%m/%Y}, às {slot.hour}h"


def free_slots(
    request: Request,
    now: datetime,
    lawyer: str,
    booked: Collection[str] = (),
    limit: int = MAX_OFFERED,
    *,
    from_end: bool = False,
) -> list[datetime]:
    """Up to `limit` free slots, earliest first, never in the past, within 2 hours or
    more than 30 days from today.

    The search starts on the day asked for and moves forward (a Sunday or a full day
    falls through to the next business day), up to 14 days. With `from_end` it goes the
    other way: the latest free slots inside the 30 days (for a request beyond them).
    `booked` holds the slots already taken for this lawyer, as stored text.
    """
    now = to_recife(now)
    today, horizon = now.date(), now.date() + timedelta(days=MAX_DAYS_AHEAD)
    first = today
    if request.next_week:  # Monday of the next week
        first += timedelta(days=7 - first.weekday())
    if request.date and request.date > first:
        first = request.date
    last = first + timedelta(days=HORIZON_DAYS - 1)
    if request.next_week and request.weekday is None and request.date is None:
        last = first + timedelta(days=4)  # "semana que vem" stays in that week
    if from_end:
        first, last = today, horizon
    last = min(last, horizon)
    days = [first + timedelta(days=i) for i in range(max((last - first).days + 1, 0))]
    if from_end:
        days.reverse()
    # The date only says where to start; the other fields filter every slot.
    wanted = replace(request, date=None)
    hours = range(OPEN_HOUR, CLOSE_HOUR)
    found: list[datetime] = []
    for day in days:
        if not (is_business_day(day) and request.weekday in (None, day.weekday())):
            continue
        for hour in reversed(hours) if from_end else hours:
            slot = datetime.combine(day, time(hour), tzinfo=TZ)
            if (
                wanted.matches(slot)
                and slot >= now + MIN_LEAD
                and not is_busy_by_rule(lawyer, slot)
                and to_text(slot) not in booked
            ):
                found.append(slot)
                if len(found) == limit:
                    return sorted(found)
    return sorted(found)
