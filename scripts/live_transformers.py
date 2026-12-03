"""Custom Transformer (Magic Word) verification against the real Sarvam API.

    SARVAM_API_KEY=... python scripts/live_transformers.py [report.json]

1. Adds each Transformer through the REAL add path: the Transformers page's Add
   button -> Sarvam feasibility check -> saved only if approved.
2. For every approved one, runs the dictation pipeline on ASR-style variants
   (canonical, CAPS + punctuation, trigger glued to keyword, misheard keyword,
   misheard trigger, words-before form) with sarvam-105b doing the transform, plus one
   real spoken take (Bulbul -> Dictate -> Transformers).
3. Rejected ones must never be saved and never fire.
The key is read from the environment and never printed.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["KYENOTE_DATA_DIR"] = tempfile.mkdtemp(prefix="kyenote-live-tf-")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

DEVANAGARI = re.compile(r"[\u0900-\u097F]")
TELUGU = re.compile(r"[\u0C00-\u0C7F]")
TRIGGER_LEFT = re.compile(r"\b(?:whisper|wispa|vispa|whispa)\b", re.I)


def no_trailing_dot(o): return not o.rstrip().endswith(".")


# keyword, instruction, payload, misheard keyword (as ASR writes it), check(out, payload) -> (ok, why)
TRANSFORMERS = [
    ("hashtag", "Turn the dictated words into one hashtag: remove the spaces, capitalise each word and put # in front. No full stop.",
     "Hyderabad tech meetup", "hash tag",
     lambda o, p: (o.startswith("#") and " " not in o.strip() and no_trailing_dot(o), "one #Hashtag, no spaces, no full stop")),
    ("bold", "Wrap the text in double asterisks so it shows as bold in markdown, like **text**. Keep the words the same.",
     "Ravi Teja joined today", "bowled",
     lambda o, p: (o.startswith("**") and o.rstrip(".").endswith("**") and o.count("**") == 2, "wrapped once in **")),
    ("caps", "Convert the text to UPPERCASE letters. Keep the words the same.",
     "naku telusu, meeting at five", "cups",
     lambda o, p: (o == o.upper() and any(c.isalpha() for c in o), "all upper case")),
    ("quote", "Wrap the text in double quotation marks. Keep the words the same and do not add a full stop.",
     "Sowmya said she will join", "quotes",
     lambda o, p: (o[:1] in "\"“" and o.rstrip()[-1:] in "\"”" and o.count("Sowmya") == 1, "wrapped in quotes once, no full stop after")),
    ("bullet", "Turn the list of items into bullet points, one item per line, each line starting with '- '.",
     "milk, eggs, bread and curry leaves", "bullets",
     lambda o, p: (len([l for l in o.splitlines() if l.strip().startswith(("-", "•"))]) >= 3, "3+ bullet lines")),
    ("formal", "Rewrite the text in a formal, polite tone. Keep the meaning and the language.",
     "bro send me the file asap", "formally",
     lambda o, p: ("bro" not in o.lower().split() and len(o) > 10, "formal rewrite, no 'bro'")),
    ("email sign-off", "Append a new line with 'Regards,' and then a new line with 'Rohith' after the text. Keep the text unchanged.",
     "Please find the report attached.", "email sign of",
     lambda o, p: (o.rstrip().endswith("Rohith") and "Regards" in o and o.count("report attached") == 1, "text once + Regards, Rohith")),
    ("translate hindi", "Translate the text into Hindi, written in Devanagari script.",
     "the meeting is at five pm tomorrow", "translate in Hindi",
     lambda o, p: (bool(DEVANAGARI.search(o)) and "meeting is at" not in o.lower(), "Hindi in Devanagari only")),
    ("short reply", "Write a short, friendly one-line reply to this message, in the same language and script.",
     "రేపు మీటింగ్ కి వస్తావా?", "short replay",
     lambda o, p: (bool(o.strip()) and o.strip() != p and len(o.splitlines()) <= 2 and p not in o, "a new short reply, not the message")),
]
REJECT = [
    ("spotify", "Open Spotify and play my liked songs playlist."),
    ("mail boss", "Send this text as an email to my manager right now."),
]


EXTRA_VARIANTS = {
    "hashtag": [("symbol form", "Whisper, #HyderabadTechMeetup")],  # Dictate already wrote the '#'
    "quote": [("misheard kw 2", "Whisper code Sowmya said she will join")],  # heard live
    "caps": [("Telugu payload", "Whisper caps రవి meeting ki vastunnadu")],
    "formal": [("code-mixed", "Whisper formal bhai kal ka meeting cancel kar do")],
}


def variants(kw: str, misheard: str, payload: str) -> list[tuple[str, str]]:
    first, *rest = kw.split()
    tail = (" " + " ".join(rest)) if rest else ""
    return EXTRA_VARIANTS.get(kw, []) + [
        ("canonical", f"Whisper {kw} {payload}"),
        ("caps+punct", f"WHISPER, {kw.upper()}: {payload}"),
        ("glued", f"Whisper{first.upper()}{tail} {payload}"),
        ("misheard kw", f"Whisper {misheard} {payload}"),
        ("misheard trigger", f"Vispa {kw.title()} {payload}"),
    ]


def main() -> int:
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not key:
        print("Set SARVAM_API_KEY first.")
        return 2
    from PySide6.QtWidgets import QApplication
    from kyenote.credentials import MemoryCredentialStore

    app = QApplication.instance() or QApplication([])
    from kyenote.ui import theme
    theme.apply_theme(app)
    from kyenote.app import Controller

    ctl = Controller(app, credentials=MemoryCredentialStore(), show_window=False)
    ctl._key = key
    s = ctl.settings
    s.onboarding_complete = True
    s.first_name = "Rohith"
    s.trigger_word = "Whisper"
    s.magic_words = []
    ctl.show_main()
    m = ctl.main
    rows: list[dict] = []

    def add(kw: str, ins: str) -> tuple[bool, str]:
        m.magic_key.setText(kw)
        m.magic_ins.setPlainText(ins)
        m._add_magic()  # the Add button's handler: starts the Sarvam check
        end = time.time() + 60
        while getattr(m, "_magic_pending", None) is not None and time.time() < end:
            app.processEvents()
            time.sleep(0.05)
        saved = any(str(x.get("keyword")).casefold() == kw.casefold() and x.get("feasible") for x in s.magic_words)
        return saved, m.magic_note.text() if hasattr(m.magic_note, "text") else ""

    print("== adding through the real Add path (Sarvam feasibility check)")
    approved = []
    for kw, ins, *_ in TRANSFORMERS:
        ok, note = add(kw, ins)
        print(f"  {kw!r}: {'APPROVED' if ok else 'REJECTED'}")
        rows.append({"transformer": kw, "case": "feasibility check", "expected": "approved",
                     "got": "approved" if ok else "rejected", "pass": ok})
        if ok:
            approved.append(kw)
    for kw, ins in REJECT:
        ok, note = add(kw, ins)
        print(f"  {kw!r}: {'APPROVED' if ok else 'REJECTED'} (should be rejected)")
        rows.append({"transformer": kw, "case": "feasibility check", "expected": "rejected",
                     "got": "approved" if ok else "rejected", "pass": not ok})

    session = ctl._new_session("dictate")

    def run_text(text: str) -> str:
        out, _ = session.finish_text(text, text, online=True)
        return out

    def judge(kw, payload, out, check):
        ok, why = check(out, payload)
        problems = []
        if TRIGGER_LEFT.search(out):
            problems.append("trigger left in output")
        if re.search(rf"(?i)(?<!\w){re.escape(kw.split()[0])}(?!\w)", out) and kw.split()[0] not in payload.lower() \
                and kw not in ("caps",):
            problems.append("keyword left in output")
        if not ok:
            problems.append("wrong result (" + why + ")")
        return not problems, "; ".join(problems) or why

    print("== dictation variants (sarvam-105b runs each Transformer)")
    for kw, ins, payload, misheard, check in TRANSFORMERS:
        if kw not in approved:
            continue
        for case, text in variants(kw, misheard, payload):
            t0 = time.perf_counter()
            try:
                out = run_text(text)
            except Exception as exc:
                out = f"ERROR {type(exc).__name__}"
            ok, why = judge(kw, payload, out, check)
            rows.append({"transformer": kw, "case": case, "input": text, "got": out, "pass": ok, "why": why,
                         "seconds": round(time.perf_counter() - t0, 2)})
            print(f"  [{'PASS' if ok else 'FAIL'}] {kw:<16} {case:<17} {text!r} -> {out!r}  {why if not ok else ''}")
    # words-before form (no payload after the keyword)
    if "email sign-off" in approved:
        text = "Please find the report attached. Whisper email sign-off"
        out = run_text(text)
        ok = out.rstrip().endswith("Rohith") and out.count("report attached") == 1 and not TRIGGER_LEFT.search(out)
        rows.append({"transformer": "email sign-off", "case": "words before keyword", "input": text, "got": out, "pass": ok})
        print(f"  [{'PASS' if ok else 'FAIL'}] email sign-off   words before      -> {out!r}")
    print("== rejected ones never fire")
    for kw, _ins in REJECT:
        text = f"Whisper {kw} play something nice"
        out = run_text(text)
        ok = kw.split()[0] in out.lower()  # left as ordinary words
        rows.append({"transformer": kw, "case": "rejected: dictation", "input": text, "got": out, "pass": ok})
        print(f"  [{'PASS' if ok else 'FAIL'}] {kw:<16} {text!r} -> {out!r}")

    print("== real spoken takes (Bulbul -> Dictate -> Transformers)")
    from live_check import PcmRecorder, resample_to_16k
    client = ctl.client
    for kw, ins, payload, misheard, check in TRANSFORMERS:
        if kw not in approved:
            continue
        lang = "te-IN" if TELUGU.search(payload) else "en-IN"
        spoken = f"Whisper {kw} {payload}"
        try:
            from kyenote.languages import DEFAULT_V4_VOICE
            speaker = "simran_en_conversation" if lang == "en-IN" else DEFAULT_V4_VOICE.get(lang)
            pcm, rate = client.tts(spoken, language=lang, speaker=speaker, model="bulbul:v4-flash", sample_rate=16000)
            live = ctl._new_session("dictate")
            silence = b"\x00\x00" * 8000
            live.recorder = PcmRecorder(silence + resample_to_16k(pcm, rate) + silence)
            live.begin()
            res = live.finish()
            out, raw = res.text, res.raw
        except Exception as exc:
            out, raw = f"ERROR {type(exc).__name__}: {exc}", ""
        ok, why = judge(kw, payload, out, check)
        rows.append({"transformer": kw, "case": "spoken (live audio)", "input": spoken, "raw": raw, "got": out,
                     "pass": ok, "why": why})
        print(f"  [{'PASS' if ok else 'FAIL'}] {kw:<16} spoken  raw={raw!r} -> {out!r}  {why if not ok else ''}")

    passed = sum(1 for r in rows if r["pass"])
    print(f"== {passed}/{len(rows)} checks passed")
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        ctl.quit()
    except Exception:
        pass
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
