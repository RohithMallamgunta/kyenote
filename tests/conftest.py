import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("KYENOTE_DATA_DIR", tempfile.mkdtemp(prefix="kyenote-tests-"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session", autouse=True)
def qt_application():
    """Keep the one QApplication alive until all Qt tests have finished."""
    if sys.platform == "win32":
        import ctypes
        # Native failures must produce a failed test run, never a hidden Windows dialog.
        ctypes.windll.kernel32.SetErrorMode(3)
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance() or QApplication([])
    application.setQuitOnLastWindowClosed(False)
    yield application


@pytest.fixture(autouse=True)
def simulated_keyboard(monkeypatch):
    """Exercise shortcut logic without installing global OS hooks or sending keys.

    Individual shortcut tests can still replace these boundaries with their own
    fakes. Keep the real hook implementation on the class for its source checks.
    """
    from kyenote import hotkey

    original_init = hotkey.HotkeyService.__init__

    def simulated_init(service, *args, **kwargs):
        original_init(service, *args, **kwargs)
        service._win_loop = lambda: None

    monkeypatch.setattr(hotkey.HotkeyService, "__init__", simulated_init)
    monkeypatch.setattr(hotkey, "_inject_dummy", lambda: None)
    monkeypatch.setattr(hotkey, "_inject_mask_release", lambda _vk: None)


@pytest.fixture(autouse=True)
def qt_objects(qt_application, monkeypatch):
    """Retain controllers and release their Qt objects on the test's GUI thread.

    quit() ends the real application's event loop; it does not delete its windows
    or controllers. Tests keep using that loop, so they must release those objects
    explicitly instead of leaving timers and Python cycles for a later test.
    """
    import gc

    from PySide6.QtCore import QCoreApplication, QEvent, QTimer
    from PySide6.QtWidgets import QApplication
    from shiboken6 import isValid
    from kyenote import app as app_module
    Controller = app_module.Controller

    workers = []
    original_run_in_thread = app_module.run_in_thread

    def tracked_run_in_thread(work, done):
        thread = original_run_in_thread(work, done)
        workers.append(thread)
        return thread

    monkeypatch.setattr(app_module, "run_in_thread", tracked_run_in_thread)
    controllers = []
    original_init = Controller.__init__

    def retained_init(controller, *args, **kwargs):
        controllers.append(controller)
        original_init(controller, *args, **kwargs)

    monkeypatch.setattr(Controller, "__init__", retained_init)
    yield

    for controller in controllers:
        if not isValid(controller):
            continue
        for timer in controller.findChildren(QTimer):
            timer.stop()
        session = getattr(controller, "session", None)
        if session is not None:
            session.cancel()
        for name in ("meter", "player", "hotkeys"):
            service = getattr(controller, name, None)
            if service is not None:
                service.stop()
        hotkeys = getattr(controller, "hotkeys", None)
        thread = getattr(hotkeys, "_thread", None)
        if thread is not None:
            thread.join(timeout=2)
            assert not thread.is_alive(), "The keyboard hook did not stop after its UI test"
    # A callback must finish emitting its Qt signal before its receiver is deleted.
    for worker in workers:
        worker.join(timeout=10)
        assert not worker.is_alive(), "A background UI task did not finish after its test"
    for controller in controllers:
        client = getattr(controller, "client", None)
        if client is not None:
            client.close()

    for widget in QApplication.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    for controller in controllers:
        if isValid(controller):
            controller.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qt_application.processEvents()
    controllers.clear()
    gc.collect()
