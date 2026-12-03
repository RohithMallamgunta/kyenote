"""Dictionary words and spelling corrections that take effect in dictation.

Two kinds share one list:
  - word: a term Kyenote should spell exactly (names, jargon)
  - spelling: a misspelling → correct spelling pair (btw → by the way)

After Dictate returns, we apply spelling pairs and nudge close misses of known
words. The API vocabulary is also sent so Dictate can hear them on the way in.
"""

from __future__ import annotations

import re
import time
import uuid
from difflib import SequenceMatcher

# Sarvam Dictate vocabulary limits (docs.sarvam.ai, 2026):
# up to 1,000 entries; word and each sounds_like form ≤ 64 characters;
# at most 5 sounds_like per entry; each form may belong to only one word.
VOCAB_MAX_ENTRIES = 1000
VOCAB_MAX_WORD_LEN = 64
VOCAB_MAX_SOUNDS = 5
SOUNDS_LIKE_LIMIT_MESSAGE = (
    "Each word can have up to 5 “sounds like” spellings (Sarvam's limit). "
    "Please keep the five that matter most."
)


def clean_sounds_like(sounds, *, word: str = "", used: set[str] | None = None,
                      limit: int = VOCAB_MAX_SOUNDS) -> list[str]:
    """Dedupe case-insensitively, drop empties and the word itself, cap length, keep the first `limit`.

    If `used` is given, skip forms already claimed by another entry (and record the ones kept).
    """
    kept: list[str] = []
    seen: set[str] = set()
    word_key = (word or "").strip().casefold()
    for raw in sounds or []:
        item = str(raw).strip()[:VOCAB_MAX_WORD_LEN]
        if not item:
            continue
        key = item.casefold()
        if key == word_key or key in seen or (used is not None and key in used):
            continue
        seen.add(key)
        kept.append(item)
        if len(kept) >= limit:
            break
    if used is not None:
        used.update(item.casefold() for item in kept)
    return kept


def sounds_like_too_many(sounds, *, word: str = "") -> bool:
    """True when the list has more than five distinct forms (after the usual clean-up)."""
    return len(clean_sounds_like(sounds, word=word, limit=VOCAB_MAX_SOUNDS + 1)) > VOCAB_MAX_SOUNDS


def new_entry(kind: str, word: str = "", misspelling: str = "", correction: str = "",
              sounds_like: list[str] | None = None) -> dict:
    word = (word or correction or "").strip()
    miss = (misspelling or "").strip()
    corr = (correction or word).strip()
    if kind == "spelling":
        word = corr
        sounds = [s for s in ([miss] + list(sounds_like or [])) if s and s.casefold() != corr.casefold()]
    else:
        sounds = [s for s in (sounds_like or []) if s.strip()]
        miss, corr = "", word
    sounds = clean_sounds_like(sounds, word=word)
    return {
        "id": uuid.uuid4().hex,
        "kind": "spelling" if kind == "spelling" else "word",
        "word": word,
        "misspelling": miss,
        "correction": corr if kind == "spelling" else "",
        "sounds_like": sounds,
        "starred": False,
        "created": time.time(),
    }


def migrate_entry(value) -> dict | None:
    if isinstance(value, str):
        value = {"word": value}
    if not isinstance(value, dict):
        return None
    word = str(value.get("word") or value.get("correction") or "").strip()
    miss = str(value.get("misspelling") or value.get("from") or "").strip()
    corr = str(value.get("correction") or value.get("to") or word).strip()
    kind = value.get("kind") or ("spelling" if miss and corr and miss.casefold() != corr.casefold() else "word")
    if not word and not corr:
        return None
    sounds = value.get("sounds_like") or []
    if isinstance(sounds, str):
        sounds = [s for s in sounds.split(",")]
    sounds = [str(s).strip() for s in sounds if str(s).strip()]
    if miss and miss.casefold() not in {s.casefold() for s in sounds} and miss.casefold() != (corr or word).casefold():
        sounds = [miss] + sounds
    sounds = clean_sounds_like(sounds, word=(corr if kind == "spelling" else word) or word)
    entry = {
        "id": str(value.get("id") or uuid.uuid4().hex),
        "kind": "spelling" if kind == "spelling" else "word",
        "word": (corr if kind == "spelling" else word) or word,
        "misspelling": miss,
        "correction": corr if kind == "spelling" else "",
        "sounds_like": sounds,
        "starred": bool(value.get("starred")),
        "created": float(value.get("created") or time.time()),
    }
    if value.get("auto"):
        entry["auto"] = True
    return entry


