"""First-run greetings must never say Welcome back; later launches always do.

Time-of-day buckets: 5–12 morning, 12–17 afternoon, 17–21 evening,
21–24 late night, 0–5 early hours.
"""

from datetime import datetime, timezone, timedelta

from kyenote.greeting import (
    FIRST_SUBLINES,
    SUBLINES,
    greeting_text,
    greeting_meta,
    period_key,
    period_label,
)

IST = timezone(timedelta(hours=5, minutes=30))

BOUNDARIES = (
    ((0, 0), "early_hours", "Early hours"),
    ((2, 52), "early_hours", "Early hours"),
    ((4, 59), "early_hours", "Early hours"),
    ((5, 0), "morning", "Morning"),
    ((11, 59), "morning", "Morning"),
    ((12, 0), "afternoon", "Afternoon"),
    ((16, 59), "afternoon", "Afternoon"),
    ((17, 0), "evening", "Evening"),
    ((20, 59), "evening", "Evening"),
    ((21, 0), "late_night", "Late night"),
    ((23, 59), "late_night", "Late night"),
)

# Words that must not appear in a given bucket's sublines (or first-run lines).
# "evening" after midnight was the bug Rohith would see.
FORBIDDEN = {
    "morning": ("afternoon", "evening", "late night", "late evening", "tonight", "night owl", "proper rest"),
    "afternoon": ("morning", "evening", "late night", "late evening", "tonight", "night owl", "proper rest"),
    "evening": ("morning", "afternoon", "late night", "late evening", "night owl", "proper rest"),
    "late_night": ("morning", "afternoon", "evening", "late evening", "night owl", "proper rest"),
    "early_hours": ("morning", "afternoon", "evening", "late evening", "late night", "tonight", "night owl", "proper rest"),
    "first_run": ("morning", "afternoon", "evening", "late night", "late evening", "tonight", "night owl", "proper rest"),
}


def _at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, 28, hour, minute, tzinfo=IST)


def _assert_clean(text: str, forbidden: tuple[str, ...], label: str) -> None:
    lower = text.lower()
    for word in forbidden:
        assert word not in lower, f"{label!r} contains {word!r}: {text!r}"


def test_boundary_hours_map_to_the_right_bucket():
    for (hour, minute), key, label in BOUNDARIES:
        now = _at(hour, minute)
        assert period_key(now.hour) == key, (hour, minute)
        assert period_label(now.hour) == label
        assert label in greeting_meta(now)
        assert "Late evening" not in greeting_meta(now)


def test_first_run_at_252_am_is_welcome_and_early_hours():
    title, meta, sub = greeting_text("Rohith", now=_at(2, 52), first_run=True)
    assert title == "Welcome, Rohith"
    assert "Welcome back" not in title
    assert "Early hours" in meta
    assert "Late evening" not in meta
    assert "Saturday, 28 November" in meta
    _assert_clean(sub, FORBIDDEN["first_run"], "first-run subline")
    assert sub in FIRST_SUBLINES


def test_first_run_is_welcome_never_back():
    title, meta, sub = greeting_text("Rohith", now=_at(23, 30), first_run=True)
    assert title == "Welcome, Rohith"
    assert "Welcome back" not in title
    assert "Late night" in meta
    _assert_clean(sub, FORBIDDEN["first_run"], "first-run subline")


def test_first_run_early_morning_is_still_welcome():
    title, meta, _ = greeting_text("Ada", now=_at(3), first_run=True)
    assert title == "Welcome, Ada"
    assert "Welcome back" not in title
    assert "Early hours" in meta


def test_later_launch_always_says_welcome_back():
    for (hour, minute), key, label in BOUNDARIES:
        title, meta, sub = greeting_text("Ada", now=_at(hour, minute), first_run=False)
        assert title == "Welcome back, Ada", (hour, minute)
        assert label in meta
        assert sub in SUBLINES[key]
        _assert_clean(title + meta + sub, FORBIDDEN[key], f"{key} at {hour}:{minute:02d}")


def test_every_subline_fits_its_bucket():
    for key, pool in SUBLINES.items():
        assert pool, key
        for line in pool:
            _assert_clean(line, FORBIDDEN[key], f"{key} pool")
    for line in FIRST_SUBLINES:
        _assert_clean(line, FORBIDDEN["first_run"], "first-run pool")


def test_title_always_includes_a_name():
    # Setup requires a first name; the greeting still includes a fallback
    # so the hero never reads as an empty 'Welcome,'.
    title, _, _ = greeting_text("", now=_at(8), first_run=True)
    assert title == "Welcome, there"
    title, _, _ = greeting_text("  ", now=_at(8), first_run=False)
    assert title == "Welcome back, there"
