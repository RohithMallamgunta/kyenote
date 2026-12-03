"""Start-up never fails silently (run.bat uses pythonw, which has no console).

Covers the 'run.bat does nothing' report: crash log + visible error box, optional
subsystems that fail are skipped, a fresh data folder (right after uninstall) opens
setup, an unresponsive running copy is reported, and the hook thread's message loop
uses real MSG field names (msg.hwnd killed the hook thread on Windows every 10 s).
"""
from __future__ import annotations

import ast
import inspect
import sys
import textwrap
from ctypes import wintypes
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from kyenote import startup
from kyenote.credentials import MemoryCredentialStore


def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def boxes(monkeypatch):
    shown = []
    monkeypatch.setattr(startup, "show_error", lambda title, msg: shown.append((title, msg)))
    return shown


def test_crash_is_logged_and_shown(tmp_path, monkeypatch, boxes):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path / "fresh"))  # folder does not exist yet
    try:
        raise ModuleNotFoundError("No module named 'httpx'")
    except ModuleNotFoundError:
        startup.report_crash()
    log = tmp_path / "fresh" / "logs" / "crash.log"
    assert log.exists() and "No module named 'httpx'" in log.read_text(encoding="utf-8")
    title, msg = boxes[0]
    assert title == "Kyenote could not start"
    assert str(log) in msg and "setup.bat" in msg and "run.bat debug" in msg


def test_import_failure_in_main_module_is_reported(tmp_path, monkeypatch, boxes):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    monkeypatch.setitem(sys.modules, "kyenote.app", None)  # ImportError on 'from kyenote.app import main'
    import kyenote.__main__ as entry

    assert entry._run() == 1
    assert boxes and "Kyenote could not start" == boxes[0][0]
    assert (tmp_path / "logs" / "crash.log").exists()


def test_clean_exit_shows_nothing(tmp_path, monkeypatch, boxes):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    import types

    fake = types.ModuleType("kyenote.app")
    fake.main = lambda: 0
    monkeypatch.setitem(sys.modules, "kyenote.app", fake)
    import kyenote.__main__ as entry

    assert entry._run() == 0 and boxes == []


def test_optional_step_failure_is_logged_and_skipped(caplog):
    def boom():
        raise OSError("SetWindowLongPtrW failed")

    assert startup.optional("floating bar", boom, "fallback") == "fallback"
    assert "floating bar failed to start" in caplog.text


def _controller(tmp_path, monkeypatch, **patches):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    app = qapp()
    from kyenote import app as app_mod

    for target, value in patches.items():
        obj_path, attr = target.rsplit(".", 1)
        obj = {"overlays": __import__("kyenote.ui.overlays", fromlist=["x"]),
               "HotkeyService": app_mod.HotkeyService}[obj_path]
        monkeypatch.setattr(obj, attr, value)
    return app_mod.Controller(app, credentials=MemoryCredentialStore(), show_window=False)


def test_app_starts_when_the_floating_bar_cannot_be_created(tmp_path, monkeypatch):
    def broken_bar(*_a, **_k):
        raise RuntimeError("no layered windows")

    ctl = _controller(tmp_path, monkeypatch, **{"overlays.FloatBar": broken_bar})
    try:
        assert not ctl.bar.isVisible()
        ctl._key = "sk_test_dummy"
        ctl.settings.onboarding_complete = True
        ctl.refresh_bar()        # no error without a bar
        ctl._watch_shortcuts()   # watchdog copes too
        assert ctl.pill is not None  # dictation UI unaffected
    finally:
        ctl.quit()


def test_app_starts_when_shortcuts_fail_to_start(tmp_path, monkeypatch):
    def broken_start(self):
        raise OSError("SetWindowsHookEx exploded")

    ctl = _controller(tmp_path, monkeypatch, **{"HotkeyService.start": broken_start})
    try:
        assert "keyboard shortcuts" in startup.FAILED
    finally:
        ctl.quit()
        startup.FAILED.clear()


def test_fresh_data_folder_without_key_opens_setup(tmp_path, monkeypatch):
    """Right after uninstall: no data folder, no saved key -> onboarding, never a silent exit."""
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path / "gone"))
    from kyenote.app import Controller

    ctl = Controller(qapp(), credentials=MemoryCredentialStore(), show_window=True)
    try:
        assert ctl.onboarding is not None and ctl.onboarding.isVisible()
        assert ctl.main is None
        assert (tmp_path / "gone").is_dir()
    finally:
        ctl.quit()
        ctl.onboarding.close()


def test_onboarded_but_key_missing_opens_setup(tmp_path, monkeypatch):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    from kyenote.app import Controller
    from kyenote.settings import load_settings, save_settings, settings_path

    p = settings_path(tmp_path)
    s = load_settings(p)
    s.onboarding_complete = True
    save_settings(p, s)
    ctl = Controller(qapp(), credentials=MemoryCredentialStore(), show_window=True)
    try:
        assert ctl.onboarding is not None and ctl.onboarding.isVisible()
    finally:
        ctl.quit()
        ctl.onboarding.close()


def test_running_copy_that_does_not_answer_is_reported(tmp_path, monkeypatch, boxes):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    from kyenote import app as app_mod

    class Held:
        signalled = False

        def __init__(self, _d): pass
        def acquire(self): return False
        def owner_pid(self): return 4242

    monkeypatch.setattr(app_mod, "SingleInstance", Held)
    monkeypatch.setattr(app_mod, "QApplication", _FakeQApp)
    assert app_mod.main() == 0
    assert boxes and boxes[0][0] == "Kyenote is already running" and "4242" in boxes[0][1]


def test_running_copy_that_answers_just_shows_its_window(tmp_path, monkeypatch, boxes):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    from kyenote import app as app_mod

    class Held:
        signalled = True

        def __init__(self, _d): pass
        def acquire(self): return False

    monkeypatch.setattr(app_mod, "SingleInstance", Held)
    monkeypatch.setattr(app_mod, "QApplication", _FakeQApp)
    assert app_mod.main() == 0 and boxes == []


class _FakeQApp:
    """Lets main() run up to the single-instance check without a second QApplication."""

    def __init__(self, *_a): self._real = qapp()
    def __getattr__(self, name): return getattr(self._real, name)

    @staticmethod
    def setHighDpiScaleFactorRoundingPolicy(*_a): pass


def test_hook_message_loop_uses_real_msg_fields():
    """wintypes.MSG has hWnd/message/wParam/lParam/time/pt: 'msg.hwnd' raised AttributeError
    on Windows and killed the shortcut thread on the first watchdog tick."""
    from kyenote import hotkey

    fields = {name for name, _ in wintypes.MSG._fields_}
    src = inspect.getsource(hotkey.HotkeyService._win_loop)
    tree = ast.parse(textwrap.dedent(src))
    used = {n.attr for n in ast.walk(tree)
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "msg"}
    assert used and used <= fields, used - fields


def test_main_module_is_guarded():
    src = Path(__import__("kyenote.__main__", fromlist=["x"]).__file__).read_text(encoding="utf-8")
    assert "report_crash" in src and "enable_native_crash_log" in src
