import json

import httpx
import numpy as np

from kyenote.dictation import DictationSession
from kyenote.sarvam.client import DictateResult
from kyenote.sarvam.errors import SarvamError
from tests.helpers import chat_body, client_with, multipart_fields


class FakeRecorder:
    def __init__(self, seconds=2.0, loud=True):
        n = int(16000 * seconds)
        arr = (np.sin(np.arange(n) / 10) * (8000 if loud else 10)).astype("<i2")
        self.pcm = arr.tobytes()
        self.level = 0.1
        self.error = ""
        self.sink = None

    def start(self):
        return True

    def attach(self, sink):
        self.sink = sink
        sink(self.pcm[:3200])

    def current_pcm(self):
        return self.pcm

    def stop(self):
        return self.pcm

    @property
    def seconds(self):
        return len(self.pcm) / 32000


def clip_handler(log, text="Hello Rohith.", degraded=None):
    def handler(request):
        log.append(request.url.path)
        if request.url.path == "/v2/dictate":
            log.append(multipart_fields(request))
            return httpx.Response(200, json={"text": text, "transcript": "hello rohit", "degraded": degraded,
                                             "usage": {"audio_duration_s": 2}})
        if request.url.path == "/v1/chat/completions":
            return httpx.Response(200, json=chat_body("Hello, Rohith."))
        return httpx.Response(404)
    return handler


def session(client, recorder, **kw):
    args = dict(language="auto", mode="codemix", style={"preset": "clean"}, vocabulary=[{"word": "Rohith"}],
                recorder=recorder)
    args.update(kw)
    return DictationSession(client, **args)


def test_clip_path_with_snippets_and_vocabulary():
    log = []
    s = session(client_with(clip_handler(log, text="Mail it to Whisper my email.")), FakeRecorder(),
                snippets=[{"trigger": "my email", "expansion": "r@x.com"}])
    assert s.begin()
    out = s.finish()
    assert out.route == "clip" and out.text == "Mail it to r@x.com"
    assert json.loads(log[1]["vocabulary"]) == [{"word": "Rohith"}]


def test_auth_error_is_reported():
    s = session(client_with(lambda r: httpx.Response(403, json={"error": {"code": "invalid_api_key_error"}})),
                FakeRecorder())
    s.begin()
    out = s.finish()
    assert out.error.kind == "auth"


def test_network_failure_mid_request_is_reported():
    def handler(request):
        raise httpx.ReadError("connection reset")
    s = session(client_with(handler), FakeRecorder())
    s.begin()
    out = s.finish()
    assert out.error.kind == "offline" and not out.text


def test_silence_trim_sends_audio_once_no_duplicate_first_word():
    """v3 bug: with silence skip on, the trimmed backlog was streamed and then the
    whole buffer replayed, so the first word came out twice. v4 sends one clip."""
    log = []
    rec = FakeRecorder(seconds=2.0)
    rec.pcm = b"\x00\x00" * 8000 + rec.pcm + b"\x00\x00" * 8000
    s = session(client_with(clip_handler(log)), rec, silence_skip=True)
    s.begin()
    out = s.finish()
    assert log.count("/v2/dictate") == 1
    assert out.text == "Hello Rohith"  # short fragment: no trailing full stop (fix round)


def test_long_take_uses_job():
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        if request.method == "POST":
            return httpx.Response(200, json={"job_id": "j"})
        if request.method == "GET":
            return httpx.Response(200, json={"job_state": "Completed", "result": {"text": "Long.", "transcript": "long",
                                                                                  "degraded": None, "usage": {}}})
        return httpx.Response(204)

    import kyenote.sarvam.client as client_mod

    original = client_mod.time.sleep
    client_mod.time.sleep = lambda s: None
    try:
        s = session(client_with(handler), FakeRecorder(seconds=31))
        s.begin()
        out = s.finish()
    finally:
        client_mod.time.sleep = original
    assert out.route == "job" and out.text == "Long"
    assert ("POST", "/v2/dictate/jobs") in calls


def test_degraded_uses_105b_cleanup():
    log = []
    s = session(client_with(clip_handler(log, text="hello rohit", degraded="llm_timeout")), FakeRecorder())
    s.begin()
    out = s.finish()
    assert out.degraded == "llm_timeout" and out.cleaned_by_llm and out.text == "Hello, Rohith"


def test_silence_is_empty_and_not_sent():
    log = []
    s = session(client_with(clip_handler(log)), FakeRecorder(loud=False))
    s.begin()
    out = s.finish()
    assert out.empty and log == []


def test_silent_take_is_not_sent():
    log = []
    rec = FakeRecorder(seconds=1.5, loud=False)
    rec.pcm = b"\x00\x00" * 16000  # one second of true silence
    s = session(client_with(clip_handler(log)), rec, silence_skip=True, snippets=[{"trigger": "x", "expansion": "y"}])
    s.begin()
    out = s.finish()
    assert out.silent and out.empty and not out.text
    assert log == []  # no /v2/dictate
