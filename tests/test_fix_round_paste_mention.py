"""Fix round (Rohith's Windows report): stale clipboard paste, paste that never lands,
the 'mention' Magic Word, random full stops, shortcut dying after idle, the optional
Sarvam clean-up, the floating bar and the small listening pill."""

from __future__ import annotations

import heapq
import itertools
import time

import httpx
import numpy as np
import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from kyenote import llm
from kyenote.dictation import DictationSession
from kyenote.hotkey import ChordEngine, HotkeyService, REFRESH_EVERY_S
from kyenote.paste import PasteRoutine, fallback_message
from kyenote.settings import Settings
from kyenote.transformers import (count_commands, normalise_keywords, run_simple_rule, transform,
                                  trim_fragment_period)
from kyenote.win.focus import FocusInfo
from tests.helpers import chat_body, client_with

USER = "copied for the other app"


def qapp():
    return QApplication.instance() or QApplication([])


# =========================================================== 1/2. paste
class SimOS:
    def __init__(self, clip=USER):
        self.now = 0
        self.clip = clip
        self.seq = 1
        self.inserted: list[str] = []
        self.field = "existing text"
        self.paste_works = True
        self.hostile = None  # a foreign app that rewrites the clipboard whenever we set it
        self._q, self._n = [], itertools.count()
        self.fg = FocusInfo(hwnd=10, focus=11, focus_class="Chrome_RenderWidgetHostHWND", process="chrome.exe")

    def write(self, value):
        self.clip = value
        self.seq += 1

    def after(self, ms, fn):
        heapq.heappush(self._q, (self.now + ms, next(self._n), fn))

    def run(self, ms=10000):
        end = self.now + ms
        while self._q and self._q[0][0] <= end:
            t, _, fn = heapq.heappop(self._q)
            self.now = t
            fn()
        self.now = end


class SimPort:
    def __init__(self, os_, probe=True):
        self.os = os_
        self.probe_enabled = probe
        self.remembered = []
        self.pastes = 0

    def own_insert(self, text): return False
    def foreground(self): return self.os.fg
    def em_replace(self, hwnd, text): return False
    def snapshot(self): return self.os.clip

    def set_text(self, text):
        self.os.write(text)
        if self.os.hostile is not None:
            self.os.write(self.os.hostile)
        return self.os.clip == text

    def clipboard_text(self): return self.os.clip
    def restore(self, snap): self.os.write(snap)
    def sequence(self): return self.os.seq
    def modifiers_held(self): return False

    def send_paste(self):
        self.pastes += 1
        if self.os.paste_works:
            self.os.inserted.append(self.os.clip)
            self.os.field += self.os.clip
        return True

    def type_text(self, text):
        self.os.inserted.append(text)
        return True

    def field_probe(self):
        return self.os.field if self.probe_enabled else None

    def after(self, ms, fn): self.os.after(ms, fn)
    def remember(self, text, reason): self.remembered.append((text, reason))


def do_paste(os_, routine, text):
    results = []
    routine.insert(text, os_.fg, results.append)
    os_.run(10000)
    assert len(results) == 1
    return results[0]


def test_clipboard_that_cannot_be_set_types_the_text_instead_of_pasting_an_old_copy():
    os_ = SimOS()
    port = SimPort(os_)
    os_.hostile = "an item from a few copies ago"
    result = do_paste(os_, PasteRoutine(port), "My dictation")
    assert port.pastes == 0, "Ctrl+V must not be sent when the clipboard does not hold our text"
    assert os_.inserted == ["My dictation"] and result.method == "typed"


def test_clipboard_rewritten_before_ctrl_v_aborts_instead_of_pasting_the_old_copy():
    os_ = SimOS()
    port = SimPort(os_)
    held = {"n": 3}

    def modifiers():
        if held["n"]:
            held["n"] -= 1
            os_.write("an item from a few copies ago")  # phone sync / clipboard manager
            os_.hostile = "an item from a few copies ago"
            return True
        return False
    port.modifiers_held = modifiers
    result = do_paste(os_, PasteRoutine(port), "My dictation")
    assert port.pastes == 0 and os_.inserted == []
    assert not result.ok and result.reason in ("clipboard_busy", "send_failed")
    assert port.remembered and port.remembered[0][0] == "My dictation"  # kept in Kyenote → Clipboard


