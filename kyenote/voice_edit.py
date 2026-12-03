"""Voice Edit: turn a spoken instruction into a safe change to the target text.

sarvam-105b (thinking off, low temperature) answers in one of two shapes:
  * replace: a short list of find/replace pairs that Kyenote applies itself, so
    the rest of the text can't be damaged ("spell Rohit with an h");
  * rewrite: the full new text, for tone/format/translation requests.

Structured JSON output (response_format=json_schema) is verified to work on
sarvam-105b; a simple prefix format is the fallback if the JSON can't be read.
The edit is cancelled ("Couldn't apply that edit") when the output is empty,
unreadable after one retry, the length blows up (>3x or <0.3x) without a
length request, or a number/link changes that the instruction didn't mention.
"""

from __future__ import annotations

import json
import re
import time
from collections import Counter
from dataclasses import dataclass, field

from kyenote.llm import strip_wrapping
from kyenote.sarvam.client import SarvamClient
from kyenote.sarvam.errors import SarvamError

FAIL_MESSAGE = "Couldn't apply that edit"
MAX_TARGET_CHARS = 4000

UNDO_PHRASES = {
    "undo", "undo that", "undo it", "go back", "undo the edit", "undo last edit", "revert", "revert that",
    "put it back", "change it back", "wapas", "vapas", "वापस", "अनडू", "अन्डू", "பழையபடி", "அன்டூ",
}

LENGTH_WORDS = re.compile(
    r"(?i)\b(short|shorter|shorten|brief|briefer|concise|condense|summari[sz]e|summary|trim|cut|tl;?dr|"
    r"long|longer|lengthen|expand|elaborate|detail|detailed|more detail|add|bullet|bullets|list|points|"
    r"one line|one sentence|single line|translate|in hindi|in tamil|in english|in telugu|in kannada|"
    r"in malayalam|in marathi|in bengali|in gujarati|in punjabi|email|letter|paragraph|"
    r"chhota|chota|lamba|sankshep)\b"
)
NUMBER_RE = re.compile(r"\d[\d,.:/-]*\d|\d")
URL_RE = re.compile(r"(?i)\b(?:https?://|www\.)\S+|\b[\w.+-]+@[\w-]+\.[\w.-]+")

SYSTEM_PROMPT = """You are the voice-edit engine of a dictation app. The user selected some text and said an instruction.
Decide the smallest change that does what they asked, and answer with JSON only.

Use {"kind": "replace", "pairs": [{"find": "...", "replace": "..."}]} for small fixes such as spelling a name,
changing one word, a date or a time. Each "find" must be copied exactly from the text and should be as short as
possible while still being unique. Use {"kind": "rewrite", "text": "..."} when the instruction changes tone,
length, format (for example bullet points) or language, or touches most of the text.

Rules:
- Keep the original language and script unless the instruction asks for another.
- Never add facts. Keep names, numbers, dates, email addresses and links exactly unless the instruction is about them.
- For a rewrite, return the whole new text and nothing else in "text": no quotes, no explanation, no markdown fences.
- If the instruction is unclear, make no change: {"kind": "replace", "pairs": []}.

Examples:
Text: "Thanks Rohit, see you Friday." Instruction: "spell Rohit with an h"
-> {"kind": "replace", "pairs": [{"find": "Rohit", "replace": "Rohith"}]}   (add the letter h to the end of the name)
Text: "Meet Vaishnavi at 5." Instruction: "change Vaishnavi to Vyshnavi"
-> {"kind": "replace", "pairs": [{"find": "Vaishnavi", "replace": "Vyshnavi"}]}
Text: "hey send the deck pls" Instruction: "make it more professional"
-> {"kind": "rewrite", "text": "Hi, could you please send the deck?"}"""

RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "voice_edit",
        "schema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["replace", "rewrite"]},
                "pairs": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"find": {"type": "string"}, "replace": {"type": "string"}},
                        "required": ["find", "replace"],
                    },
                },
                "text": {"type": "string"},
            },
            "required": ["kind"],
        },
    },
}

