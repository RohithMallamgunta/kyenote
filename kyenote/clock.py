"""Store history times as aware UTC; show them in the local timezone."""

from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

# Display names follow the user's machine timezone, not a hard-coded zone.


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_timestamp() -> float:
    return utc_now().timestamp()


def aware_utc(value) -> datetime:
    """Accept a UNIX timestamp, an ISO string, or a datetime; return UTC-aware."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            # Legacy naive values were written with time.time()/fromtimestamp local
            # convention: treat naive as UTC (time.time() epoch is UTC).
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    if isinstance(value, str) and value.strip():
        text = value.strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return utc_now()
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    return utc_now()


def to_epoch(value) -> float:
    return aware_utc(value).timestamp()


def to_iso(value) -> str:
    return aware_utc(value).isoformat().replace("+00:00", "Z")


def local_zone():
    return datetime.now().astimezone().tzinfo or timezone.utc


def to_local(value, tz=None) -> datetime:
    return aware_utc(value).astimezone(tz or local_zone())


def format_entry_time(value, now: datetime | None = None, tz=None) -> str:
    """e.g. 'Today · 10:30 AM', 'Yesterday · 6:05 PM', '12 Nov · 4:00 PM'."""
    tz = tz or local_zone()
    local = to_local(value, tz)
    now = now or datetime.now(tz)
    if now.tzinfo is None:
        now = now.replace(tzinfo=tz)
    else:
        now = now.astimezone(tz)
    clock = local.strftime("%I:%M %p").lstrip("0")
    today = now.date()
    day = local.date()
    if day == today:
        prefix = "Today"
    elif day == today.fromordinal(today.toordinal() - 1):
        prefix = "Yesterday"
    elif day.year == today.year:
        prefix = local.strftime("%d %b").lstrip("0")
    else:
        prefix = local.strftime("%d %b %Y").lstrip("0")
    return f"{prefix} · {clock}"


def calendar_day(value, tz=None) -> date:
    return to_local(value, tz).date()
