from datetime import datetime, timezone, timedelta

from kyenote.clock import aware_utc, format_entry_time, to_epoch, to_iso, utc_now


def test_iso_round_trip_is_aware_utc():
    now = utc_now()
    iso = to_iso(now)
    assert iso.endswith("Z")
    back = aware_utc(iso)
    assert back.tzinfo is not None
    assert abs((back - now).total_seconds()) < 0.002
    assert abs(to_epoch(iso) - now.timestamp()) < 0.002


def test_naive_epoch_is_treated_as_utc():
    moment = datetime(2024, 11, 25, 5, 40, tzinfo=timezone.utc)
    dt = aware_utc(moment.timestamp())
    assert dt.tzinfo is not None
    assert dt.hour == 5 and dt.minute == 40
    # A naive datetime is interpreted as UTC, not as local wall time.
    naive = datetime(2024, 11, 25, 5, 40)
    assert aware_utc(naive).hour == 5


def test_display_today_yesterday_and_date_in_local_zone():
    tz = timezone(timedelta(hours=5, minutes=30), name="IST")
    now = datetime(2026, 11, 27, 22, 0, tzinfo=tz)
    today = now.replace(hour=10, minute=30)
    yesterday = (now - timedelta(days=1)).replace(hour=18, minute=5)
    older = datetime(2026, 11, 12, 16, 0, tzinfo=tz)
    assert format_entry_time(today, now=now, tz=tz) == "Today · 10:30 AM"
    assert format_entry_time(yesterday, now=now, tz=tz) == "Yesterday · 6:05 PM"
    assert format_entry_time(older, now=now, tz=tz) == "12 Nov · 4:00 PM"
    # A UTC instant is shown in the given local zone (IST is UTC+5:30).
    utc = datetime(2026, 11, 27, 5, 0, tzinfo=timezone.utc)
    assert "10:30 AM" in format_entry_time(utc, now=now, tz=tz)
