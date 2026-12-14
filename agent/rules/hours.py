"""Business days and opening hours, always in America/Recife (ARQUITETURA.md, section b).

Day and hour come from code, never from the model. "Now" comes from an injectable
clock, so tests choose the date. Holidays are NOT handled (declared in the README).
"""

from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    TZ = ZoneInfo("America/Recife")
except ZoneInfoNotFoundError:  # no tz database installed: Recife has no daylight saving
    TZ = timezone(timedelta(hours=-3), "America/Recife")

OPEN_HOUR = 8
CLOSE_HOUR = 18  # the office closes at 18h; the last 45-minute slot starts at 17h

Clock = Callable[[], datetime]


def recife_now() -> datetime:
    return datetime.now(TZ)


def to_recife(moment: datetime) -> datetime:
    """An aware datetime in Recife time; a naive one is taken as already in Recife."""
    if moment.tzinfo is None:
        return moment.replace(tzinfo=TZ)
    return moment.astimezone(TZ)


def is_business_day(day: date) -> bool:
    return day.weekday() < 5  # Monday to Friday


def within_hours(moment: datetime) -> bool:
    moment = to_recife(moment)
    return is_business_day(moment.date()) and OPEN_HOUR <= moment.hour < CLOSE_HOUR


def next_business_time(moment: datetime) -> datetime:
    """`moment` itself when the office is open; else the next opening (8h, business day)."""
    moment = to_recife(moment)
    if within_hours(moment):
        return moment
    day = moment.date()
    if not (is_business_day(day) and moment.hour < OPEN_HOUR):
        day += timedelta(days=1)
    while not is_business_day(day):
        day += timedelta(days=1)
    return datetime.combine(day, time(OPEN_HOUR), tzinfo=TZ)
