"""Local history of dictations, voice edits and read-alouds.

Times are stored as UTC (UNIX epoch plus an ISO-8601 `created_utc` field) and
shown in the local timezone. Saved entries are kept regardless of the 24-hour
window. Nothing leaves the PC.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from kyenote.clock import format_entry_time, to_epoch, to_iso, utc_timestamp

DAY = 24 * 60 * 60

# Public type labels used in the UI.
KIND_LABELS = {
    "dictation": "Dictation",
    "edit": "Voice edit",
    "dictation_edit": "Dictation + Voice edit",
    "smart": "Smart Dictate",
    "read": "Read aloud",
    "summary": "Read aloud",
}


@dataclass
class HistoryEntry:
    id: str
    kind: str  # dictation | edit | dictation_edit | read | summary
    text: str
    created: float  # UNIX epoch, UTC
    saved: bool = False
    extra: dict = field(default_factory=dict)
    created_utc: str = ""  # ISO-8601 UTC, e.g. 2026-11-27T16:30:00Z
    raw_text: str = ""  # transcript before clean-up / AI edits
    before_text: str = ""  # text before a voice edit

    def label(self) -> str:
        return KIND_LABELS.get(self.kind, self.kind.replace("_", " ").title())

    def when(self) -> str:
        return format_entry_time(self.created)

    def audio_path(self) -> str:
        return str(self.extra.get("audio") or "")


class History:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.entries: list[HistoryEntry] = []
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            self.entries = []
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.entries = [_load_entry(item) for item in raw]
            self.entries = [e for e in self.entries if e is not None]
        except (OSError, ValueError, TypeError):
            self.entries = []

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".json.tmp")
            payload = []
            for e in self.entries:
                data = asdict(e)
                data["created_utc"] = e.created_utc or to_iso(e.created)
                payload.append(data)
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            return

    def add(self, kind: str, text: str, now: float | None = None, **extra) -> HistoryEntry:
        ts = utc_timestamp() if now is None else to_epoch(now)
        raw_text = str(extra.pop("raw_text", "") or "")
        before_text = str(extra.pop("before_text", "") or "")
        entry = HistoryEntry(
            uuid.uuid4().hex, kind, text, ts, False, extra,
            created_utc=to_iso(ts), raw_text=raw_text, before_text=before_text,
        )
        self.entries.insert(0, entry)
        self.save()
        return entry

    def update(self, entry_id: str, **fields) -> HistoryEntry | None:
        for e in self.entries:
            if e.id != entry_id:
                continue
            for key, value in fields.items():
                if key == "extra" and isinstance(value, dict):
                    e.extra.update(value)
                elif hasattr(e, key):
                    setattr(e, key, value)
            self.save()
            return e
        return None

    def prune(self, dictation_retention: str, read_retention: str, now: float | None = None) -> None:
        now = utc_timestamp() if now is None else now
        kept = []
        for e in self.entries:
            retention = dictation_retention if e.kind in ("dictation", "edit", "dictation_edit") else read_retention
            if e.saved or retention == "always" or now - e.created < DAY:
                kept.append(e)
        if len(kept) != len(self.entries):
            self.entries = kept
            self.save()

    def of(self, *kinds: str) -> list[HistoryEntry]:
        return [e for e in self.entries if e.kind in kinds]

    def filtered(self, key: str) -> list[HistoryEntry]:
        """Filter dropdown: everything, dictations, edits, reads, combined."""
        if key in ("", "everything"):
            return list(self.entries)
        if key == "dictations":
            return [e for e in self.entries if e.kind in ("dictation", "dictation_edit")]
        if key == "edits":
            return [e for e in self.entries if e.kind in ("edit", "dictation_edit")]
        if key == "reads":
            return [e for e in self.entries if e.kind in ("read", "summary")]
        if key == "combined":
            return [e for e in self.entries if e.kind == "dictation_edit"]
        return list(self.entries)

    def toggle_saved(self, entry_id: str) -> HistoryEntry | None:
        for e in self.entries:
            if e.id == entry_id:
                e.saved = not e.saved
                self.save()
                return e
        return None

    def delete(self, entry_id: str) -> HistoryEntry | None:
        found = next((e for e in self.entries if e.id == entry_id), None)
        self.entries = [e for e in self.entries if e.id != entry_id]
        self.save()
        return found

    def clear(self, *kinds: str, unsaved_only: bool = False) -> None:
        def keep(e: HistoryEntry) -> bool:
            if unsaved_only and e.saved:
                return True
            if kinds and e.kind not in kinds:
                return True
            if unsaved_only:
                return False
            if kinds:
                return False
            return False

        if unsaved_only or kinds:
            self.entries = [e for e in self.entries if keep(e)]
        else:
            # Default clear: never wipe saved entries.
            self.entries = [e for e in self.entries if e.saved]
        self.save()

    def get(self, entry_id: str) -> HistoryEntry | None:
        return next((e for e in self.entries if e.id == entry_id), None)


def _load_entry(item: dict) -> HistoryEntry | None:
    if not isinstance(item, dict):
        return None
    known = {k: v for k, v in item.items() if k in HistoryEntry.__dataclass_fields__}
    if "created" in known:
        known["created"] = to_epoch(known.get("created_utc") or known["created"])
    elif "created_utc" in item:
        known["created"] = to_epoch(item["created_utc"])
    else:
        return None
    if not known.get("created_utc"):
        known["created_utc"] = to_iso(known["created"])
    try:
        return HistoryEntry(**known)
    except TypeError:
        return None
