"""Frozen-safe paths for icons and fonts.

PyInstaller extracts data files under sys._MEIPASS. A normal checkout uses the
assets directory next to the kyenote package.
"""

from __future__ import annotations

import sys
from pathlib import Path

UI_ASSETS = (
    "logo/kyenote.ico",
    "logo/kyenote-icon-256.png",
    "logo/kyenote-logo-ink.png",
    "logo/kyenote-logo-white.png",
    "logo/kyenote-mark-ink.png",
    "logo/kyenote-mark-white.png",
    "fonts/Inter-Regular.ttf",
    "fonts/Inter-Medium.ttf",
    "fonts/Inter-Semibold.ttf",
    "fonts/Sora.ttf",
)


def bundle_root() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def resource_path(*parts: str) -> Path:
    return bundle_root().joinpath("assets", *parts)
