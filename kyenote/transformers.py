"""Transformers: spoken trigger + command, expanded on this PC after Dictate.

The trigger word is Whisper (UI2, Rohith: Murmur becomes Whisper; still one word). Only
Whisper (and the ways speech-to-text tends to spell it) fires; "Murmur", "Trigger" and
"Kyenote" are ordinary words. The trigger itself is never written.

Built-in commands (deterministic first, sarvam-105b second):
  <trigger> write email address …
  <trigger> write URL …
  <trigger> write spelling …
  <trigger> do math …

Custom snippets: a short keyword that expands to stored text.
Magic Words: a keyword plus a free-form instruction (text-in, text-out). Feasibility
is judged by Sarvam before the command can be added.
"""

from __future__ import annotations

import ast
import math
import operator
import re
from typing import Callable

# "Kyenote" was a trigger word until v5: removed (Rohith) because Dictate often mis-hears or
# misspells it. v5 made Murmur the only trigger word; UI2 (Rohith) renames it to Whisper.
# Still one word. Saved settings that say Murmur, Trigger or Kyenote move to Whisper.
TRIGGER_WORDS = ("Whisper",)
DEFAULT_TRIGGER_WORD = "Whisper"
RETIRED_TRIGGER_WORDS = ("Murmur", "Trigger", "Kyenote")

# --------------------------------------------------------------------------- snippets / expand

# How speech-to-text tends to write each trigger word. All are matched without
# regard to case, so a style rule such as ALL CAPS still fires.
TRIGGER_ALIASES = {
    # "vispa"/"wispa": Dictate's spelling of an Indian-English "whisper" (seen live: "VISPAMention").
    "Whisper": ("whisper", "whispers", "wisper", "whispa", "wispa", "vispa", "vispar", "visper"),
}

_FILLERS = r"(?:u+m+|u+h+|e+r+m*|a+h+|hmm+|okay|ok|so|like|please)"
_SEP = r"[\s,.;:!?\-\u2013\u2014]+"
# Sentinels that protect an expansion from later clean-up steps (dictionary
# corrections, emoji names). Private-use characters never appear in speech.
_PROTECT_OPEN = "\ue000"
_PROTECT_CLOSE = "\ue001"


def _norm(text: str) -> str:
    return re.sub(r"[\s\-,.;:!?'\u2019\"]+", " ", text.casefold()).strip()


def _words_pattern(phrase: str) -> str:
    words = [re.escape(w) for w in re.split(r"[\s\-]+", phrase.strip()) if w]
    return r"[\s,\-]+".join(words)


def trigger_aliases(word: str = DEFAULT_TRIGGER_WORD) -> tuple[str, ...]:
    """How Dictate spells the trigger word. Whisper is the only one; any other word
    (an old saved Murmur, Trigger or Kyenote) means Whisper."""
    return TRIGGER_ALIASES[DEFAULT_TRIGGER_WORD]


def official_triggers(chosen: str = "") -> tuple[str, ...]:
    """The words that start a snippet or Magic Word. Only Whisper, whatever `chosen` says."""
    return TRIGGER_WORDS


def _trigger_names(word: str) -> list[str]:
    """Every alias of the official trigger words (and of `word` if it is custom)."""
    names, seen = [], set()
    for w in official_triggers(word):
        for a in trigger_aliases(w):
            key = a.casefold()
            if key not in seen:
                seen.add(key)
                names.append(a)
    return names


def _trigger_pattern(word: str) -> str:
    """Any official trigger word (or a common mis-hearing), then punctuation and fillers.

    Whisper is the only trigger word, so “Murmur my email” is ordinary text.
    """
    alts = "|".join(_words_pattern(a) for a in sorted(_trigger_names(word), key=len, reverse=True))
    return rf"(?<!\w)(?:{alts}){_SEP}(?:{_FILLERS}{_SEP})*"


def has_trigger(text: str, trigger_word: str = DEFAULT_TRIGGER_WORD) -> bool:
    if not text:
        return False
    return re.search(_trigger_pattern(trigger_word), text + " ", re.IGNORECASE) is not None


def _protect(value: str, store: list[str] | None) -> str:
    if store is None:
        return value
    store.append(value)
    return f"{_PROTECT_OPEN}{len(store) - 1}{_PROTECT_CLOSE}"


def restore_protected(text: str, store: list[str]) -> str:
    if not store:
        return text
    return re.sub(
        rf"{_PROTECT_OPEN}(\d+){_PROTECT_CLOSE}",
        lambda m: store[int(m.group(1))] if int(m.group(1)) < len(store) else "",
        text,
    )


