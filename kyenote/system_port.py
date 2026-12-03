"""The real PastePort: Qt clipboard + Win32 focus/SendInput. Runs on the Qt main thread."""

from __future__ import annotations

import logging
import sys
from typing import Callable

from PySide6.QtCore import QMimeData, QTimer
from PySide6.QtGui import QGuiApplication

from kyenote.fields import OwnField
from kyenote.win import focus as winfocus
from kyenote.win.focus import FocusInfo

log = logging.getLogger("kyenote.paste")

# Keep Kyenote's temporary clipboard text out of Windows clipboard history (Win+V) and cloud sync.
_EXCLUDE = (
    ('application/x-qt-windows-mime;value="ExcludeClipboardContentFromMonitorProcessing"', b"\x00\x00\x00\x00"),
    ('application/x-qt-windows-mime;value="CanIncludeInClipboardHistory"', b"\x00\x00\x00\x00"),
    ('application/x-qt-windows-mime;value="CanUploadToCloudClipboard"', b"\x00\x00\x00\x00"),
)


def _sequence() -> int:
    if sys.platform != "win32":
        return 0
    import ctypes

    return int(ctypes.windll.user32.GetClipboardSequenceNumber())


_PROBE_POOL = None
PROBE_TIMEOUT_S = 0.35
PROBE_MAX_CHARS = 20000


def _probe_focused_field() -> object | None:  # pragma: no cover - Windows only
    global _PROBE_POOL
    import concurrent.futures as cf
    import hashlib

    def work():
        from kyenote.win import uia

        field = uia.focused_field(max_value=PROBE_MAX_CHARS)
        if field is None or field.value is None or field.is_password:
            return None
        value = field.value.replace("\r\n", "\n")
        return (len(value), hashlib.sha1(value.encode("utf-8", "replace")).hexdigest())

    if _PROBE_POOL is None:
        _PROBE_POOL = cf.ThreadPoolExecutor(max_workers=1, thread_name_prefix="kyenote-probe")
    try:
        return _PROBE_POOL.submit(work).result(timeout=PROBE_TIMEOUT_S)
    except Exception:
        return None


def _probe_focus_kind() -> tuple[str, bool] | None:  # pragma: no cover - Windows only
    """(UIA control type, editable?) of the focused element, or None when it can't be read quickly."""
    global _PROBE_POOL
    import concurrent.futures as cf

    def work():
        from kyenote.win import uia

        field = uia.focused_field(max_value=200)
        if field is None:
            return None
        editable = bool(field.is_password or field.is_document or field.selection is not None
                        or (field.value is not None and not field.readonly))
        return (field.control_type or "", editable)

    if _PROBE_POOL is None:
        _PROBE_POOL = cf.ThreadPoolExecutor(max_workers=1, thread_name_prefix="kyenote-probe")
    try:
        return _PROBE_POOL.submit(work).result(timeout=PROBE_TIMEOUT_S)
    except Exception:
        return None