PREFIX_PROMPT = """Answer in exactly one of these two plain formats, nothing else:
REPLACE
<find text> => <replacement text>
(one pair per line)
or
REWRITE
<the whole new text>"""


@dataclass
class EditPlan:
    kind: str  # replace | rewrite
    pairs: list[tuple[str, str]] = field(default_factory=list)
    text: str = ""


@dataclass
class EditOutcome:
    ok: bool
    before: str
    after: str = ""
    kind: str = ""
    reason: str = ""
    seconds: float = 0.0


def normalise_instruction(text: str) -> str:
    return re.sub(r"[^\w\s\u0900-\u0DFF]", "", (text or "").casefold()).strip()


def is_undo_command(instruction: str) -> bool:
    return normalise_instruction(instruction) in UNDO_PHRASES


def length_change_requested(instruction: str) -> bool:
    return bool(LENGTH_WORDS.search(instruction or ""))


def parse_plan(content: str) -> EditPlan | None:
    """Reads the JSON shape, else the REPLACE/REWRITE prefix shape. None if neither."""
    content = strip_wrapping(content)
    if not content:
        return None
    data = None
    try:
        data = json.loads(content)
    except ValueError:
        match = re.search(r"\{.*\}", content, re.S)
        if match:
            try:
                data = json.loads(match.group(0))
            except ValueError:
                data = None
    if isinstance(data, dict) and data.get("kind") in ("replace", "rewrite"):
        if data["kind"] == "rewrite":
            text = data.get("text")
            if not isinstance(text, str):
                return None
            return EditPlan("rewrite", text=strip_wrapping(text))
        pairs = []
        for item in data.get("pairs") or []:
            if isinstance(item, dict) and isinstance(item.get("find"), str) and isinstance(item.get("replace"), str):
                pairs.append((item["find"], item["replace"]))
            elif isinstance(item, (list, tuple)) and len(item) == 2 and all(isinstance(x, str) for x in item):
                pairs.append((item[0], item[1]))
            else:
                return None
        return EditPlan("replace", pairs=pairs)
    head, _, rest = content.partition("\n")
    head = head.strip().upper().rstrip(":")
    if head == "REWRITE":
        return EditPlan("rewrite", text=rest.strip())
    if head == "REPLACE":
        pairs = []
        for line in rest.splitlines():
            if "=>" in line:
                find, _, repl = line.partition("=>")
                if find.strip():
                    pairs.append((find.strip(), repl.strip()))
        return EditPlan("replace", pairs=pairs)
    return None


def apply_pairs(text: str, pairs: list[tuple[str, str]]) -> str | None:
    """Applies each find/replace once, left to right, on the original text. None if a find is missing."""
    spans = []
    for find, repl in pairs:
        if not find:
            return None
        index = text.find(find)
        if index < 0:
            # Tolerate a different case from the model ("rohit" vs "Rohit").
            index = text.casefold().find(find.casefold())
            if index < 0:
                return None
        spans.append((index, index + len(find), repl))
    spans.sort()
    for (a0, a1, _), (b0, _b1, _) in zip(spans, spans[1:]):
        if b0 < a1:
            return None
    out = []
    cursor = 0
    for start, end, repl in spans:
        out.append(text[cursor:start])
        out.append(repl)
        cursor = end
    out.append(text[cursor:])
    return "".join(out)


def _numbers(text: str) -> Counter:
    return Counter(n.replace(",", "") for n in NUMBER_RE.findall(text))


def _links(text: str) -> Counter:
    return Counter(u.rstrip(".,;:!?)") for u in URL_RE.findall(text))


