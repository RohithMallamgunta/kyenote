"""Tray popup: Open, Recent (one entry), Read Aloud model/voice, Quit; plain-menu fallback."""

from __future__ import annotations

import json
import time

import pytest
from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from kyenote import tray as tray_logic
from kyenote.clipboard_store import ClipEntry
from kyenote.credentials import MemoryCredentialStore
from kyenote.history import HistoryEntry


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
    ctl._key = "sk_test_dummy_tray_key_123"
    ctl.settings.first_name = "Ada"
    ctl.settings.onboarding_complete = True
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


def _h(kind, text, created, id_="h"):
    return HistoryEntry(id_ + kind, kind, text, created, False, {})


def _clip(text, created, id_="c1"):
    return ClipEntry(id_, text, created, "paste_failed")


# ------------------------------------------------------------ pure logic
def test_recent_picks_newest_across_history_and_clipboard_with_labels():
    assert tray_logic.recent_item([], []) is None
    hist = [_h("dictation", "older dictation", 100), _h("smart", "smart one", 300),
            _h("read", "a read aloud entry", 900), _h("edit", "edited", 200)]
    item = tray_logic.recent_item(hist, [_clip("clip text", 250)])
    assert (item.label, item.text, item.source) == ("Smart Dictate", "smart one", "history")
    item = tray_logic.recent_item(hist, [_clip("clip text", 400)])
    assert (item.label, item.source) == ("Clipboard", "clipboard")
    assert tray_logic.recent_item([_h("dictation_edit", "x", 1)], []).label == "Voice Edit"
    assert tray_logic.recent_item([_h("edit", "x", 1)], []).label == "Voice Edit"
    assert tray_logic.recent_item([_h("dictation", "x", 1)], []).label == "Dictation"
    # Read Aloud entries alone are not "recent dictation"
    assert tray_logic.recent_item([_h("read", "x", 1), _h("summary", "y", 2)], []) is None


def test_failed_paste_kept_in_both_stores_shows_history_label():
    hist = [_h("dictation", "hello there", 100.0)]
    item = tray_logic.recent_item(hist, [_clip("hello there", 100.4)])
    assert (item.label, item.source) == ("Dictation", "history")


def test_preview_collapses_and_cuts():
    assert tray_logic.preview("a\n\n b   c") == "a b c"
    long = "word " * 100
    out = tray_logic.preview(long, 50)
    assert len(out) <= 50 and out.endswith("…")


def test_voice_choices_match_read_aloud_page(c):
    c.show_main()
    m = c.main
    for model in ("bulbul:v4-flash", "bulbul:v3", "piper"):
        m.tts_model.set_value(model)  # emits: the page saves and refills
        QApplication.processEvents()
        options, current = tray_logic.voice_choices(c.settings)
        page = [(m.tts_voice.itemData(i), m.tts_voice.itemText(i)) for i in range(m.tts_voice.count())]
        assert options == page
        assert current == m.tts_voice.value()


def test_popup_position_stays_on_screen_and_near_icon():
    screen = QRect(0, 0, 1920, 1040)
    size = QSize(330, 400)
    p = tray_logic  # noqa: F841
    from kyenote.ui.tray_popup import popup_position
    pos = popup_position(size, QRect(1800, 1045, 24, 24), screen)  # bottom taskbar
    assert pos.y() + 400 <= 1040 and pos.x() + 330 <= 1920 and pos.y() < 1045
    pos = popup_position(size, QRect(1800, 2, 24, 24), screen)  # top taskbar
    assert pos.y() >= 26
    pos = popup_position(size, QRect(0, 900, 24, 24), screen)  # left taskbar
    assert pos.x() >= 24 and pos.y() + 400 <= 1040


# ------------------------------------------------------------ popup widget
def test_popup_sections_order_and_empty_state(c):
    popup = c.tray_popup
    assert popup is not None
    popup.refresh(None, False)
    assert popup.recent_empty.isVisibleTo(popup) and not popup.copy_button.isVisibleTo(popup)
    assert popup.history_button.isVisibleTo(popup)
    # Final build (Rohith): logo + wordmark on top; Open Kyenote moved to just above Quit.
    ys = [popup.brand, popup.recent_title, popup.read_button, popup.model_combo, popup.voice_combo,
          popup.open_button, popup.quit_button]
    popup.show()
    QApplication.processEvents()
    pos = [wd.mapTo(popup, wd.rect().topLeft()).y() for wd in ys]
    assert pos == sorted(pos)
    popup.hide()


def test_popup_never_shows_the_key(c):
    c.history.add("dictation", "hello", now=time.time())
    popup = c.tray_popup
    popup.refresh(c.tray_recent(), False)
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QLabel
    texts = [x.text() for x in popup.findChildren(QLabel) + popup.findChildren(QAbstractButton)]
    texts += [x.itemText(i) for x in popup.findChildren(QComboBox) for i in range(x.count())]
    joined = " ".join(texts)
    assert "sk_test_dummy_tray_key_123" not in joined and "sk_" not in joined