class SystemPastePort:
    def __init__(self, remember: Callable[[str, str], None]) -> None:
        self._remember = remember

    # -- own widgets
    def own_insert(self, text: str) -> bool:
        field = OwnField.focused()
        if field is None or field.password:
            return False
        return field.insert(text)

    # -- focus
    def foreground(self) -> FocusInfo:
        try:
            return winfocus.foreground()
        except Exception:
            log.exception("foreground lookup failed")
            return FocusInfo()

    def em_replace(self, hwnd: int, text: str) -> bool:
        try:
            from kyenote.win import edit_control

            return edit_control.replace_selection(hwnd, text)
        except Exception:
            log.exception("EM_REPLACESEL failed")
            return False

    # -- clipboard
    def snapshot(self) -> object:
        source = QGuiApplication.clipboard().mimeData()
        copy = QMimeData()
        if source is None:
            return copy
        try:
            for fmt in source.formats():
                data = source.data(fmt)
                if data is not None and not data.isEmpty():
                    copy.setData(fmt, data)
            if source.hasImage():
                copy.setImageData(source.imageData())
            if source.hasText() and not copy.hasText():
                copy.setText(source.text())
        except Exception:
            log.exception("clipboard snapshot failed")
        return copy

    def set_text(self, text: str) -> bool:
        if sys.platform == "win32":
            # Rendered now through Win32 (retries a busy clipboard, hidden from Win+V),
            # then read back for real: see kyenote/win/clipboard.py for why not Qt.
            from kyenote.win import clipboard as winclip

            try:
                if winclip.set_text(text):
                    return self.clipboard_text() == text.replace("\r\n", "\n")
                log.warning("Win32 clipboard write failed; trying Qt's clipboard")
            except Exception:
                log.exception("Win32 clipboard write failed; trying Qt's clipboard")
        return self._qt_set_text(text)

    def _qt_set_text(self, text: str) -> bool:
        mime = QMimeData()
        mime.setText(text)
        if sys.platform == "win32":
            for fmt, value in _EXCLUDE:
                mime.setData(fmt, value)
        try:
            QGuiApplication.clipboard().setMimeData(mime)
        except Exception:
            log.exception("clipboard write failed")
            return False
        return self.clipboard_text() == text.replace("\r\n", "\n")

    def clipboard_text(self) -> str | None:
        if sys.platform == "win32":
            from kyenote.win import clipboard as winclip

            try:
                return winclip.get_text()
            except Exception:
                log.exception("clipboard read failed")
                return None
        try:
            return QGuiApplication.clipboard().text()
        except Exception:
            return None

    def restore(self, snapshot: object) -> None:
        try:
            if isinstance(snapshot, QMimeData) and snapshot.formats():
                QGuiApplication.clipboard().setMimeData(snapshot)
            else:
                QGuiApplication.clipboard().clear()
        except Exception:
            log.exception("clipboard restore failed")

    def sequence(self) -> int:
        """Clipboard change counter (0 when unknown)."""
        try:
            return _sequence()
        except Exception:
            return 0

    def field_probe(self) -> object | None:
        """A fingerprint of the focused field's text, or None when it can't be read quickly.

        Used to notice a Ctrl+V that changed nothing. Runs UI Automation on a worker
        thread with a short timeout, so a slow or hung app never freezes Kyenote.
        """
        if sys.platform != "win32":
            return None
        return _probe_focused_field()

    def no_text_field(self, fg) -> bool:
        """True only when Kyenote is sure nothing editable has the focus (see fields.py)."""
        if sys.platform != "win32":
            return False
        from kyenote.fields import NO_FIELD_WINDOW_CLASSES, confident_no_text_field
        if (getattr(fg, "window_class", "") or "").lower() in NO_FIELD_WINDOW_CLASSES:
            return True
        kind = _probe_focus_kind()
        if kind is None:
            return False
        control_type, editable = kind
        return confident_no_text_field(fg.window_class, fg.focus_class, control_type, editable)

    # -- keys
    def modifiers_held(self) -> bool:
        from kyenote.win import input as winput

        return bool(winput.modifiers_down())

    def send_paste(self) -> bool:
        if sys.platform != "win32":
            return False
        from kyenote.win import input as winput

        return winput.send_ctrl("v")

    def type_text(self, text: str) -> bool:
        if sys.platform != "win32":
            return False
        from kyenote.win import input as winput

        return winput.type_unicode(text)

    def after(self, ms: int, fn: Callable[[], None]) -> None:
        QTimer.singleShot(ms, fn)

    def remember(self, text: str, reason: str) -> None:
        self._remember(text, reason)

    # -- Voice Edit's last-resort selection read: copy, read, restore
    def copy_selection(self, done: Callable[[str | None], None], wait_ms: int = 1500) -> None:
        if sys.platform != "win32":
            done(None)
            return
        from kyenote.win import input as winput

        snapshot = self.snapshot()
        state = {"waited": 0, "polls": 0, "seq": 0}

        def wait_mods() -> None:
            if winput.modifiers_down() and state["waited"] < wait_ms:
                state["waited"] += 20
                QTimer.singleShot(20, wait_mods)
                return
            state["seq"] = _sequence()
            if not winput.send_ctrl("c"):
                done(None)
                return
            QTimer.singleShot(40, poll)

        def poll() -> None:
            state["polls"] += 1
            if _sequence() != state["seq"]:
                QTimer.singleShot(30, finish)  # let the app finish writing every format
                return
            if state["polls"] < 15:
                QTimer.singleShot(40, poll)
                return
            done("")  # nothing was copied: no selection

        def finish() -> None:
            text = self.clipboard_text() or ""
            self.restore(snapshot)
            done(text.replace("\r\n", "\n"))

        wait_mods()
