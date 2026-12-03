"""Read aloud with Bulbul: pick the language, put Roman Indic text into native
script, split into sentence chunks, synthesise ahead while playing.

Bulbul reads native script far better than romanised text ("significantly
reduces output quality", Sarvam docs), so Tanglish / Roman Hindi is sent
through /transliterate first. Bulbul gives no word timings, so Kyenote shows
the current sentence and estimates progress inside it from its length.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass
from typing import Callable

from kyenote.languages import (
    LANGUAGE_NAMES,
    SCRIPT_TO_TTS,
    TTS_CODES,
    dominant_script,
)
from kyenote.sarvam.client import SarvamClient
from kyenote.sarvam.errors import SarvamError

log = logging.getLogger("kyenote.read")

FIRST_CHUNK_CHARS = 220
CHUNK_CHARS = 480
HARD_LIMIT = 2400  # Bulbul takes up to 2500 characters per request
TRANSLIT_LIMIT = 900  # /transliterate takes up to 1000 characters

SENTENCE_END = re.compile(r"(?<=[.!?।॥৷])(?:\s+|$)|\n+")


@dataclass
class PreparedText:
    text: str  # what Bulbul will read
    language: str  # Bulbul language code
    original: str
    transliterated: bool = False
    note: str = ""  # shown in the pill, e.g. "Converted Tanglish to Tamil script"
    unsupported: str = ""  # a language Bulbul can't speak


@dataclass
class Chunk:
    index: int
    text: str
    block: int = -1  # which screen block it came from (area reading), for the outline


def clean_for_speech(text: str) -> str:
    text = re.sub(r"https?://\S+", " link ", text)
    text = re.sub(r"[*_`#>|]+", " ", text)
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()


def split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in SENTENCE_END.split(text) if p and p.strip()]
    return parts


def split_chunks(text: str, first: int = FIRST_CHUNK_CHARS, size: int = CHUNK_CHARS) -> list[Chunk]:
    """Sentence-aligned chunks. The first is short so the first audio starts sooner."""
    sentences = []
    for sentence in split_sentences(text):
        while len(sentence) > HARD_LIMIT:
            cut = sentence.rfind(" ", 0, HARD_LIMIT)
            cut = cut if cut > HARD_LIMIT // 2 else HARD_LIMIT
            sentences.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if sentence:
            sentences.append(sentence)
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        limit = first if not chunks else size
        if current and len(current) + 1 + len(sentence) > limit:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
        if not chunks and len(current) >= first:
            chunks.append(current)
            current = ""
    if current:
        chunks.append(current)
    return [Chunk(i, c) for i, c in enumerate(chunks)]


ENGLISH_HINTS = set(
    "the a an to of and is are was were be in on for with that this it you your we our they i my me at by "
    "from as will would can could should have has had not do does please thanks thank".split()
)


def looks_english(text: str) -> bool:
    """Cheap check so plain English skips the language-ID round trip."""
    words = re.findall(r"[A-Za-z']+", text.lower())
    if len(words) < 4:
        return False
    hits = sum(1 for w in words if w in ENGLISH_HINTS)
    return hits / len(words) >= 0.25


def detect_language(text: str, client: SarvamClient | None, preferred: str = "auto") -> tuple[str, str]:
    """Returns (language, script). Script is Latn/Deva/Taml/...; language is a Bulbul code or another code."""
    script = dominant_script(text)
    if script and script not in ("Latn", "Other"):
        language = SCRIPT_TO_TTS.get(script, "")
        if script == "Deva" and preferred == "mr-IN":
            language = "mr-IN"
        if script == "Arab":
            language = "ur-IN"
        return language or script, script
    if preferred != "auto" and preferred in TTS_CODES and preferred != "en-IN":
        # A fixed Indic language with Latin text: it is Roman Hindi / Tanglish unless LID says English.
        if client is not None:
            try:
                lid, lid_script = client.identify_language(text[:1000])
                if lid == "en-IN":
                    return "en-IN", "Latn"
            except SarvamError as err:
                log.info("language id failed: %s", err.code or err.kind)
        return preferred, "Latn"
    if preferred == "en-IN" or looks_english(text):
        return "en-IN", "Latn"
    if client is not None:
        try:
            lid, lid_script = client.identify_language(text[:1000])
            if lid:
                return lid, lid_script or "Latn"
        except SarvamError as err:
            log.info("language id failed: %s", err.code or err.kind)
    return "en-IN", "Latn"


def transliterate_long(client: SarvamClient, text: str, target: str) -> str:
    pieces = []
    for chunk in split_chunks(text, first=TRANSLIT_LIMIT, size=TRANSLIT_LIMIT):
        pieces.append(client.transliterate(chunk.text, "en-IN", target) or chunk.text)
    return " ".join(pieces)


def prepare_text(text: str, client: SarvamClient | None, preferred: str = "auto") -> PreparedText:
    original = text
    text = clean_for_speech(text)
    if not text:
        return PreparedText("", "en-IN", original)
    language, script = detect_language(text, client, preferred)
    if language not in TTS_CODES:
        name = LANGUAGE_NAMES.get(language, language)
        return PreparedText(text, "en-IN", original, unsupported=name)
    if preferred != "auto" and preferred in TTS_CODES:
        # Trust an explicit language when it matches the script we see, or when
        # the text is still Latin (Roman Hindi / Tanglish / Roman Telugu).
        if script != "Latn":
            mapped = SCRIPT_TO_TTS.get(script, language)
            if mapped in TTS_CODES:
                language = mapped
    # Never romanise or re-transliterate text that is already in an Indic script.
    # Doing so is a common cause of garbled Telugu / Hindi / Tamil audio.
    if script == "Latn" and language != "en-IN" and client is not None:
        try:
            native = transliterate_long(client, text, language)
            if native.strip():
                name = LANGUAGE_NAMES.get(language, language)
                return PreparedText(native, language, original, True, f"Read in {name} script")
        except SarvamError as err:
            log.info("transliteration failed: %s", err.code or err.kind)
    return PreparedText(text, language, original)


def prepare_blocks(texts: list[str], client: SarvamClient | None,
                   preferred: str = "auto") -> tuple[PreparedText, list[Chunk]]:
    """Area reading: one language decision for the whole area, chunks tagged with their block."""
    cleaned = [clean_for_speech(t) for t in texts]
    joined = "\n".join(c for c in cleaned if c)
    if not joined:
        return PreparedText("", "en-IN", ""), []
    language, script = detect_language(joined, client, preferred)
    if language not in TTS_CODES:
        name = LANGUAGE_NAMES.get(language, language)
        return PreparedText(joined, "en-IN", joined, unsupported=name), []
    note = ""
    transliterated = False
    if script == "Latn" and language != "en-IN" and client is not None:
        try:
            cleaned = [transliterate_long(client, c, language) if c else c for c in cleaned]
            transliterated = True
            note = f"Read in {LANGUAGE_NAMES.get(language, language)} script"
        except SarvamError as err:
            log.info("transliteration failed: %s", err.code or err.kind)
    chunks: list[Chunk] = []
    for block, text in enumerate(cleaned):
        for piece in split_chunks(text):
            chunks.append(Chunk(len(chunks), piece.text, block))
    prepared = PreparedText("\n".join(cleaned), language, joined, transliterated, note)
    return prepared, chunks


# ---------------------------------------------------------------- pronunciation

# Built in: the app's own name is said "keynote" (K-E-Y N-O-T-E). A user entry for the
# same word wins.
BUILTIN_PRONUNCIATIONS = ({"word": "Kyenote", "say": "keynote"},)


def is_builtin_pronunciation_word(word: str) -> bool:
    """Built-in words (Kyenote) always have a pronunciation: their row can't be deleted."""
    word = str(word or "").strip().casefold()
    return any(b["word"].casefold() == word for b in BUILTIN_PRONUNCIATIONS)


