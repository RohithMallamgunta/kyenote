"""v4 critical bug: an OLD result (the Smart Write code) was inserted instead of a new dictation.

The model below is a tiny Windows: one clipboard, and a target app that reads the
clipboard some time AFTER Ctrl+V (a busy browser or editor). A virtual clock drives
`after()`. Every test asserts what the *target actually received*.
"""

from __future__ import annotations

import heapq
import itertools
import time

import pytest
from PySide6.QtWidgets import QApplication

from kyenote.credentials import MemoryCredentialStore
from kyenote.dictation import DictationOutcome
from kyenote.paste import RESTORE_DELAY_MS, RESTORE_MAX_MS, PasteRoutine, restore_delay_for
from kyenote.win.focus import FocusInfo

CODE = "def is_palindrome(s):\n    s = ''.join(c.lower() for c in s if c.isalnum())\n    return s == s[::-1]"
BIG = "This is a big chunk of dictated text. " * 40
USER = "USER CLIPBOARD"


class SimOS:
    def __init__(self, clipboard=USER, app_delay_ms=0):
        self.now = 0
        self.clip = clipboard
        self.app_delay_ms = app_delay_ms
        self.inserted: list[str] = []
        self._q, self._n = [], itertools.count()
        self.fg = FocusInfo(hwnd=10, focus=11, focus_class="Chrome_RenderWidgetHostHWND", process="chrome.exe")
        self.held = 0
        self.on_modifier_poll = None  # hook: a foreign process touches the clipboard while we wait

    def after(self, ms, fn):
        heapq.heappush(self._q, (self.now + ms, next(self._n), fn))

    def run(self, ms):
        end = self.now + ms
        while self._q and self._q[0][0] <= end:
            t, _, fn = heapq.heappop(self._q)
            self.now = t
            fn()
        self.now = end


class SimPort:
    def __init__(self, os_, set_ok=True):
        self.os = os_
        self.set_ok = set_ok
        self.remembered = []
        self.pastes_sent = 0

    def own_insert(self, text): return False
    def foreground(self): return self.os.fg
    def em_replace(self, hwnd, text): return False
    def snapshot(self): return self.os.clip

    def set_text(self, text):
        if not self.set_ok:
            return False
        self.os.clip = text
        return True

    def clipboard_text(self): return self.os.clip

    def restore(self, snap):
        self.os.clip = snap if snap is not None else ""

    def modifiers_held(self):
        if self.os.held > 0:
            self.os.held -= 1
            if self.os.on_modifier_poll:
                self.os.on_modifier_poll(self)
            return True
        return False

    def send_paste(self):
        o = self.os
        self.pastes_sent += 1
        o.after(o.app_delay_ms, lambda: o.inserted.append(o.clip))  # the app reads the clipboard late
        return True

    def type_text(self, text):
        self.os.inserted.append(text)
        return True

    def after(self, ms, fn): self.os.after(ms, fn)
    def remember(self, text, reason): self.remembered.append((text, reason))


def make(app_delay=0, clipboard=USER, **port_kw):
    os_ = SimOS(clipboard=clipboard, app_delay_ms=app_delay)
    port = SimPort(os_, **port_kw)
    return os_, port, PasteRoutine(port)


def paste(os_, routine, text, delay=None, wait_ms=8000):
    if delay is not None:
        os_.app_delay_ms = delay
    results = []
    routine.insert(text, os_.fg, results.append)
    os_.run(wait_ms)
    assert len(results) == 1, "done() must be called exactly once"
    return results[0]


# ------------------------------------------------------------------ the reported sequence
@pytest.mark.parametrize("delay", [0, 800, 1500, 4000])
def test_smart_write_then_long_dictation_then_two_more(delay):
    os_, port, routine = make()
    paste(os_, routine, CODE, 0)
    paste(os_, routine, BIG, delay)
    paste(os_, routine, "Second dictation.", 0)
    paste(os_, routine, BIG, delay)
    assert os_.inserted == [CODE, BIG, "Second dictation.", BIG]