def test_recent_entry_copy_and_history_link(c, monkeypatch):
    c.history.add("edit", "line one " * 40, now=time.time())
    popup = c.tray_popup
    popup.refresh(c.tray_recent(), False)
    assert popup.recent_kind.text() == "Voice Edit"
    assert popup.recent_text.text().count("\n") <= 1 and popup.recent_text.text().endswith("…")
    popup.show()
    QTest.mouseClick(popup.copy_button, Qt.MouseButton.LeftButton)
    assert QApplication.clipboard().text() == ("line one " * 40).strip()
    assert popup.copy_button.text() == "Copied"  # brief confirmation, then it closes
    QTest.qWait(600)
    assert not popup.isVisible() and popup.copy_button.text() == "Copy"
    popup.show()
    QTest.mouseClick(popup.history_button, Qt.MouseButton.LeftButton)
    QTest.qWait(20)
    assert c.main is not None and c.main.isVisible()
    assert c.main.stack.currentWidget() is c.main.pages["history"]


def test_open_read_aloud_and_quit_buttons(c, monkeypatch):
    calls = []
    monkeypatch.setattr(c, "run_read_option", lambda v: calls.append(v))
    c.tray_popup.read_option.disconnect()
    c.tray_popup.read_option.connect(c.run_read_option)
    popup = c.tray_popup
    popup.refresh(None, False)
    # The same four options as the chooser.
    assert list(popup.read_buttons) == ["selection", "area", "summary_selection", "summary_area"]
    for value in popup.read_buttons:
        popup.show()
        QTest.mouseClick(popup.read_buttons[value], Qt.MouseButton.LeftButton)
        QTest.qWait(20)
        assert calls[-1] == value and not popup.isVisible()
    assert calls == ["selection", "area", "summary_selection", "summary_area"]
    popup.show()
    QTest.mouseClick(popup.open_button, Qt.MouseButton.LeftButton)
    QTest.qWait(20)
    assert c.main is not None and c.main.isVisible()
    quits = []
    popup.quit_requested.disconnect()
    popup.quit_requested.connect(lambda: quits.append(1))
    popup.show()
    QTest.mouseClick(popup.quit_button, Qt.MouseButton.LeftButton)
    QTest.qWait(20)
    assert quits == [1]


def test_escape_closes_popup(c):
    popup = c.tray_popup
    popup.refresh(None, False)
    popup.show()
    QTest.keyClick(popup, Qt.Key.Key_Escape)
    assert not popup.isVisible()


def test_model_and_voice_sync_both_ways(c, tmp_path):
    c.show_main()
    m = c.main
    popup = c.tray_popup
    popup.refresh(None, False)
    # tray -> settings -> page
    popup.model_combo.set_value("bulbul:v3")
    popup._model_changed()
    assert c.settings.tts_model == "bulbul:v3" and m.tts_model.value() == "bulbul:v3"
    voice = popup.voice_combo.itemData(popup.voice_combo.count() - 1)
    popup.voice_combo.setCurrentIndex(popup.voice_combo.count() - 1)
    assert m.tts_voice.value() == voice
    # page -> settings -> tray (refreshed when it opens)
    m.tts_model.set_value("piper")
    m.tts_voice.set_value("male")
    popup.refresh(None, False)
    assert popup.model_combo.value() == "piper" and popup.voice_combo.value() == "male"
    assert c.settings.tts_piper_voice == "male"


def test_quick_toggles_drive_the_same_settings_as_home(c):
    c.show_main()
    m = c.main
    popup = c.tray_popup
    c.settings.show_bar = True
    c.set_paused(False)
    popup.refresh(None, False)
    assert popup.orb_toggle.isChecked() and not popup.pause_toggle.isChecked()
    popup.show()
    # tray -> settings, Home and Settings (Pause on = Home's Keyboard shortcuts off)
    QTest.mouseClick(popup.pause_toggle, Qt.MouseButton.LeftButton)
    assert c.settings.paused is True
    assert not m.home_keys_toggle.isChecked() and m.pause_box.isChecked()
    assert popup.isVisible()  # flipping a switch keeps the popup open
    QTest.mouseClick(popup.orb_toggle, Qt.MouseButton.LeftButton)
    assert c.settings.show_bar is False
    assert not m.home_orb_toggle.isChecked() and not m.bar_box.isChecked()
    assert not c.bar.isVisible()
    # Home -> tray, live while open
    m.home_keys_toggle.setChecked(True)
    assert c.settings.paused is False and not popup.pause_toggle.isChecked()
    m.home_orb_toggle.setChecked(True)
    assert c.settings.show_bar is True and popup.orb_toggle.isChecked()
    # Settings -> tray
    m.bar_box.setChecked(False)
    assert not popup.orb_toggle.isChecked() and not m.home_orb_toggle.isChecked()
    m.pause_box.setChecked(True)
    QApplication.processEvents()
    assert c.settings.paused is True and popup.pause_toggle.isChecked()
    c.set_paused(False)  # pause shortcut / anything else
    assert not popup.pause_toggle.isChecked() and m.home_keys_toggle.isChecked()
    popup.hide()