def with_builtin_pronunciations(items) -> list[dict]:
    items = [i for i in (items or []) if isinstance(i, dict)]
    have = {str(i.get("word", "")).strip().casefold() for i in items}
    return items + [dict(b) for b in BUILTIN_PRONUNCIATIONS if b["word"].casefold() not in have]


def apply_pronunciations(text: str, items) -> str:
    """Swaps each listed word for its typed sound-alike before the text is spoken.

    items: [{"word": "Rohith", "say": "Ro hith"}, ...]. Whole words, any case.
    The built-in ones (Kyenote -> keynote) apply unless the list has its own entry.
    The text on screen is untouched; only what the voice reads changes.
    """
    for item in sorted(with_builtin_pronunciations(items), key=lambda i: -len(str(i.get("word", "")))):
        word = str(item.get("word", "")).strip()
        say = str(item.get("say", "")).strip()
        if not word or not say:
            continue
        if re.fullmatch(r"[\w'.-]+(?: [\w'.-]+)*", word, flags=re.ASCII):
            pattern = r"(?<![\w])" + re.escape(word) + r"(?![\w])"
        else:
            pattern = re.escape(word)
        text = re.sub(pattern, lambda _m, s=say: s, text, flags=re.IGNORECASE)
    return text


# ---------------------------------------------------------------- read-along highlight

def sentence_spans(text: str) -> list[tuple[int, int]]:
    spans = []
    start = 0
    for m in SENTENCE_END.finditer(text):
        end = m.start()
        if text[start:end].strip():
            spans.append((start, end))
        start = m.end()
    if text[start:].strip():
        spans.append((start, len(text)))
    return spans or [(0, len(text))]


