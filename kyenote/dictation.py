"""One hold of the dictation (or voice-edit) key, from mic-open to finished text.

The take is recorded while the key is held. On release it is (optionally)
trimmed of silence and sent once: as a clip (≤30 s) or, for longer takes, as a
job. There is no live word streaming (removed in v4: partial words were often
wrong and the trimmed backlog was sent twice, which repeated the first word).
If Dictate's own finishing step didn't run (`degraded`), sarvam-105b cleans the
raw text instead. Transformers and dictionary fixes run locally afterwards.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable

from kyenote import llm
from kyenote.audio import RATE, Recorder
from kyenote.dictionary import apply_corrections
from kyenote.silence import analyse
from kyenote.transformers import transform
from kyenote.sarvam.client import DictateResult, SarvamClient, pcm16_to_wav
from kyenote.sarvam.errors import SarvamError

log = logging.getLogger("kyenote.dictation")

CLIP_LIMIT_SECONDS = 29.5
MIN_SECONDS = 0.3


@dataclass
class DictationOutcome:
    text: str = ""
    raw: str = ""
    route: str = ""  # clip | job | offline
    seconds: float = 0.0
    degraded: str | None = None  # Dictate's reason, if its clean-up didn't run
    cleaned_by_llm: bool = False
    empty: bool = False
    error: SarvamError | None = None
    language: str | None = None
    timings: dict | None = None
    silent: bool = False
    pcm: bytes = b""
    sample_rate: int = RATE
    corrections: int = 0
    cleaned_by_sarvam: bool = False  # the optional Settings clean-up ran and was used
    recording_seconds: float = 0.0  # full capture, before silence trimming; used for speaking speed


class DictationSession:
    def __init__(
        self,
        client: SarvamClient,
        *,
        language: str,
        mode: str,
        style: dict | None,
        vocabulary: list | None,
        snippets: list | None = None,
        model: str | None = None,
        context: dict | None = None,
        device: str = "",
        recorder: Recorder | None = None,
        dictionary_words: list[str] | None = None,
        expand: bool = True,
        silence_skip: bool = True,
        dictionary: list | None = None,
        trigger_word: str = "Whisper",
        magic_words: list | None = None,
        transform_llm=None,
        magic_run=None,
        offline_stt_model: str = "",
        sarvam_cleanup: bool = False,
    ) -> None:
        self.client = client
        self.language = language or "auto"
        self.mode = mode
        self.style = style
        self.vocabulary = vocabulary or None
        self.snippets = snippets or []
        self.model = model
        self.context = context
        self.recorder = recorder or Recorder(device)
        self.dictionary_words = dictionary_words or []
        self.expand = expand
        self.silence_skip = silence_skip
        self.dictionary = dictionary or []
        self.trigger_word = trigger_word
        self.magic_words = magic_words or []
        self.offline_stt_model = offline_stt_model
        self.sarvam_cleanup = sarvam_cleanup
        self.transform_llm = transform_llm
        self.magic_run = magic_run
        self._cancelled = False
        self.mic_error = ""
        self.started = 0.0

    # ------------------------------------------------------------------ hold
    def begin(self) -> bool:
        """Opens the mic. False if the mic can't open."""
        return self.open_mic() and self.go_live()

    def open_mic(self) -> bool:
        """Starts recording into the buffer (used at 'arm', before the Copilot-key guard passes)."""
        if self.started:
            return not self.mic_error
        self.started = time.perf_counter()
        if not self.recorder.start():
            self.mic_error = self.recorder.error or "microphone unavailable"
            return False
        return True

    def _use_offline(self) -> bool:
        if not self.offline_stt_model:
            return False
        try:
            from kyenote.network import is_online
            from kyenote import offline as offline_mod
            return (not is_online()) and offline_mod.stt_installed(self.offline_stt_model)
        except Exception:
            return False

    def go_live(self) -> bool:
        """The hold is confirmed (the mic is already recording)."""
        return not self.mic_error

    @property
    def level(self) -> float:
        return self.recorder.level

    @property
    def seconds(self) -> float:
        return self.recorder.seconds

    def cancel(self) -> None:
        self._cancelled = True
        self.recorder.stop()

    # ------------------------------------------------------------------ release
    def finish(self) -> DictationOutcome:
        """Blocking: run it off the UI thread."""
        t_release = time.perf_counter()
        pcm = self.recorder.stop()
        recording_seconds = len(pcm) / (RATE * 2)
        result_audio = analyse(pcm, enabled=self.silence_skip)
        if self.silence_skip:
            pcm = result_audio.pcm
        seconds = len(pcm) / (RATE * 2)
        outcome = DictationOutcome(seconds=seconds, timings={}, pcm=pcm, sample_rate=RATE,
                                   recording_seconds=recording_seconds)
        if self._cancelled:
            outcome.empty = True
            return outcome
        if result_audio.silent or seconds < MIN_SECONDS:
            outcome.empty = True
            outcome.silent = True
            return outcome

        if self._use_offline():
            try:
                from kyenote import offline as offline_mod
                text_local = offline_mod.transcribe_pcm(pcm, RATE, self.offline_stt_model,
                                                        getattr(self, "language", "") or "")
            except Exception as exc:
                log.exception("local transcription failed")
                outcome.error = SarvamError("protocol", f"Local model failed: {exc}")
                return outcome
            outcome.route = "offline"
            outcome.language = "en-IN"
            outcome.raw = text_local
            text = (text_local or "").strip()
            if not text:
                outcome.empty = True
                return outcome
            outcome.text, outcome.corrections = self.finish_text(text, text_local, online=False)
            return outcome

        result: DictateResult | None = None
        try:
            result = self._send_recorded(pcm, seconds)
        except SarvamError as err:
            outcome.error = err
            return outcome
        outcome.timings["release_to_text"] = round(time.perf_counter() - t_release, 3)
        outcome.route = result.route
        outcome.language = result.language_code
        outcome.raw = result.transcript or result.text
        text = (result.text or "").strip()
        if result.degraded:
            outcome.degraded = result.degraded
            raw = (result.transcript or result.text or "").strip()
            if raw:
                try:
                    text = llm.cleanup_text(self.client, raw, self.dictionary_words)
                    outcome.cleaned_by_llm = True
                except SarvamError as err:
                    log.info("clean-up fallback failed: %s", err.kind)
                    text = raw
        if not text:
            outcome.empty = True
            return outcome
        text = self._maybe_cleanup(text, outcome)
        outcome.text, outcome.corrections = self.finish_text(text, outcome.raw or text, online=True)
        return outcome

    def _maybe_cleanup(self, text: str, outcome: DictationOutcome) -> str:
        """The optional Settings clean-up (sarvam-105b). Off: returns `text` untouched.

        Never for a take that holds a command (snippets and Magic Words stay exact),
        never twice (the degraded path already cleaned it), and any failure keeps the
        original text silently."""
        if not self.sarvam_cleanup or not self.expand or outcome.cleaned_by_llm:
            return text
        from kyenote.transformers import has_trigger

        if has_trigger(text, self.trigger_word) or has_trigger(outcome.raw or "", self.trigger_word):
            return text
        started = time.perf_counter()
        cleaned = llm.sarvam_cleanup(self.client, text, self.dictionary_words)
        if outcome.timings is not None:
            outcome.timings["cleanup"] = round(time.perf_counter() - started, 3)
        if not cleaned:
            return text
        outcome.cleaned_by_sarvam = cleaned.strip() != text.strip()
        return cleaned.strip()

    def finish_text(self, text: str, raw: str = "", *, online: bool = True) -> tuple[str, int]:
        """Transformers, then dictionary fixes, on the finished text.

        Expansions are protected so dictionary fixes can't touch them. If Sarvam's
        clean-up dropped or rewrote the trigger word but the raw transcript still
        has it, the raw transcript is transformed instead, so a command never
        silently turns into ordinary text.
        """
        from kyenote.transformers import count_commands, has_trigger, restore_protected, trim_fragment_period

        store: list[str] = []
        if self.expand:
            source = text
            use_raw = raw and not has_trigger(text, self.trigger_word) and has_trigger(raw, self.trigger_word)
            if raw and not use_raw and raw.strip() != text.strip():
                # Clean-up kept the trigger but dropped or changed the command word
                # (seen live: raw 'WhisperMENTION Rohit' -> text 'Whisper Rohit').
                kw = dict(snippets=self.snippets, commands=self.magic_words, trigger_word=self.trigger_word)
                use_raw = count_commands(raw, **kw) > count_commands(text, **kw)
            if use_raw:
                source = raw.strip()
                if source:
                    source = source[0].upper() + source[1:]
            text = transform(
                source,
                snippets=self.snippets,
                commands=self.magic_words,
                trigger_word=self.trigger_word,
                llm=self.transform_llm if online else None,
                magic_run=self.magic_run if online else None,
                protect=store,
            )
        corrections = 0
        if self.dictionary:
            text, corrections = apply_corrections(text, self.dictionary)
        text = restore_protected(text, store).strip()
        if not store:
            # Only plain dictation: a snippet or Transformer result is typed exactly as produced.
            text = trim_fragment_period(text)
        return text, corrections

    def _send_recorded(self, pcm: bytes, seconds: float) -> DictateResult:
        wav = pcm16_to_wav(pcm)
        kwargs = dict(language=self.language, mode=self.mode, style=self.style, vocabulary=self.vocabulary,
                      context=self.context, model=self.model)
        if seconds <= CLIP_LIMIT_SECONDS:
            return self.client.dictate_clip(wav, **kwargs)
        return self.client.dictate_job(wav, **kwargs)


def run_in_thread(fn: Callable[[], object], done: Callable[[object], None]) -> threading.Thread:
    def target() -> None:
        try:
            value = fn()
        except Exception as exc:  # delivered to the caller, which shows a message
            log.exception("background task failed")
            value = exc
        done(value)

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    return thread