def guard(before: str, after: str, instruction: str, kind: str) -> str:
    """Returns '' if the change is safe, else the reason it isn't."""
    if not after.strip():
        return "empty"
    if after == before:
        return "unchanged"
    if not length_change_requested(instruction) and kind == "rewrite":
        ratio = len(after) / max(1, len(before))
        if ratio > 3.0 or (ratio < 0.3 and len(before) > 20):
            return "length"
    said_numbers = _numbers(instruction)
    lost_numbers = _numbers(before) - _numbers(after)
    new_numbers = _numbers(after) - _numbers(before)
    if (lost_numbers or new_numbers) and not said_numbers and not re.search(r"(?i)number|digit|date|time|amount|price", instruction):
        return "numbers"
    if (lost_numbers or new_numbers) and said_numbers:
        unexplained = new_numbers - said_numbers
        if unexplained:
            return "numbers"
    links_changed = (_links(before) - _links(after)) or (_links(after) - _links(before))
    if links_changed and not URL_RE.search(instruction) and not re.search(r"(?i)link|url|email|website|address", instruction):
        return "links"
    return ""


class VoiceEditor:
    def __init__(self, client: SarvamClient) -> None:
        self.client = client

    def plan(self, text: str, instruction: str) -> EditPlan:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Instruction: {instruction}\n\nText:\n\"\"\"\n{text}\n\"\"\""},
        ]
        budget = min(8192, max(400, int(len(text) * 2.5) + 200))
        result = self.client.chat(messages, max_tokens=budget, temperature=0.2, response_format=RESPONSE_FORMAT)
        plan = parse_plan(result.content)
        if plan is not None:
            return plan
        # One retry with the plain prefix format.
        messages[0] = {"role": "system", "content": SYSTEM_PROMPT.split("Rules:")[0] + PREFIX_PROMPT}
        result = self.client.chat(messages, max_tokens=budget, temperature=0.1)
        plan = parse_plan(result.content)
        if plan is None:
            raise SarvamError("protocol", FAIL_MESSAGE, None, "format")
        return plan

    def edit(self, text: str, instruction: str) -> EditOutcome:
        started = time.perf_counter()
        if not text.strip():
            return EditOutcome(False, text, reason="no_text")
        if not instruction.strip():
            return EditOutcome(False, text, reason="no_instruction")
        plan = self.plan(text, instruction)
        if plan.kind == "replace":
            if not plan.pairs:
                return EditOutcome(False, text, kind="replace", reason="no_change", seconds=time.perf_counter() - started)
            after = apply_pairs(text, plan.pairs)
            if after is None:
                return EditOutcome(False, text, kind="replace", reason="find_missing", seconds=time.perf_counter() - started)
        else:
            after = plan.text
            # Keep the selection's outer whitespace so the paste fits back in place.
            lead = text[: len(text) - len(text.lstrip())]
            trail = text[len(text.rstrip()):]
            after = lead + after.strip() + trail
        reason = guard(text, after, instruction, plan.kind)
        if reason:
            return EditOutcome(False, text, after, plan.kind, reason, time.perf_counter() - started)
        return EditOutcome(True, text, after, plan.kind, "", time.perf_counter() - started)


@dataclass
class EditRecord:
    field_id: str
    before: str
    after: str
    at: float


class EditHistory:
    """In memory only, cleared after ten minutes or when the app closes."""

    def __init__(self, ttl: float = 600.0) -> None:
        self.ttl = ttl
        self._items: list[EditRecord] = []

    def push(self, field_id: str, before: str, after: str, now: float | None = None) -> None:
        now = time.time() if now is None else now
        self.prune(now)
        self._items.append(EditRecord(field_id, before, after, now))

    def last(self, now: float | None = None) -> EditRecord | None:
        self.prune(time.time() if now is None else now)
        return self._items[-1] if self._items else None

    def pop(self) -> EditRecord | None:
        return self._items.pop() if self._items else None

    def prune(self, now: float) -> None:
        self._items = [r for r in self._items if now - r.at < self.ttl]

    def clear(self) -> None:
        self._items.clear()
