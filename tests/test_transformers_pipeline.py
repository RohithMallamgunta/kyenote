"""Transformers through the real dictation pipeline (DictationSession.finish).

Sarvam's HTTP API is faked with httpx.MockTransport; everything after it is the
production code: silence trim, Dictate clip, degraded clean-up fallback,
Transformers (built-ins, snippets, Magic Words), dictionary fixes, offline path.
"""

import json

import httpx
import numpy as np
import pytest

from kyenote import llm
from kyenote.dictation import DictationSession
from tests.helpers import chat_body, client_with, multipart_fields

SNIPPETS = [
    {"kind": "snippet", "trigger": "My full name", "expansion": "Rohith Mallamgunta"},
    {"kind": "snippet", "trigger": "my email address", "expansion": "alex.author@example.com"},
    {"kind": "snippet", "trigger": "My Phone Number", "expansion": "9000012345"},
]
MAGIC = [{"kind": "magic", "keyword": "formalise", "instruction": "Rewrite this as a short, polite email.",
          "feasible": True}]


class Rec:
    def __init__(self):
        n = 16000 * 2
        self.pcm = (np.sin(np.arange(n) / 10) * 8000).astype("<i2").tobytes()
        self.level, self.error = 0.1, ""

    def start(self):
        return True

    def attach(self, sink):
        pass

    def current_pcm(self):
        return self.pcm

    def stop(self):
        return self.pcm

    @property
    def seconds(self):
        return 2.0


def sarvam(text, transcript=None, degraded=None, chat=None, log=None):
    def handler(request):
        if log is not None:
            log.append(request.url.path)
        if request.url.path == "/v2/dictate":
            if log is not None:
                log.append(multipart_fields(request))
            return httpx.Response(200, json={"text": text, "transcript": transcript or text.lower(),
                                             "degraded": degraded, "usage": {"audio_duration_s": 2}})
        if request.url.path == "/v1/chat/completions":
            body = json.loads(request.content)
            reply = chat(body) if chat else "ok"
            return httpx.Response(200, json=chat_body(reply))
        return httpx.Response(404)
    return client_with(handler)


def run(client, *, trigger="Whisper", style=None, dictionary=None, magic=None, offline=""):
    s = DictationSession(client, language="auto", mode="codemix", style=style or {"preset": "clean"},
                         vocabulary=None, recorder=Rec(), snippets=SNIPPETS, trigger_word=trigger,
                         magic_words=magic or [], dictionary=dictionary or [],
                         transform_llm=llm.transformer_fallback(client), magic_run=llm.magic_runner(client),
                         silence_skip=True, offline_stt_model=offline)
    s.begin()
    return s.finish()


@pytest.mark.parametrize("heard,expected", [
    ("Whisper my full name.", "Rohith Mallamgunta"),
    ("Whisper, my email address.", "alex.author@example.com"),
    ("Whisper my phone number.", "9000012345"),
    ("WHISPER MY PHONE NUMBER.", "9000012345"),
    ("Call me on Whisper my phone number after lunch.", "Call me on 9000012345 after lunch."),
])
def test_rohiths_exact_snippet_cases_online(heard, expected):
    out = run(sarvam(heard))
    assert out.text == expected
    assert "Whisper" not in out.text and "HEY" not in out.text and "\n" not in out.text


def test_style_rule_all_caps_is_sent_and_expansion_kept():
    log = []
    style = {"preset": "clean", "rules": "Write everything in capital letters."}
    out = run(sarvam("PLEASE SEND IT TO WHISPER MY EMAIL ADDRESS.", log=log), style=style)
    assert out.text == "PLEASE SEND IT TO alex.author@example.com"
    assert json.loads(log[1]["style"])["rules"] == "Write everything in capital letters."


def test_trigger_dropped_by_cleanup_falls_back_to_raw_transcript():
    out = run(sarvam("My phone number.", transcript="whisper my phone number"))
    assert out.text == "9000012345"


def test_degraded_cleanup_by_105b_then_transformers():
    def chat(body):
        system = body["messages"][0]["content"]
        assert system.startswith("You clean up dictated text")
        return "Whisper, my full name."
    out = run(sarvam("whisper my full name", degraded="llm_timeout", chat=chat))
    assert out.cleaned_by_llm and out.text == "Rohith Mallamgunta"


def test_magic_word_end_to_end_uses_sarvam_105b():
    seen = []

    def chat(body):
        seen.append(body["messages"][1]["content"])
        return "Hello, could you please send me the report by tomorrow? Thank you."
    out = run(sarvam("Whisper formalise hey can you send me the report by tomorrow"), magic=MAGIC, )
    # no chat handler: default reply "ok" proves the call happened
    assert out.text == "ok"
    out = run(sarvam("Whisper formalise hey can you send me the report by tomorrow", chat=chat), magic=MAGIC)
    assert out.text.startswith("Hello, could you please")
    assert "Rewrite this as a short, polite email." in seen[0] and "send me the report" in seen[0]


def test_builtin_email_and_math_through_pipeline():
    assert run(sarvam("Whisper write email address rohith at gmail dot com.")).text == "rohith@gmail.com"
    assert run(sarvam("Whisper do math 25 plus 17.")).text == "42"


def test_builtin_llm_fallback_when_parser_fails():
    out = run(sarvam("Whisper write URL the sarvam docs page", chat=lambda b: "https://docs.sarvam.ai"))
    assert out.text == "https://docs.sarvam.ai"


def test_no_leak_between_takes_or_from_garbage_dictionary():
    garbage = [{"kind": "spelling", "word": "Alex.author@example.com\nHEY", "misspelling": "my",
                "correction": "Alex.author@example.com\nHEY", "sounds_like": ["my"], "auto": True}]
    from kyenote.settings import clean_dictionary
    cleaned = clean_dictionary(garbage)
    assert cleaned == []
    first = run(sarvam("Whisper my email address."), dictionary=cleaned)
    second = run(sarvam("Whisper my phone number."), dictionary=cleaned)
    third = run(sarvam("Let's meet at my office."), dictionary=cleaned)
    assert (first.text, second.text, third.text) == (
        "alex.author@example.com", "9000012345", "Let's meet at my office.")


def test_offline_faster_whisper_path(monkeypatch):
    from kyenote import offline as offline_mod
    import kyenote.network as network
    monkeypatch.setattr(network, "is_online", lambda: False)
    monkeypatch.setattr(offline_mod, "stt_installed", lambda m: True)
    monkeypatch.setattr(offline_mod, "transcribe_pcm", lambda pcm, rate, model, language="": " Whisper, my phone number.")
    out = run(sarvam("unused"), offline="tiny")
    assert out.route == "offline" and out.text == "9000012345"
