"""v4 final: Hold to talk + Clear on every practice box, Transformers test by voice,
Smart Write in setup, first-run greeting, and audit fixes."""

from __future__ import annotations

import json

import pytest
from PySide6.QtWidgets import QApplication, QPushButton

from kyenote.credentials import MemoryCredentialStore
from kyenote.dictation import DictationOutcome
from kyenote.fields import OwnField
from kyenote.paste import PasteResult
from kyenote.ui import widgets as w


def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    app = qapp()
    from kyenote.app import Controller
    from kyenote.ui import theme as theme_mod

    theme_mod.apply_theme(app)
    ctl = Controller(app, credentials=MemoryCredentialStore(), show_window=False)
    ctl._key = "sk_test_dummy"
    ctl.settings.first_name = "Ada"
    ctl.settings.auto_learn = False
    yield ctl
    try:
        ctl.quit()
    except Exception:
        pass
    from PySide6.QtCore import QCoreApplication, QEvent
    for widget in QApplication.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    QApplication.processEvents()


@pytest.fixture
def m(c):
    c.settings.onboarding_complete = True
    c.show_main()
    assert c.main is not None
    return c.main


@pytest.fixture
def ob(c):
    c.show_onboarding()
    assert c.onboarding is not None
    c.onboarding.key_tested(True, "ok")
    return c.onboarding


def _row_buttons_after(hold):
    """The buttons sitting in the same row as the Hold button, in order."""
    parent = hold.parentWidget()
    # Walk every layout under the parent to find the one holding this button.
    from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

    def find(layout):
        if layout is None:
            return None
        for i in range(layout.count()):
            item = layout.itemAt(i)
            if item.widget() is hold:
                return layout
            if item.layout() is not None:
                found = find(item.layout())
                if found is not None:
                    return found
        return None

    row = find(parent.layout())
    # UI2: the Dictionary test box stacks Hold to talk above Clear (a column), elsewhere a row.
    assert isinstance(row, (QHBoxLayout, QVBoxLayout))
    widgets = [row.itemAt(i).widget() for i in range(row.count()) if row.itemAt(i).widget() is not None]
    return widgets[widgets.index(hold) + 1:]


def _settings_json(c):
    return json.dumps(c.settings.__dict__, default=str, sort_keys=True)


# ------------------------------------------------------------------ Transformers test field
def test_transformers_test_button_replaced_by_hold_to_talk_and_clear(m):
    page = m.pages["dictionary"]  # v5: Transformers live on the Dictionary page
    texts = [b.text() for b in page.findChildren(QPushButton)]
    assert "Test" not in texts
    assert isinstance(m.trans_hold, w.HoldButton) and m.trans_hold.text() == "Hold to talk"
    after = _row_buttons_after(m.trans_hold)
    assert after and after[0].text() == "Clear"


def test_transformers_hold_focuses_box_and_acts_like_the_shortcut(c, m, monkeypatch):
    calls = []
    monkeypatch.setattr(c, "_screen_hold", lambda kind, down: calls.append((kind, down)))
    m.show_section("transformers")
    m.trans_hold.pressed.emit()
    assert QApplication.focusWidget() in (m.trans_test, None)  # offscreen may have no active window
    assert m.trans_result.text().startswith("Listening")
    m.trans_hold.released.emit()
    assert calls == [("dictate", True), ("dictate", False)]


def _fake_own_paste(c, widget):
    def insert(text, target, done, check_field=False):
        widget.insertPlainText(text)
        done(PasteResult(True, "pasted", "own"))
    c.paste.insert = insert


def test_voice_into_transformers_box_shows_the_transformed_result(c, m):
    _fake_own_paste(c, m.trans_test)
    out = DictationOutcome(text="user@example.com", raw="Kyenote my email", route="clip", seconds=2.0)
    c._dictation_done(out, OwnField(m.trans_test))
    assert m.trans_test.toPlainText() == "user@example.com"
    shown = m.trans_result.text()
    assert "You said:" in shown and "Kyenote my email" in shown
    assert "Kyenote wrote:" in shown and "user@example.com" in shown


def test_voice_into_transformers_box_without_a_match_says_so(c, m):
    _fake_own_paste(c, m.trans_test)
    out = DictationOutcome(text="Hello there.", raw="hello there", route="clip", seconds=1.0)
    c._dictation_done(out, OwnField(m.trans_test))
    assert "No Transformer changed this" in m.trans_result.text()


def test_voice_into_other_boxes_does_not_touch_the_transformers_result(c, m):
    _fake_own_paste(c, m.dictate_test)
    m.trans_result.setText("")
    c._dictation_done(DictationOutcome(text="Hi.", raw="hi", seconds=1.0), OwnField(m.dictate_test))
    assert m.dictate_test.toPlainText() == "Hi."
    assert m.trans_result.text() == ""


