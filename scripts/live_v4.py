"""v4 live checks against the real Sarvam API, through Kyenote's own code paths.

    SARVAM_API_KEY=... python scripts/live_v4.py

Bulbul speaks each test phrase, the audio goes through DictationSession exactly as a
held Shift+Win take would (Dictate -> Transformers -> dictionary), then the app's
emoji step. The key is read from the environment and never printed. Small cost:
about 12 short clips, a few Bulbul sentences and a few sarvam-105b calls.
"""

from __future__ import annotations

import os
import re
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kyenote import llm  # noqa: E402
from kyenote.dictation import DictationSession  # noqa: E402
from kyenote.emoji import apply_spoken_emojis  # noqa: E402
from kyenote.sarvam.client import SarvamClient  # noqa: E402
from kyenote.settings import DEFAULT_DICTATE_MODEL  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
from live_check import PcmRecorder, resample_to_16k  # noqa: E402

EMAIL = "rohith.test@xyzmail.com"  # placeholder, not a real address
PHONE = "+91 90000 00000"
SNIPPETS = [{"trigger": "my email address", "expansion": EMAIL},
            {"trigger": "my phone number", "expansion": PHONE}]
MAGIC = [{"kind": "magic", "keyword": "formal",
          "instruction": "Rewrite the sentence before this in a formal tone.", "feasible": True}]
RESULTS = []


