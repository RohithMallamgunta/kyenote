"""Time saved, streaks and the rupee estimate on Home. Local counters only."""

from __future__ import annotations

import datetime as _dt
import math

TYPING_WPM = 40.0

# Pay-as-you-go rates (₹, before GST) from docs.sarvam.ai/api/getting-started/pricing, Nov 2026.
RATE_DICTATE_PER_MIN = 0.50
RATE_TTS_V4_PER_1K = 2.0
RATE_TTS_V3_PER_1K = 3.0
RATE_LLM_IN_PER_M = 10.0
RATE_LLM_OUT_PER_M = 25.0
RATE_TRANSLIT_PER_1K = 2.0
RATE_LID_PER_1K = 0.35
RATE_VISION_PER_PAGE = 0.50


def word_count(text: str) -> int:
    return len([w for w in text.split() if w])


def record_speech(settings, outcome) -> None:
    """Count spoken words against the same take's untrimmed recording duration.

    Output totals include AI drafts and snippet expansions, so they cannot measure
    speaking speed. Missing transcripts or durations contribute neither counter.
    """
    words = word_count(getattr(outcome, "raw", "") or "")
    seconds = getattr(outcome, "recording_seconds", 0.0) or 0.0
    if not words or not math.isfinite(seconds) or seconds <= 0:
        return
    settings.stats_spoken_words += words
    settings.stats_spoken_seconds += seconds


def speaking_wpm(words: int, seconds: float) -> float:
    """Duration-weighted speaking speed; never include time between takes."""
    if words <= 0 or not math.isfinite(seconds) or seconds <= 0:
        return 0.0
    return words * 60.0 / seconds


def time_saved_seconds(words: int, dictation_seconds: float, wpm: float = TYPING_WPM) -> float:
    if wpm <= 0:
        raise ValueError("wpm must be positive")
    return (words / wpm) * 60.0 - dictation_seconds


def format_minutes(seconds: float) -> str:
    minutes = seconds / 60.0
    if abs(minutes) < 0.05:
        return "0 min"
    if abs(minutes) < 10:
        return f"{minutes:.1f} min"
    return f"{minutes:.0f} min"


def streak(days: list[str], today: _dt.date | None = None) -> int:
    today = today or _dt.date.today()
    have = set(days)
    count = 0
    day = today
    if day.isoformat() not in have:
        day = today - _dt.timedelta(days=1)
    while day.isoformat() in have:
        count += 1
        day -= _dt.timedelta(days=1)
    return count


def estimate_rupees(settings) -> float:
    return (
        settings.usage_audio_seconds / 60.0 * RATE_DICTATE_PER_MIN
        + settings.usage_tts_chars_v4 / 1000.0 * RATE_TTS_V4_PER_1K
        + settings.usage_tts_chars_v3 / 1000.0 * RATE_TTS_V3_PER_1K
        + settings.usage_llm_in / 1e6 * RATE_LLM_IN_PER_M
        + settings.usage_llm_out / 1e6 * RATE_LLM_OUT_PER_M
        + settings.usage_translit_chars / 1000.0 * RATE_TRANSLIT_PER_1K
        + settings.usage_lid_chars / 1000.0 * RATE_LID_PER_1K
        + settings.usage_vision_pages * RATE_VISION_PER_PAGE
    )