def test_restore_never_overwrites_a_newer_copy_even_with_the_same_text():
    os_ = SimOS()
    port = SimPort(os_)
    routine = PasteRoutine(port)
    results = []
    routine.insert("Same words", os_.fg, results.append)
    os_.run(500)
    os_.write("Same words")  # the user copies identical text after the paste
    os_.run(10000)
    assert results[0].ok
    assert os_.clip == "Same words", "the user's newer copy must survive"


def test_users_clipboard_restored_after_a_normal_paste():
    os_ = SimOS()
    port = SimPort(os_)
    result = do_paste(os_, PasteRoutine(port), "Hello there")
    assert result.ok and result.method == "ctrl_v"
    assert os_.inserted == ["Hello there"] and os_.clip == USER


def test_paste_that_changes_nothing_is_retried_once_then_left_on_clipboard_with_notice():
    os_ = SimOS()
    os_.paste_works = False
    port = SimPort(os_)
    result = do_paste(os_, PasteRoutine(port), "Lost words")
    assert port.pastes == 2, "one retry, no more"
    assert not result.ok and result.reason == "not_landed"
    assert fallback_message(result) == "Couldn't type it, press Ctrl+V"
    assert os_.clip == "Lost words", "text stays on the clipboard (no restore) for a manual Ctrl+V"
    assert port.remembered == [("Lost words", "not_landed")]


def test_retry_succeeds_when_the_second_ctrl_v_lands():
    os_ = SimOS()
    os_.paste_works = False
    port = SimPort(os_)
    original = port.send_paste

    def flaky():
        if port.pastes == 1:
            os_.paste_works = True
        return original()
    port.send_paste = flaky
    result = do_paste(os_, PasteRoutine(port), "Second time lucky")
    assert result.ok and os_.inserted == ["Second time lucky"] and os_.clip == USER


def test_unreadable_field_behaves_exactly_as_before():
    os_ = SimOS()
    os_.paste_works = False  # we can't see the field, so we can't know; no retry, no double paste
    port = SimPort(os_, probe=False)
    result = do_paste(os_, PasteRoutine(port), "Words")
    assert result.ok and port.pastes == 1


def test_consecutive_dictations_never_paste_each_other_or_the_user_copy():
    os_ = SimOS()
    port = SimPort(os_)
    routine = PasteRoutine(port)
    for text in ("one", "two", "three"):
        do_paste(os_, routine, text)
    assert os_.inserted == ["one", "two", "three"] and os_.clip == USER


# =========================================================== 3. mention Magic Word
MENTION = [{"kind": "magic", "keyword": "mention", "feasible": True,
            "instruction": "Add an @ symbol (at the rate symbol) without a space in front of the text I dictated. "
                           "Don't add a full stop after the name."}]


def never_called(*_a):
    raise AssertionError("simple rules must not call the model")


@pytest.mark.parametrize("spoken,expected", [
    ("Whisper mention Rohit.", "@Rohit"),
    ("Whisper, mention Rohith", "@Rohith"),
    ("WhisperMENTION Rohit", "@Rohit"),               # glued (seen live)
    ("WISPAMention Priya.", "@Priya"),               # 'whisper' heard as WISPA, glued (seen live)
    ("Whisper Mansion Venkatesh.", "@Venkatesh"),    # 'mention' heard as Mansion (seen live)
    ("Whisper MENTION Lakshminarayana.", "@Lakshminarayana"),
    ("Whisper mentioned Ananya", "@Ananya"),
    ("Whisper mention Sai Krishna.", "@Sai Krishna"),
    ("Whisper mention Sowmya Reddy", "@Sowmya Reddy"),
])
def test_mention_is_exact_and_deterministic(spoken, expected):
    out = transform(spoken, commands=MENTION, trigger_word="Whisper", magic_run=never_called)
    assert out == expected


def test_mention_inside_a_sentence_keeps_the_sentence():
    out = transform("Thanks for the review Whisper mention Rohit", commands=MENTION, trigger_word="Whisper",
                    magic_run=never_called)
    assert out == "Thanks for the review @Rohit"


