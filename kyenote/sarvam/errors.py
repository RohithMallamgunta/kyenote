"""Plain-language errors for every Sarvam call."""

from __future__ import annotations

TOPUP_URL = "https://indus.sarvam.ai/billing"
KEY_URL = "https://indus.sarvam.ai/key-management"


class SarvamError(Exception):
    """kind: auth | credit | rate | offline | bad_request | server | timeout | protocol"""

    def __init__(self, kind: str, message: str, status: int | None = None, code: str = "", detail: str = "") -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.status = status
        self.code = code
        self.detail = detail

    @property
    def retryable(self) -> bool:
        return self.kind in ("server", "timeout", "offline", "protocol")

    def __str__(self) -> str:
        return self.message


MESSAGES = {
    "auth": "That key wasn't accepted. Check it on the Sarvam dashboard.",
    "credit": "Your Sarvam credit has run out. Top up at indus.sarvam.ai/billing.",
    "rate": "Sarvam is limiting requests on this key. Wait a few seconds and try again.",
    "offline": "Can't reach Sarvam, check your internet.",
    "timeout": "Sarvam took too long to answer. Try again.",
    "server": "Sarvam had a problem on its side. Try again in a moment.",
    "bad_request": "Sarvam couldn't use that request.",
    "protocol": "Sarvam sent an answer Kyenote couldn't read.",
}


def from_status(status: int, body: object = None, text: str = "") -> SarvamError:
    code = ""
    message = ""
    if isinstance(body, dict):
        err = body.get("error") if isinstance(body.get("error"), dict) else body
        if isinstance(err, dict):
            code = str(err.get("code") or err.get("type") or "")
            message = str(err.get("message") or err.get("detail") or "")
    detail = (message or text or "")[:300]
    if status in (401, 403) or code in ("invalid_api_key_error", "authentication_error"):
        return SarvamError("auth", MESSAGES["auth"], status, code, detail)
    if status == 402 or code == "insufficient_quota_error" or "credit" in message.lower() and status == 429:
        return SarvamError("credit", MESSAGES["credit"], status, code, detail)
    if status == 429:
        return SarvamError("rate", MESSAGES["rate"], status, code, detail)
    if status in (408, 504):
        return SarvamError("timeout", MESSAGES["timeout"], status, code, detail)
    if status >= 500:
        return SarvamError("server", MESSAGES["server"], status, code, detail)
    text_msg = MESSAGES["bad_request"]
    if detail:
        text_msg = f"{text_msg} ({detail[:160]})"
    return SarvamError("bad_request", text_msg, status, code, detail)


def offline(detail: str = "") -> SarvamError:
    return SarvamError("offline", MESSAGES["offline"], None, "network", detail[:200])


def timeout(detail: str = "") -> SarvamError:
    return SarvamError("timeout", MESSAGES["timeout"], None, "timeout", detail[:200])
