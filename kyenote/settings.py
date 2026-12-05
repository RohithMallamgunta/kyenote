"""Settings live in a JSON file under the Kyenote data directory. The API key never does."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from kyenote.languages import (
    DEFAULT_V3_VOICE,
    DEFAULT_V4_VOICE,
    DICTATE_CODES,
    SCRIPT_CODES,
    STYLE_PRESETS,
    TTS_CODES,
    V3_VOICES,
    V4_VOICES,
)
from kyenote.dictionary import (
    VOCAB_MAX_ENTRIES,
    VOCAB_MAX_SOUNDS,
    clean_sounds_like,
    entry_is_sane,
    migrate_entry,
    vocabulary as dictionary_vocabulary,
)
from kyenote.paths import data_dir
from kyenote.transformers import DEFAULT_TRIGGER_WORD

# Final round: one Win-plus-modifier family. The dedicated "read selected text" and
# "read a screen area" shortcuts are gone; the Read Aloud chooser covers both.
DEFAULT_HOTKEYS: dict[str, list[str]] = {
    "dictate": ["ctrl", "win"],
    "edit": ["alt", "win"],
    "smart": ["ctrl", "alt", "win"],
    "chooser": ["shift", "alt", "win"],
    "pause": ["alt", "shift", "p"],
}
HOTKEY_LABELS = {
    "dictate": "Dictate (hold)",
    "edit": "Voice Edit (hold)",
    "smart": "Smart Dictate (hold)",
    "chooser": "Read Aloud chooser",
    "pause": "Pause or resume shortcuts",
}
# Bumped when an update must reset something once. 2 = the final-round shortcut defaults:
# every existing install is moved to the new defaults once; later changes stick.
SETTINGS_VERSION = 2
TTS_MODELS = ("bulbul:v4-flash", "bulbul:v3", "piper")
DEFAULT_DICTATE_MODEL = "dictate-v1-2026-11-11"
SUMMARY_LENGTHS = ("short", "detailed")
OCR_ENGINES = ("windows", "vision")
RETENTION = ("24h", "always")
PACES = (0.75, 1.0, 1.25, 1.5, 1.75)
PLAYBACK_PACES = tuple(round(x * 0.25, 2) for x in range(1, 9))  # 0.25 to 2.0
THEMES = ("light", "dark", "system")
# UI labels for the Settings (and any other) theme picker. The stored value is the first item.
THEME_CHOICES = (("light", "Light"), ("dark", "Dark"), ("system", "System default"))
OFFLINE_STT_MODELS = ("", "tiny", "base", "large-v3-turbo")


@dataclass
class Settings:
    version: int = SETTINGS_VERSION
    onboarding_complete: bool = False
    first_name: str = ""
    last_name: str = ""
    welcome_seen: bool = False
    # Dictation
    language: str = "auto"
    script_mode: str = "codemix"
    style_preset: str = "clean"
    # v4: hold Ctrl+Alt+Win (default), say what you want written; sarvam-105b writes it.
    smart_write: bool = True
    style_rules: str = ""
    dictate_model: str = DEFAULT_DICTATE_MODEL
    microphone: str = ""
    dictionary: list[dict] = field(default_factory=list)  # {"word": str, "sounds_like": [str]}
    snippets: list[dict] = field(default_factory=list)  # {"trigger": str, "expansion": str}
    # Voice edit
    undo_seconds: int = 8
    # Read aloud
    tts_model: str = "bulbul:v4-flash"
    tts_language: str = "auto"
    tts_voices: dict = field(default_factory=lambda: dict(DEFAULT_V4_VOICE))
    tts_voices_v3: dict = field(default_factory=lambda: dict(DEFAULT_V3_VOICE))
    tts_pace: float = 1.0
    summary_length: str = "short"
    ocr_engine: str = "windows"
    # Shortcuts
    hotkeys: dict = field(default_factory=lambda: {k: list(v) for k, v in DEFAULT_HOTKEYS.items()})
    # Privacy
    dictation_retention: str = "24h"
    read_retention: str = "24h"
    start_with_windows: bool = False
    paused: bool = False
    # Stats and usage estimate (local counters, not Sarvam's billing)
    stats_words: int = 0
    stats_dictation_seconds: float = 0.0
    # Speaking speed starts fresh: older output counters include AI drafts and expansions.
    stats_spoken_words: int = 0
    stats_spoken_seconds: float = 0.0
    stats_days: list[str] = field(default_factory=list)
    usage_audio_seconds: float = 0.0
    usage_tts_chars_v4: int = 0
    usage_tts_chars_v3: int = 0
    usage_llm_in: int = 0
    usage_llm_out: int = 0
    usage_translit_chars: int = 0
    usage_lid_chars: int = 0
    usage_vision_pages: int = 0
    edits_applied: int = 0
    edits_undone: int = 0
    reads: int = 0
    # Appearance and profile
    theme: str = "system"
    # Silence skip: drop all-silent takes and trim leading/trailing silence
    silence_skip: bool = True
    # Optional: sarvam-105b proofreads each dictation (off = exactly the old behaviour).
    # v5 (Rohith): on for new users. A settings file saved before v5 that never had this
    # key keeps it off (load_settings), and any saved choice is kept as it is.
    sarvam_cleanup: bool = True
    # The small always-on-top bar (hover: Dictate / Voice Edit / Smart Dictate)
    show_bar: bool = True
    # Incognito Mode (v5): results are inserted but never kept in History, on the clipboard,
    # on Kyenote's Clipboard page or as recordings. Off by default.
    incognito: bool = False
    bar_pos: list = field(default_factory=list)  # [x, y] of the bar's centre; empty = default spot
    # Recordings live here (empty = the default under the data directory)
    recordings_dir: str = ""
    always_save: bool = False
    # UI3: one quiet cue after a dictation (Dictate, Voice Edit, Smart Write) is written. On by default.
    done_sound: bool = True
    # Transformers
    trigger_word: str = DEFAULT_TRIGGER_WORD  # Whisper only (UI2); Murmur/Trigger/Kyenote migrate to it
    magic_words: list[dict] = field(default_factory=list)
    # Offline models (downloaded on demand; empty means unused)
    offline_stt_model: str = ""
    offline_tts_voice: str = ""
    offline_tts_wanted: list = field(default_factory=list)
    emoji_favorites: list = field(default_factory=list)
    day_seconds: dict = field(default_factory=dict)  # YYYY-MM-DD -> seconds of use
    day_edit_seconds: dict = field(default_factory=dict)  # YYYY-MM-DD -> seconds of voice edits
    day_read_seconds: dict = field(default_factory=dict)  # YYYY-MM-DD -> seconds read aloud
    day_reads: dict = field(default_factory=dict)  # YYYY-MM-DD -> read-aloud count
    day_edits: dict = field(default_factory=dict)  # YYYY-MM-DD -> voice edits applied
    tts_piper_voice: str = "female"
    # Read Aloud pronunciations: [{"word": "Rohith", "say": "Ro hith"}]; Kyenote -> keynote is built in
    pronunciations: list = field(default_factory=list)
    # Insights
    words_corrected: int = 0
    dictionary_fixes: int = 0
    # Beta: estimated Sarvam spend (rupees) per feature, and the dismissed "New" card id
    usage_by_feature: dict = field(default_factory=dict)
    whats_new_seen: str = ""
    # Home: the Bulbul credit notice, once dismissed, stays dismissed (even if Bulbul is picked again).
    bulbul_notice_dismissed: bool = False
    app_usage: dict = field(default_factory=dict)  # app name -> words
    day_words: dict = field(default_factory=dict)  # YYYY-MM-DD -> words
    # Feedback target (mailto: or https://). Empty uses the documented default.
    feedback_url: str = ""
    style_rule_list: list[str] = field(default_factory=list)

    def normalised(self) -> "Settings":
        self.first_name = str(self.first_name or "").strip()[:40]
        self.last_name = str(getattr(self, "last_name", "") or "").strip()[:40]
        self.welcome_seen = bool(getattr(self, "welcome_seen", False))
        wanted = getattr(self, "offline_tts_wanted", None) or []
        self.offline_tts_wanted = [v for v in wanted if v in ("male", "female")]
        # A Magic Word still "pending" a Sarvam check was never accepted: drop it.
        self.magic_words = [m for m in (self.magic_words or []) if isinstance(m, dict) and not m.get("pending")]
        ubf = getattr(self, "usage_by_feature", None)
        if not isinstance(ubf, dict):
            ubf = {}
        clean_ubf = {}
        for k, v in ubf.items():
            try:
                clean_ubf[str(k)] = max(0.0, float(v))
            except (TypeError, ValueError):
                continue
        self.usage_by_feature = clean_ubf
        self.whats_new_seen = str(getattr(self, "whats_new_seen", "") or "")[:40]
        self.bulbul_notice_dismissed = bool(getattr(self, "bulbul_notice_dismissed", False))
        favs = getattr(self, "emoji_favorites", None) or []
        self.emoji_favorites = [str(c) for c in favs if c][:50]
        days = getattr(self, "day_seconds", None) or {}
        if not isinstance(days, dict):
            days = {}
        self.day_seconds = {str(k): max(0.0, float(v)) for k, v in days.items()}
        for name, cast in (("day_edit_seconds", float), ("day_read_seconds", float),
                           ("day_reads", int), ("day_edits", int)):
            raw = getattr(self, name, None) or {}
            clean = {}
            if isinstance(raw, dict):
                for k, v in raw.items():
                    try:
                        clean[str(k)] = max(0, cast(v))
                    except (TypeError, ValueError):
                        continue
            setattr(self, name, clean)
        if self.tts_piper_voice not in ("male", "female"):
            self.tts_piper_voice = "female"
        self.pronunciations = clean_pronunciations(getattr(self, "pronunciations", None))
        if self.language not in DICTATE_CODES:
            self.language = "auto"
        if self.script_mode not in SCRIPT_CODES:
            self.script_mode = "codemix"
        if self.style_preset == "none":
            self.style_preset = "light"  # v4 removed "As heard"; Light keeps every word
        if self.style_preset not in STYLE_PRESETS:
            self.style_preset = "clean"
        self.style_rules = str(self.style_rules or "")[:2000]
        rules = []
        for rule in (self.style_rule_list or []):
            rule = str(rule).strip()
            if rule and rule not in rules:
                rules.append(rule)
        if not rules and self.style_rules.strip():
            # Migrate the older single-textbox value (one rule per line or semicolon).
            for part in re.split(r"[\n;]+", self.style_rules):
                part = part.strip()
                if part and part not in rules:
                    rules.append(part)
        self.style_rule_list = rules[:25]
        self.style_rules = "\n".join(self.style_rule_list)
        self.dictate_model = str(self.dictate_model or DEFAULT_DICTATE_MODEL).strip() or DEFAULT_DICTATE_MODEL
        self.microphone = str(self.microphone or "")
        self.dictionary = clean_dictionary(self.dictionary)
        self.snippets = clean_snippets(self.snippets)
        try:
            self.undo_seconds = max(3, min(30, int(self.undo_seconds)))
        except (TypeError, ValueError):
            self.undo_seconds = 8
        if self.tts_model not in TTS_MODELS:
            self.tts_model = "bulbul:v4-flash"
        if self.tts_language != "auto" and self.tts_language not in TTS_CODES:
            self.tts_language = "auto"
        voices = dict(DEFAULT_V4_VOICE)
        for code, voice in (self.tts_voices or {}).items():
            if code in voices and voice in V4_VOICES:
                voices[code] = voice
        self.tts_voices = voices
        voices3 = dict(DEFAULT_V3_VOICE)
        for code, voice in (self.tts_voices_v3 or {}).items():
            if code in voices3 and voice in V3_VOICES:
                voices3[code] = voice
        self.tts_voices_v3 = voices3
        try:
            self.tts_pace = max(0.5, min(2.0, float(self.tts_pace)))
        except (TypeError, ValueError):
            self.tts_pace = 1.0
        if self.summary_length not in SUMMARY_LENGTHS:
            self.summary_length = "short"
        if self.ocr_engine not in OCR_ENGINES:
            self.ocr_engine = "windows"
        hotkeys = {k: list(v) for k, v in DEFAULT_HOTKEYS.items()}
        for action, keys in (self.hotkeys or {}).items():
            if action in hotkeys and isinstance(keys, list) and keys:
                hotkeys[action] = [str(k).lower() for k in keys]
        self.hotkeys = hotkeys
        if self.dictation_retention not in RETENTION:
            self.dictation_retention = "24h"
        if self.read_retention not in RETENTION:
            self.read_retention = "24h"
        self.stats_days = sorted(set(str(d) for d in self.stats_days or []))[-400:]
        if self.theme not in THEMES:
            self.theme = "system"
        self.smart_write = bool(getattr(self, "smart_write", True))
        self.silence_skip = bool(self.silence_skip)
        self.sarvam_cleanup = bool(getattr(self, "sarvam_cleanup", False))
        self.show_bar = bool(getattr(self, "show_bar", True))
        self.incognito = bool(getattr(self, "incognito", False))
        self.done_sound = bool(getattr(self, "done_sound", True))
        pos = getattr(self, "bar_pos", None) or []
        try:
            self.bar_pos = [int(pos[0]), int(pos[1])] if len(pos) == 2 else []
        except (TypeError, ValueError):
            self.bar_pos = []
        self.always_save = bool(self.always_save)
        if self.always_save:
            self.dictation_retention = "always"
            self.read_retention = "always"
        self.recordings_dir = str(self.recordings_dir or "").strip()
        # Whisper is the only trigger word (UI2). Old Murmur, Trigger or Kyenote (or anything else) -> Whisper.
        self.trigger_word = DEFAULT_TRIGGER_WORD
        if self.offline_stt_model not in OFFLINE_STT_MODELS:
            self.offline_stt_model = ""
        self.offline_tts_voice = str(self.offline_tts_voice or "").strip()
        self.feedback_url = str(self.feedback_url or "").strip()
        try:
            self.words_corrected = max(0, int(self.words_corrected))
            self.dictionary_fixes = max(0, int(self.dictionary_fixes))
        except (TypeError, ValueError):
            self.words_corrected = 0
            self.dictionary_fixes = 0
        usage = {}
        for app, count in (self.app_usage or {}).items():
            try:
                usage[str(app)] = max(0, int(count))
            except (TypeError, ValueError):
                continue
        self.app_usage = usage
        days = {}
        for day, count in (self.day_words or {}).items():
            try:
                days[str(day)] = max(0, int(count))
            except (TypeError, ValueError):
                continue
        self.day_words = days
        return self

    def set_style_rules(self, rules: list[str]) -> None:
        """Replace the rule list. Also rewrites the legacy `style_rules` text: normalised()
        migrates that text into an empty list, so leaving the old text behind made the last
        deleted rule come back on the next save/load (the "can't delete a rule" bug)."""
        clean: list[str] = []
        for rule in rules or []:
            rule = str(rule).strip()
            if rule and rule not in clean:
                clean.append(rule)
        self.style_rule_list = clean[:25]
        self.style_rules = "\n".join(self.style_rule_list)

    def style(self) -> dict:
        """Dictate's `style` part: the preset, plus the user's own rules if any."""
        style = {"preset": self.style_preset}
        rules = [r.strip() for r in (self.style_rule_list or []) if str(r).strip()]
        if not rules and self.style_rules.strip():
            rules = [self.style_rules.strip()]
        if rules:
            style["rules"] = "\n".join(rules)[:2000]
        return style

    def vocabulary(self) -> list[dict]:
        """Dictionary terms in Dictate's `vocabulary` shape (Sarvam: word ≤64, ≤5 sounds_like, ≤1000 terms)."""
        # Leave one slot so the trigger word can be appended when it is not already listed.
        vocab = dictionary_vocabulary(self.dictionary, VOCAB_MAX_ENTRIES - 1)
        from kyenote.transformers import trigger_aliases
        trigger = (self.trigger_word or DEFAULT_TRIGGER_WORD).strip()[:64]
        if trigger and trigger.casefold() not in {v["word"].casefold() for v in vocab}:
            used = {s.casefold() for v in vocab for s in v.get("sounds_like", [])}
            sounds = clean_sounds_like(trigger_aliases(trigger), word=trigger, used=used,
                                      limit=VOCAB_MAX_SOUNDS)
            item = {"word": trigger}
            if sounds:
                item["sounds_like"] = sounds
            vocab.append(item)
        return vocab