def _snippet_pairs(snippets: list[dict]) -> list[tuple[str, str]]:
    pairs = []
    for item in snippets or []:
        if item.get("kind") and item.get("kind") not in ("snippet", "expansion", ""):
            continue
        key = str(item.get("trigger") or item.get("keyword") or "").strip()
        expansion = str(item.get("expansion") or item.get("text") or "")
        if key and expansion.strip():
            pairs.append((key, expansion))
    return pairs


def expand_snippets(text: str, snippets: list[dict], trigger_word: str = DEFAULT_TRIGGER_WORD,
                    _store: list[str] | None = None) -> str:
    """Replace `<trigger> <keyword>` (and only that phrase) with its expansion.

    Case, punctuation and fillers between the words are tolerated ("Whisper, uh,
    My Email Address."). The trigger is consumed. Each keyword maps to its own
    expansion; the longest keyword wins when one is a prefix of another.
    """
    if not text:
        return text
    pairs = _snippet_pairs(snippets)
    if not pairs:
        return text
    pairs.sort(key=lambda p: len(p[0]), reverse=True)
    lookup: dict[str, str] = {}
    for k, e in pairs:
        lookup.setdefault(_norm(k), e)
    alternatives = "|".join(_words_pattern(k) for k, _ in pairs)
    pattern = re.compile(
        rf"{_trigger_pattern(trigger_word)}(?P<t>{alternatives})(?!\w)(?P<dot>[.!?]+(?=\s*$))?",
        re.IGNORECASE,
    )

    def repl(match: re.Match) -> str:
        expansion = lookup.get(_norm(match.group("t")))
        if expansion is None:
            return match.group(0)
        return _protect(expansion, _store)

    return pattern.sub(repl, text)


# --------------------------------------------------------------------------- built-in parsers

_AT = r"(?:at(?:\s+the\s+rate)?|@)"
_DOT = r"(?:dot|period|full\s+stop|\.)"
_DASH = r"(?:dash|hyphen|minus|-)"
_SLASH = r"(?:slash|/)"
_LETTER = r"[A-Za-z]"

SYMBOLS = {
    "comma": ",", "period": ".", "full stop": ".", "dot": ".", "at": "@",
    "at the rate": "@", "hash": "#", "hashtag": "#", "pound": "#",
    "star": "*", "asterisk": "*", "underscore": "_", "dash": "-",
    "hyphen": "-", "minus": "-", "plus": "+", "slash": "/",
    "backslash": "\\", "colon": ":", "semicolon": ";", "question mark": "?",
    "exclamation": "!", "exclamation mark": "!", "ampersand": "&", "and sign": "&",
    "percent": "%", "percentage": "%", "tilde": "~", "caret": "^",
    "equals": "=", "equal": "=", "open bracket": "(", "close bracket": ")",
    "open parenthesis": "(", "close parenthesis": ")",
    "open square bracket": "[", "close square bracket": "]",
    "quote": '"', "double quote": '"', "apostrophe": "'", "single quote": "'",
    "space": " ",
}


def _collapse_spaced_letters(text: str) -> str:
    """'r o h i t h' -> 'rohith' when a run of single letters is spoken."""
    def repl(match: re.Match) -> str:
        return re.sub(r"\s+", "", match.group(0))
    return re.compile(rf"\b(?:{_LETTER}\s+){{1,}}{_LETTER}\b").sub(repl, text)


