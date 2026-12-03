"""The one "Change shortcut" dialog, used in setup and in Settings.

Shows the current keys, fills in the new chord live ("Shift + Win + D") while
keys are held, and on release offers Save or Redo. Nothing is saved until Save.
Clashes with other Kyenote shortcuts, and with everyday Windows / app shortcuts,
are explained inside the dialog.

On Windows the low-level keyboard hook records the chord (so Win, Alt+Tab and
friends can be captured without Windows acting on them). Without the hook (other
platforms, tests) the dialog records Qt key events itself.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QDialog, QFrame, QLabel, QVBoxLayout

from kyenote.hotkey import ACTION_NAMES, describe, validate_binding
from kyenote.ui import theme as t
from kyenote.ui import widgets as w
from kyenote.ui.dialogs import AppDialog

_QT_KEYS = {
    Qt.Key.Key_Shift: "shift", Qt.Key.Key_Control: "ctrl", Qt.Key.Key_Alt: "alt",
    Qt.Key.Key_Meta: "win", Qt.Key.Key_Super_L: "win", Qt.Key.Key_Super_R: "win",
    Qt.Key.Key_Tab: "tab", Qt.Key.Key_Backtab: "tab", Qt.Key.Key_Space: "space",
    Qt.Key.Key_Return: "enter", Qt.Key.Key_Enter: "enter", Qt.Key.Key_Escape: "esc",
    Qt.Key.Key_Up: "up", Qt.Key.Key_Down: "down", Qt.Key.Key_Left: "left", Qt.Key.Key_Right: "right",
    Qt.Key.Key_Backspace: "backspace", Qt.Key.Key_Delete: "delete", Qt.Key.Key_Insert: "insert",
    Qt.Key.Key_Home: "home", Qt.Key.Key_End: "end", Qt.Key.Key_PageUp: "pageup",
    Qt.Key.Key_PageDown: "pagedown", Qt.Key.Key_Period: ".", Qt.Key.Key_Comma: ",",
    Qt.Key.Key_Minus: "-", Qt.Key.Key_Equal: "=", Qt.Key.Key_Slash: "/", Qt.Key.Key_Semicolon: ";",
}

PROMPT = "Press the new keys together, then let go."


def qt_key_name(key: int) -> str:
    """Kyenote's key name for a Qt key code ('' if unknown)."""
    try:
        qkey = Qt.Key(key)
    except ValueError:
        return ""
    if qkey in _QT_KEYS:
        return _QT_KEYS[qkey]
    if Qt.Key.Key_A <= qkey <= Qt.Key.Key_Z or Qt.Key.Key_0 <= qkey <= Qt.Key.Key_9:
        return chr(int(qkey)).lower()
    if Qt.Key.Key_F1 <= qkey <= Qt.Key.Key_F24:
        return f"f{int(qkey) - int(Qt.Key.Key_F1) + 1}"
    return ""


StartCapture = Callable[[Callable[[list], None], Callable[[list], None]], bool]