def display_label(entry: dict) -> str:
    if entry.get("kind") == "spelling":
        src = entry.get("misspelling") or (entry.get("sounds_like") or [""])[0]
        return f"{src} → {entry.get('correction') or entry.get('word')}"
    return entry.get("word") or ""


def vocabulary(entries: list[dict], limit: int = VOCAB_MAX_ENTRIES) -> list[dict]:
    """Shape expected by Dictate's vocabulary part, within Sarvam's limits."""
    out = []
    used_sounds: set[str] = set()
    seen = set()
    limit = min(limit, VOCAB_MAX_ENTRIES)
    for entry in entries or []:
        word = str(entry.get("word") or entry.get("correction") or "").strip()[:VOCAB_MAX_WORD_LEN]
        if not word or word.casefold() in seen or "\n" in word:
            continue
        seen.add(word.casefold())
        item = {"word": word}
        sounds = []
        if entry.get("misspelling"):
            sounds.append(entry["misspelling"])
        sounds.extend(entry.get("sounds_like") or [])
        kept = clean_sounds_like(sounds, word=word, used=used_sounds)
        if kept:
            item["sounds_like"] = kept
        out.append(item)
        if len(out) >= limit:
            break
    return out


def dictionary_words(entries: list[dict]) -> list[str]:
    return [e["word"] for e in entries or [] if e.get("word")]


def apply_corrections(text: str, entries: list[dict]) -> tuple[str, int]:
    """Post-process a transcript: apply spelling pairs, then close matches of known words.

    Returns (text, number of replacements). Whole-word, case-insensitive; the
    replacement keeps the dictionary's canonical spelling.
    """
    if not text or not entries:
        return text, 0
    # Longest misspellings first so "btw" does not steal from a longer pair.
    pairs: list[tuple[str, str]] = []
    canon: list[str] = []
    for e in entries:
        word = (e.get("word") or e.get("correction") or "").strip()
        if not word or "\n" in word or "\r" in word:
            continue
        canon.append(word)
        miss = (e.get("misspelling") or "").strip()
        if miss and miss.casefold() != word.casefold():
            pairs.append((miss, word))
        for s in e.get("sounds_like") or []:
            s = str(s).strip()
            if s and s.casefold() != word.casefold():
                pairs.append((s, word))
    if not pairs and not canon:
        return text, 0
    pairs.sort(key=lambda p: len(p[0]), reverse=True)
    count = 0
    result = text
    for src, dst in pairs:
        pattern = re.compile(rf"(?<!\w){re.escape(src)}(?!\w)", re.IGNORECASE)

        def repl(match, _dst=dst):
            nonlocal count
            count += 1
            return _dst

        result = pattern.sub(repl, result)
    # Close typo of a known word (one-token, high similarity), but not if it already
    # matches a dictionary word exactly.
    known = {w.casefold(): w for w in canon}

    def maybe(token: str) -> str:
        nonlocal count
        if token.casefold() in known:
            # Already a known word; keep dictionary casing if it is clearly the same word.
            canon_w = known[token.casefold()]
            if token != canon_w and token.casefold() == canon_w.casefold():
                count += 1
                return canon_w
            return token
        if not token.isalpha() or len(token) < 4:
            return token
        best, best_s = None, 0.0
        for w in canon:
            if abs(len(w) - len(token)) > 2:
                continue
            score = SequenceMatcher(None, token.casefold(), w.casefold()).ratio()
            if score > best_s:
                best, best_s = w, score
        if best and best_s >= 0.84:
            count += 1
            return best
        return token

    result = re.sub(r"\b[\w''-]+\b", lambda m: maybe(m.group(0)), result)
    return result, count


