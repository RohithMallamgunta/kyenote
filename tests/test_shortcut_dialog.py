"""Change shortcut dialog: opens without crashing, captures through the hook or Qt keys,
validates clashes, and only saves on Save."""

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from kyenote.settings import DEFAULT_HOTKEYS
from kyenote.ui.shortcut_dialog import ShortcutDialog


def qapp():
    return QApplication.instance() or QApplication([])


def test_hook_capture_progress_ok_and_clash():
    qapp()
    seen = {}

    def start(progress, done):
        seen["progress"], seen["done"] = progress, done
        return True

    stopped = []
    dlg = ShortcutDialog(None, "edit", "Voice Edit", DEFAULT_HOTKEYS["edit"], DEFAULT_HOTKEYS, start,
                         lambda: stopped.append(1))
    assert dlg.note.text() == "" if hasattr(dlg.note, "text") else True
    assert not dlg.save_btn.isEnabled()
    seen["progress"](["alt", "win"])
    assert "Win" in dlg.live.text() and "Alt" in dlg.live.text()
    seen["done"](["alt", "win", "k"])
    assert dlg.save_btn.isEnabled()
    dlg.accept()
    assert dlg.result_keys == ["alt", "k", "win"] and stopped


def test_clash_blocks_save():
    qapp()
    box = {}
    dlg = ShortcutDialog(None, "edit", "Voice Edit", DEFAULT_HOTKEYS["edit"], DEFAULT_HOTKEYS,
                         lambda p, d: box.update(d=d) or True, lambda: None)
    box["d"](["ctrl", "win"])  # Dictate's default
    assert not dlg.save_btn.isEnabled()
    dlg.accept()
    assert dlg.result_keys is None and dlg.isVisible() is False  # never accepted


def test_qt_key_fallback_when_no_hook():
    qapp()
    dlg = ShortcutDialog(None, "smart", "Smart Dictate", DEFAULT_HOTKEYS["smart"], DEFAULT_HOTKEYS, None, None)
    assert dlg._qt_capture
    for key in (Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_J):
        QApplication.sendEvent(dlg, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))
    for key in (Qt.Key.Key_J, Qt.Key.Key_Alt, Qt.Key.Key_Shift):
        QApplication.sendEvent(dlg, QKeyEvent(QEvent.Type.KeyRelease, key, Qt.KeyboardModifier.NoModifier))
    assert dlg.keys == ["alt", "j", "shift"], dlg.keys
    assert dlg.save_btn.isEnabled(), dlg.note.text() if hasattr(dlg.note, "text") else ""


def test_controller_capture_hotkey_saves_only_on_save(tmp_path, monkeypatch):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    qapp()
    from kyenote.app import Controller
    from kyenote.credentials import MemoryCredentialStore

    c = Controller(QApplication.instance(), credentials=MemoryCredentialStore(), show_window=False)
    try:
        def cancel_exec(self):
            self._on_done(["alt", "win", "k"])
            return 0

        monkeypatch.setattr(ShortcutDialog, "exec", cancel_exec)
        c.capture_hotkey("edit")
        assert c.settings.hotkeys["edit"] == DEFAULT_HOTKEYS["edit"]

        def save_exec(self):
            self._on_done(["alt", "win", "k"])
            self.accept()
            return 1

        monkeypatch.setattr(ShortcutDialog, "exec", save_exec)
        c.capture_hotkey("edit")
        assert sorted(c.settings.hotkeys["edit"]) == ["alt", "k", "win"]
    finally:
        c.quit()
