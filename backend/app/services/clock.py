"""One place for "now" and "today", so tests can move the date. Business days are Phnom Penh calendar days (SRS 5)."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.core.config import get_settings

ZONE = ZoneInfo(get_settings().TZ)
_shift = timedelta(0)


def now() -> datetime:
    return datetime.now(timezone.utc) + _shift


def today() -> date:
    return now().astimezone(ZONE).date()


def local_day(moment: datetime) -> date:
    return aware(moment).astimezone(ZONE).date()


def aware(moment: datetime) -> datetime:
    """SQLite gives timestamps back without a time zone; they are UTC."""
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def travel(**delta) -> None:
    """Tests only: travel(days=31); travel() goes back to the real time."""
    global _shift
    _shift = timedelta(**delta)
