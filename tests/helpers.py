import base64
import io
import json
import wave

import httpx

from kyenote.sarvam.client import SarvamClient


def wav_bytes(seconds: float = 0.5, rate: int = 22050, value: int = 1000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = int(seconds * rate)
        w.writeframes((value.to_bytes(2, "little", signed=True)) * frames)
    return buf.getvalue()


def tts_body(seconds: float = 0.2) -> dict:
    return {"request_id": "r", "audios": [base64.b64encode(wav_bytes(seconds)).decode()]}


def client_with(handler, usage=None) -> SarvamClient:
    return SarvamClient("sk_test_key", transport=httpx.MockTransport(handler), usage_hook=usage)


def multipart_fields(request: httpx.Request) -> dict:
    """Very small multipart parser for the form parts Kyenote sends."""
    ctype = request.headers["content-type"]
    boundary = ctype.split("boundary=")[1].encode()
    body = request.read()
    fields = {}
    for part in body.split(b"--" + boundary):
        if b"Content-Disposition" not in part:
            continue
        head, _, value = part.partition(b"\r\n\r\n")
        name = head.split(b'name="')[1].split(b'"')[0].decode()
        fields[name] = value.rstrip(b"\r\n")
    return fields


def chat_body(content: str, prompt: int = 50, completion: int = 20) -> dict:
    return {"choices": [{"message": {"content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": prompt, "completion_tokens": completion}}


def jdump(x) -> str:
    return json.dumps(x)
