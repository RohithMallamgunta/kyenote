"""In-app feedback: a prefilled Google Form (default), with a mailto fallback. Never keys.

The live form is FEEDBACK_FORM_URL. The app prefills three answers through the form's
entry IDs (topic, area, version + OS); the user writes the message in the form itself.
If the browser can't be opened, the app falls back to a prefilled mailto (compose()).
settings.feedback_url or KYENOTE_FEEDBACK_URL still override the target.

Older notes:

The default is a mailto: link with a filled subject and body. A Google Form
URL also works if you set settings.feedback_url (or KYENOTE_FEEDBACK_URL).
A prefilled email is usually better than a bare form: the user can attach
files, edit the text, and you receive it in a mailbox you already read.
Document the placeholder in the README so it can be pointed at a real inbox.
"""

from __future__ import annotations

import os
import platform
import re
from pathlib import Path
from urllib.parse import quote, urlencode

from kyenote import __version__
from kyenote.paths import log_path

DEFAULT_MAILTO = "mailto:jpr7547@gmail.com"
CATEGORIES = {
    "broken": "Something's broken",
    "feature": "Suggest a feature",
    "other": "Something else",
}

# The live Google Form (responses go to the owner's form inbox).
FEEDBACK_FORM_URL = (
    "https://docs.google.com/forms/d/e/1FAIpQLSduQ9LNk3r2i0H4t2zi6JBiwRc_Z_ns8e3yr0zLRXfRJOFIrQ/viewform"
)
ENTRY_CATEGORY = "entry.544138593"   # Q1: exactly one of CATEGORIES' labels
ENTRY_AREA = "entry.1874120644"      # Q2: one of AREAS
ENTRY_INFO = "entry.469444386"       # Q3: version + OS only (scrubbed)
AREAS = (
    "Dictation",
    "Voice Edit",
    "Smart Dictate",
    "Read Aloud",
    "Mouse Orb",
    "Transformers (Snippets & Magic Words)",
    "Dictionary",
    "Offline models",
    "Setup or Install",
    "Settings",
    "Other",
)

_KEY_RE = re.compile(r"(sk_[A-Za-z0-9_-]{8,}|api[_-]?key\s*[:=]\s*\S+)", re.I)


def _scrub(text: str) -> str:
    return _KEY_RE.sub("[redacted]", text or "")


def diagnostics(settings=None) -> str:
    lines = [
        f"Kyenote {__version__}",
        f"OS: {platform.system()} {platform.release()} ({platform.machine()})",
        f"Python: {platform.python_version()}",
    ]
    if settings is not None:
        lines.append(f"Theme: {getattr(settings, 'theme', '')}")
        lines.append(f"Language: {getattr(settings, 'language', '')}")
        lines.append(f"Silence skip: {getattr(settings, 'silence_skip', '')}")
    path = log_path()
    if path.is_file():
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")
            tail = "\n".join(raw.splitlines()[-80:])
            lines.append("Recent log (keys stripped):")
            lines.append(_scrub(tail))
        except OSError:
            pass
    return "\n".join(lines)


def target_url(settings=None) -> str:
    url = ""
    if settings is not None:
        url = str(getattr(settings, "feedback_url", "") or "").strip()
    if not url:
        url = (os.environ.get("KYENOTE_FEEDBACK_URL") or "").strip()
    return url or DEFAULT_MAILTO


def compose(category: str, message: str, *, attach_diagnostics: bool = False, settings=None) -> str:
    """Return a URL the app can open (mailto: or https form)."""
    label = CATEGORIES.get(category, category or "Feedback")
    body = (message or "").strip() or "(no message)"
    if attach_diagnostics:
        body = body + "\n\n--- diagnostics ---\n" + diagnostics(settings)
    body = _scrub(body)
    target = target_url(settings)
    if target.startswith("mailto:"):
        # Keep any address already in the URL; replace subject/body.
        address = target.split("?", 1)[0]
        query = urlencode({"subject": f"Kyenote feedback: {label}", "body": body}, quote_via=quote)
        return f"{address}?{query}"
    # Google Form or other https endpoint: append entry placeholders if the
    # URL has no query, otherwise just open it. Rohith can set a prefilled form.
    sep = "&" if "?" in target else "?"
    try:
        return target + sep + urlencode({"usp": "pp_url", "kyenote_category": label, "kyenote_message": body[:1500]})
    except Exception:
        return target