def test_typed_transformer_test_still_runs_and_explains_no_change(m):
    from PySide6.QtGui import QShortcut
    keys = {sc.key().toString() for sc in m.trans_test.findChildren(QShortcut)}
    assert "Ctrl+Return" in keys
    sent = []
    m.test_transformer.connect(sent.append)
    m.trans_test.setPlainText("Kyenote my email")
    m._run_transformer_test()
    assert sent == ["Kyenote my email"]
    m.set_transformer_result("Kyenote my email")
    assert "No Transformer changed this" in m.trans_result.text()
    m.set_transformer_result("user@example.com")
    assert m.trans_result.text() == "user@example.com"
    m.trans_test.clear()
    m._run_transformer_test()
    assert "can't be empty" in m.trans_result.text()


# ------------------------------------------------------------------ Clear next to every Hold button
def _clearable_holds(m, ob):
    # v5: setup's three Hold buttons share one try-it box and one Clear (after the last Hold).
    return m.findChildren(w.HoldButton) + [ob.try_holds["smart"]]


def test_every_hold_button_has_a_clear_next_to_it(m, ob):
    holds = _clearable_holds(m, ob)
    labels = sorted(h.text() for h in holds)
    assert len(holds) >= 5, labels  # 4 in the main window, 1 row in setup
    shared = {m.try_holds["dictate"], m.try_holds["edit"]}  # v5: share the Dictation box's Clear
    for hold in holds:
        after = _row_buttons_after(hold)
        if hold in shared:
            assert "Clear" in [b.text() for b in after], hold.text()
            continue
        assert after and after[0].text() == "Clear", hold.text()
    # Setup: Hold to dictate, Hold to edit, Hold to Smart Dictate, then one Clear.
    row = _row_buttons_after(ob.try_holds["dictate"])
    assert [b.text() for b in row[:3]] == ["Hold to edit", "Hold to Smart Dictate", "Clear"]


def test_clear_empties_only_that_box_and_never_saved_data(c, m, ob):
    m.dictate_test.setPlainText("one")
    m.edit_test.setPlainText("two")
    m.trans_test.setPlainText("three")
    m.trans_result.setText("result")
    ob.dictate_box.setPlainText("four")
    ob.smart_box.setPlainText("five")
    before = _settings_json(c)
    for hold in _clearable_holds(m, ob):
        [b for b in _row_buttons_after(hold) if b.text() == "Clear"][0].click()
    assert m.dictate_test.toPlainText() == m.edit_test.toPlainText() == m.trans_test.toPlainText() == ""
    assert ob.dictate_box.toPlainText() == ob.smart_box.toPlainText() == ""
    assert m.trans_result.text() == ""
    assert _settings_json(c) == before


def test_dictionary_test_has_clear(m):
    m.dict_test.setPlainText("kai note")
    m._test_dictionary()
    assert not m.dict_test_result.isHidden()
    # v5: the Dictionary page also holds the Transformers test box (its own Clear).
    clear = _row_buttons_after(m.dict_hold)
    assert clear and clear[0].text() == "Clear"
    clear[0].click()
    assert m.dict_test.toPlainText() == "" and m.dict_test_result.isHidden()


def test_main_try_it_hold_buttons_are_wired(c, m, monkeypatch):
    calls = []
    monkeypatch.setattr(c, "_screen_hold", lambda kind, down: calls.append((kind, down)))
    by_text = {}
    for hold in m.findChildren(w.HoldButton):
        by_text.setdefault(hold.text(), []).append(hold)
    dictate_hold = [h for h in by_text["Hold to talk"] if h is not m.trans_hold][0]
    dictate_hold.pressed.emit()
    dictate_hold.released.emit()
    edit_hold = by_text["Hold to say your edit"][0]
    m.edit_test.setPlainText("hey can u send it")  # v5: shared box starts empty
    edit_hold.pressed.emit()
    assert m.edit_test.textCursor().hasSelection()  # whole sample selected if nothing was
    edit_hold.released.emit()
    assert calls == [("dictate", True), ("dictate", False), ("edit", True), ("edit", False)]


def test_hold_button_uses_the_filled_white_text_style():
    from kyenote.ui import theme as t
    hold = w.HoldButton("Hold to talk")
    sheet = hold.styleSheet()
    assert "#FFFFFF" in sheet and t.P.button in sheet


