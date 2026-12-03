"""Insights helpers: percentage rounding that sums to 100, and chart units."""

from __future__ import annotations

from typing import Iterable


def largest_remainder_percentages(weights: dict[str, float]) -> list[tuple[str, int]]:
    """Turn non-negative weights into integer percents that sum to 100.

    Uses the largest-remainder method. Zero or empty input returns [].
    """
    items = [(name, max(0.0, float(value))) for name, value in weights.items()]
    total = sum(value for _, value in items)
    if total <= 0 or not items:
        return []
    raw = [(name, value * 100.0 / total) for name, value in items]
    floors = [(name, int(pct)) for name, pct in raw]
    remainder = 100 - sum(p for _, p in floors)
    leftovers = sorted(
        ((pct - int(pct), name) for name, pct in raw),
        key=lambda item: (-item[0], item[1]),
    )
    bumped = {name: floor for name, floor in floors}
    for i in range(remainder):
        bumped[leftovers[i][1]] += 1
    # Keep the original insertion order.
    return [(name, bumped[name]) for name, _ in items]


def with_other(weights: dict[str, float], *, max_rows: int = 6) -> dict[str, float]:
    """Keep the biggest rows and fold the rest into Other, if needed."""
    if len(weights) <= max_rows:
        return dict(weights)
    ranked = sorted(weights.items(), key=lambda item: (-item[1], item[0]))
    keep = dict(ranked[: max_rows - 1])
    other = sum(value for _, value in ranked[max_rows - 1 :])
    if other:
        keep["Other"] = other
    return keep


def chart_unit(values_minutes: Iterable[float]) -> tuple[str, list[float]]:
    """Pick minutes, or hours when the largest value is over 60 minutes."""
    values = [max(0.0, float(v)) for v in values_minutes]
    peak = max(values, default=0.0)
    if peak > 60:
        return "hours", [v / 60.0 for v in values]
    return "minutes", values


FRIENDLY_APPS = {
    "pythonw.exe": "Kyenote",
    "python.exe": "Kyenote",
    "kyenote.exe": "Kyenote",
    "kyenote": "Kyenote",
}


def friendly_app_name(raw: str) -> str:
    text = (raw or "").strip() or "Unknown"
    key = text.lower()
    if key in FRIENDLY_APPS:
        return FRIENDLY_APPS[key]
    # Strip a path, keep the filename, drop .exe for a slightly friendlier label
    # only when we have a known mapping; otherwise show the original basename.
    base = text.replace("\\", "/").split("/")[-1]
    mapped = FRIENDLY_APPS.get(base.lower())
    if mapped:
        return mapped
    if base.lower() == "notepad.exe":
        return "Notepad"
    if base.lower() in {"winword.exe", "word.exe"}:
        return "Word"
    if base.lower() in {"excel.exe"}:
        return "Excel"
    if base.lower() in {"powerpnt.exe", "powerpoint.exe"}:
        return "PowerPoint"
    if base.lower() in {"chrome.exe", "google chrome"}:
        return "Chrome"
    if base.lower() in {"msedge.exe", "msedge"}:
        return "Edge"
    if base.lower() in {"firefox.exe"}:
        return "Firefox"
    if base.lower() in {"code.exe"}:
        return "VS Code"
    if base.lower() in {"outlook.exe"}:
        return "Outlook"
    if base.lower().endswith(".exe") and len(base) > 4:
        # Keep the executable name so an unknown app is still recognisable.
        return base
    return text
