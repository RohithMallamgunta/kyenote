"""Text that could not be pasted, kept for 24 hours (the Clipboard page)."""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

TTL_SECONDS = 24 * 60 * 60


@dataclass
class ClipEntry:
    id: str
    text: str
    created: float
    reason: str


def clipboard_path(directory: Path) -> Path:
    return directory / "clipboard.json"


def load_entries(path: Path, now: float | None = None) -> list[ClipEntry]:
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = []
    for item in raw if isinstance(raw, list) else []:
        try:
            if item.get("text"):
                entries.append(ClipEntry(str(item["id"]), str(item["text"]), float(item["created"]),
                                         str(item.get("reason") or "paste_failed")))
        except (KeyError, TypeError, ValueError):
            continue
    return prune(entries, now if now is not None else time.time())


def save_entries(path: Path, entries: list[ClipEntry]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps([asdict(e) for e in entries], indent=2, ensure_ascii=False)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(payload + "\n", encoding="utf-8")
    tmp.replace(path)


def prune(entries: list[ClipEntry], now: float, ttl: float = TTL_SECONDS) -> list[ClipEntry]:
    return [e for e in entries if now - e.created < ttl]


def add_entry(entries: list[ClipEntry], text: str, reason: str, now: float) -> list[ClipEntry]:
    cleaned = text.strip()
    if not cleaned:
        return entries
    return [ClipEntry(uuid.uuid4().hex, cleaned, now, reason), *prune(entries, now)]
