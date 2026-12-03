"""Plain httpx/websockets client for every Sarvam API Kyenote uses.

Formats follow docs.sarvam.ai (Nov 2026) and were checked against the live API
by scripts/live_check.py. The key is sent only in the `api-subscription-key`
header and is never logged.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import time
import wave
import zipfile
from dataclasses import dataclass, field
from typing import Callable

import httpx

from kyenote.sarvam.errors import SarvamError, from_status, offline, timeout

log = logging.getLogger("kyenote.sarvam")

BASE = "https://api.sarvam.ai"
LLM_MODEL = "sarvam-105b"
CLIP_MAX_SECONDS = 30.0
CLIP_MAX_BYTES = 10_000_000


@dataclass
class DictateResult:
    text: str
    transcript: str = ""
    degraded: str | None = None
    language_code: str | None = None
    model: str = ""
    audio_seconds: float = 0.0
    request_id: str = ""
    route: str = "clip"
    corrections: list = field(default_factory=list)


@dataclass
class ChatResult:
    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    finish_reason: str = ""


@dataclass
class VisionResult:
    text: str
    blocks: list = field(default_factory=list)  # [{"text", "bbox_norm": [x1,y1,x2,y2], "order"}]
    pages: int = 1


UsageHook = Callable[[str, float], None]


def pcm16_to_wav(pcm: bytes, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def wav_to_pcm16(data: bytes) -> tuple[bytes, int, int]:
    """Returns (pcm, sample_rate, channels) for a 16-bit WAV."""
    with wave.open(io.BytesIO(data), "rb") as w:
        if w.getsampwidth() != 2:
            raise SarvamError("protocol", "Unexpected audio format from Sarvam.")
        return w.readframes(w.getnframes()), w.getframerate(), w.getnchannels()


def _json(response: httpx.Response):
    try:
        return response.json()
    except ValueError:
        return None


class SarvamClient:
    def __init__(
        self,
        key: str | Callable[[], str | None],
        *,
        transport: httpx.BaseTransport | None = None,
        usage_hook: UsageHook | None = None,
        timeout_s: float = 60.0,
    ) -> None:
        self._key = key
        self.usage_hook = usage_hook
        self._http = httpx.Client(
            base_url=BASE,
            timeout=httpx.Timeout(timeout_s, connect=10.0),
            transport=transport,
            follow_redirects=False,  # a 307 from a trailing slash points at http:// (see Dictate docs)
        )

    # ------------------------------------------------------------ plumbing
    def key(self) -> str:
        key = self._key() if callable(self._key) else self._key
        if not key:
            raise SarvamError("auth", "Add your Sarvam key first (Settings → Account).", None, "no_key")
        return key

    def headers(self) -> dict:
        return {"api-subscription-key": self.key()}

    def _usage(self, kind: str, amount: float) -> None:
        if self.usage_hook and amount:
            try:
                self.usage_hook(kind, amount)
            except Exception:  # pragma: no cover - never let accounting break a call
                log.exception("usage hook failed")

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            response = self._http.request(method, path, headers=self.headers(), **kwargs)
        except httpx.TimeoutException as exc:
            raise timeout(type(exc).__name__) from exc
        except httpx.TransportError as exc:
            raise offline(type(exc).__name__) from exc
        if response.status_code >= 400:
            body = _json(response)
            err = from_status(response.status_code, body, response.text[:300])
            log.info("sarvam %s %s -> %s %s", method, path, response.status_code, err.code)
            raise err
        return response

    def close(self) -> None:
        self._http.close()

    # ------------------------------------------------------------ key test
    def test_key(self) -> float:
        """One tiny real call (transliterate 7 characters, ~₹0.01). Returns seconds taken."""
        started = time.perf_counter()
        result = self.transliterate("namaste", "en-IN", "hi-IN")
        if not result:
            raise SarvamError("protocol", "Sarvam answered, but the test result was empty.")
        return time.perf_counter() - started

    # ------------------------------------------------------------ dictate
    def _dictate_form(self, language: str, mode: str, style: dict | None, vocabulary: list | None,
                      context: dict | None, model: str | None) -> dict:
        data: dict[str, str] = {}
        if language:
            data["language_code"] = language
        if mode:
            data["mode"] = mode
        if style:
            data["style"] = json.dumps(style, ensure_ascii=False)
        if vocabulary:
            data["vocabulary"] = json.dumps(vocabulary, ensure_ascii=False)
        if context:
            data["context"] = json.dumps(context, ensure_ascii=False)
        if model:
            data["model"] = model
        return data

    @staticmethod
    def _dictate_result(body: dict, route: str) -> DictateResult:
        usage = body.get("usage") or {}
        try:
            seconds = float(usage.get("audio_duration_s") or 0.0)
        except (TypeError, ValueError):
            seconds = 0.0
        return DictateResult(
            text=str(body.get("text") or ""),
            transcript=str(body.get("transcript") or ""),
            degraded=body.get("degraded"),
            language_code=body.get("language_code"),
            model=str(body.get("model") or ""),
            audio_seconds=seconds,
            request_id=str(body.get("request_id") or ""),
            route=route,
            corrections=list(body.get("corrections") or []),
        )

    def dictate_clip(self, wav: bytes, *, language: str = "auto", mode: str = "codemix",
                     style: dict | None = None, vocabulary: list | None = None,
                     context: dict | None = None, model: str | None = None) -> DictateResult:
        if len(wav) > CLIP_MAX_BYTES:
            raise SarvamError("bad_request", "That recording is too large for a clip.")
        data = self._dictate_form(language, mode, style, vocabulary, context, model)
        try:
            response = self._request("POST", "/v2/dictate", data=data, files={"file": ("take.wav", wav, "audio/wav")})
        except SarvamError as err:
            if model and err.kind == "bad_request" and "model" in (err.detail or "").lower():
                log.info("dictate snapshot %s refused; using the dictate-v1 alias", model)
                data.pop("model", None)
                response = self._request("POST", "/v2/dictate", data=data, files={"file": ("take.wav", wav, "audio/wav")})
            else:
                raise
        body = _json(response)
        if not isinstance(body, dict):
            raise SarvamError("protocol", "Sarvam sent an answer Kyenote couldn't read.")
        result = self._dictate_result(body, "clip")
        if not result.degraded:
            self._usage("audio_seconds", result.audio_seconds)
        return result

    def dictate_job(self, wav: bytes, *, language: str = "auto", mode: str = "codemix",
                    style: dict | None = None, vocabulary: list | None = None,
                    context: dict | None = None, model: str | None = None,
                    poll_seconds: float = 5.0, max_wait: float = 600.0,
                    sleep: Callable[[float], None] = time.sleep) -> DictateResult:
        """Long takes (over 30 s): create a job, poll every 5 s (Sarvam's minimum), read it, delete it."""
        data = self._dictate_form(language, mode, style, vocabulary, context, model)
        response = self._request("POST", "/v2/dictate/jobs", data=data,
                                 files={"file": ("take.wav", wav, "audio/wav")},
                                 timeout=httpx.Timeout(180.0, connect=10.0))
        created = _json(response) or {}
        job_id = created.get("job_id")
        if not job_id:
            raise SarvamError("protocol", "Sarvam didn't return a job id.")
        waited = 0.0
        try:
            while True:
                sleep(poll_seconds)
                waited += poll_seconds
                job = _json(self._request("GET", f"/v2/dictate/jobs/{job_id}")) or {}
                state = job.get("job_state")
                if state == "Completed":
                    result = self._dictate_result(job.get("result") or {}, "job")
                    if not result.degraded:
                        self._usage("audio_seconds", result.audio_seconds)
                    return result
                if state == "Failed":
                    err = job.get("error") or {}
                    raise SarvamError("server", f"Sarvam couldn't finish that recording ({err.get('code', 'failed')}).",
                                      None, str(err.get("code") or ""), str(err.get("message") or ""))
                if waited >= max_wait:
                    raise timeout("job did not finish")
        finally:
            try:
                self._request("DELETE", f"/v2/dictate/jobs/{job_id}")
            except SarvamError:
                pass

    # ------------------------------------------------------------ chat (sarvam-105b)
    def chat(self, messages: list[dict], *, max_tokens: int = 1024, temperature: float = 0.2,
             response_format: dict | None = None, model: str = LLM_MODEL,
             timeout_s: float = 45.0, connect_s: float = 10.0) -> ChatResult:
        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "reasoning_effort": None,  # thinking off, so reasoning can't eat max_tokens
            "stream": False,
        }
        if response_format:
            payload["response_format"] = response_format
        response = self._request("POST", "/v1/chat/completions", json=payload,
                                 timeout=httpx.Timeout(timeout_s, connect=connect_s))
        body = _json(response) or {}
        choices = body.get("choices") or []
        if not choices:
            raise SarvamError("protocol", "Sarvam-105B returned no answer.")
        message = choices[0].get("message") or {}
        usage = body.get("usage") or {}
        result = ChatResult(
            content=str(message.get("content") or ""),
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            finish_reason=str(choices[0].get("finish_reason") or ""),
        )
        self._usage("llm_in", result.prompt_tokens)
        self._usage("llm_out", result.completion_tokens)
        return result

    # ------------------------------------------------------------ Bulbul
    def tts(self, text: str, *, language: str, speaker: str, model: str = "bulbul:v4-flash",
            pace: float = 1.0, sample_rate: int = 22050) -> tuple[bytes, int]:
        """Returns (16-bit mono PCM, sample rate). Text must be 1-2500 characters."""
        text = text.strip()
        if not text:
            return b"", sample_rate
        payload = {
            "text": text[:2500],
            "language_code": language,
            "speaker": speaker,
            "model": model,
            "pace": round(max(0.5, min(2.0, pace)), 2),
            "speech_sample_rate": sample_rate,
            "output_audio_codec": "wav",
        }
        response = self._request("POST", "/text-to-speech", json=payload)
        body = _json(response) or {}
        audios = body.get("audios") or []
        if not audios:
            raise SarvamError("protocol", "Bulbul returned no audio.")
        pcm = bytearray()
        rate = sample_rate
        for item in audios:
            chunk, rate, channels = wav_to_pcm16(base64.b64decode(item))
            if channels != 1:
                raise SarvamError("protocol", "Unexpected audio format from Sarvam.")
            pcm += chunk
        self._usage("tts_v4" if "v4" in model else "tts_v3", len(payload["text"]))
        return bytes(pcm), rate

    # ------------------------------------------------------------ text
    def transliterate(self, text: str, source: str, target: str) -> str:
        payload = {"input": text[:1000], "source_language_code": source, "target_language_code": target}
        body = _json(self._request("POST", "/transliterate", json=payload)) or {}
        self._usage("translit", len(payload["input"]))
        return str(body.get("transliterated_text") or "")

    def identify_language(self, text: str) -> tuple[str | None, str | None]:
        payload = {"input": text[:1000]}
        body = _json(self._request("POST", "/text-lid", json=payload)) or {}
        self._usage("lid", len(payload["input"]))
        return body.get("language_code"), body.get("script_code")

    # ------------------------------------------------------------ Vision (Document AI parse)
    def vision_parse(self, png: bytes, *, language: str = "en-IN", poll_seconds: float = 1.0,
                     max_wait: float = 60.0, sleep: Callable[[float], None] = time.sleep) -> VisionResult:
        response = self._request("POST", "/doc-ai/v1/job/parse",
                                 files={"file": ("area.png", png, "image/png")},
                                 data={"language": language, "output_format": "md"})
        job_id = (_json(response) or {}).get("job_id")
        if not job_id:
            raise SarvamError("protocol", "Sarvam Vision didn't return a job id.")
        waited = 0.0
        status = {}
        while True:
            sleep(poll_seconds)
            waited += poll_seconds
            status = _json(self._request("GET", f"/doc-ai/v1/job/{job_id}/status")) or {}
            state = status.get("status")
            if state in ("completed", "partially_completed"):
                break
            if state in ("failed", "rejected"):
                raise SarvamError("server", "Sarvam Vision couldn't read that area.", None, str(state))
            if waited >= max_wait:
                raise timeout("vision job did not finish")
        link = _json(self._request("GET", f"/doc-ai/v1/job/{job_id}/download-url")) or {}
        url = link.get("url")
        if not url:
            raise SarvamError("protocol", "Sarvam Vision didn't return a download link.")
        try:
            archive = httpx.get(url, timeout=30.0).content  # pre-signed URL: no key header
        except httpx.TransportError as exc:
            raise offline(type(exc).__name__) from exc
        pages = int(((status.get("usage") or {}).get("pages_processed")) or 1)
        self._usage("vision_pages", pages)
        return parse_vision_zip(archive)


