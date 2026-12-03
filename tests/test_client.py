import io
import json
import zipfile

import httpx
import pytest

from kyenote.sarvam.client import pcm16_to_wav, wav_to_pcm16
from kyenote.sarvam.errors import SarvamError
from tests.helpers import chat_body, client_with, multipart_fields, tts_body, wav_bytes


def test_key_header_and_test_key_uses_transliterate():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["key"] = request.headers.get("api-subscription-key")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"transliterated_text": "नमस्ते"})

    client = client_with(handler)
    assert client.test_key() >= 0
    assert seen["path"] == "/transliterate"
    assert seen["key"] == "sk_test_key"
    assert seen["body"]["input"] == "namaste"


@pytest.mark.parametrize("status,body,kind", [
    (403, {"error": {"code": "invalid_api_key_error", "message": "bad"}}, "auth"),
    (401, {}, "auth"),
    (402, {"error": {"code": "insufficient_quota_error", "message": "no credit"}}, "credit"),
    (429, {"error": {"code": "rate_limit_exceeded_error"}}, "rate"),
    (500, {}, "server"),
    (400, {"error": {"code": "invalid_request_error", "message": "x"}}, "bad_request"),
])
def test_error_mapping(status, body, kind):
    client = client_with(lambda r: httpx.Response(status, json=body))
    with pytest.raises(SarvamError) as info:
        client.transliterate("a", "en-IN", "hi-IN")
    assert info.value.kind == kind
    assert info.value.message


def test_offline_error():
    def handler(request):
        raise httpx.ConnectError("no route")

    with pytest.raises(SarvamError) as info:
        client_with(handler).test_key()
    assert info.value.kind == "offline"
    assert "internet" in info.value.message


def test_dictate_clip_form_parts_and_no_trailing_slash():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["fields"] = multipart_fields(request)
        return httpx.Response(200, json={"request_id": "x", "model": "dictate-v1-2026-11-11", "transcript": "rohit here",
                                         "text": "Rohith here.", "language_code": "en-IN", "corrections": [],
                                         "degraded": None, "usage": {"audio_duration_s": 1.5}})

    usage = []
    client = client_with(handler, usage=lambda k, a: usage.append((k, a)))
    result = client.dictate_clip(wav_bytes(), language="auto", mode="codemix", style={"preset": "clean"},
                                 vocabulary=[{"word": "Rohith", "sounds_like": ["Rohit"]}], model="dictate-v1-2026-11-11")
    assert seen["path"] == "/v2/dictate"
    f = seen["fields"]
    assert f["language_code"] == b"auto" and f["mode"] == b"codemix"
    assert json.loads(f["vocabulary"])[0]["word"] == "Rohith"
    assert json.loads(f["style"]) == {"preset": "clean"}
    assert "context" not in f  # never send an empty part
    assert all(v != b"" for k, v in f.items() if k != "file")
    assert result.text == "Rohith here." and result.audio_seconds == 1.5
    assert ("audio_seconds", 1.5) in usage


def test_dictate_clip_falls_back_to_alias_when_snapshot_refused():
    calls = []

    def handler(request):
        fields = multipart_fields(request)
        calls.append(fields.get("model"))
        if fields.get("model"):
            return httpx.Response(400, json={"error": {"code": "invalid_request_error", "message": "unknown model"}})
        return httpx.Response(200, json={"text": "ok", "transcript": "ok", "degraded": None, "usage": {}})

    result = client_with(handler).dictate_clip(wav_bytes(), model="dictate-v1-2099-01-01")
    assert calls == [b"dictate-v1-2099-01-01", None]
    assert result.text == "ok"


def test_degraded_clip_is_not_counted():
    usage = []
    client = client_with(lambda r: httpx.Response(200, json={"text": "raw", "transcript": "raw", "degraded": "llm_timeout",
                                                             "usage": {"audio_duration_s": 3}}),
                         usage=lambda k, a: usage.append(k))
    result = client.dictate_clip(wav_bytes())
    assert result.degraded == "llm_timeout"
    assert "audio_seconds" not in usage