def sentence_at(text: str, fraction: float) -> int:
    """Which sentence is being spoken `fraction` (0..1) of the way through `text`.

    Bulbul gives no word timings, so time is shared out by sentence length.
    """
    spans = sentence_spans(text)
    lengths = [max(1, len(text[a:b].strip())) for a, b in spans]
    total = sum(lengths)
    target = max(0.0, min(1.0, fraction)) * total
    run = 0
    for i, n in enumerate(lengths):
        run += n
        if target < run:
            return i
    return len(spans) - 1


def highlight_html(text: str, fraction: float, ink: str, dim: str, mark: str, limit: int = 420) -> str:
    """Rich text with the current sentence bright and the rest dimmed."""
    import html

    spans = sentence_spans(text)
    current = sentence_at(text, fraction)
    parts = []
    for i, (a, b) in enumerate(spans):
        piece = html.escape(text[a:b].strip())
        if i == current:
            parts.append(f'<span style="color:{ink}; background:{mark}; font-weight:600;">&nbsp;{piece}&nbsp;</span>')
        else:
            parts.append(f'<span style="color:{dim};">{piece}</span>')
    # Keep a window around the current sentence so the bar stays a few lines tall.
    lo, hi = max(0, current - 1), min(len(parts), current + 2)
    while hi - lo < len(parts) and sum(len(text[a:b]) for a, b in spans[lo:hi]) < limit:
        if lo > 0:
            lo -= 1
        if hi < len(parts):
            hi += 1
    shown = " ".join(parts[lo:hi])
    if lo > 0:
        shown = "… " + shown
    if hi < len(parts):
        shown += " …"
    return shown


# ---------------------------------------------------------------- synthesis pipeline


@dataclass
class VoiceChoice:
    model: str
    speaker: str
    fallback_speaker: str  # bulbul:v3 speaker
    pace: float = 1.0
    pronunciations: list | None = None  # [{"word", "say"}], applied before speaking


class ReadJob:
    """Synthesises chunks in a background thread, at most `ahead` chunks ahead of playback.

    `on_chunk(chunk, pcm, rate)` is called in order. bulbul:v4-flash failures that
    are not about the key or credit fall back to bulbul:v3 for the rest of the job.
    """

    def __init__(self, client: SarvamClient, prepared: PreparedText, voice: VoiceChoice,
                 on_chunk: Callable[[Chunk, bytes, int], None],
                 on_error: Callable[[SarvamError], None],
                 on_done: Callable[[], None], ahead: int = 2, chunks: list[Chunk] | None = None) -> None:
        self.client = client
        self.prepared = prepared
        self.voice = voice
        self.on_chunk = on_chunk
        self.on_error = on_error
        self.on_done = on_done
        self.chunks = chunks if chunks is not None else split_chunks(prepared.text)
        self._stop = threading.Event()
        self._slots = threading.Semaphore(ahead)
        self.model_used = voice.model
        self.first_audio_at: float | None = None
        self.started_at = time.perf_counter()

    def start(self) -> None:
        threading.Thread(target=self._run, name="bulbul", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self._slots.release()

    def chunk_played(self) -> None:
        """Called by the player when a chunk finished, to let the next one be fetched."""
        self._slots.release()

    def set_pace(self, pace: float) -> None:
        self.voice.pace = pace

    def synth(self, text: str) -> tuple[bytes, int]:
        text = apply_pronunciations(text, self.voice.pronunciations)
        language = self.prepared.language
        if self.voice.model == "piper":
            from kyenote import offline

            try:
                return offline.synthesize_local(text, self.voice.speaker or "female", self.voice.pace)
            except Exception as exc:
                raise SarvamError("offline_voice", str(exc), None, "piper") from exc
        if self.model_used == "bulbul:v4-flash":
            try:
                return self.client.tts(text, language=language, speaker=self.voice.speaker,
                                       model="bulbul:v4-flash", pace=self.voice.pace)
            except SarvamError as err:
                if err.kind in ("auth", "credit", "offline", "rate"):
                    raise
                log.info("bulbul:v4-flash failed (%s); falling back to bulbul:v3", err.code or err.kind)
                self.model_used = "bulbul:v3"
        return self.client.tts(text, language=language, speaker=self.voice.fallback_speaker,
                               model="bulbul:v3", pace=self.voice.pace)

    def _run(self) -> None:
        try:
            for chunk in self.chunks:
                self._slots.acquire()
                if self._stop.is_set():
                    return
                pcm, rate = self.synth(chunk.text)
                if self._stop.is_set():
                    return
                if self.first_audio_at is None:
                    self.first_audio_at = time.perf_counter()
                self.on_chunk(chunk, pcm, rate)
        except SarvamError as err:
            if not self._stop.is_set():
                self.on_error(err)
            return
        except Exception as exc:  # pragma: no cover
            log.exception("read job crashed")
            if not self._stop.is_set():
                self.on_error(SarvamError("protocol", "Read aloud failed.", None, type(exc).__name__))
            return
        if not self._stop.is_set():
            self.on_done()
