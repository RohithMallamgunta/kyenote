"""Live checks for the fix round (mention Magic Word, fragment full stops, Sarvam clean-up).

    SARVAM_API_KEY=... python scripts/live_fix_round.py

The key is read from the environment and never printed.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from kyenote import llm  # noqa: E402
from kyenote.dictation import DictationSession  # noqa: E402
from kyenote.sarvam.client import SarvamClient  # noqa: E402
from kyenote.settings import DEFAULT_DICTATE_MODEL, Settings  # noqa: E402
from live_check import PcmRecorder, resample_to_16k  # noqa: E402

MENTION = [{"kind": "magic", "keyword": "mention", "feasible": True,
            "instruction": "Add an at the rate symbol without a space in front of the text I dictated. "
                           "Skip the full stop after the name."}]


def main() -> int:
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not key:
        print("Set SARVAM_API_KEY first.")
        return 2
    client = SarvamClient(lambda: key)
    cache: dict = {}

    def speak(text, lang="en-IN", speaker="simran_en_conversation"):
        k = (text, lang)
        if k not in cache:
            pcm, rate = client.tts(text, language=lang, speaker=speaker, model="bulbul:v4-flash", sample_rate=16000)
            cache[k] = resample_to_16k(pcm, rate)
        return cache[k]

    s = Settings(trigger_word="Murmur", magic_words=MENTION).normalised()

    def dictate(text, lang="en-IN", cleanup=False, language="en-IN", speaker="simran_en_conversation"):
        silence = b"\x00\x00" * 8000
        sess = DictationSession(client, language=language, mode="codemix", style={"preset": "clean"},
                                vocabulary=s.vocabulary(), model=DEFAULT_DICTATE_MODEL,
                                recorder=PcmRecorder(silence + speak(text, lang, speaker) + silence),
                                trigger_word="Murmur", magic_words=MENTION,
                                transform_llm=llm.transformer_fallback(client), magic_run=llm.magic_runner(client),
                                sarvam_cleanup=cleanup)
        sess.begin()
        return sess.finish()

    ok_all = True
    print("== mention")
    for name in ("Rohit", "Priya", "Venkatesh", "Lakshmi Narayana", "Ananya", "Sai Krishna"):
        out = dictate(f"Murmur mention {name}")
        good = out.text.startswith("@") and out.text.count("@") == 1 and not out.text.endswith(".") \
            and "whisper" not in out.text.lower()
        ok_all &= good
        print(f"[{'PASS' if good else 'FAIL'}] 'Murmur mention {name}' -> {out.text!r} (raw {out.raw!r})")
    print("== fragments / sentences")
    for text, want_dot in (("next Tuesday", False), ("the quarterly report", False),
                           ("I will send the report to the whole team by tomorrow evening", True)):
        out = dictate(text)
        good = out.text.endswith(".") == want_dot
        ok_all &= good
        print(f"[{'PASS' if good else 'FAIL'}] {text!r} -> {out.text!r}")
    print("== Sarvam clean-up (on)")
    samples = [
        ("um so I was thinking that we we should meet on Friday at the office", "en-IN", "en-IN", "simran_en_conversation"),
        ("అమ్మ నేను ఈరోజు ఆఫీసుకి కొంచెం లేటుగా వస్తాను మీటింగ్ పోస్ట్‌పోన్ చేయండి", "te-IN", "te-IN", None),
        ("kal ka meeting basically postpone ho gaya hai so please update the calendar", "hi-IN", "auto", None),
    ]
    for text, lang, language, speaker in samples:
        spk = speaker or "simran_en_conversation"
        try:
            off = dictate(text, lang, cleanup=False, language=language, speaker=spk)
            on = dictate(text, lang, cleanup=True, language=language, speaker=spk)
        except Exception as exc:
            print(f"[FAIL] {lang}: {type(exc).__name__}: {exc}")
            ok_all = False
            continue
        lat = (on.timings or {}).get("cleanup")
        good = bool(on.text) and on.error is None
        ok_all &= good
        print(f"[{'PASS' if good else 'FAIL'}] {lang} cleanup {lat}s cleaned={on.cleaned_by_sarvam}\n    off: {off.text!r}\n    on:  {on.text!r}")
    print("ALL PASS" if ok_all else "SOME FAILED")
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