# ------------------------------------------------------------------ Smart Write in setup
def test_setup_has_a_smart_write_step_with_shortcut_and_practice(c, ob):
    # v5: Smart Write is introduced on the one Dictation step, with Dictate and Voice Edit.
    from kyenote.ui.onboarding import DICTATION, STEPS
    assert "Smart Dictate" not in STEPS and "Voice Edit" not in STEPS
    ob.first_name.setText("Ada")
    ob._name_changed()
    ob.go(DICTATION)
    assert ob.stack.currentIndex() == DICTATION
    page = ob.stack.currentWidget()
    holds = page.findChildren(w.HoldButton)
    assert [h.text() for h in holds] == ["Hold to dictate", "Hold to edit", "Hold to Smart Dictate"]
    rows = ob._cap_rows["smart"]
    assert rows and list(rows[0].caps._keys) == c.settings.hotkeys["smart"] == ["ctrl", "alt", "win"]
    assert len(rows) == 1 and page.isAncestorOf(rows[0])


def test_setup_smart_hold_routes_to_smart_write(c, ob, monkeypatch):
    calls = []
    monkeypatch.setattr(c, "_arm_hold", lambda kind: calls.append(("arm", kind)))
    monkeypatch.setattr(c, "_start_hold", lambda kind: calls.append(("start", kind)))
    monkeypatch.setattr(c, "_stop_hold", lambda kind: calls.append(("stop", kind)))
    hold = ob.findChildren(w.HoldButton, None)
    smart = [h for h in hold if h.text() == "Hold to Smart Dictate"][0]
    smart.pressed.emit()
    smart.released.emit()
    assert calls == [("arm", "smart"), ("start", "smart"), ("stop", "smart")]


def test_smart_hold_with_smart_write_off_does_nothing_but_explain(c, ob, monkeypatch):
    c.settings.smart_write = False
    calls = []
    monkeypatch.setattr(c, "_arm_hold", lambda kind: calls.append(kind))
    c._screen_hold("smart", True)
    c._screen_hold("smart", False)
    assert calls == []
    assert "Smart Dictate is off" in c.pill.text.text()


def test_setup_shortcut_change_updates_both_rows(c, ob):
    c.settings.hotkeys["dictate"] = ["ctrl", "alt", "d"]
    ob.refresh_hotkeys()
    rows = ob._cap_rows["dictate"]
    assert len(rows) == 1  # v5: no separate Done step listing the shortcuts again
    assert all(list(r.caps._keys) == ["ctrl", "alt", "d"] for r in rows)


def test_setup_finish_still_works_with_the_extra_step(c, ob):
    from kyenote.ui.onboarding import STEPS
    c._key = "sk_test_dummy"
    ob.go(1)
    ob.first_name.setText("Ada")
    ob._name_changed()
    for _ in range(len(STEPS) + 2):
        if ob.stack.currentIndex() == len(STEPS) - 1:
            break
        ob._skip() if ob.skip.isVisible() else ob._next()
    assert ob.stack.currentIndex() == len(STEPS) - 1
    assert ob.next.text() == "Finish"
    ob._next()
    assert c.settings.onboarding_complete is True
    assert c.main is not None


# ------------------------------------------------------------------ greeting
def test_first_run_never_says_welcome_back_in_that_session(c, m):
    assert m.greeting.text() == "Welcome, Ada"
    for _ in range(3):
        m.refresh_stats()
        assert m.greeting.text() == "Welcome, Ada"
    assert c.settings.welcome_seen is True


def test_later_launch_says_welcome_back(c):
    from kyenote.ui.main_window import MainWindow
    c.settings.onboarding_complete = True
    c.settings.welcome_seen = True
    win = MainWindow(c.settings, [], lambda: 0.0)
    win.refresh_stats()
    assert win.greeting.text() == "Welcome back, Ada"
    win.close()
    win.deleteLater()


# ------------------------------------------------------------------ audit fixes
def test_smart_write_history_entry_has_no_retry_and_retry_cannot_overwrite_it(c, m):
    from kyenote.ui.history_tile import HistoryTile
    entry = c.history.add("smart", "def is_palindrome(s):\n    return s == s[::-1]")
    entry.extra["instruction"] = "write a palindrome function"
    entry.extra["audio"] = __file__  # any existing file: retry must still refuse
    tile = HistoryTile(entry)
    tips = [b.toolTip() for b in tile.findChildren(QPushButton)]
    assert "Retry transcription" not in tips
    before = entry.text
    c._retry_transcription(entry)
    assert entry.text == before
    dictation = c.history.add("dictation", "hello")
    tips = [b.toolTip() for b in HistoryTile(dictation).findChildren(QPushButton)]
    assert "Retry transcription" in tips


def test_talking_about_the_emoji_keyboard_adds_no_emoji():
    from kyenote.emoji import apply_spoken_emojis
    assert apply_spoken_emojis("Open the emoji keyboard.") == "Open the emoji keyboard."
    assert apply_spoken_emojis("Use my emoji keyboard") == "Use my emoji keyboard"
    assert apply_spoken_emojis("emoji fire at the end") == "🔥 at the end"
    assert apply_spoken_emojis("Send a fire emoji.") == "Send a 🔥"
