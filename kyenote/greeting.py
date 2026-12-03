"""Home greeting copy. First-time users must never see 'Welcome back'."""

from __future__ import annotations

from datetime import datetime

# Short, warm, professional. No cheesy late-night lines.
# First-run lines are time-neutral so they work at any hour.
FIRST_SUBLINES = (
    "Hold Ctrl + Win and start talking. Kyenote is ready.",
    "Your shortcuts are set. Dictate into the app you're in.",
)

# Every line in a pool must fit that bucket only.
SUBLINES = {
    "morning": (
        "Hold Ctrl + Win to dictate into the app you're in.",
        "A clear start — your shortcuts are ready.",
        "Open Insights when you want to see how you've been writing.",
    ),
    "afternoon": (
        "Hold Ctrl + Win to dictate into the app you're in.",
        "Your last sentence is one hold away.",
        "Open Insights when you want to see how you've been writing.",
    ),
    "evening": (
        "Hold Ctrl + Win to dictate into the app you're in.",
        "Your last sentence is one hold away.",
        "Open Insights when you want to see how you've been writing.",
    ),
    "late_night": (
        "Your shortcuts are ready, even at this hour.",
        "Dictate a last note and pick it up again tomorrow.",
    ),
    "early_hours": (
        "Your shortcuts are ready, even at this hour.",
        "Write the thought down now, and pick it up later today.",
    ),
}

PERIOD_LABEL = {
    "morning": "Morning",
    "afternoon": "Afternoon",
    "evening": "Evening",
    "late_night": "Late night",
    "early_hours": "Early hours",
}


def period_key(hour: int) -> str:
    """5–12 morning, 12–17 afternoon, 17–21 evening, 21–24 late night, 0–5 early hours."""
    hour = int(hour) % 24
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 21:
        return "evening"
    if 21 <= hour < 24:
        return "late_night"
    return "early_hours"


def period_label(hour: int) -> str:
    return PERIOD_LABEL[period_key(hour)]


def greeting_meta(now: datetime | None = None) -> str:
    """A date and time-of-day line for the Home hero, e.g. 'Saturday, 28 November  ·  Evening'."""
    now = now or datetime.now().astimezone()
    date = f"{now.strftime('%A')}, {now.day} {now.strftime('%B')}"
    return f"{date}  ·  {period_label(now.hour)}"


def greeting_text(
    name: str,
    now: datetime | None = None,
    *,
    first_run: bool = False,
) -> tuple[str, str, str]:
    """Return (title, meta, subline) for the Home hero.

    First name is required in setup, so the title always includes it.
    first_run is True until the person has seen the main window once:
    the title is then 'Welcome, {name}', never 'Welcome back'.
    Later launches always use 'Welcome back, {name}'. Time of day lives
    on the meta line, not in the title. The subline is chosen from the
    pool for that time-of-day bucket.
    """
    now = now or datetime.now().astimezone()
    who = (name or "").strip() or "there"
    yday = now.timetuple().tm_yday
    meta = greeting_meta(now)
    key = period_key(now.hour)

    if first_run:
        title = f"Welcome, {who}"
        return title, meta, FIRST_SUBLINES[yday % len(FIRST_SUBLINES)]

    title = f"Welcome back, {who}"
    pool = SUBLINES[key]
    return title, meta, pool[yday % len(pool)]


def is_late_night(now: datetime | None = None) -> bool:
    """True from 21:00 through 04:59 (late night and early hours)."""
    key = period_key((now or datetime.now().astimezone()).hour)
    return key in ("late_night", "early_hours")
