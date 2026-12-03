"""Regression tests replaying Rohith's live Transformers bug (v3, 28 Nov 2026).

Trigger 'Whisper', snippets 'My full name', 'my email address', 'My Phone Number'.
Every take came out as 'Whisper alex.author@example.com\\nHEY email address.'
"""

import pytest

from kyenote.dictionary import apply_corrections, new_entry, sanitize_dictionary, word_diffs, safe_autolearn_pairs
from kyenote.transformers import (
    apply_magic_words,
    expand_snippets,
    has_trigger,
    restore_protected,
    transform,
)

SNIPPETS = [
    {"kind": "snippet", "trigger": "My full name", "expansion": "Rohith Mallamgunta"},
    {"kind": "snippet", "trigger": "my email address", "expansion": "alex.author@example.com"},
    {"kind": "snippet", "trigger": "My Phone Number", "expansion": "9000012345"},
]


@pytest.mark.parametrize("spoken,expected", [
    ("Whisper my full name", "Rohith Mallamgunta"),
    ("Whisper my email address", "alex.author@example.com"),
    ("Whisper my phone number", "9000012345"),
    ("Whisper My Full Name.", "Rohith Mallamgunta"),
    ("Whisper, my email address.", "alex.author@example.com"),
    ("whisper, uh, my phone number", "9000012345"),
    ("WHISPER MY PHONE NUMBER.", "9000012345"),          # ALL CAPS style rule
    ("Whisper my-email address", "alex.author@example.com"),
    ("Wisper my full name", "Rohith Mallamgunta"),        # common mis-hearing
])
def test_each_keyword_gets_its_own_expansion_and_trigger_is_consumed(spoken, expected):
    out = expand_snippets(spoken, SNIPPETS, "Whisper")
    assert out == expected
    assert "whisper" not in out.casefold()
    assert "\n" not in out and "HEY" not in out


def test_snippet_inside_a_sentence_replaces_only_that_phrase():
    out = transform("Please call me on Whisper my phone number tomorrow.", snippets=SNIPPETS,
                    trigger_word="Whisper")
    assert out == "Please call me on 9000012345 tomorrow."
    out = transform("My name is Whisper my full name and my mail is Whisper my email address.",
                    snippets=SNIPPETS, trigger_word="Whisper")
    assert out == "My name is Rohith Mallamgunta and my mail is alex.author@example.com"


def test_other_trigger_names_are_ordinary_words():
    assert expand_snippets("Kyenote my phone number", SNIPPETS, "Whisper") == "Kyenote my phone number"
    assert expand_snippets("I whisper to myself", SNIPPETS, "Whisper") == "I whisper to myself"
    assert expand_snippets("Send my phone number", SNIPPETS, "Whisper") == "Send my phone number"


@pytest.mark.parametrize("trigger", ["Kyenote", "Murmur", "Trigger", "Whisper"])
def test_only_whisper_fires_whatever_the_saved_word(trigger):
    # v5 (Rohith): Whisper is the only trigger word. A leftover saved word changes nothing.
    assert transform("Whisper my full name", snippets=SNIPPETS, trigger_word=trigger) == "Rohith Mallamgunta"
    if trigger != "Whisper":
        heard = f"{trigger} my full name"
        assert transform(heard, snippets=SNIPPETS, trigger_word=trigger) == heard


def test_kyenote_is_no_longer_a_trigger_word():
    # v5 (Rohith): only Whisper; Kyenote and its mis-hearings are plain words.
    from kyenote.settings import Settings
    from kyenote.transformers import TRIGGER_WORDS
    assert TRIGGER_WORDS == ("Whisper",)
    assert Settings(trigger_word="Kyenote").normalised().trigger_word == "Whisper"
    assert Settings().trigger_word == "Whisper"
    for heard in ("Keynote my full name", "Key note, my full name", "kynote my full name"):
        assert transform(heard, snippets=SNIPPETS, trigger_word="Whisper") == heard


def test_builtins_replace_only_their_phrase():
    out = transform("Mail me at Whisper write email address rohith at gmail dot com. Thanks.",
                    trigger_word="Whisper")
    assert out == "Mail me at rohith@gmail.com. Thanks."
    out = transform("The total is Whisper do math twenty five plus seventeen rupees.", trigger_word="Whisper")
    assert out == "The total is 42 rupees."
    out = transform("Open Whisper write URL sarvam dot ai slash docs", trigger_word="Whisper")
    assert out == "Open https://sarvam.ai/docs"
    out = transform("Whisper write spelling capital r o h i t h", trigger_word="Whisper")
    assert out.replace(" ", "") in ("Rohith", "ROHITH")