@pytest.mark.parametrize("delay", [0, 800, 1500, 4000])
def test_smart_write_text_left_on_clipboard_is_never_pasted_again(delay):
    """The Smart Write restore did not happen (clipboard still holds the code): the next
    dictations used to snapshot that code as 'the user's clipboard' and paste it back."""
    os_, port, routine = make()
    paste(os_, routine, CODE, 0)
    os_.clip = CODE  # restore skipped: the code is what is on the clipboard now
    paste(os_, routine, BIG, delay)
    paste(os_, routine, "Second dictation.", 0)
    paste(os_, routine, BIG, delay)
    assert os_.inserted == [CODE, BIG, "Second dictation.", BIG]
    assert CODE not in os_.inserted[1:]


def test_users_real_clipboard_is_still_restored_normally():
    os_, port, routine = make()
    paste(os_, routine, "hello there", 300)
    assert os_.inserted == ["hello there"]
    assert os_.clip == USER


def test_kyenote_text_is_not_restored_as_the_users_clipboard():
    os_, port, routine = make(clipboard=CODE)
    paste(os_, routine, "hello there", 0)  # first, tell the routine CODE is ours
    os_.clip = CODE
    routine._own(CODE)
    paste(os_, routine, "new dictation", 3000)
    assert os_.inserted[-1] == "new dictation"
    assert os_.clip != CODE  # the old Kyenote text is never put back


def test_restore_waits_long_enough_for_a_slow_target():
    assert restore_delay_for("short") == RESTORE_DELAY_MS >= 1500
    assert restore_delay_for(BIG) > RESTORE_DELAY_MS
    assert restore_delay_for("x" * 100000) == RESTORE_MAX_MS
    os_, port, routine = make()
    paste(os_, routine, BIG, 1400)
    assert os_.inserted == [BIG]


# ------------------------------------------------------------------ ordering / serialisation
def test_second_paste_waits_until_first_has_been_read():
    os_, port, routine = make(app_delay=1000)
    r1, r2 = [], []
    routine.insert("first result", os_.fg, r1.append)
    routine.insert("second result", os_.fg, r2.append)  # arrives while the first is still pending
    assert r2 == []  # queued, the clipboard was not swapped under the first paste
    os_.run(10000)
    assert os_.inserted == ["first result", "second result"]
    assert len(r1) == 1 and len(r2) == 1 and r1[0].ok and r2[0].ok
    assert os_.clip == USER


def test_three_rapid_pastes_in_order_and_user_clipboard_survives():
    os_, port, routine = make(app_delay=900)
    results = []
    for text in ("one", "two", "three"):
        routine.insert(text, os_.fg, results.append)
    os_.run(30000)
    assert os_.inserted == ["one", "two", "three"]
    assert os_.clip == USER


def test_stale_restore_cannot_touch_a_newer_paste():
    os_, port, routine = make(app_delay=0)
    paste(os_, routine, "first", 0, wait_ms=100)  # restore still pending
    token_before = routine._token
    # Force the give-up path: a newer paste starts while the old restore is still scheduled.
    routine._busy_since = time.monotonic() - 1000
    results = []
    routine.insert("second", os_.fg, results.append)
    assert routine._token == token_before + 1
    os_.run(10000)
    assert os_.inserted == ["first", "second"]


# ------------------------------------------------------------------ verify before Ctrl+V
def test_clipboard_is_set_again_if_a_foreign_process_replaced_it_while_waiting_for_modifiers():
    os_, port, routine = make()
    os_.held = 5
    os_.on_modifier_poll = lambda p: setattr(os_, "clip", "something a clipboard manager put back")
    res = paste(os_, routine, "the new dictation", 0)
    assert res.ok and os_.inserted == ["the new dictation"]


def test_nothing_old_is_pasted_when_the_clipboard_cannot_be_set_again():
    os_, port, routine = make()
    os_.held = 3

    def foreign(p):
        os_.clip = CODE          # someone put the old text back...
        p.set_ok = False         # ...and now the clipboard cannot be written

    os_.on_modifier_poll = foreign
    res = paste(os_, routine, "the new dictation", 0)
    assert not res.ok
    assert port.pastes_sent == 0           # Ctrl+V was never sent
    assert os_.inserted == []              # so nothing (certainly not the old code) was inserted
    assert port.remembered and port.remembered[0][0] == "the new dictation"  # kept in Clipboard page
    assert res.reason in ("send_failed", "clipboard_busy")