def test_dictate_job_polls_and_deletes():
    log = []

    def handler(request):
        log.append((request.method, request.url.path))
        if request.method == "POST":
            return httpx.Response(200, json={"job_id": "j1", "job_state": "Accepted"})
        if request.method == "GET":
            n = sum(1 for m, _ in log if m == "GET")
            if n < 2:
                return httpx.Response(200, json={"job_id": "j1", "job_state": "Running"})
            return httpx.Response(200, json={"job_id": "j1", "job_state": "Completed",
                                             "result": {"text": "long take", "transcript": "long take", "degraded": None,
                                                        "usage": {"audio_duration_s": 45}}})
        return httpx.Response(204)

    sleeps = []
    result = client_with(handler).dictate_job(wav_bytes(), sleep=sleeps.append)
    assert result.text == "long take" and result.route == "job"
    assert sleeps == [5.0, 5.0]
    assert log[-1] == ("DELETE", "/v2/dictate/jobs/j1")


def test_chat_sends_thinking_off_and_counts_tokens():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return httpx.Response(200, json=chat_body("hello", 11, 7))

    usage = {}
    client = client_with(handler, usage=lambda k, a: usage.__setitem__(k, a))
    result = client.chat([{"role": "user", "content": "hi"}], response_format={"type": "json_object"})
    assert seen["model"] == "sarvam-105b"
    assert "reasoning_effort" in seen and seen["reasoning_effort"] is None
    assert seen["response_format"] == {"type": "json_object"}
    assert result.content == "hello"
    assert usage == {"llm_in": 11, "llm_out": 7}


def test_tts_decodes_wav():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return httpx.Response(200, json=tts_body(0.1))

    pcm, rate = client_with(handler).tts("Hello there", language="en-IN", speaker="simran_en_conversation")
    assert rate == 22050 and len(pcm) == int(0.1 * 22050) * 2
    assert seen["model"] == "bulbul:v4-flash" and seen["output_audio_codec"] == "wav"


def test_wav_round_trip():
    pcm = b"\x01\x00\x02\x00" * 100
    back, rate, channels = wav_to_pcm16(pcm16_to_wav(pcm, 16000))
    assert back == pcm and rate == 16000 and channels == 1


def test_identify_language():
    client = client_with(lambda r: httpx.Response(200, json={"language_code": "ta-IN", "script_code": "Latn"}))
    assert client.identify_language("naalaikku meeting") == ("ta-IN", "Latn")


def _vision_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("area.md", "# Title\n\nHello **world**")
        z.writestr("metadata/page_001.json", json.dumps({"blocks": [
            {"text": "Second", "bbox_norm": [0, 0.5, 1, 1], "reading_order": 2},
            {"text": "First", "bbox_norm": [0, 0, 1, 0.5], "reading_order": 1},
        ]}))
    return buf.getvalue()


def test_vision_parse(monkeypatch):
    archive = _vision_zip()

    def handler(request):
        path = request.url.path
        if path.endswith("/parse"):
            return httpx.Response(201, json={"job_id": "v1"})
        if path.endswith("/status"):
            return httpx.Response(200, json={"status": "completed", "usage": {"pages_processed": 1}})
        if path.endswith("/download-url"):
            return httpx.Response(200, json={"url": "https://files.example/out.zip"})
        return httpx.Response(404)

    monkeypatch.setattr(httpx, "get", lambda url, timeout=None: httpx.Response(200, content=archive))
    result = client_with(handler).vision_parse(b"png", sleep=lambda s: None)
    assert [b["text"] for b in result.blocks] == ["First", "Second"]
    assert "Hello world" in result.text


def test_timeout_mid_request():
    def handler(request):
        raise httpx.ReadTimeout("slow")

    with pytest.raises(SarvamError) as info:
        client_with(handler).test_key()
    assert info.value.kind == "timeout"
    assert "too long" in info.value.message.lower() or "try again" in info.value.message.lower()


def test_disconnect_mid_request():
    def handler(request):
        raise httpx.ReadError("connection reset")

    with pytest.raises(SarvamError) as info:
        client_with(handler).test_key()
    assert info.value.kind == "offline"
    assert "internet" in info.value.message
