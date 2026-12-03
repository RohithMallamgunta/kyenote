import json
import threading

import httpx

from kyenote.readaloud import (
    PreparedText,
    ReadJob,
    VoiceChoice,
    clean_for_speech,
    detect_language,
    looks_english,
    prepare_blocks,
    prepare_text,
    split_chunks,
)
from tests.helpers import client_with, tts_body


def test_chunks_are_sentence_aligned_and_first_is_short():
    text = " ".join(f"This is sentence number {i}." for i in range(60))
    chunks = split_chunks(text)
    assert len(chunks[0].text) <= 220
    assert all(len(c.text) <= 480 for c in chunks[1:])
    assert " ".join(c.text for c in chunks) == text
    assert all(c.text.endswith(".") for c in chunks)


def test_hard_limit_split():
    chunks = split_chunks("word " * 1000)
    assert all(len(c.text) <= 2400 for c in chunks)


def test_clean_for_speech():
    assert clean_for_speech("**Bold** see https://x.com") == "Bold see link"


def test_looks_english():
    assert looks_english("Please send me the report by tomorrow, thanks")
    assert not looks_english("naalaikku meeting irukku call pannunga")


def test_native_script_needs_no_api():
    assert detect_language("नमस्ते, आप कैसे हैं?", None) == ("hi-IN", "Deva")
    assert detect_language("வணக்கம் எப்படி இருக்கீங்க", None) == ("ta-IN", "Taml")


def lid_translit_handler(lid="ta-IN", translit="நாளைக்கு மீட்டிங் இருக்கு"):
    def handler(request):
        if request.url.path == "/text-lid":
            return httpx.Response(200, json={"language_code": lid, "script_code": "Latn"})
        if request.url.path == "/transliterate":
            body = json.loads(request.content)
            assert body["source_language_code"] == "en-IN" and body["target_language_code"] == lid
            return httpx.Response(200, json={"transliterated_text": translit})
        return httpx.Response(404)
    return handler


def test_tanglish_is_transliterated():
    prepared = prepare_text("naalaikku meeting irukku", client_with(lid_translit_handler()))
    assert prepared.language == "ta-IN" and prepared.transliterated
    assert prepared.text == "நாளைக்கு மீட்டிங் இருக்கு"


def test_unsupported_language_flagged():
    prepared = prepare_text("یہ ایک جملہ ہے", None)
    assert prepared.unsupported == "Urdu"


def test_prepare_blocks_tags_chunks():
    prepared, chunks = prepare_blocks(["First block here is in English and it is fine.", "Second block of the area."], None)
    assert prepared.language == "en-IN"
    assert [c.block for c in chunks] == [0, 1]


def test_read_job_falls_back_to_v3():
    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append(body["model"])
        if body["model"] == "bulbul:v4-flash":
            return httpx.Response(500, json={})
        return httpx.Response(200, json=tts_body(0.05))

    got, done = [], threading.Event()
    job = ReadJob(client_with(handler), PreparedText("One. Two.", "en-IN", "One. Two."),
                  VoiceChoice("bulbul:v4-flash", "simran_en_conversation", "simran"),
                  on_chunk=lambda c, pcm, rate: (got.append(c.text), job.chunk_played()),
                  on_error=lambda e: done.set(), on_done=done.set)
    job.start()
    assert done.wait(5)
    assert got == ["One. Two."]
    assert calls == ["bulbul:v4-flash", "bulbul:v3"]
    assert job.model_used == "bulbul:v3"


def test_read_job_auth_error_does_not_fall_back():
    errors, done = [], threading.Event()
    job = ReadJob(client_with(lambda r: httpx.Response(403, json={})), PreparedText("Hi.", "en-IN", "Hi."),
                  VoiceChoice("bulbul:v4-flash", "a", "b"), on_chunk=lambda *a: None,
                  on_error=lambda e: (errors.append(e.kind), done.set()), on_done=done.set)
    job.start()
    assert done.wait(5)
    assert errors == ["auth"]