def parse_email(spoken: str) -> str | None:
    text = spoken.strip().strip(".")
    text = re.sub(rf"(?i)\b{_AT}\b", " @ ", text)
    text = re.sub(rf"(?i)\b{_DOT}\b", " . ", text)
    text = re.sub(rf"(?i)\b{_DASH}\b", "-", text)
    text = _collapse_spaced_letters(text)
    text = re.sub(r"\s*@\s*", "@", text)
    text = re.sub(r"\s*\.\s*", ".", text)
    text = re.sub(r"\s+", "", text)
    text = text.strip(".,;: ")
    if re.fullmatch(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", text):
        return text
    return None


def parse_url(spoken: str) -> str | None:
    text = spoken.strip().strip(".")
    text = re.sub(rf"(?i)\b{_DOT}\b", ".", text)
    text = re.sub(rf"(?i)\b{_SLASH}\b", "/", text)
    text = re.sub(rf"(?i)\b{_DASH}\b", "-", text)
    text = re.sub(r"(?i)\bw\s*w\s*w\b", "www", text)
    text = re.sub(r"(?i)\bhttps?\s*$", "", text)
    text = _collapse_spaced_letters(text)
    text = re.sub(r"\s*\.\s*", ".", text)
    text = re.sub(r"\s*/\s*", "/", text)
    text = re.sub(r"\s+", "", text)
    text = text.strip(".,;: ")
    if not text:
        return None
    if not re.match(r"(?i)^https?://", text):
        text = "https://" + text
    host = re.sub(r"(?i)^https?://", "", text).split("/")[0]
    if "." not in host or " " in text:
        return None
    return text


def parse_spelling(spoken: str) -> str | None:
    if not spoken.strip():
        return None
    tokens = re.findall(r"[A-Za-z0-9]+|[^A-Za-z0-9\s]+", spoken)
    # Rebuild with multi-word symbol names (at the rate, question mark, …)
    lowered = spoken.casefold()
    out: list[str] = []
    i = 0
    words = spoken.split()
    cap_next = False
    caps_on = False
    while i < len(words):
        window = " ".join(words[i:]).casefold()
        matched = None
        for name, symbol in sorted(SYMBOLS.items(), key=lambda kv: -len(kv[0])):
            if window == name or window.startswith(name + " "):
                matched = (len(name.split()), symbol)
                break
        if matched:
            n, symbol = matched
            if symbol == " ":
                out.append(" ")
            else:
                out.append(symbol)
            cap_next = False
            i += n
            continue
        w = words[i]
        key = w.casefold()
        if key in ("capital", "capitals", "caps", "cap", "upper", "uppercase"):
            # "caps on" / "caps off" or cap the next letter/word
            nxt = words[i + 1].casefold() if i + 1 < len(words) else ""
            if nxt == "on":
                caps_on = True
                i += 2
                continue
            if nxt == "off":
                caps_on = False
                i += 2
                continue
            cap_next = True
            i += 1
            continue
        if key == "space":
            out.append(" ")
            cap_next = False
            i += 1
            continue
        piece = w
        if cap_next or caps_on:
            piece = w[:1].upper() + w[1:] if cap_next and not caps_on else w.upper()
            cap_next = False
        elif len(w) == 1:
            piece = w  # single letter as spoken
        out.append(piece)
        i += 1
    text = "".join(out)
    # Runs of single letters that were spoken separately are already concatenated
    # if the user said "space" between words; letter-by-letter "R O H" becomes "ROH"
    # which is intended for spell-out.
    return text if text.strip() else None


_ONES = {
    "zero": 0, "oh": 0, "nought": 0,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19,
}
_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}
_SCALES = {"hundred": 100, "thousand": 1_000, "lakh": 100_000, "million": 1_000_000, "crore": 10_000_000}
_OPS = {
    "plus": "+", "add": "+", "added to": "+", "and": "+",
    "minus": "-", "subtract": "-", "subtracted from": "-", "less": "-", "take away": "-",
    "times": "*", "multiplied by": "*", "multiply": "*", "into": "*",
    "over": "/", "divided by": "/", "divide": "/", "by": "/",
    "to the power of": "**", "power": "**", "squared": "**2", "cubed": "**3",
    "open bracket": "(", "close bracket": ")", "open paren": "(", "close paren": ")",
    "point": ".", "dot": ".",
}
# "and" is too common in numbers ("one hundred and five") to always mean plus.
_OPS_SAFE = {k: v for k, v in _OPS.items() if k not in ("and", "by", "into")}


def _words_to_number_stream(tokens: list[str]) -> tuple[str, int]:
    """Consume leading number-words; return (number-string, tokens_consumed) or ("", 0)."""
    i = 0
    total = 0
    current = 0
    seen = False
    while i < len(tokens):
        w = tokens[i].casefold().replace("-", "")
        if w in _ONES:
            current += _ONES[w]
            seen = True
            i += 1
            continue
        if w in _TENS:
            current += _TENS[w]
            seen = True
            i += 1
            continue
        if w in _SCALES:
            scale = _SCALES[w]
            if current == 0:
                current = 1
            if scale >= 1000:
                total += current * scale
                current = 0
            else:
                current *= scale
            seen = True
            i += 1
            continue
        if w == "and" and seen:
            i += 1
            continue
        break
    if not seen:
        return "", 0
    return str(total + current), i