def test_clipboard_unavailable_types_text_instead_of_pasting_old():
    os_, port, routine = make(clipboard=CODE, set_ok=False)
    res = paste(os_, routine, "the new dictation", 0)
    assert res.ok and res.method == "typed"
    assert os_.inserted == ["the new dictation"]


def test_queue_drains_after_a_failed_paste():
    os_, port, routine = make(app_delay=500)
    os_.fg = FocusInfo(hwnd=10, focus=11, focus_class="x", elevated=True)  # first one falls back
    r1, r2 = [], []
    routine.insert("blocked", os_.fg, r1.append)
    os_.fg = FocusInfo(hwnd=10, focus=11, focus_class="x")
    routine.insert("works", os_.fg, r2.append)
    os_.run(10000)
    assert r1 and not r1[0].ok and r2 and r2[0].ok
    assert "works" in os_.inserted and CODE not in os_.inserted


# ------------------------------------------------------------------ controller level
@pytest.fixture
def ctl(tmp_path, monkeypatch):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    from kyenote.app import Controller
    from kyenote.ui import theme as theme_mod

    theme_mod.apply_theme(app)
    c = Controller(app, credentials=MemoryCredentialStore(), show_window=False)
    c._key = "sk_test"
    c.client.tts = lambda text, **kw: (b"\x00\x00" * 1600, 16000)
    c.settings.onboarding_complete = True
    c.settings.first_name = "Ada"
    c.settings.auto_learn = False
    yield c
    try:
        c.player.stop()
        c.quit()
    except Exception:
        pass
    from PySide6.QtCore import QCoreApplication, QEvent
    for w in QApplication.topLevelWidgets():
        w.close()
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    QApplication.processEvents()


def _wire(ctl, app_delay):
    os_ = SimOS(app_delay_ms=app_delay)
    port = SimPort(os_)
    ctl.port = port
    ctl.paste = PasteRoutine(port)
    return os_, port


def _outcome(text, seconds=12.0, route="clip"):
    return DictationOutcome(text=text, raw=text, route=route, seconds=seconds)


@pytest.mark.parametrize("delay", [0, 1500])
def test_controller_smart_write_then_three_dictations(ctl, delay):
    os_, port = _wire(ctl, delay)
    target = os_.fg
    smart = _outcome("write a python code for palindrome function", 4.0)
    ctl._smart_done(smart, smart.text, CODE, target)
    os_.run(8000)
    for text in (BIG, "Short second dictation.", "Third dictation right after."):
        os_.app_delay_ms = delay
        ctl._dictation_done(_outcome(text, 40.0, "job"), target)
        os_.run(8000)
    pasted = [t.strip() for t in os_.inserted]
    assert pasted[0] == CODE
    # dictations after the first one are joined with a leading space; compare stripped
    assert pasted[1:] == [BIG.strip(), "Short second dictation.", "Third dictation right after."]
    assert all(CODE not in t for t in pasted[1:])


def test_controller_same_result_is_inserted_only_once(ctl):
    os_, port = _wire(ctl, 0)
    out = _outcome("hello once")
    ctl._dictation_done(out, os_.fg)
    ctl._dictation_done(out, os_.fg)  # delivered twice for whatever reason
    os_.run(8000)
    assert [t.strip() for t in os_.inserted] == ["hello once"]
    smart = _outcome("write x")
    ctl._smart_done(smart, "write x", "print('x')", os_.fg)
    ctl._smart_done(smart, "write x", "print('x')", os_.fg)
    os_.run(8000)
    assert os_.inserted.count("print('x')") == 1


def test_controller_failed_dictation_pastes_nothing_old(ctl):
    os_, port = _wire(ctl, 0)
    smart = _outcome("write a palindrome function", 3.0)
    ctl._smart_done(smart, smart.text, CODE, os_.fg)
    os_.run(8000)
    before = list(os_.inserted)
    from kyenote.sarvam.errors import SarvamError
    bad = DictationOutcome(error=SarvamError("server", "Sarvam is having trouble right now."))
    ctl._dictation_done(bad, os_.fg)
    ctl._dictation_done(DictationOutcome(empty=True), os_.fg)
    ctl._dictation_done(RuntimeError("boom"), os_.fg)
    ctl._smart_done(smart, "x", SarvamError("server", "down"), os_.fg)
    os_.run(8000)
    assert os_.inserted == before == [CODE]