def settings_path(directory: Path | None = None) -> Path:
    return (directory or data_dir()) / "settings.json"


def load_settings(path: Path) -> Settings:
    if not path.exists():
        return Settings().normalised()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings().normalised()
    if not isinstance(raw, dict):
        return Settings().normalised()
    known = {name: raw[name] for name in Settings.__dataclass_fields__ if name in raw}
    try:
        settings = Settings(**known)
    except TypeError:
        return Settings().normalised()
    if "version" not in raw:
        settings.version = 1  # files from before versioning
    if "sarvam_cleanup" not in raw:
        settings.sarvam_cleanup = False  # an older install: keep clean-up off as it was
    return migrate(settings).normalised()


def migrate(settings: Settings) -> Settings:
    """One-time upgrades, keyed on `version`. Safe to run on every load."""
    try:
        version = int(settings.version or 1)
    except (TypeError, ValueError):
        version = 1
    if version < 2:
        # Final round (Rohith's call): everyone moves to the new default shortcuts, and the
        # two removed read shortcuts go away. Custom shortcuts are not carried over.
        settings.hotkeys = {k: list(v) for k, v in DEFAULT_HOTKEYS.items()}
        version = 2
    settings.version = max(version, SETTINGS_VERSION)
    return settings


def save_settings(path: Path, settings: Settings) -> None:
    settings.normalised()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(asdict(settings), indent=2, ensure_ascii=False)
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(payload + "\n", encoding="utf-8")
        temporary.replace(path)
    except OSError:
        return