def system_info() -> str:
    """Version and OS only: never keys, transcripts or logs."""
    return _scrub(
        f"Kyenote {__version__}; {platform.system()} {platform.release()} ({platform.machine()}); "
        f"Python {platform.python_version()}"
    )[:300]


def form_url(category: str, area: str = "Other", *, include_info: bool = True, settings=None) -> str:
    """The prefilled feedback form. Unknown categories map to "Something else", unknown areas
    to "Other". A custom settings.feedback_url / KYENOTE_FEEDBACK_URL that is a mailto wins."""
    custom = ""
    if settings is not None:
        custom = str(getattr(settings, "feedback_url", "") or "").strip()
    custom = custom or (os.environ.get("KYENOTE_FEEDBACK_URL") or "").strip()
    base = custom or FEEDBACK_FORM_URL
    if base.startswith("mailto:"):
        return compose(category, f"Area: {area}", attach_diagnostics=False, settings=settings)
    label = CATEGORIES.get(category) or (category if category in CATEGORIES.values() else CATEGORIES["other"])
    area = area if area in AREAS else "Other"
    params = [("usp", "pp_url"), (ENTRY_CATEGORY, label), (ENTRY_AREA, area)]
    if include_info:
        params.append((ENTRY_INFO, system_info()))
    base = base.split("?", 1)[0]
    return base + "?" + urlencode(params, quote_via=quote)


def mailto_fallback(category: str, area: str = "Other", *, include_info: bool = True) -> str:
    """Used only if the form can't be opened. Address is DEFAULT_MAILTO."""
    label = CATEGORIES.get(category, CATEGORIES["other"])
    body = f"Area: {area}\n\n(write your feedback here)"
    if include_info:
        body += "\n\n--- " + system_info()
    query = urlencode({"subject": f"Kyenote feedback: {label}", "body": body}, quote_via=quote)
    return f"{DEFAULT_MAILTO}?{query}"


# --------------------------------------------------------------------------- Rate Kyenote
# The sidebar's "Rate Kyenote" form (a 0-5 slider in 0.5 steps and an optional comment).
# Delivery: Rohith's Google Form, prefilled, the same way as Report something wrong.
# The email (RATING_EMAIL) is only the fallback when the browser can't be opened.
RATING_EMAIL = "jpr7547@gmail.com"
RATING_FORM_URL = (
    "https://docs.google.com/forms/d/e/1FAIpQLSfy9fTZ1_6a--RNVXWhjSGpKekKtoTs308xgTDKavOpj_zUbg/viewform"
)
RATING_ENTRY_SCORE = "entry.1133297301"     # 0-10 linear scale; send int(round(rating*2))
RATING_ENTRY_COMMENT = "entry.1318129008"   # "What do you like or dislike?"; omit if empty
RATING_ENTRY_INFO = ""                      # do not prefill the form's email field (entry.127359470)
# Optional: a Forms "Get pre-filled link" can still fill in any blank IDs above.
# The explicit RATING_FORM_URL / RATING_ENTRY_* win if set.
RATING_PREFILL_LINK = ""
RATING_STEPS = 10             # the slider: 0..10 half-stars = 0..5 in 0.5 steps
COMMENT_MAX = 1500            # first trim on the comment; the URL is then kept under RATING_URL_MAX
RATING_URL_MAX = 2000


def clamp_rating(value) -> float:
    """0..5, rounded to the nearest 0.5."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = 0.0
    return max(0.0, min(5.0, round(value * 2) / 2))


def rating_form_score(value) -> int:
    """Map the 0-5 (0.5-step) slider to the form's 0-10 linear scale: 0 -> 0, 3.5 -> 7, 5 -> 10."""
    return int(round(clamp_rating(value) * 2))


def rating_label(value) -> str:
    """4.0 -> "4", 4.5 -> "4.5"."""
    value = clamp_rating(value)
    return f"{value:g}"


def rating_stars(value) -> str:
    """Five stars for the rating: full ★, a half as ½, empty ☆ (e.g. 4.5 -> "★★★★½")."""
    value = clamp_rating(value)
    full = int(value)
    half = value - full >= 0.5
    return "★" * full + ("½" if half else "") + "☆" * (5 - full - (1 if half else 0))