class ShortcutDialog(AppDialog):
    progress_seen = Signal(list)
    chord_done = Signal(list)

    def __init__(
        self,
        parent,
        action: str,
        label: str,
        current: list[str],
        bindings: dict[str, list[str]],
        start_capture: StartCapture | None = None,
        stop_capture: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent, "Change shortcut", min_width=520, min_height=400, width=560, height=440)
        self.action = action
        self.bindings = {k: list(v) for k, v in (bindings or {}).items()}
        self._start_capture = start_capture
        self._stop_capture = stop_capture
        self._qt_capture = False
        self._qt_down: set[str] = set()
        self._qt_keys: set[str] = set()
        self.keys: list[str] = []
        self.result_keys: list[str] | None = None
        self.set_subtitle(f"{label}. Kyenote listens for the new keys only while this window is open.")

        self.body.addWidget(w.label("Current shortcut", 13, t.P.muted, "medium"))
        self.current_caps = w.KeyCaps(list(current or []))
        self.body.addWidget(self.current_caps)

        self.body.addSpacing(4)
        self.body.addWidget(w.label("New shortcut", 13, t.P.muted, "medium"))
        self.live_box = QFrame()
        self.live_box.setObjectName("shortcutLive")
        box = QVBoxLayout(self.live_box)
        box.setContentsMargins(16, 14, 16, 14)
        self.live = QLabel(PROMPT)
        self.live.setObjectName("shortcutLiveText")
        self.live.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.live.setWordWrap(True)
        box.addWidget(self.live)
        self.body.addWidget(self.live_box)
        self.note = w.Banner("", "info")
        self.body.addWidget(self.note)
        self.add_stretch()

        self.cancel_btn = self.add_cancel()
        self.redo_btn = w.outline("Redo")
        self.redo_btn.clicked.connect(self.redo)
        self.add_button(self.redo_btn)
        self.save_btn = self.add_ok("Save")
        for button in (self.cancel_btn, self.redo_btn, self.save_btn):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setAutoDefault(False)
            button.setDefault(False)
        self.set_validator(self._problem)
        self.progress_seen.connect(self._on_progress)
        self.chord_done.connect(self._on_done)
        self._style_live(recording=True)
        self.begin()

    # ------------------------------------------------------------ capture
    def begin(self) -> None:
        self.keys = []
        self._qt_down.clear()
        self._qt_keys.clear()
        self.live.setText(PROMPT)
        self.note.show_text("", "info")
        self.show_error("")
        self.redo_btn.setEnabled(False)
        self.save_btn.setEnabled(False)
        self._style_live(recording=True)
        started = False
        if self._start_capture is not None:
            try:
                started = bool(self._start_capture(self.progress_seen.emit, self.chord_done.emit))
            except Exception:
                started = False
        self._qt_capture = not started
        if self._qt_capture:
            self.setFocus(Qt.FocusReason.OtherFocusReason)

    def redo(self) -> None:
        self._stop()
        self.begin()

    def _stop(self) -> None:
        if not self._qt_capture and self._stop_capture is not None:
            try:
                self._stop_capture()
            except Exception:
                pass

    def _on_progress(self, keys: list) -> None:
        if self.keys:  # already finished; ignore late progress
            return
        self.live.setText(describe(keys) if keys else PROMPT)
        self._style_live(recording=True)

    def _on_done(self, keys: list) -> None:
        self.keys = sorted(set(keys))
        self.live.setText(describe(self.keys) if self.keys else PROMPT)
        self.redo_btn.setEnabled(True)
        problem = validate_binding(self.action, self.keys, self.bindings)
        self._style_live(recording=False, ok=not problem)
        if problem:
            self.note.show_text(problem, "error")
            self.save_btn.setEnabled(False)
        else:
            same = set(self.keys) == set(self.bindings.get(self.action) or [])
            name = ACTION_NAMES.get(self.action, self.action)
            text = "That's already the shortcut." if same else f"Looks good. Save to use it for {name}, or Redo."
            self.note.show_text(text, "ok")
            self.save_btn.setEnabled(True)

    def _problem(self) -> str | None:
        if not self.keys:
            return "Press the new keys first."
        problem = validate_binding(self.action, self.keys, self.bindings)
        return problem or None

    def accept(self) -> None:
        if self._problem():
            super().accept()  # shows the problem via the validator and stays open
            return
        self.result_keys = list(self.keys)
        self._stop()
        super().accept()

    def reject(self) -> None:
        self._stop()
        super().reject()

    # ------------------------------------------------------------ Qt fallback
    def event(self, ev):  # noqa: D401 - Qt override
        # Qt sends events (e.g. the title change) while __init__ is still running.
        if not getattr(self, "_qt_capture", False):
            return super().event(ev)
        if self._qt_capture and ev.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) and not self.keys:
            if ev.isAutoRepeat():
                return True
            name = qt_key_name(ev.key())
            if not name:
                return True
            if ev.type() == QEvent.Type.KeyPress:
                fresh = name not in self._qt_keys
                self._qt_down.add(name)
                self._qt_keys.add(name)
                if fresh:
                    self._on_progress(sorted(self._qt_keys))
            else:
                self._qt_down.discard(name)
                if not self._qt_down and self._qt_keys:
                    self._on_done(sorted(self._qt_keys))
            return True
        if self._qt_capture and ev.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) and self.keys:
            # After a chord is recorded, keys do nothing until Redo (no accidental Save).
            if ev.type() == QEvent.Type.KeyPress and ev.key() == Qt.Key.Key_Escape:
                self.reject()
            return True
        return super().event(ev)

    # ------------------------------------------------------------ look
    def _style_live(self, *, recording: bool, ok: bool = True) -> None:
        p = t.P
        border = p.button if recording else (p.ok if ok else p.danger)
        self.live_box.setStyleSheet(
            f"QFrame#shortcutLive {{ background: {p.card}; border: 2px dashed {border}; border-radius: 12px; }}"
        )
        self.live.setFont(t.heading(20) if not recording or self.live.text() != PROMPT else t.sans(14, "medium"))
        self.live.setStyleSheet(f"color: {p.ink if self.live.text() != PROMPT else p.muted};")

    def exec_for_keys(self) -> list[str] | None:
        return self.result_keys if self.exec() == QDialog.DialogCode.Accepted else None