def clean_dictionary(values) -> list[dict]:
    seen = set()
    out = []
    for value in values or []:
        entry = migrate_entry(value)
        if not entry or not entry_is_sane(entry):
            continue
        key = (entry["kind"], entry["word"].casefold(), (entry.get("misspelling") or "").casefold())
        if key in seen or not entry["word"]:
            continue
        seen.add(key)
        out.append(entry)
    used: set[str] = set()
    for entry in out:
        miss = (entry.get("misspelling") or "").strip()
        sounds = list(entry.get("sounds_like") or [])
        if miss and miss.casefold() not in {s.casefold() for s in sounds}:
            sounds = [miss] + sounds
        # Cap at 5 and keep the word; extras are dropped, never the entry itself.
        entry["sounds_like"] = clean_sounds_like(sounds, word=entry["word"], used=used)
    return out


def clean_pronunciations(values) -> list[dict]:
    out: list[dict] = []
    seen = set()
    for item in values or []:
        if not isinstance(item, dict):
            continue
        word = str(item.get("word", "")).strip()[:60]
        say = str(item.get("say", "")).strip()[:120]
        if not word or not say or word.casefold() in seen:
            continue
        seen.add(word.casefold())
        out.append({"word": word, "say": say})
    return out[:200]


def clean_snippets(values) -> list[dict]:
    """Keep each snippet dict when it is already clean, so the UI's Edit/Delete
    buttons (which hold a reference to that dict) still point at the live entry
    after a save. Always preserve `created` so Newest/Oldest sort keeps working."""
    seen = set()
    out = []
    for value in values or []:
        if not isinstance(value, dict):
            continue
        trigger = str(value.get("trigger", "")).strip()
        expansion = str(value.get("expansion", ""))
        if not trigger or not expansion.strip() or trigger.casefold() in seen:
            continue
        seen.add(trigger.casefold())
        if value.get("trigger") == trigger and value.get("expansion") == expansion:
            out.append(value)
        else:
            item = dict(value)
            item["trigger"] = trigger
            item["expansion"] = expansion
            out.append(item)
    return out
