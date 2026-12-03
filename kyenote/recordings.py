"""On-disk recordings for dictation, voice-edit instructions and read-aloud audio.

Kept for 24 hours unless the history entry is saved or Settings says Always save.
The folder can be changed in Settings. Paths stay inside the chosen folder.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from kyenote.paths import data_dir

SECTIONS = ("dictation", "edit", "read")
DAY = 24 * 60 * 60


def default_recordings_dir() -> Path:
    path = data_dir() / "recordings"
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return path


def recordings_dir(override: str = "") -> Path:
    if override:
        path = Path(override).expanduser()
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return path
    return default_recordings_dir()


def path_for(entry_id: str, section: str, override: str = "", ext: str = ".wav") -> Path:
    section = section if section in SECTIONS else "dictation"
    folder = recordings_dir(override) / section
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    name = "".join(ch for ch in entry_id if ch.isalnum() or ch in "-_") or "clip"
    return folder / f"{name}{ext}"


def save_wav(entry_id: str, section: str, pcm: bytes, rate: int, override: str = "") -> str:
    from kyenote.silence import write_wav
    dest = path_for(entry_id, section, override)
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        write_wav(dest, pcm, rate)
        return str(dest)
    except OSError:
        return ""


def size_bytes(override: str = "") -> dict[str, int]:
    root = recordings_dir(override)
    out = {s: 0 for s in SECTIONS}
    out["total"] = 0
    for section in SECTIONS:
        folder = root / section
        if not folder.exists():
            continue
        total = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
        out[section] = total
        out["total"] += total
    return out


def format_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    if n < 1024 * 1024 * 1024:
        return f"{n / (1024 * 1024):.1f} MB"
    return f"{n / (1024 * 1024 * 1024):.2f} GB"


def delete_for(entry_id: str, override: str = "") -> None:
    for section in SECTIONS:
        path = path_for(entry_id, section, override)
        if path.exists():
            path.unlink()


def cleanup(keep_ids: set[str], override: str = "", sections: list[str] | None = None,
            older_than: float | None = None, now: float | None = None) -> int:
    """Delete files whose entry is not in `keep_ids`, optionally only older ones / some sections.

    Returns the number of files removed.
    """
    import time
    now = time.time() if now is None else now
    removed = 0
    for section in (sections or SECTIONS):
        if section not in SECTIONS:
            continue
        folder = recordings_dir(override) / section
        if not folder.exists():
            continue
        for path in folder.glob("*"):
            if not path.is_file():
                continue
            stem = path.stem
            if stem in keep_ids:
                continue
            if older_than is not None:
                try:
                    mtime = path.stat().st_mtime
                except OSError:
                    continue
                if now - mtime < older_than:
                    continue
            try:
                path.unlink()
                removed += 1
            except OSError:
                pass
    return removed


def disk_status(override: str = "", warn_bytes: int = 500 * 1024 * 1024) -> dict:
    """Free space on the recordings volume and whether we should prompt a cleanup."""
    root = recordings_dir(override)
    try:
        usage = shutil.disk_usage(root)
        free, total = usage.free, usage.total
    except OSError:
        free, total = 0, 0
    used = size_bytes(override)
    return {
        "free": free,
        "total": total,
        "recordings": used["total"],
        "by_section": used,
        "low": bool(total and free < warn_bytes),
    }
