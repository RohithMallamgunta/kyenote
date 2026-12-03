"""Where Kyenote keeps its files. On Windows that is %LOCALAPPDATA%\\Kyenote."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def data_dir() -> Path:
    override = os.environ.get("KYENOTE_DATA_DIR")
    if override:
        path = Path(override)
    elif sys.platform == "win32":
        root = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        path = Path(root) / "Kyenote"
    else:
        root = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        path = Path(root) / "kyenote"
    path.mkdir(parents=True, exist_ok=True)
    return path


def log_path() -> Path:
    path = data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path / "kyenote.log"
