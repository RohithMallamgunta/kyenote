"""Plain logic behind the tray popup (no Qt): the single Recent entry and the
Read Aloud model/voice choices. Reads the existing history and clipboard stores
as they are; nothing here writes their files or changes their format."""

from __future__ import annotations

from dataclasses import dataclass

# History kinds that count as "something the user dictated" for Recent.
# Read Aloud entries (read, summary) are not shown there.
RECENT_LABELS = {
    "dictation": "Dictation",
    "edit": "Voice Edit",
    "dictation_edit": "Voice Edit",
    "smart": "Smart Dictate",
}
CLIPBOARD_LABEL = "Clipboard"


@dataclass(frozen=True)
class RecentItem:
    source: str  # "history" | "clipboard"
    entry_id: str
    label: str
    text: str
    created: float


def recent_item(history_entries, clips) -> RecentItem | None:
    """The newest item across dictation-type history and the Clipboard store.

    When the newest is a clipboard copy of text that is also in history (a paste that
    failed is kept in both), the history entry wins so the label says what it was."""
    candidates: list[RecentItem] = []
    for e in history_entries or []:
        label = RECENT_LABELS.get(getattr(e, "kind", ""))
        text = str(getattr(e, "text", "") or "").strip()
        if label and text:
            candidates.append(RecentItem("history", str(e.id), label, text, float(e.created)))
    for c in clips or []:
        text = str(getattr(c, "text", "") or "").strip()
        if text:
            candidates.append(RecentItem("clipboard", str(c.id), CLIPBOARD_LABEL, text, float(c.created)))
    if not candidates:
        return None
    best = max(candidates, key=lambda item: item.created)
    if best.source == "clipboard":
        twins = [c for c in candidates if c.source == "history" and c.text == best.text]
        if twins:
            best = max(twins, key=lambda item: item.created)
    return best


def preview(text: str, limit: int = 120) -> str:
    """One paragraph, whitespace collapsed, cut with an ellipsis (the label elides further)."""
    flat = " ".join(str(text or "").split())
    if len(flat) <= limit:
        return flat
    return flat[: max(0, limit - 1)].rstrip() + "…"


def _voice_language(settings) -> str:
    lang = getattr(settings, "tts_language", "auto") or "auto"
    if settings.tts_model == "piper" or lang == "auto":
        return "en-IN"
    return lang


def voice_choices(settings) -> tuple[list[tuple[str, str]], str]:
    """(options, current) for the Voice selector: the same list the Read Aloud page shows."""
    if settings.tts_model == "piper":
        from kyenote.ui.widgets import PIPER_VOICE_OPTIONS
        return list(PIPER_VOICE_OPTIONS), settings.tts_piper_voice
    lang = _voice_language(settings)
    if settings.tts_model == "bulbul:v3":
        from kyenote.languages import V3_VOICES
        return [(v, v.title()) for v in V3_VOICES], settings.tts_voices_v3.get(lang) or ""
    from kyenote.languages import default_voice_for, voice_label, voices_for
    options = [(v, voice_label(v)) for v in voices_for(lang, settings.tts_model)]
    return options, settings.tts_voices.get(lang) or default_voice_for(lang, settings.tts_model)


def set_voice(settings, voice: str) -> None:
    """Save a Voice pick exactly where the Read Aloud page saves it."""
    if not voice:
        return
    lang = _voice_language(settings)
    if settings.tts_model == "piper":
        settings.tts_piper_voice = voice
    elif settings.tts_model == "bulbul:v3":
        settings.tts_voices_v3[lang] = voice
    else:
        settings.tts_voices[lang] = voice