def test_word_mention_without_trigger_is_left_alone():
    text = "I will mention Rohit in the meeting."
    assert transform(text, commands=MENTION, trigger_word="Whisper", magic_run=never_called) == text


def test_official_trigger_fires_even_when_another_word_is_selected():
    # Whisper always expands, even if an old saved word is something else
    # (including a leftover "Kyenote" setting from older installs).
    out = transform("Whisper mention Rohit", commands=MENTION, trigger_word="Kyenote", magic_run=never_called)
    assert out == "@Rohit"


def test_kyenote_spoken_as_trigger_does_not_fire():
    # Kyenote was removed as a trigger word on purpose (round 6) and must stay inert.
    text = "Kyenote mention Rohit"
    assert transform(text, commands=MENTION, trigger_word="Whisper", magic_run=never_called) == text


@pytest.mark.parametrize("instruction,text,expected", [
    ("put @ before the name", "Rohit.", "@Rohit"),
    ("Add at the rate sign in front, no space, skip the full stop", "Priya", "@Priya"),
    ("prefix a hashtag", "launch day.", "#launch day"),
    ("add the at symbol at the end", "Rohit", "Rohit@"),
])
def test_simple_rule_variants(instruction, text, expected):
    assert run_simple_rule(instruction, text) == expected


@pytest.mark.parametrize("instruction", [
    "Translate this into Hindi",
    "Rewrite the sentence before this in a formal tone.",
    "Add an @ in front and translate the name into Telugu",
])
def test_complex_rules_still_go_to_the_model(instruction):
    assert run_simple_rule(instruction, "Rohit") is None


def test_model_echo_is_removed():
    cmds = [{"kind": "magic", "keyword": "tagme", "feasible": True, "instruction": "Make it a Slack handle in camel case"}]
    out = transform("Whisper tagme Rohit", commands=cmds, trigger_word="Whisper", magic_run=lambda i, t: "Rohit @Rohit")
    assert out == "@Rohit"


def test_clean_up_dropped_the_keyword_so_raw_transcript_is_used():
    rec = _Recorder()
    s = DictationSession(None, language="en-IN", mode="codemix", style=None, vocabulary=None, recorder=rec,
                         trigger_word="Whisper", magic_words=MENTION, magic_run=never_called)
    text, _ = s.finish_text("Whisper Rohit", "WhisperMENTION Rohit")
    assert text == "@Rohit"


def test_normalise_and_count():
    assert normalise_keywords("WhisperMENTION Rohit", ["mention"], "Whisper") == "Whisper MENTION Rohit"
    assert count_commands("Whisper Rohit", commands=MENTION, trigger_word="Whisper") == 0
    assert count_commands("WhisperMENTION Rohit", commands=MENTION, trigger_word="Whisper") == 1
    # ordinary words right after the trigger are not turned into the keyword
    assert normalise_keywords("Whisper motion picture", ["mention"], "Whisper") == "Whisper motion picture"


# =========================================================== 4. full stops
@pytest.mark.parametrize("text,expected", [
    ("Next Tuesday.", "Next Tuesday"),
    ("Rohit.", "Rohit"),
    ("The quarterly report.", "The quarterly report"),
    ("Ping @Rohit.", "Ping @Rohit"),
    ("Send it to rohith@example.com.", "Send it to rohith@example.com"),
    ("Open www.kyenote.app.", "Open www.kyenote.app"),
    ("I will send the report by tomorrow evening.", "I will send the report by tomorrow evening."),
    ("Hi. How are you.", "Hi. How are you."),
    ("Wait...", "Wait..."),
    ("Really?", "Really?"),
    ("Great!", "Great!"),
    ("", ""),
])
def test_trailing_full_stop_only_on_real_sentences(text, expected):
    assert trim_fragment_period(text) == expected


# =========================================================== 6. Sarvam clean-up switch
class _Recorder:
    def __init__(self, seconds=2.0):
        n = int(16000 * seconds)
        self.pcm = (np.sin(np.arange(n) / 10) * 8000).astype("<i2").tobytes()
        self.level, self.error = 0.1, ""

    def start(self): return True
    def stop(self): return self.pcm

    @property
    def seconds(self): return len(self.pcm) / 32000


