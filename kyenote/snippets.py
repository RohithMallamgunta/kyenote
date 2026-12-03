"""Back-compat wrapper. Transformers own snippet expansion now."""

from __future__ import annotations

from kyenote.transformers import expand_snippets as _expand


def expand_snippets(text: str, snippets: list[dict], trigger_word: str = "Whisper") -> str:
    return _expand(text, snippets, trigger_word=trigger_word)