def word_diffs(before: str, after: str) -> list[tuple[str, str]]:
    """Small word-level replacements from `before` to `after` (auto-learn)."""
    a = re.findall(r"\w+|[^\w\s]+|\s+", before)
    b = re.findall(r"\w+|[^\w\s]+|\s+", after)
    sm = SequenceMatcher(a=a, b=b, autojunk=False)
    out: list[tuple[str, str]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "replace":
            continue
        left = "".join(a[i1:i2]).strip()
        right = "".join(b[j1:j2]).strip()
        if not left or not right:
            continue
        # Only learn short, single-token (or two-token) corrections.
        if len(left) > 40 or len(right) > 40:
            continue
        if left.casefold() == right.casefold():
            continue
        if left.isalpha() or " " not in left:
            out.append((left, right))
    return out


# --------------------------------------------------------------------------- auto-learn safety
# v3 learned garbage like 'my' -> 'Alex.author@example.com\nHEY' by diffing the
# inserted text against a whole field that held other text. These guards make
# auto-learn only accept a genuine one-word typo fix.

STOPWORDS = frozenset("""
a an the and or but if so to of in on at by for from with as is are was were be been am i me my
mine we our you your he she it its they them their this that these those what which who whom
can could will would shall should may might must do does did done have has had not no yes hey hi
hello ok okay full name phone number email address please thanks thank
""".split())

_WORD = re.compile(r"^[\w'\u2019\-]+$")


def _looks_like_fix(src: str, dst: str) -> bool:
    if not src or not dst or src.casefold() == dst.casefold():
        return False
    if not _WORD.match(src) or not _WORD.match(dst):
        return False
    if src.casefold() in STOPWORDS or dst.casefold() in STOPWORDS:
        return False
    if len(src) < 3 or len(dst) > 32:
        return False
    return SequenceMatcher(None, src.casefold(), dst.casefold()).ratio() >= 0.6


def safe_autolearn_pairs(inserted: str, field_text: str) -> list[tuple[str, str]]:
    """Corrections worth learning after the user edited what Kyenote typed.

    Only when the field holds roughly just our text (so the diff is about our
    words), and only single-word, typo-like replacements (at most two).
    """
    inserted = (inserted or "").strip()
    after = (field_text or "").strip()
    if not inserted or not after or "\n" in after:
        return []
    if abs(len(after) - len(inserted)) > max(6, len(inserted) * 0.2):
        return []
    pairs = [(s, d) for s, d in word_diffs(inserted, after) if _looks_like_fix(s, d)]
    return pairs if len(pairs) <= 2 else []


def entry_is_sane(entry: dict) -> bool:
    word = str(entry.get("word") or entry.get("correction") or "")
    miss = str(entry.get("misspelling") or "")
    if not word.strip() or "\n" in word or "\r" in word or len(word) > 64:
        return False
    if entry.get("kind") == "spelling":
        if miss.casefold() in STOPWORDS:
            return False
        if entry.get("auto") and not _looks_like_fix(miss, word):
            return False
    return True


def sanitize_dictionary(entries: list[dict]) -> list[dict]:
    return [e for e in entries or [] if isinstance(e, dict) and entry_is_sane(e)]


def _name_ok(name: str) -> bool:
    name = (name or "").strip()
    return 2 <= len(name) <= 40 and any(ch.isalpha() for ch in name) and "\n" not in name


def add_name_words(entries: list[dict], names, previous=()) -> tuple[list[dict], list[str]]:
    """Setup's Hello step: the user's first and last name go into the Dictionary as words.

    No duplicates (any case), sane names only. Names this setup added earlier (`previous`)
    and no longer typed are taken out again, so editing the name doesn't leave junk.
    Returns (new entries, the names now added by setup)."""
    wanted = []
    for name in names or []:
        name = " ".join(str(name or "").split())
        if _name_ok(name) and name.casefold() not in {w.casefold() for w in wanted}:
            wanted.append(name)
    drop = {p.casefold() for p in previous or []} - {w.casefold() for w in wanted}
    out = [e for e in entries or []
           if not (e.get("kind", "word") == "word" and str(e.get("word", "")).casefold() in drop)]
    have = {str(e.get("word") or e.get("correction") or "").casefold() for e in out}
    added = []
    for name in wanted:
        if name.casefold() in have:
            if name.casefold() in {p.casefold() for p in previous or []}:
                added.append(name)
            continue
        out.append(new_entry("word", name))
        have.add(name.casefold())
        added.append(name)
    return out, added


def protected_name_words(first: str = "", last: str = "") -> set[str]:
    """The user's own first and last name (casefolded): setup puts them in the Dictionary
    and they can't be deleted there. Follows the names in settings, so a renamed user's
    old name becomes an ordinary (deletable) word again."""
    out = set()
    for name in (first, last):
        name = " ".join(str(name or "").split())
        if _name_ok(name):
            out.add(name.casefold())
    return out


def is_protected_entry(entry: dict, protected: set[str]) -> bool:
    if not isinstance(entry, dict) or not protected:
        return False
    if entry.get("kind", "word") != "word" or entry.get("misspelling"):
        return False
    return str(entry.get("word") or "").strip().casefold() in protected


def remove_entry(entries: list[dict], entry: dict, protected: set[str]) -> list[dict]:
    """Entries without `entry`, unless it is a protected name word (then unchanged)."""
    entries = list(entries or [])
    if is_protected_entry(entry, protected):
        return entries
    return [e for e in entries if e is not entry and e != entry]