def rating_mailto(value, comment: str = "", *, include_info: bool = True) -> str:
    """mailto:RATING_EMAIL with subject "Kyenote rating: X/5" and the rating + comment."""
    label = rating_label(value)
    comment = _scrub((comment or "").strip())[:COMMENT_MAX]
    body = f"Rating: {label}/5 {rating_stars(value)}\n\nWhat I like or dislike:\n{comment or '(nothing written)'}"
    if include_info:
        body += "\n\n--- " + system_info()
    query = urlencode({"subject": f"Kyenote rating: {label}/5", "body": body}, quote_via=quote)
    return f"mailto:{RATING_EMAIL}?{query}"


def rating_form_config() -> tuple[str, str, str, str]:
    """(form URL, score entry, comment entry, info entry). Empty URL or score = use email."""
    url = RATING_FORM_URL.strip()
    score, comment, info = RATING_ENTRY_SCORE.strip(), RATING_ENTRY_COMMENT.strip(), RATING_ENTRY_INFO.strip()
    link = RATING_PREFILL_LINK.strip()
    if link and link.lower().startswith("https://"):
        from urllib.parse import parse_qsl
        base, _, query = link.partition("?")
        entries = []
        for key, _value in parse_qsl(query, keep_blank_values=True):
            if key.startswith("entry.") and key not in entries:
                entries.append(key)
        url = url or base
        entries += ["", "", ""]
        score = score or entries[0]
        comment = comment or entries[1]
        info = info or entries[2]
    if not url.lower().startswith("https://"):
        return "", "", "", ""
    return url, score, comment, info


def rating_form_ready() -> bool:
    url, score, _comment, _info = rating_form_config()
    return bool(url and score)


def rating_url(value, comment: str = "", *, include_info: bool = True) -> str:
    """Where "Send rating" goes: the prefilled Google Form when RATING_FORM_URL and its entry
    IDs are set, otherwise the prefilled email (rating_mailto). The rating is sent as
    int(round(rating*2)) on the form's 0-10 scale. The comment is included only when
    non-empty, URL-encoded, and trimmed so the URL stays under RATING_URL_MAX."""
    if not rating_form_ready():
        return rating_mailto(value, comment, include_info=include_info)
    form, entry_score, entry_comment, entry_info = rating_form_config()
    base = form.split("?", 1)[0]
    score = str(rating_form_score(value))
    comment = _scrub((comment or "").strip())[:COMMENT_MAX]
    info = system_info() if (entry_info and include_info) else ""

    def build(text: str) -> str:
        params = [("usp", "pp_url"), (entry_score, score)]
        if entry_comment and text:
            params.append((entry_comment, text))
        if entry_info and info:
            params.append((entry_info, info))
        return base + "?" + urlencode(params, quote_via=quote)

    url = build(comment)
    while comment and len(url) > RATING_URL_MAX:
        overflow = len(url) - RATING_URL_MAX
        comment = comment[: max(0, len(comment) - max(1, overflow))]
        url = build(comment)
    return url


# --------------------------------------------------------------------------- mail helpers
GMAIL_COMPOSE = "https://mail.google.com/mail/"


def gmail_compose_url(to: str, subject: str, body: str) -> str:
    """Gmail's web compose window, prefilled. Works when no mail app is installed."""
    to = (to or "").strip()
    query = urlencode({"view": "cm", "fs": "1", "to": to, "su": subject or "", "body": body or ""},
                      quote_via=quote)
    return f"{GMAIL_COMPOSE}?{query}"


def mailto_address(url: str = "") -> str:
    """The email address inside a mailto: URL (or a bare address)."""
    text = (url or DEFAULT_MAILTO).strip()
    if text.lower().startswith("mailto:"):
        text = text[7:]
    return text.split("?", 1)[0].strip()


def parse_mailto(url: str) -> tuple[str, str, str]:
    """(address, subject, body) from a mailto: URL."""
    from urllib.parse import parse_qs, unquote, urlparse
    url = (url or "").strip()
    if not url.lower().startswith("mailto:"):
        return mailto_address(url), "", ""
    # urlparse("mailto:a@b.com?subject=X") works
    parsed = urlparse(url)
    address = unquote(parsed.path or "")
    q = {k.lower(): (v[0] if v else "") for k, v in parse_qs(parsed.query, keep_blank_values=True).items()}
    return address, q.get("subject", ""), q.get("body", "")