def run(name, fn):
    t0 = time.perf_counter()
    try:
        ok, detail = fn()
    except Exception as exc:
        ok, detail = False, f"{type(exc).__name__}: {exc}"
        traceback.print_exc(limit=2)
    RESULTS.append((name, ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name:<58} {time.perf_counter() - t0:5.1f}s  {detail}", flush=True)


def main() -> int:
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not key:
        print("Set SARVAM_API_KEY first.")
        return 2
    client = SarvamClient(lambda: key)
    audio_cache: dict[str, bytes] = {}

    def speak(text: str) -> bytes:
        if text not in audio_cache:
            pcm, rate = client.tts(text, language="en-IN", speaker="simran_en_conversation",
                                   model="bulbul:v4-flash", sample_rate=16000)
            audio_cache[text] = resample_to_16k(pcm, rate)
        return audio_cache[text]

    def dictate(spoken: str, *, rules: str = "", trigger: str = "Murmur") -> tuple[str, str]:
        silence = b"\x00\x00" * 8000
        style = {"preset": "clean"}
        if rules:
            style["rules"] = rules
        session = DictationSession(
            client, language="en-IN", mode="codemix", style=style, vocabulary=None,
            snippets=SNIPPETS, model=DEFAULT_DICTATE_MODEL, recorder=PcmRecorder(silence + speak(spoken) + silence),
            expand=True, silence_skip=True, trigger_word=trigger, magic_words=MAGIC,
            transform_llm=llm.transformer_fallback(client), magic_run=llm.magic_runner(client),
        )
        session.begin()
        out = session.finish()
        if out.error:
            raise RuntimeError(out.error.message)
        return apply_spoken_emojis(out.text), getattr(out, "raw", "")

    def clean(t: str) -> str:
        return t.strip().rstrip(".").strip()

    # ---- Snippets, the exact cases from the bug video
    def s1():
        text, raw = dictate("Murmur my email address")
        return clean(text) == EMAIL, f"out='{text}' raw='{raw}'"
    run("Snippet: 'Murmur my email address' -> only the email", s1)

    def s2():
        text, raw = dictate("Murmur my phone number")
        return clean(text) == PHONE, f"out='{text}'"
    run("Snippet: 'Murmur my phone number' -> only the number", s2)

    def s3():
        text, raw = dictate("Please send the invoice to Murmur my email address by tomorrow.")
        ok = EMAIL in text and "whisper" not in text.lower() and "invoice" in text.lower() and "\n" not in text
        return ok, f"out='{text}'"
    run("Snippet mid-sentence: trigger consumed, rest kept", s3)

    def s4():
        text, raw = dictate("I will update my email address next week.")
        return EMAIL not in text and "email address" in text.lower(), f"out='{text}'"
    run("No trigger: words stay, no expansion", s4)

    def s5():
        text, raw = dictate("Whisper my email address")
        return EMAIL not in text, f"out='{text}' (v5: Murmur is the only trigger, so Whisper is ordinary)"
    run("Removed trigger word: no expansion", s5)

    # ---- ALL CAPS style rule
    caps = "Write everything in capital letters."

    def c1():
        text, raw = dictate("Murmur my email address", rules=caps)
        return clean(text) == EMAIL, f"out='{text}'"
    run("ALL CAPS rule + 'Murmur my email address' -> exact email", c1)

    def c2():
        text, raw = dictate("Please call me at Murmur my phone number after the meeting.", rules=caps)
        letters = [ch for ch in text.replace(PHONE, "") if ch.isalpha()]
        upper = sum(ch.isupper() for ch in letters) / max(1, len(letters))
        ok = PHONE in text and upper > 0.9 and "WHISPER" not in text
        return ok, f"out='{text}' upper={upper:.0%}"
    run("ALL CAPS rule: sentence in caps, snippet intact", c2)

    def c3():
        text, raw = dictate("Please send the invoice to Murmur my email address by tomorrow.", rules=caps)
        letters = [ch for ch in text.replace(EMAIL, "") if ch.isalpha()]
        upper = sum(ch.isupper() for ch in letters) / max(1, len(letters))
        return EMAIL in text and upper > 0.9, f"out='{text}' upper={upper:.0%}"
    run("ALL CAPS rule: email stays lower case inside caps text", c3)

    # ---- Magic words
    def m1():
        text, raw = dictate("Murmur write email address user at xyzmail dot com")
        ok = bool(re.fullmatch(r"user@\w+\.com", clean(text)))
        return ok and "whisper" not in text.lower(), f"out='{text}' (domain spelling is the recogniser's)"
    run("Built-in magic word: write email address", m1)

    def m2():
        text, raw = dictate("Murmur do math twenty five plus seventeen")
        return "42" in text and "whisper" not in text.lower(), f"out='{text}'"
    run("Built-in magic word: do math", m2)

    def m3():
        text, raw = dictate("hey can you send me the report by tomorrow its kinda urgent Murmur formal")
        low = text.lower()
        ok = "whisper" not in low and "formal" not in low.split()[-1:] and "report" in low and "kinda" not in low
        return ok, f"out='{text}'"
    run("Custom magic word 'formal' rewrites the sentence", m3)

    # ---- Smart Write (sarvam-105b), as the app calls it
    def w1():
        out = llm.smart_write(client, "write a short email to my team saying the design review moves to Friday at 3 pm",
                              "Rohith")
        ok = "friday" in out.lower() and len(out) > 40 and "write a short email" not in out.lower()
        return ok, f"out='{out[:160].replace(chr(10), ' / ')}…'"
    run("Smart Write: instruction -> finished email", w1)

    def w2():
        text, raw = dictate("write a two line thank you note to Priya for the quick turnaround")
        out = llm.smart_write(client, text, "Rohith")
        return "priya" in out.lower() and len(out) > 20, f"heard='{text}' -> '{out[:120].replace(chr(10), ' / ')}'"
    run("Smart Write: spoken instruction end to end", w2)

    # ---- Emoji runs
    def e1():
        text, raw = dictate("Great job team fire emoji heart emoji and rocket emoji")
        ok = "🔥❤️🚀" in text and " and " not in text.split("team")[-1]
        return ok, f"out='{text}'"
    run("Emoji run: back to back, no commas/spaces/'and'", e1)

    def e2():
        text, raw = dictate("That was a great demo")
        return not any(ord(ch) > 0x2600 for ch in text), f"out='{text}' (no automatic emojis)"
    run("No emoji added when none was spoken", e2)

    passed = sum(ok for _, ok in RESULTS)
    print(f"\n{passed}/{len(RESULTS)} live checks passed")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