def _handler(log, text, chat_reply=None, chat_status=200):
    def handler(request):
        log.append(request.url.path)
        if request.url.path == "/v2/dictate":
            return httpx.Response(200, json={"text": text, "transcript": text, "usage": {"audio_duration_s": 2}})
        if request.url.path == "/v1/chat/completions":
            if chat_status != 200:
                return httpx.Response(chat_status, json={"error": {"code": "internal_server_error"}})
            return httpx.Response(200, json=chat_body(chat_reply or ""))
        return httpx.Response(404)
    return handler


def _session(handler, **kw):
    return DictationSession(client_with(handler), language="auto", mode="codemix", style=None, vocabulary=None,
                            recorder=_Recorder(), trigger_word="Whisper", **kw)


SAID = "um so I was thinking we we should meet on Friday at the office and discuss it"


def test_cleanup_off_is_the_old_behaviour_and_never_calls_the_model():
    log = []
    s = _session(_handler(log, SAID))
    s.begin()
    out = s.finish()
    assert "/v1/chat/completions" not in log
    assert out.text == SAID and not out.cleaned_by_sarvam


def test_cleanup_on_uses_the_cleaned_text():
    log = []
    cleaned = "I was thinking we should meet on Friday at the office and discuss it."
    s = _session(_handler(log, SAID, cleaned), sarvam_cleanup=True)
    s.begin()
    out = s.finish()
    assert log.count("/v1/chat/completions") == 1
    assert out.text == cleaned and out.cleaned_by_sarvam and "cleanup" in out.timings


@pytest.mark.parametrize("reply,status", [
    ("", 200),
    ("Sure! Here is the cleaned text: I was thinking we should meet on Friday.", 200),
    ("x " * 200, 200),
    ("", 500),
])
def test_cleanup_failure_or_bad_output_falls_back_silently(reply, status):
    log = []
    s = _session(_handler(log, SAID, reply, status), sarvam_cleanup=True)
    s.begin()
    out = s.finish()
    assert out.text == SAID and out.error is None and not out.cleaned_by_sarvam


def test_cleanup_skips_takes_with_a_command():
    log = []
    s = _session(_handler(log, "Whisper mention Rohit"), sarvam_cleanup=True, magic_words=MENTION,
                 magic_run=never_called)
    s.begin()
    out = s.finish()
    assert "/v1/chat/completions" not in log and out.text == "@Rohit"


def test_cleanup_timeout_returns_none_quickly():
    class Slow:
        def chat(self, *a, **k):
            time.sleep(3)
    started = time.perf_counter()
    assert llm.sarvam_cleanup(Slow(), "hello there friend", timeout_s=0.5) is None
    assert time.perf_counter() - started < 1.5


def test_settings_defaults():
    s = Settings().normalised()
    # v5 (Rohith): Sarvam clean-up is on for new users (older saved files keep theirs).
    assert s.sarvam_cleanup is True and s.show_bar is True and s.bar_pos == []
    s2 = Settings(bar_pos=["10", 20]).normalised()
    assert s2.bar_pos == [10, 20]
    assert Settings(bar_pos=[1]).normalised().bar_pos == []


# =========================================================== 5. shortcut after idle
def test_missed_key_up_no_longer_kills_the_shortcut():
    e = ChordEngine({"dictate": ["shift", "win"]}, guard=0)
    e.event("shift", True)
    assert "start:dictate" in e.event("win", True).actions
    # PC locked: the key-ups are never seen; on return the keys are not down any more
    e.prune(lambda k: False)
    fx = e.event("shift", True)
    assert "cancel:dictate" in fx.actions
    assert "start:dictate" in e.event("win", True).actions, "the next press works again"