def _to_expression(spoken: str) -> str | None:
    text = spoken.strip().rstrip(".")
    # Normalise "twenty-five" already split by split()
    tokens = [tok for tok in re.findall(r"[A-Za-z]+|\d+(?:\.\d+)?|\*\*|[+\-*/()^]", text) if tok]
    if not tokens:
        return None
    out: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        # multi-word ops
        joined = " ".join(tokens[i:]).casefold()
        hit = None
        for name, sym in sorted(_OPS_SAFE.items(), key=lambda kv: -len(kv[0])):
            if joined == name or joined.startswith(name + " "):
                hit = (len(name.split()), sym)
                break
        if hit:
            n, sym = hit
            out.append(sym)
            i += n
            continue
        if re.fullmatch(r"\d+(?:\.\d+)?", tok) or tok in "+-*/()" or tok == "**":
            out.append(tok)
            i += 1
            continue
        number, n = _words_to_number_stream(tokens[i:])
        if n:
            out.append(number)
            i += n
            continue
        return None
    expr = "".join(out) if all(len(p) == 1 or p == "**" or re.fullmatch(r"\d+(?:\.\d+)?", p) or p in "+-*/()" for p in out) else " ".join(out)
    # Clean spaces around operators we joined without spaces already
    expr = re.sub(r"\s+", "", "".join(out))
    return expr or None


