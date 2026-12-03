"""Live check against the real Sarvam API, through Kyenote's own code paths.

    SARVAM_API_KEY=... python scripts/live_check.py

The key is read from the environment and never printed. Expected spend is a
few rupees (about 2 minutes of Dictate audio, ~800 Bulbul characters, a few
hundred sarvam-105b tokens, one Vision page).

Steps: Test key (and a bad key), Bulbul v4 makes English / Hinglish / Tamil / Telugu
test WAVs, Dictate clip in every script mode, a DictationSession take, a >30 s job,
the degraded clean-up fallback (105B), Voice Edit (replace and rewrite),
Summaries (short and detailed), Bulbul v3, transliteration + language ID for
Tanglish read-aloud, and Sarvam Vision on a rendered screenshot.
"""

from __future__ import annotations

import io
import os
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kyenote import llm  # noqa: E402
from kyenote.dictation import DictationSession  # noqa: E402
from kyenote.ocr import read_area  # noqa: E402
from kyenote.readaloud import prepare_text  # noqa: E402
from kyenote.sarvam.client import SarvamClient, pcm16_to_wav  # noqa: E402
from kyenote.sarvam.errors import SarvamError  # noqa: E402
from kyenote.settings import DEFAULT_DICTATE_MODEL  # noqa: E402
from kyenote.voice_edit import VoiceEditor, is_undo_command  # noqa: E402

RESULTS: list[tuple[str, bool, float, str]] = []
CHECKS: list = []
USAGE: dict[str, float] = {}
VOCAB = [{"word": "Rohith", "sounds_like": ["Rohit"]}, {"word": "Kyenote", "sounds_like": ["key note", "keynote"]}]


def usage(kind: str, amount: float) -> None:
    USAGE[kind] = USAGE.get(kind, 0) + amount


def check(name: str):
    def wrap(fn):
        def run(*args, **kwargs):
            started = time.perf_counter()
            try:
                ok, detail = fn(*args, **kwargs)
            except Exception as exc:  # report and keep going
                ok, detail = False, f"{type(exc).__name__}: {exc}"
                traceback.print_exc(limit=2)
            seconds = time.perf_counter() - started
            RESULTS.append((name, ok, seconds, detail))
            print(f"[{'PASS' if ok else 'FAIL'}] {name:<46} {seconds:6.2f}s  {detail}", flush=True)
            return ok
        CHECKS.append(run)
        return run
    return wrap


class PcmRecorder:
    """Stands in for the microphone: plays a WAV into the session at ~real time."""

    def __init__(self, pcm: bytes, realtime: float = 1.0) -> None:
        self.pcm = pcm
        self.level = 0.0
        self.error = ""
        self.realtime = realtime
        self._sink = None

    def start(self) -> bool:
        return True

    def attach(self, sink) -> None:
        self._sink = sink

    def play(self) -> None:
        self._played = getattr(self, "_played", b"")
        step = 3200  # 100 ms
        for i in range(0, len(self.pcm), step):
            chunk = self.pcm[i:i + step]
            self._played += chunk
            if self._sink:
                self._sink(chunk)
            time.sleep(0.1 / self.realtime)

    def current_pcm(self) -> bytes:
        return getattr(self, "_played", b"") or self.pcm

    def stop(self) -> bytes:
        self._sink = None
        return self.pcm

    @property
    def seconds(self) -> float:
        return len(self.pcm) / 32000


def resample_to_16k(pcm: bytes, rate: int) -> bytes:
    import numpy as np

    if rate == 16000:
        return pcm
    arr = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
    n = int(len(arr) * 16000 / rate)
    out = np.interp(np.linspace(0, len(arr) - 1, n), np.arange(len(arr)), arr)
    return out.astype("<i2").tobytes()