def parse_vision_zip(archive: bytes) -> VisionResult:
    try:
        zf = zipfile.ZipFile(io.BytesIO(archive))
    except zipfile.BadZipFile as exc:
        raise SarvamError("protocol", "Sarvam Vision sent an unreadable result.") from exc
    text_parts = []
    blocks = []
    for name in sorted(zf.namelist()):
        if name.endswith(".md"):
            text_parts.append(zf.read(name).decode("utf-8", "replace"))
        elif ("/metadata/" in name or name.startswith("metadata/")) and name.endswith(".json"):
            try:
                page = json.loads(zf.read(name))
            except ValueError:
                continue
            for block in page.get("blocks") or []:
                if block.get("text"):
                    blocks.append({
                        "text": block["text"],
                        "bbox_norm": block.get("bbox_norm"),
                        "order": block.get("reading_order", len(blocks)),
                    })
    blocks.sort(key=lambda b: b["order"])
    text = "\n".join(t.strip() for t in text_parts if t.strip())
    if not text and blocks:
        text = "\n".join(b["text"] for b in blocks)
    return VisionResult(text=_strip_markdown(text), blocks=blocks, pages=1)


def _strip_markdown(text: str) -> str:
    import re

    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"(\*\*|__)(.*?)\1", r"\2", text)
    text = re.sub(r"^\s*[-*]\s+", "", text, flags=re.M)
    text = re.sub(r"\|", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()