def test_quick_toggles_are_the_second_section(c):
    popup = c.tray_popup
    popup.refresh(None, False)
    popup.show()
    QApplication.processEvents()
    y = lambda wd: wd.mapTo(popup, wd.rect().topLeft()).y()  # noqa: E731
    # Final build (Rohith): logo + wordmark on top; Open Kyenote moved to just above Quit.
    assert (y(popup.brand) < y(popup.orb_toggle) < y(popup.pause_toggle)
            < y(popup.recent_title) < y(popup.read_button) < y(popup.open_button) < y(popup.quit_button))
    assert popup.orb_toggle.text() == "Mouse Orb" and popup.pause_toggle.text() == "Pause shortcuts"
    assert not hasattr(popup, "pause_button") and not hasattr(popup, "keys_toggle")
    popup.hide()


def test_left_and_right_click_open_popup_and_fallback_menu(c, monkeypatch):
    R = QSystemTrayIcon.ActivationReason
    c._tray_activated(R.Trigger)
    assert c.tray_popup.isVisible()
    c._tray_activated(R.Trigger)  # a second click closes it
    assert not c.tray_popup.isVisible()
    c._tray_activated(R.Context)
    assert c.tray_popup.isVisible()
    c.tray_popup.hide()
    # showing fails -> the plain menu pops up instead
    shown = []
    monkeypatch.setattr(c, "show_tray_popup", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(c.tray_menu, "popup", lambda *_a: shown.append("menu"))
    c._tray_activated(R.Context)
    assert shown == ["menu"]
    # the plain menu still has its actions
    names = [a.text() for a in c.tray_menu.actions() if a.text()]
    assert "Open Kyenote" in names and "Quit Kyenote" in names


def test_popup_build_failure_keeps_old_tray(tmp_path, monkeypatch):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    app = qapp()
    from kyenote import app as app_mod
    monkeypatch.setattr(app_mod.Controller, "_build_tray_popup",
                        lambda self: (_ for _ in ()).throw(RuntimeError("no popup")))
    ctl = app_mod.Controller(app, credentials=MemoryCredentialStore(), show_window=False)
    try:
        assert ctl.tray_popup is None
        assert ctl.tray.contextMenu() is ctl.tray_menu
        opened = []
        monkeypatch.setattr(ctl, "show_main", lambda: opened.append(1))
        ctl._tray_activated(QSystemTrayIcon.ActivationReason.Trigger)
        assert opened == [1]
    finally:
        ctl.quit()


def test_stores_untouched_by_popup(c):
    from kyenote.clipboard_store import clipboard_path
    c.history.add("dictation", "keep me", now=time.time())
    c.history.save()
    c._remember_clip("clip me", "paste_failed")
    hist_before = (c.directory / "history.json").read_bytes()
    clip_file = clipboard_path(c.directory)
    clip_before = clip_file.read_bytes() if clip_file.exists() else None
    c.show_tray_popup()
    QTest.mouseClick(c.tray_popup.copy_button, Qt.MouseButton.LeftButton)
    QTest.qWait(600)
    assert (c.directory / "history.json").read_bytes() == hist_before
    assert (clip_file.read_bytes() if clip_file.exists() else None) == clip_before
    json.loads(hist_before)


def test_clicking_the_whole_entry_copies_and_closes(c):
    QApplication.clipboard().setText("something else")
    c.history.add("smart", "the smart result", now=time.time())
    popup = c.tray_popup
    popup.refresh(c.tray_recent(), False)
    popup.show()
    QTest.mouseClick(popup.recent_text, Qt.MouseButton.LeftButton)  # child text passes the click on
    assert QApplication.clipboard().text() == "the smart result"
    assert popup.recent_hint.text() == "Copied"
    QTest.qWait(600)
    assert not popup.isVisible()
    popup.refresh(c.tray_recent(), False)
    assert popup.recent_hint.text() == "Click to copy"


def test_tray_copy_is_a_user_copy_for_the_paste_routine(c):
    """Text Kyenote pasted earlier is 'its own'; once the user copies it from the tray,
    the next paste must save and restore it like any user copy."""
    c.paste._own("hello from dictation")
    assert c.paste._is_own("hello from dictation")
    c._tray_copy("hello from dictation")
    assert QApplication.clipboard().text() == "hello from dictation"
    assert not c.paste._is_own("hello from dictation")


def test_tray_copy_waits_for_a_running_paste(c, monkeypatch):
    QApplication.clipboard().setText("before")
    c.paste._busy = True
    c.paste._busy_since = time.monotonic()
    c._tray_copy("later")
    assert QApplication.clipboard().text() == "before"  # not swapped under the paste
    c.paste._busy = False
    QTest.qWait(250)
    assert QApplication.clipboard().text() == "later"


def test_paste_routine_user_copied_keeps_other_own_texts():
    from kyenote.paste import PasteRoutine
    r = PasteRoutine(port=None)
    r._own("a")
    r._own("b")
    r._own("a")
    r.user_copied("a")
    assert not r._is_own("a") and r._is_own("b")
    r.user_copied("")
    assert r._is_own("b")