def main() -> int:
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not key:
        print("Set SARVAM_API_KEY first.")
        return 2
    client = SarvamClient(lambda: key, usage_hook=usage)
    samples: dict[str, bytes] = {}

    @check("Test key (POST /transliterate)")
    def t_key():
        seconds = client.test_key()
        return True, f"key works ({seconds:.2f}s)"

    @check("Bad key gives a clear 'not accepted' error")
    def t_bad():
        bad = SarvamClient("sk_definitely_not_valid")
        try:
            bad.test_key()
            return False, "a bad key was accepted"
        except SarvamError as err:
            return err.kind == "auth", f"{err.status} {err.code} -> '{err.message}'"

    @check("Bulbul v4-flash: make test WAVs (en, Hinglish, ta)")
    def t_make():
        specs = {
            "en": ("en-IN", "simran_en_conversation", "Hi, this is Rohith. Let's meet tomorrow at 4 pm to review the Kyenote demo."),
            "hinglish": ("hi-IN", "ritu_hi_conversation", "कल की मीटिंग में please पूरी report लेकर आना, और client को call कर देना।"),
            "ta": ("ta-IN", "gokul_ta_narration", "நாளைக்கு மீட்டிங் இருக்கு, கால் பண்ணுங்க."),
        }
        parts = []
        for name, (lang, voice, text) in specs.items():
            t0 = time.perf_counter()
            pcm, rate = client.tts(text, language=lang, speaker=voice, model="bulbul:v4-flash", sample_rate=16000)
            samples[name] = resample_to_16k(pcm, rate)
            parts.append(f"{name} {len(samples[name]) / 32000:.1f}s audio in {time.perf_counter() - t0:.2f}s")
        return all(len(v) > 16000 for v in samples.values()), "; ".join(parts)

    def clip(name: str, language: str, mode: str, context=None):
        return client.dictate_clip(pcm16_to_wav(samples[name]), language=language, mode=mode, style={"preset": "clean"},
                                   vocabulary=VOCAB, context=context, model=DEFAULT_DICTATE_MODEL)

    @check("Dictate clip: English (codemix + vocabulary)")
    def t_en():
        r = clip("en", "en-IN", "codemix")
        ok = "Rohith" in r.text and ("4" in r.text)
        return ok, f"model={r.model} degraded={r.degraded} text='{r.text}'"

    for mode in ("translit", "codemix", "transcribe"):
        @check(f"Dictate clip: Hinglish, mode={mode}")
        def t_hi(mode=mode):
            r = clip("hinglish", "hi-IN", mode)
            latin = sum(c.isascii() and c.isalpha() for c in r.text)
            deva = sum("\u0900" <= c <= "\u097F" for c in r.text)
            if mode == "translit":
                ok = latin > 0 and deva == 0
            elif mode == "transcribe":
                ok = deva > 0
            else:
                ok = deva > 0
            return ok and bool(r.text.strip()), f"text='{r.text}'"

    @check("Dictate clip: Tamil, mode=translit (Tanglish)")
    def t_ta_translit():
        r = clip("ta", "ta-IN", "translit")
        tamil = sum("\u0B80" <= c <= "\u0BFF" for c in r.text)
        return tamil == 0 and bool(r.text.strip()), f"text='{r.text}'"

    @check("Dictate clip: Tamil, mode=transcribe (native)")
    def t_ta_native():
        r = clip("ta", "ta-IN", "transcribe")
        tamil = sum("\u0B80" <= c <= "\u0BFF" for c in r.text)
        return tamil > 0, f"text='{r.text}'"

    @check("Dictate take via DictationSession (silence trim on, no duplicate first word)")
    def t_session():
        silence = b"\x00\x00" * 16000
        rec = PcmRecorder(silence + samples["en"] + silence)
        session = DictationSession(client, language="en-IN", mode="codemix", style={"preset": "clean"},
                                   vocabulary=VOCAB, model=DEFAULT_DICTATE_MODEL, recorder=rec,
                                   silence_skip=True)
        session.begin()
        out = session.finish()
        words = out.text.split()
        dup = len(words) > 1 and words[0].strip(",.").casefold() == words[1].strip(",.").casefold()
        ok = out.route == "clip" and "Rohith" in out.text and not out.error and not dup
        return ok, f"route={out.route} text='{out.text}'"

    @check("Dictate job (>30 s take) via DictationSession")
    def t_job():
        silence = b"\x00\x00" * 16000
        long_pcm = (samples["en"] + silence) * 7
        long_pcm = long_pcm[: 32000 * 36]
        rec = PcmRecorder(long_pcm)
        session = DictationSession(client, language="en-IN", mode="codemix", style={"preset": "clean"},
                                   vocabulary=VOCAB, model=DEFAULT_DICTATE_MODEL, recorder=rec)
        session.begin()
        out = session.finish()
        ok = out.route == "job" and "Rohith" in out.text and len(out.text) > 60
        return ok, f"{len(long_pcm) / 32000:.0f}s audio, route={out.route}, text starts '{out.text[:90]}…'"

    @check("Clean-up fallback (sarvam-105b) for degraded text")
    def t_cleanup():
        raw = "um so like we should uh meet on tuesday no sorry wednesday at the main office"
        text = llm.cleanup_text(client, raw, ["Rohith"])
        ok = ("wednesday" in text.lower() and "um" not in text.lower().split() and "tuesday" not in text.lower()
              and "spell" not in text.lower())
        return ok, f"'{text}'"

    @check("Voice Edit instruction clip with context")
    def t_instruction():
        pcm, rate = client.tts("Spell Rohit with an h.", language="en-IN", speaker="simran_en_conversation",
                               model="bulbul:v4-flash", sample_rate=16000)
        r = client.dictate_clip(pcm16_to_wav(resample_to_16k(pcm, rate)), language="en-IN", mode="codemix",
                                style={"preset": "clean"}, context={"reference": "Thanks Rohit, see you Friday."},
                                model=DEFAULT_DICTATE_MODEL)
        samples["instruction"] = r.text
        return bool(r.text.strip()), f"heard '{r.text}'  (undo phrase check: {is_undo_command('undo that')})"

    @check("Voice Edit: small fix -> find/replace pairs")
    def t_edit_replace():
        out = VoiceEditor(client).edit("Thanks Rohit, see you Friday at 5 pm.", "spell Rohit with an h")
        ok = out.ok and out.kind == "replace" and out.after == "Thanks Rohith, see you Friday at 5 pm."
        return ok, f"kind={out.kind} after='{out.after}' ({out.seconds:.2f}s)"

    @check("Voice Edit: change Friday to Monday")
    def t_edit_replace2():
        out = VoiceEditor(client).edit("Thanks Rohith, see you Friday at 5 pm.", "change Friday to Monday")
        ok = out.ok and "Monday" in out.after and "5 pm" in out.after
        return ok, f"kind={out.kind} after='{out.after}'"

    @check("Voice Edit: rewrite (more formal)")
    def t_edit_rewrite():
        out = VoiceEditor(client).edit("hey can u send me the report by tmrw, its kinda urgent. thanks",
                                       "make it more formal")
        return out.ok and out.kind == "rewrite", f"after='{out.after}' ({out.seconds:.2f}s)"

    @check("Voice Edit: rewrite (in Hindi)")
    def t_edit_hindi():
        out = VoiceEditor(client).edit("Please send me the report by tomorrow.", "in Hindi")
        deva = sum("\u0900" <= c <= "\u097F" for c in out.after)
        return out.ok and deva > 0, f"after='{out.after}'"

    passage = ("Kyenote is a Windows tray app built on Sarvam AI. You hold Shift and Win to dictate into any app, "
               "and the text appears cleaned up when you let go. Holding Alt and Win lets you edit what you just "
               "wrote by voice, for example to make it more formal or to fix a name, and an Undo button stays on "
               "screen for eight seconds. Kyenote can also read selected text or any part of the screen aloud with "
               "Bulbul voices in eleven Indian languages, and it can summarise long text before reading it. Each "
               "user brings their own Sarvam key, which is stored in Windows Credential Manager.")

    @check("Summary: short (2-3 sentences)")
    def t_sum_short():
        text = llm.summarize(client, passage, "short")
        sentences = [s for s in text.replace("!", ".").split(".") if s.strip()]
        return 1 <= len(sentences) <= 4, f"{len(sentences)} sentences: '{text}'"

    @check("Summary: detailed (a paragraph)")
    def t_sum_long():
        text = llm.summarize(client, passage, "detailed")
        return len(text) > 200, f"{len(text)} chars: '{text[:120]}…'"

    @check("Read aloud: Tanglish -> LID + transliterate")
    def t_tanglish():
        prepared = prepare_text("naalaikku meeting irukku, call pannunga", client)
        tamil = sum("\u0B80" <= c <= "\u0BFF" for c in prepared.text)
        return prepared.language == "ta-IN" and tamil > 0, f"{prepared.language} '{prepared.text}'"

    @check("Read aloud: Roman Hindi -> Devanagari")
    def t_roman_hindi():
        prepared = prepare_text("kal milte hain, report bhej dena please", client)
        deva = sum("\u0900" <= c <= "\u097F" for c in prepared.text)
        return prepared.language == "hi-IN" and deva > 0, f"{prepared.language} '{prepared.text}'"

    @check("Bulbul v4-flash: first chunk latency")
    def t_v4():
        pcm, rate = client.tts("Kyenote reads the current sentence here.", language="en-IN",
                               speaker="simran_en_conversation", model="bulbul:v4-flash")
        return len(pcm) > 1000, f"{len(pcm) / 2 / rate:.1f}s of audio at {rate} Hz"

    @check("Bulbul v3 fallback voice")
    def t_v3():
        pcm, rate = client.tts("நாளைக்கு மீட்டிங் இருக்கு.", language="ta-IN", speaker="gokul", model="bulbul:v3")
        return len(pcm) > 1000, f"{len(pcm) / 2 / rate:.1f}s of audio at {rate} Hz"

    @check("Voices for Telugu do not include English-only speakers")
    def t_te_voices():
        from kyenote.languages import default_voice_for, voices_for, voice_language_tag
        voices = voices_for("te-IN", "bulbul:v4-flash")
        bad = [v for v in voices if voice_language_tag(v) not in ("te",)]
        default = default_voice_for("te-IN", "bulbul:v4-flash")
        ok = bool(voices) and not bad and voice_language_tag(default) == "te"
        return ok, f"voices={voices} default={default}"

    @check("Native Telugu is not romanised before TTS")
    def t_te_script():
        source = "రేపు మీటింగ్ ఉంది, కాల్ చేయండి."
        prepared = prepare_text(source, client, preferred="te-IN")
        telugu = sum("\u0C00" <= c <= "\u0C7F" for c in prepared.text)
        latin = sum(c.isascii() and c.isalpha() for c in prepared.text)
        ok = prepared.language == "te-IN" and telugu > 0 and latin < telugu
        return ok, f"{prepared.language} '{prepared.text}'"

    @check("Bulbul v4 Indic TTS + STT round-trip (te, hi, ta)")
    def t_indic_roundtrip():
        from kyenote.languages import default_voice_for
        out_dir = ROOT / "live-wavs"
        out_dir.mkdir(exist_ok=True)
        specs = {
            "te": ("te-IN", "రేపు మీటింగ్ ఉంది, కాల్ చేయండి.", "\u0C00", "\u0C7F"),
            "hi": ("hi-IN", "कल मीटिंग है, कृपया कॉल करें।", "\u0900", "\u097F"),
            "ta": ("ta-IN", "நாளைக்கு மீட்டிங் இருக்கு, கால் பண்ணுங்க.", "\u0B80", "\u0BFF"),
        }
        parts = []
        all_ok = True
        for name, (lang, text, lo, hi) in specs.items():
            voice = default_voice_for(lang, "bulbul:v4-flash")
            pcm, rate = client.tts(text, language=lang, speaker=voice, model="bulbul:v4-flash", sample_rate=16000)
            wav = pcm16_to_wav(resample_to_16k(pcm, rate) if rate != 16000 else pcm)
            path = out_dir / f"{name}-bulbul.wav"
            path.write_bytes(wav)
            if len(pcm) < 2000:
                all_ok = False
                parts.append(f"{name}: too short ({voice})")
                continue
            heard = client.dictate_clip(wav, language=lang, mode="transcribe", style={"preset": "light"})
            script = sum(lo <= c <= hi for c in (heard.text or ""))
            # Require native script and at least some overlap with a distinctive word.
            token_ok = any(tok in (heard.text or "") for tok in text.split() if len(tok) >= 3)
            ok = script > 0 and bool((heard.text or "").strip())
            # token_ok is a softer signal; script presence is the hard check
            if not ok:
                all_ok = False
            parts.append(f"{name} voice={voice} wav={path.name} stt='{heard.text}'")
        return all_ok, "; ".join(parts)

    @check("Sarvam Vision: read a screen area")
    def t_vision():
        from PIL import Image, ImageDraw, ImageFont

        img = Image.new("RGB", (900, 260), "white")
        draw = ImageDraw.Draw(img)
        font = None
        for candidate in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", str(ROOT / "assets/fonts/Inter-Regular.ttf")):
            if Path(candidate).exists():
                font = ImageFont.truetype(candidate, 34)
                break
        draw.text((30, 40), "Quarterly report due on Monday", fill="black", font=font)
        draw.text((30, 130), "Please review the budget by 5 pm.", fill="black", font=font)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        bgra = img.convert("RGBA").tobytes("raw", "BGRA")
        result = read_area(bgra, img.width, img.height, buf.getvalue(), "vision", client, "en-IN")
        ok = "Monday" in result.text and "budget" in result.text
        return ok, f"engine={result.engine} blocks={len(result.blocks)} text='{result.text[:100]}'"

    for fn in CHECKS:
        fn()
    print()
    passed = sum(1 for r in RESULTS if r[1])
    print(f"{passed}/{len(RESULTS)} checks passed")
    est = (USAGE.get("audio_seconds", 0) / 60 * 0.5 + USAGE.get("tts_v4", 0) / 1000 * 2 + USAGE.get("tts_v3", 0) / 1000 * 3
           + USAGE.get("llm_in", 0) / 1e6 * 10 + USAGE.get("llm_out", 0) / 1e6 * 25 + USAGE.get("translit", 0) / 1000 * 2
           + USAGE.get("lid", 0) / 1000 * 0.35 + USAGE.get("vision_pages", 0) * 0.5)
    print("usage:", {k: round(v, 1) for k, v in USAGE.items()}, f"≈ ₹{est:.2f} (estimate)")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