_BIN = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod,
    ast.FloorDiv: operator.floordiv,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _eval_ast(node):
    if isinstance(node, ast.Expression):
        return _eval_ast(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        return _BIN[type(node.op)](_eval_ast(node.left), _eval_ast(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval_ast(node.operand))
    raise ValueError("unsupported")


def parse_math(spoken: str) -> str | None:
    expr = _to_expression(spoken)
    if not expr:
        # Already a numeric expression typed as digits
        candidate = re.sub(r"\s+", "", spoken.strip().rstrip("."))
        if re.fullmatch(r"[0-9+\-*/().^]+", candidate):
            expr = candidate.replace("^", "**")
        else:
            return None
    try:
        tree = ast.parse(expr, mode="eval")
        value = _eval_ast(tree)
    except Exception:
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, float):
        return f"{value:.10g}"
    return str(value)


BUILTIN_PREFIXES = (
    ("write email address", "email"),
    ("write e-mail address", "email"),
    ("write email", "email"),
    ("write e-mail", "email"),
    ("write url", "url"),
    ("write link", "url"),
    ("write spelling", "spelling"),
    ("write spell", "spelling"),
    ("spell out", "spelling"),
    # Speech recognisers often hear "write" as "right" / "rite".
    ("right email address", "email"),
    ("right e-mail address", "email"),
    ("right email", "email"),
    ("rite email address", "email"),
    ("rite email", "email"),
    ("right url", "url"),
    ("right link", "url"),
    ("right spelling", "spelling"),
    ("du math", "math"),
    ("doo math", "math"),
    ("do math", "math"),
    ("do maths", "math"),
    ("calculate", "math"),
    ("what's", "math"),
    ("whats", "math"),
)


def parse_builtin(kind: str, spoken: str) -> str | None:
    if kind == "email":
        return parse_email(spoken)
    if kind == "url":
        return parse_url(spoken)
    if kind == "spelling":
        return parse_spelling(spoken)
    if kind == "math":
        return parse_math(spoken)
    return None


# A command's spoken argument runs to the end of its sentence (or the next trigger).
_ARG_END = r"(?=[.!?](?:\s|$)|\n|$)"


def _parse_prefix(kind: str, rest: str) -> tuple[str, str] | None:
    """Parse the longest leading run of words; return (result, leftover words)."""
    words = rest.split()
    if kind == "spelling":
        result = parse_builtin(kind, rest)
        return (result, "") if result is not None else None
    for n in range(len(words), 0, -1):
        result = parse_builtin(kind, " ".join(words[:n]))
        if result is not None:
            return result, " ".join(words[n:])
    return None


def apply_builtins(text: str, trigger_word: str = DEFAULT_TRIGGER_WORD,
                   llm: Callable[[str, str], str | None] | None = None,
                   _store: list[str] | None = None) -> str:
    """Replace `<trigger> <command> …` with the parsed result, leftover-free."""
    if not text:
        return text
    prefixes = sorted(BUILTIN_PREFIXES, key=lambda p: -len(p[0]))
    trig = _trigger_pattern(trigger_word)
    pattern = re.compile(
        rf"{trig}(?P<cmd>{'|'.join(_words_pattern(n) for n, _ in prefixes)})(?![^\W\d])[\s,:]*"
        rf"(?P<rest>(?:(?!{trig}).)*?){_ARG_END}(?P<dot>\.(?=\s*$))?",
        re.IGNORECASE,
    )

    def repl(match: re.Match) -> str:
        cmd = _norm(match.group("cmd"))
        kind = next((k for n, k in prefixes if _norm(n) == cmd), "")
        rest = (match.group("rest") or "").strip().strip(",;:")
        if not kind or not rest:
            return match.group(0)
        parsed = _parse_prefix(kind, rest)
        if parsed is None and llm is not None:
            try:
                value = llm(kind, rest)
            except Exception:
                value = None
            if value:
                parsed = (value.strip(), "")
        if parsed is None:
            return match.group(0)
        value, leftover = parsed
        out = _protect(value, _store)
        if leftover:
            return f"{out} {leftover}{match.group('dot') or ''}"
        return out

    return pattern.sub(repl, text)


# --------------------------------------------------------------------------- Magic Words

def _magic_items(commands: list[dict]) -> list[tuple[str, str]]:
    items = []
    for item in commands or []:
        if item.get("pending") or item.get("feasible") is False:
            continue
        if item.get("kind") not in ("magic", "command", "magic_word") and not item.get("instruction"):
            continue
        key = str(item.get("keyword") or item.get("trigger") or "").strip()
        instruction = str(item.get("instruction") or "").strip()
        if key and instruction:
            items.append((key, instruction))
    return items


# Simple Magic Words ("put an @ in front of the name, no full stop") are done here,
# exactly and instantly, instead of by the model. The model sometimes kept the
# original too ("Rohit @Rohit") or invented text ("Rohit @ something").
_SYMBOL_WORDS = (
    (r"@|at[\s-]*the[\s-]*rate(?:\s+of)?|at[\s-]*(?:sign|symbol|mark)|at\s*-?\s*rate", "@"),
    (r"#|hash\s*tag|hashtag|hash(?:\s+(?:sign|symbol|mark))?|pound\s+(?:sign|symbol)", "#"),
)
_PREFIX_WORDS = r"\b(?:before|in\s+front|front|prefix|prefixed|prepend|start|starting|beginning|begin|precede|preceding|leading|lead)\b"
_SUFFIX_WORDS = r"\b(?:after|end|ending|suffix|append|trailing|behind)\b"
_NO_DOT_WORDS = r"(?:full[\s-]*stop|period|\bdot\b|punctuation|fullstop)"
# Words a simple prefix/suffix instruction may contain. Anything else (translate,
# formal, capitalise, ...) means the instruction asks for more: the model does it.
_SIMPLE_WORDS = set("""
a an the and or but to of in on at as for with without no not never don't dont do does doesn't any
add adds adding put puts insert inserts place places prepend append use type write make keep give
sign symbol mark character char rate hash hashtag tag pound
before in front of prefix prefixed start starting beginning begin precede preceding leading lead
after end ending suffix trailing behind
space spaces gap between directly immediately right just only exactly
text word words name names dictated dictate say said spoke spoken speak whatever what that this it its
i me my you your user person someone mention mentions mentioned mentioning handle username
full stop stops period periods dot dots fullstop punctuation punctuations comma commas
skip skips remove removes drop omit leave out avoid add rule rules also then so please
is are be should must will would can could
""".split())


def _simple_rule(instruction: str) -> dict | None:
    """{'symbol': '@', 'where': 'prefix', 'space': False} for simple symbol rules, else None."""
    ins = " ".join((instruction or "").casefold().split())
    if not ins or len(ins) > 400:
        return None
    symbol = ""
    rest = ins
    for pattern, sym in _SYMBOL_WORDS:
        if re.search(rf"(?<!\w)(?:{pattern})(?!\w)", rest):
            if symbol:
                return None  # two different symbols: not simple
            symbol = sym
            rest = re.sub(rf"(?<!\w)(?:{pattern})(?!\w)", " ", rest)
    if not symbol:
        return None
    words = re.findall(r"[a-z']+", rest)
    if any(w not in _SIMPLE_WORDS for w in words):
        return None
    # Position: a "before" word wins; "after" only counts when it isn't about the full stop.
    no_dot_clause = re.sub(rf"{_SUFFIX_WORDS}\s+(?:the\s+)?(?:name|text|word|it)", " ", ins)
    if re.search(_PREFIX_WORDS, ins):
        where = "prefix"
    elif re.search(_SUFFIX_WORDS, no_dot_clause) and not re.search(_NO_DOT_WORDS, ins):
        where = "suffix"
    else:
        where = "prefix"
    space = bool(re.search(r"\bwith\s+(?:a\s+)?space\b", ins)) and not re.search(
        r"\b(?:without|no|not|never|don'?t)\b[^.]*\bspace", ins)
    return {"symbol": symbol, "where": where, "space": space}


def run_simple_rule(instruction: str, text: str) -> str | None:
    """The exact result of a simple symbol rule, or None when the rule isn't simple."""
    rule = _simple_rule(instruction)
    if rule is None:
        return None
    body = (text or "").strip()
    body = re.sub(r"[\s.\u3002!?,;:]+$", "", body)  # a handle never ends in punctuation
    body = body.lstrip(rule["symbol"]).strip()
    if not body:
        return None
    gap = " " if rule["space"] else ""
    if rule["where"] == "suffix":
        return f"{body}{gap}{rule['symbol']}"
    return f"{rule['symbol']}{gap}{body}"


def _dedupe_model_echo(target: str, result: str) -> str:
    """'Rohit @Rohit' for target 'Rohit': the model kept the original and added the answer."""
    clean_target = re.sub(r"[\s.!?,;:]+$", "", target.strip())
    out = result.strip()
    if not clean_target or len(out) <= len(clean_target):
        return out
    head = out[:len(clean_target)]
    tail = out[len(clean_target):].strip(" ,;:-\u2013\u2014\n")
    if head.casefold() == clean_target.casefold() and tail and clean_target.casefold() in tail.casefold():
        return tail
    return out


def _phonetic(word: str) -> str:
    w = re.sub(r"[^a-z]", "", word.casefold())
    if not w:
        return ""
    w = re.sub(r"(?:ssion|sion|tion|shun|shon|shan|shion|tian)", "X", w)
    w = w.replace("ph", "f").replace("ck", "k").replace("sh", "X").replace("v", "w").replace("z", "s")
    w = w.replace("qu", "k").replace("q", "k").replace("c", "k").replace("d", "t")  # 'code' ~ 'quote', 'bolt' ~ 'bold'
    head, tail = w[0], re.sub(r"[aeiouywh]", "", w[1:])
    out = head + tail
    return re.sub(r"(.)\1+", r"\1", out)


def _keyword_variant(word: str, keyword: str) -> bool:
    """'mentioned' / 'mentions' / 'Mansion' heard for the keyword 'mention'."""
    a, b = word.casefold(), keyword.casefold()
    if a == b:
        return True
    if len(b) < 4 or not a.isalpha():
        return False
    if a in (b + "s", b + "es", b + "ed", b + "d", b + "ing"):
        return True
    import difflib

    if difflib.SequenceMatcher(None, a, b).ratio() >= 0.85:
        return True
    pa, pb = _phonetic(a), _phonetic(b)
    return len(a) >= 4 and pa == pb and pa[:1] == pb[:1] and abs(len(a) - len(b)) <= 3


def _span_matches(span_words: list[str], keyword: str) -> bool:
    """Do these heard words stand for `keyword`? Word by word, or run together."""
    kw_words = [w for w in re.split(r"[\s\-]+", keyword.strip()) if w]
    if not kw_words or not span_words:
        return False
    if len(span_words) == len(kw_words) and all(_keyword_variant(a, b) for a, b in zip(span_words, kw_words)):
        return True
    joined, kw_joined = "".join(span_words).casefold(), "".join(kw_words).casefold()
    if len(kw_joined) < 5:
        return False
    import difflib

    # Run together, the heard words must be nearly the whole keyword ('emailsignof' ~
    # 'emailsignoff'), so a partial phrase like 'translate in' never stands for 'translate hindi'.
    return difflib.SequenceMatcher(None, joined, kw_joined).ratio() >= 0.9


def _closer_keyword(heard: list[str], key: str, keys: list[str]) -> bool:
    """Another of the user's keywords fits the heard words better ('bullets' is 'bullet',
    not 'bold'), so this one must not claim them."""
    import difflib

    def score(k: str) -> float:
        kw = [w for w in re.split(r"[\s\-]+", k) if w]
        if len(kw) > len(heard):
            return 0.0
        part = heard[:len(kw)]
        if _norm(" ".join(part)) == _norm(k):
            return 2.0
        if not _span_matches(part, k):
            return 0.0
        return difflib.SequenceMatcher(None, "".join(part).casefold(), "".join(kw).casefold()).ratio()

    mine = score(key)
    return any(score(k) > mine for k in keys if k != key)


def normalise_keywords(text: str, keywords: list[str], trigger_word: str = DEFAULT_TRIGGER_WORD) -> str:
    """Repairs how Dictate writes '<trigger> <keyword>' before matching, for ANY keyword
    (one word or several): 'WhisperMENTION Rohit' -> 'Whisper mention Rohit',
    'Whisper Mansion Venkatesh' -> 'Whisper mention Venkatesh', 'Whisper short replay'
    -> 'Whisper short reply', 'Whispershort reply' -> 'Whisper short reply'.
    Only the words right after the trigger are touched, and only when they sound like
    a keyword, so ordinary speech is left alone."""
    if not text or not keywords:
        return text
    keys = sorted({k.strip() for k in keywords if k and k.strip()}, key=lambda k: (-len(k.split()), -len(k)))
    aliases = [a for a in trigger_aliases(trigger_word) if " " not in a]
    if not keys or not aliases:
        return text
    alias_re = "|".join(re.escape(a) for a in sorted(aliases, key=len, reverse=True))
    word = r"[^\W\d_]+"
    for key in keys:
        n = len([w for w in re.split(r"[\s\-]+", key) if w])
        for extra in (0, 1):  # a keyword can also be heard as one more word ('men shun')
            count = n + extra
            if count > 4:
                continue
            span = word + rf"(?:[\s,\-]+{word}){{{count - 1}}}" if count > 1 else word
            pattern = re.compile(rf"(?<!\w)(?P<t>{alias_re})(?P<sep>{_SEP})?(?P<span>{span})(?!\w)", re.IGNORECASE)

            def fix(match: re.Match, key=key, n=n, extra=extra) -> str:
                if not match.group("sep"):
                    # Glued ('WhisperMENTION', 'Whispershort reply'): find the trigger spelling
                    # whose remainder is exactly the keyword.
                    glued = match.group("t") + match.group("span")
                    for alias in sorted(aliases, key=len, reverse=True):
                        if glued.casefold().startswith(alias):
                            rest = glued[len(alias):]
                            if rest and _norm(rest) == _norm(key):
                                return f"{glued[:len(alias)]} {rest}"
                    return match.group(0)
                heard = [w for w in re.split(r"[\s,\-]+", match.group("span")) if w]
                if _norm(" ".join(heard[:n])) == _norm(key):
                    return match.group(0)  # already the keyword (any extra word is the payload)
                if extra:
                    import difflib

                    joined, kw_joined = "".join(heard).casefold(), re.sub(r"[\s\-]+", "", key).casefold()
                    if difflib.SequenceMatcher(None, joined, kw_joined).ratio() < 0.8:
                        return match.group(0)
                if _span_matches(heard, key) and not _closer_keyword(heard, key, keys):
                    return f"{match.group('t')} {key}"
                return match.group(0)

            text = pattern.sub(fix, text)
        # A keyword that names a symbol ('hashtag', 'at the rate', 'star') can come back
        # from Dictate already as the symbol: 'Whisper, #HydTechMeetup' -> 'Whisper hashtag HydTechMeetup'.
        sym = SYMBOLS.get(_norm(key).replace("-", " "), "")
        if len(sym) == 1 and not sym.isalnum() and sym not in ".,;:!?'\" ()[]/\\-_=":
            text = re.sub(rf"(?<!\w)(?P<t>{alias_re})(?:{_SEP})?{re.escape(sym)}(?=\w)",
                          lambda m, key=key: f"{m.group('t')} {key} ", text, flags=re.IGNORECASE)
    return text


def magic_keywords(commands: list[dict] | None) -> list[str]:
    return [k for k, _ in _magic_items(commands or [])]


def count_commands(text: str, *, snippets: list[dict] | None = None, commands: list[dict] | None = None,
                   trigger_word: str = DEFAULT_TRIGGER_WORD) -> int:
    """How many '<trigger> <command>' phrases the text holds (snippets, Magic Words, built-ins)."""
    if not text:
        return 0
    text = normalise_keywords(text, magic_keywords(commands), trigger_word)
    trig = _trigger_pattern(trigger_word)
    names = [k for k, _ in _magic_items(commands or [])] + [k for k, _ in _snippet_pairs(snippets or [])]
    names += [n for n, _ in BUILTIN_PREFIXES]
    if not names:
        return 0
    alternatives = "|".join(_words_pattern(n) for n in sorted(names, key=len, reverse=True))
    return len(re.findall(rf"{trig}(?:{alternatives})(?!\w)", text + " ", re.IGNORECASE))


def apply_magic_words(text: str, commands: list[dict], trigger_word: str = DEFAULT_TRIGGER_WORD,
                      run: Callable[[str, str], str] | None = None,
                      _store: list[str] | None = None) -> str:
    """`<trigger> <keyword> <text…>` -> run(instruction, text…). The text runs to the
    next trigger or the end. A keyword with nothing after it uses the words said
    before it in the same take. Simple symbol rules (an @ in front, no full stop)
    are applied exactly, without the model."""
    if not text or not commands:
        return text
    items = _magic_items(commands)
    if not items:
        return text
    text = normalise_keywords(text, [k for k, _ in items], trigger_word)
    items.sort(key=lambda p: -len(p[0]))
    lookup = {_norm(k): ins for k, ins in items}
    alternatives = "|".join(_words_pattern(k) for k, _ in items)
    trig = _trigger_pattern(trigger_word)
    pattern = re.compile(
        rf"{trig}(?P<t>{alternatives})(?!\w)[\s,:.]*(?P<rest>(?:(?!{trig}).)*)",
        re.IGNORECASE | re.DOTALL,
    )
    match = pattern.search(text)
    if match is None:
        return text
    out: list[str] = []
    pos = 0
    for match in pattern.finditer(text):
        ins = lookup.get(_norm(match.group("t")))
        rest = (match.group("rest") or "").strip()
        before = text[pos:match.start()]
        if not ins:
            out.append(before + match.group(0))
            pos = match.end()
            continue
        target = restore_protected(rest, _store or [])
        if not target:
            target = restore_protected(before.strip(), _store or [])
            before = ""
        if not target:
            out.append(before + match.group(0))
            pos = match.end()
            continue
        result = run_simple_rule(ins, target)
        if result is None and run is not None:
            try:
                result = run(ins, target)
            except Exception:
                result = None
            if result:
                result = _dedupe_model_echo(target, result)
        if not result:
            out.append(before + match.group(0))
        else:
            out.append(before + _protect(result.strip(), _store))
        pos = match.end()
    out.append(text[pos:])
    return re.sub(r"[ \t]{2,}", " ", "".join(out)).strip()


# --------------------------------------------------------------------------- full stops

_LAST_TOKEN_NO_DOT = re.compile(
    r"(?:^|\s)(?:[@#][\w.\-]+|\S+@\S+\.\w+|(?:https?://|www\.)\S+|\S+\.(?:com|in|org|net|io|dev|co)(?:/\S*)?)\.$",
    re.IGNORECASE)
FRAGMENT_MAX_WORDS = 3


def trim_fragment_period(text: str) -> str:
    """Dictate ends every take with a full stop, even 'Next Tuesday.' or 'Rohit.'
    Drop that one trailing full stop when the take is a short fragment (3 words or
    fewer, no other sentence end) or ends with an @mention, #tag, email or link.
    Real sentences keep theirs; '...', '?' and '!' are never touched."""
    if not text:
        return text
    stripped = text.rstrip()
    if not stripped.endswith(".") or stripped.endswith(".."):
        return text
    if _LAST_TOKEN_NO_DOT.search(stripped):
        return stripped[:-1]
    body = stripped[:-1]
    if "\n" in body or re.search(r"[.!?\u3002\u0964](?:\s|$)", body):
        return text  # more than one sentence: leave the punctuation alone
    if len(body.split()) <= FRAGMENT_MAX_WORDS:
        return body
    return text


def _unglue_write(text: str, trigger_word: str) -> str:
    """'Whisperite email address …' -> 'Whisper write email address …'.

    Recognisers sometimes run the trigger and "write" together. Only touched when a
    built-in noun (email, URL, link, spelling) follows, so ordinary words are safe.
    """
    if not text:
        return text
    alts = "|".join(re.escape(a) for a in _trigger_names(trigger_word) if " " not in a)
    if not alts:
        return text
    return re.sub(rf"(?<!\w)({alts})(?:w?r?ite|right)(?=[\s,]+(?:e-?mail|url|link|spell))",
                  r"\1 write", text, flags=re.IGNORECASE)


def transform(text: str, *, snippets: list[dict] | None = None, commands: list[dict] | None = None,
              trigger_word: str = DEFAULT_TRIGGER_WORD, llm: Callable[[str, str], str | None] | None = None,
              magic_run: Callable[[str, str], str] | None = None,
              protect: list[str] | None = None) -> str:
    """Apply built-ins, then custom snippets, then Magic Words. The trigger word is consumed.

    Pass `protect=[]` to get expansions wrapped in sentinels (so later clean-up can't
    touch them); call `restore_protected(text, protect)` afterwards.
    """
    store = protect if protect is not None else []
    text = _unglue_write(text, trigger_word)
    text = apply_builtins(text, trigger_word, llm=llm, _store=store)
    text = expand_snippets(text, snippets or [], trigger_word, _store=store)
    text = apply_magic_words(text, commands or [], trigger_word, run=magic_run, _store=store)
    text = re.sub(r"[ \t]{2,}", " ", text)
    if protect is None:
        text = restore_protected(text, store)
    return text
