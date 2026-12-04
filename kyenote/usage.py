"""Which feature spent Sarvam credit (an estimate for Insights).

The Sarvam client reports usage as (kind, amount) from whatever thread made the request.
Work for a feature runs inside `feature(name)` (or `tagged(name, fn)` for thread work), so
the hook can attribute the cost. Untagged calls fall back by kind: audio → Dictation,
speech/vision/transliteration → Read Aloud, LLM → Other.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Callable, Iterator

FEATURES = {
    "dictation": "Dictation",
    "cleanup": "Sarvam clean-up",
    "smart": "Smart Dictate",
    "edit": "Voice Edit",
    "read": "Read Aloud",
    "transformers": "Transformers",
    "other": "Other",
}

_local = threading.local()


def current() -> str:
    return getattr(_local, "feature", "") or ""


@contextmanager
def feature(name: str) -> Iterator[None]:
    previous = current()
    _local.feature = name
    try:
        yield
    finally:
        _local.feature = previous


def tagged(name: str, fn: Callable[[], object]) -> Callable[[], object]:
    """Wrap thread work so its Sarvam calls count towards `name`."""
    def run():
        with feature(name):
            return fn()
    return run


def default_for(kind: str) -> str:
    if kind == "audio_seconds":
        return "dictation"
    if kind in ("tts_v4", "tts_v3", "translit", "lid", "vision_pages"):
        return "read"
    return "other"


def rupees_for(kind: str, amount: float) -> float:
    from kyenote import stats as st
    amount = float(amount or 0)
    return {
        "audio_seconds": amount / 60.0 * st.RATE_DICTATE_PER_MIN,
        "tts_v4": amount / 1000.0 * st.RATE_TTS_V4_PER_1K,
        "tts_v3": amount / 1000.0 * st.RATE_TTS_V3_PER_1K,
        "llm_in": amount / 1e6 * st.RATE_LLM_IN_PER_M,
        "llm_out": amount / 1e6 * st.RATE_LLM_OUT_PER_M,
        "translit": amount / 1000.0 * st.RATE_TRANSLIT_PER_1K,
        "lid": amount / 1000.0 * st.RATE_LID_PER_1K,
        "vision_pages": amount * st.RATE_VISION_PER_PAGE,
    }.get(kind, 0.0)


def record(table: dict, kind: str, amount: float, name: str | None = None) -> str:
    """Add this call's estimated rupees to `table` (feature → rupees). Returns the feature."""
    name = name or current() or default_for(kind)
    if name not in FEATURES:
        name = "other"
    table[name] = round(float(table.get(name, 0.0)) + rupees_for(kind, amount), 6)
    return name


def breakdown(table: dict) -> list[tuple[str, float]]:
    """(label, rupees) in FEATURES order, skipping zeros."""
    rows = []
    for key, label in FEATURES.items():
        value = float((table or {}).get(key, 0.0) or 0.0)
        if value > 0:
            rows.append((label, value))
    return rows
