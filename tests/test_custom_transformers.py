"""Custom Transformers (Magic Words) work for ANY keyword, not just 'mention'.

Mirrors the live verification in scripts/live_transformers.py: glued, misheard and
capitalised keywords after the trigger, multi-word keywords, the symbol form Dictate
writes for 'hashtag', and no false positives on ordinary speech.
"""
from __future__ import annotations

import pytest

from kyenote import llm
from kyenote.dictation import DictationSession
from kyenote.transformers import count_commands, normalise_keywords, transform


def magic(keyword, instruction="Do the thing", **kw):
    return dict({"kind": "magic", "keyword": keyword, "instruction": instruction, "feasible": True}, **kw)


KEYWORDS = ["hashtag", "bold", "caps", "quote", "bullet", "formal", "email sign-off", "translate hindi",
            "short reply"]


@pytest.mark.parametrize("spoken,expected", [
    # glued to the trigger (Dictate does this)
    ("WhisperCAPS naku telusu", "Whisper caps naku telusu"),
    ("WhisperHASHTAG launch day", "Whisper hashtag launch day"),
    ("Whispershort reply ok", "Whisper short reply ok"),
    ("WhisperTRANSLATE hindi the meeting", "Whisper translate hindi the meeting"),
    # misheard keywords
    ("Whisper bowled Ravi Teja", "Whisper bold Ravi Teja"),
    ("Whisper cups naku telusu", "Whisper caps naku telusu"),
    ("Whisper quotes Sowmya said", "Whisper quote Sowmya said"),
    ("Whisper code, Sowmya said", "Whisper quote, Sowmya said"),
    ("Whisper bullets milk, eggs", "Whisper bullet milk, eggs"),
    ("Whisper formally bro send it", "Whisper formal bro send it"),
    ("Whisper hash tag launch day", "Whisper hashtag launch day"),
    # multi-word keywords misheard
    ("Whisper short replay hi", "Whisper short reply hi"),
    ("Whisper email sign of Please", "Whisper email sign-off Please"),
    ("Whisper translate in Hindi the meeting", "Whisper translate hindi the meeting"),
    # Dictate already wrote the symbol for the keyword
    ("Whisper, #HYDTECHMEETUP", "Whisper hashtag HYDTECHMEETUP"),
])
def test_any_keyword_is_repaired_after_the_trigger(spoken, expected):
    assert normalise_keywords(spoken, KEYWORDS, "Whisper").casefold() == expected.casefold()


@pytest.mark.parametrize("spoken,keywords", [
    ("Whisper shout we shipped", ["short reply", "shout"]),
    ("Whisper motion picture", ["mention"]),
    ("Whisper cat videos", ["quote"]),
    ("Whisper translate in Hindi", ["translate"]),
    ("I want the bold one and caps too", KEYWORDS),
])
def test_ordinary_speech_is_not_turned_into_a_keyword(spoken, keywords):
    out = normalise_keywords(spoken, keywords, "Whisper")
    assert out.split()[1:] == spoken.split()[1:] or out == spoken


def test_output_is_only_the_transformed_text():
    cmds = [magic("bold", "Wrap the text in ** on both sides")]
    seen = []

    def run(instruction, text):
        seen.append(text)
        return f"**{text}**"

    for spoken in ("Whisper bold Ravi Teja joined", "WhisperBOLD Ravi Teja joined", "Wisper Bold Ravi Teja joined",
                   "Whisper bowled Ravi Teja joined"):
        assert transform(spoken, commands=cmds, trigger_word="Whisper", magic_run=run) == "**Ravi Teja joined**"
    assert set(seen) == {"Ravi Teja joined"}


def test_multi_word_keyword_with_telugu_payload():
    cmds = [magic("short reply", "Write a short reply to this message in the same language")]
    out = transform("Whisper short replay రేపు మీటింగ్ కి వస్తావా?", commands=cmds, trigger_word="Whisper",
                    magic_run=lambda i, t: "తప్పకుండా వస్తాను!" if t == "రేపు మీటింగ్ కి వస్తావా?" else t)
    assert out == "తప్పకుండా వస్తాను!"


def test_not_feasible_or_pending_items_never_fire():
    cmds = [magic("spotify", feasible=False), magic("mail boss", pending=True)]
    for spoken in ("Whisper spotify play something", "Whisper mail boss hello"):
        assert count_commands(spoken, commands=cmds, trigger_word="Whisper") == 0
        out = transform(spoken, commands=cmds, trigger_word="Whisper",
                        magic_run=lambda *_: (_ for _ in ()).throw(AssertionError("must not run")))
        assert "spotify" in out or "mail boss" in out


class _Reply:
    def __init__(self, content):
        self.content = content


class _Client:
    def __init__(self, content):
        self.content = content

    def chat(self, *_a, **_k):
        return _Reply(self.content)


def test_quotes_are_kept_when_the_instruction_asks_for_them():
    ins = "Wrap the text in double quotation marks."
    assert llm.run_magic_word(_Client('"Sowmya said she will join"'), ins, "x") == '"Sowmya said she will join"'
    # other instructions still lose stray wrapping quotes
    assert llm.run_magic_word(_Client('"Please send it."'), "Make it formal", "x") == "Please send it."


@pytest.mark.parametrize("instruction,reply,expected", [
    ("Wrap it in double quotes and do not add a full stop.", '"Saumya said she will join."',
     '"Saumya said she will join"'),
    ("One hashtag. No full stop.", "#HydTech.", "#HydTech"),
    ("Make it formal.", "Please send it.", "Please send it."),
    ("No full stop.", "Hi there. Bye now", "Hi there. Bye now"),
])
def test_no_full_stop_in_the_instruction_is_respected(instruction, reply, expected):
    assert llm.run_magic_word(_Client(reply), instruction, "x") == expected


def test_transformer_output_is_typed_exactly_without_trimming():
    cmds = [magic("formal", "Rewrite formally")]
    s = DictationSession(None, language="en-IN", mode="codemix", style=None, vocabulary=None, recorder=None,
                         trigger_word="Whisper", magic_words=cmds,
                         magic_run=lambda i, t: "Please send me the file.")
    text, _ = s.finish_text("Whisper formal bro send file", "Whisper formal bro send file")
    assert text == "Please send me the file."


def test_add_path_saves_only_approved(qapp_or_skip):
    from kyenote.settings import Settings
    from kyenote.ui.main_window import MainWindow

    settings = Settings()
    settings.magic_words = []
    win = MainWindow(settings, [], lambda: 0.0)
    asked = []
    win.test_transformer.connect(asked.append)
    for key, ok in (("bold", True), ("spotify", False)):
        win.magic_key.setText(key)
        win.magic_ins.setPlainText("Wrap in **" if ok else "Play this song on Spotify")
        win._add_magic()
        assert asked[-1].startswith(f"__judge__\n{key}\n")
        win.magic_judged(key, ok, "reason")
    saved = [m["keyword"] for m in settings.magic_words]
    assert saved == ["bold"] and settings.magic_words[0]["feasible"] is True


@pytest.fixture
def qapp_or_skip():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])