def test_watchdog_decisions():
    hk = HotkeyService(lambda a: None, {"dictate": ["shift", "win"]})
    assert hk.watch(1000.0, locked=False, idle=True) == ""
    assert hk.watch(1010.0, locked=False, idle=True) == ""
    assert hk.watch(1100.0, locked=False, idle=True) == "resume"  # tick 90 s late: slept
    assert hk.watch(1110.0, locked=True, idle=True) == ""
    assert hk.watch(1120.0, locked=False, idle=True) == "unlock"
    t = 1120.0
    for _ in range(int(REFRESH_EVERY_S // 10) - 1):
        t += 10
        assert hk.watch(t, locked=False, idle=False) == ""  # never while a key is held
    t += 10
    assert hk.watch(t, locked=False, idle=True) == "periodic"


def test_after_reinstall_resets_stuck_keys_and_notifies():
    seen = []
    hk = HotkeyService(lambda a: None, {"dictate": ["shift", "win"]})
    hk.on_refresh = seen.append
    hk.engine.down |= {"shift", "win"}
    hk.engine.active = "dictate"
    hk.after_reinstall("unlock")
    assert not hk.engine.down and hk.engine.active is None and seen == ["unlock"] and hk.reinstalls == 1


def test_dead_hook_thread_is_restarted(monkeypatch):
    hk = HotkeyService(lambda a: None, {"dictate": ["shift", "win"]})
    hk.available = True
    runs = []
    monkeypatch.setattr(hk, "_win_loop", lambda: runs.append(1))
    hk.start()
    hk._thread.join(2)
    assert not hk.alive()
    assert hk.ensure_alive() is True
    hk._thread.join(2)
    assert len(runs) == 2


# =========================================================== 7/8/9. bar and small pill
def test_listening_pill_is_small_and_never_shows_words():
    qapp()
    from kyenote.ui.overlays import Pill

    p = Pill()
    p.show_listening("dictate", "Release Shift + Win to type")
    assert p.state == "listening" and p.mini.isVisible() and not p.isVisible()
    p.update_listening(0.1, "naalaikku meeting irukku")
    assert "naalaikku" not in p.mini.label.text() and "naalaikku" not in p.text.text()
    p.show_working("Writing…", "partial words here")
    assert p.mini.label.text() == "Writing…"
    assert p.mini.width() < 260 and p.mini.height() < 40
    p.show_message("Couldn't type it, press Ctrl+V", "warn", 5, title="Copied")
    assert p.state == "message" and p.mini.isVisible() and "Ctrl+V" in p.text.text()
    p.show_message("Your Sarvam credit has run out.", "error", 0, link=("Top up", "https://x"))
    assert p.isVisible() and not p.mini.isVisible()
    p.hide_pill()
    assert not p.isVisible() and not p.mini.isVisible() and p.state == "hidden"


def test_floating_bar_hover_options_and_hold():
    qapp()
    from kyenote.ui.overlays import FloatBar

    bar = FloatBar()
    bar.place_at(QPoint(600, 700))
    bar.show_bar()
    events = []
    bar.hold.connect(lambda kind, down: events.append((kind, down)))
    small = bar.size()
    bar.expand()
    assert bar.expanded and bar.width() > small.width()
    centres = bar.option_centres()
    assert set(centres) == {"dictate", "edit", "smart", "read"}  # beta: Read Aloud added
    for kind, c in centres.items():
        assert bar.option_at(c) == kind
    assert bar.option_at(bar.pill_rect().center()) == ""
    bar.holding = "dictate"
    bar.collapse()
    assert bar.expanded, "never collapses while an option is held"
    bar.holding = ""
    bar.collapse()
    assert not bar.expanded and bar.centre() == QPoint(600, 700)
    bar.hide_bar()


def test_bar_hold_runs_the_same_path_as_the_on_screen_hold(tmp_path, monkeypatch):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    app = qapp()
    from kyenote.app import Controller
    from kyenote.credentials import MemoryCredentialStore

    ctl = Controller(app, credentials=MemoryCredentialStore(), show_window=False)
    try:
        calls = []
        monkeypatch.setattr(ctl, "_screen_hold", lambda kind, down: calls.append((kind, down)))
        ctl.bar.hold.emit("smart", True)
        ctl.bar.hold.emit("smart", False)
        assert calls == [("smart", True), ("smart", False)]
        ctl._key = "sk_test_dummy"
        ctl.settings.onboarding_complete = True
        ctl.refresh_bar()
        assert ctl.bar.isVisible()
        ctl.settings.show_bar = False
        ctl.refresh_bar()
        assert not ctl.bar.isVisible()
        ctl._bar_moved(100, 200)
        assert ctl.settings.bar_pos == [100, 200]
    finally:
        ctl.quit()
