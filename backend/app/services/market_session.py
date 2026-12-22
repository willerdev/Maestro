"""Trading-session windows for Investor real-market orders."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

_LONDON = ZoneInfo("Europe/London")
_NEW_YORK = ZoneInfo("America/New_York")
_TOKYO = ZoneInfo("Asia/Tokyo")
_HOLIDAYS = {(1, 1), (12, 25)}


def _aware(moment: datetime | None) -> datetime:
    stamp = moment or datetime.now(timezone.utc)
    if stamp.tzinfo is None:
        return stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc)


def session_status(moment: datetime | None = None) -> dict:
    now = _aware(moment)
    asian = _in_local_window(now, _TOKYO, 9, 18)
    london = _in_local_window(now, _LONDON, 8, 17)
    new_york = _in_local_window(now, _NEW_YORK, 8, 17)
    weekend = now.astimezone(_LONDON).weekday() >= 5 and now.astimezone(_NEW_YORK).weekday() >= 5 and now.astimezone(_TOKYO).weekday() >= 5
    open_sessions = []
    if asian:
        open_sessions.append("asian")
    if london:
        open_sessions.append("london")
    if new_york:
        open_sessions.append("new_york")
    return {
        "utc": now.isoformat(),
        "weekend": weekend,
        "holiday": _holiday(now),
        "asian": "asian" in open_sessions,
        "london": "london" in open_sessions,
        "new_york": "new_york" in open_sessions,
        "open": open_sessions,
        "real_market_open": bool(open_sessions),
    }


def real_market_open(moment: datetime | None = None) -> bool:
    return bool(session_status(moment)["real_market_open"])


def next_withdrawal_cycle(moment: datetime | None = None) -> datetime:
    now = _aware(moment)
    start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    if now > start:
        return start + timedelta(days=1)
    return start


def withdrawal_cycle_open(moment: datetime | None = None) -> bool:
    """A cycle is open from 00:00 UTC until the next midnight."""
    now = _aware(moment)
    return now.hour >= 0


def _holiday(now: datetime) -> bool:
    return any((local.month, local.day) in _HOLIDAYS for local in (now.astimezone(_TOKYO), now.astimezone(_LONDON), now.astimezone(_NEW_YORK)))


def _in_local_window(now: datetime, zone: ZoneInfo, start_hour: int, end_hour: int) -> bool:
    local = now.astimezone(zone)
    if local.weekday() >= 5 or (local.month, local.day) in _HOLIDAYS:
        return False
    minutes = local.hour * 60 + local.minute
    return start_hour * 60 <= minutes < end_hour * 60