def test_builtin_email_already_formatted_by_sarvam():
    # Sarvam's clean-up may already have written the address.
    assert transform("Whisper write email address rohith@gmail.com.", trigger_word="Whisper") == "rohith@gmail.com"


def test_magic_words_run_with_instruction_and_text():
    calls = []

    def run(instruction, text):
        calls.append((instruction, text))
        return text.upper()

    cmds = [{"kind": "magic", "keyword": "shout", "instruction": "Make it upper case.", "feasible": True}]
    out = transform("Whisper shout we shipped today", commands=cmds, trigger_word="Whisper", magic_run=run)
    assert out == "WE SHIPPED TODAY"
    assert calls == [("Make it upper case.", "we shipped today")]
    # Keyword at the end applies to what was said before it.
    calls.clear()
    out = apply_magic_words("we shipped today. Whisper shout", cmds, "Whisper", run=run)
    assert out == "WE SHIPPED TODAY."
    # Pending / rejected Magic Words never run.
    calls.clear()
    pending = [{"kind": "magic", "keyword": "shout", "instruction": "x", "pending": True}]
    assert transform("Whisper shout hi", commands=pending, trigger_word="Whisper", magic_run=run) == "Whisper shout hi"
    assert calls == []


def test_magic_word_receives_snippet_expansion_not_sentinels():
    seen = []
    cmds = [{"kind": "magic", "keyword": "formal", "instruction": "Formal.", "feasible": True}]
    transform("Whisper formal call Whisper my phone number", snippets=SNIPPETS, commands=cmds,
              trigger_word="Whisper", magic_run=lambda i, t: seen.append(t) or t)
    assert seen and "\ue000" not in seen[0] and "9000012345" in seen[0]


def test_protected_expansions_survive_dictionary_corrections():
    store = []
    text = transform("Whisper my email address", snippets=SNIPPETS, trigger_word="Whisper", protect=store)
    entries = [new_entry("spelling", misspelling="gmail", correction="Gmail")]
    text, _ = apply_corrections(text, entries)
    assert restore_protected(text, store) == "alex.author@example.com"


def test_has_trigger():
    assert has_trigger("whisper, my email", "Whisper")
    assert not has_trigger("nothing here", "Whisper")


# ----------------------------------------------------------------- leak: auto-learn

def test_autolearn_never_learns_from_a_field_with_other_text():
    # What happened: the field held other text, and the diff learned
    # 'my' -> 'Alex.author@example.com\nHEY' and 'full' -> 'CAN'.
    inserted = "Whisper My email address."
    field = "Whisper Alex.author@example.com\nHEY email address."
    assert safe_autolearn_pairs(inserted, field) == []
    inserted = "Whisper my full name."
    field = "hey can u send me the report by tmrw, its kinda urgent. thanks Whisper my full name."
    assert safe_autolearn_pairs(inserted, field) == []


def test_autolearn_keeps_real_typo_fixes():
    assert safe_autolearn_pairs("Thanks Rohit, see you Friday.", "Thanks Rohith, see you Friday.") == [("Rohit", "Rohith")]


def test_sanitize_drops_garbage_learned_entries():
    bad = [
        new_entry("spelling", misspelling="my", correction="Alex.author@example.com\nHEY"),
        new_entry("spelling", misspelling="full", correction="CAN"),
        new_entry("spelling", misspelling="Rohit", correction="Rohith"),
        new_entry("word", word="Kyenote"),
    ]
    bad[1]["auto"] = True
    kept = sanitize_dictionary(bad)
    words = [e["word"] for e in kept]
    assert "Rohith" in words and "Kyenote" in words
    assert all("\n" not in w for w in words) and "CAN" not in words


def test_corrections_never_insert_newlines():
    entries = [{"kind": "spelling", "word": "x\nHEY", "misspelling": "my", "correction": "x\nHEY", "sounds_like": ["my"]}]
    out, _ = apply_corrections("my phone", entries)
    assert out == "my phone"
