"""Reading, selecting and replacing text in the focused field, for Voice Edit.

Two kinds of field:
* OwnField — a Kyenote text box (the onboarding / page practice boxes), driven through Qt.
* ForeignField — any other app. Classic Win32 Edit/RichEdit controls are read
  and selected with EM_GETSEL/WM_GETTEXT/EM_SETSEL; everything else through
  UI Automation. Text is never selected by counting arrow keys.

Targets are chosen in a fixed order (see `choose_target`).
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from kyenote.win.focus import DOCUMENT_PROCESSES, FocusInfo

WHOLE_FIELD_LIMIT = 4000
BROWSERS = ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe", "arc.exe")
LAST_PASTE_TTL = 10 * 60


@dataclass
class LastPaste:
    field_id: str
    text: str
    at: float


@dataclass
class EditTarget:
    text: str
    mode: str  # selection | last_paste | field
    field_id: str


class OwnField:
    """A QLineEdit / QPlainTextEdit / QTextEdit inside Kyenote."""

    def __init__(self, widget) -> None:
        self.widget = widget
        self.field_id = f"own:{id(widget)}"
        self.password = False
        self.elevated = False
        self.is_document = False

    @staticmethod
    def focused():
        from PySide6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit, QTextEdit

        if QApplication.activeWindow() is None:
            return None
        widget = QApplication.focusWidget()
        if isinstance(widget, (QLineEdit, QPlainTextEdit, QTextEdit)) and not widget.isReadOnly():
            field = OwnField(widget)
            if isinstance(widget, QLineEdit) and widget.echoMode() != QLineEdit.EchoMode.Normal:
                field.password = True
            return field
        return None

    def _is_line(self) -> bool:
        from PySide6.QtWidgets import QLineEdit

        return isinstance(self.widget, QLineEdit)

    def selection(self) -> str | None:
        if self._is_line():
            return self.widget.selectedText()
        return self.widget.textCursor().selectedText().replace("\u2029", "\n")

    def text(self) -> str | None:
        if self._is_line():
            return self.widget.text()
        return self.widget.toPlainText()

    def contains(self, needle: str) -> bool | None:
        return needle in (self.text() or "")

    def select(self, needle: str) -> bool:
        text = self.text() or ""
        index = text.rfind(needle)
        if index < 0:
            return False
        if self._is_line():
            self.widget.setSelection(index, len(needle))
            return True
        from PySide6.QtGui import QTextCursor

        cursor = self.widget.textCursor()
        cursor.setPosition(index)
        cursor.setPosition(index + len(needle), QTextCursor.MoveMode.KeepAnchor)
        self.widget.setTextCursor(cursor)
        return True

    def select_all(self) -> bool:
        self.widget.selectAll()
        return True

    def insert(self, text: str) -> bool:
        if self._is_line():
            self.widget.insert(text)
        else:
            self.widget.textCursor().insertText(text)
        return True


class ForeignField:
    def __init__(self, fg: FocusInfo) -> None:
        self.fg = fg
        self.field_id = fg.field_id
        self.password = fg.password
        self.elevated = fg.elevated
        self.rich = fg.focus_class.lower().startswith("richedit")
        self._uia = None
        self._uia_read = False
        self.edit_hwnd = fg.focus if fg.can_replace_sel else 0

    def uia(self):
        if not self._uia_read:
            self._uia_read = True
            try:
                from kyenote.win import uia

                self._uia = uia.focused_field(max_value=200_000)
            except Exception:
                self._uia = None
            if self._uia is not None and self._uia.is_password:
                self.password = True
        return self._uia

    @property
    def is_document(self) -> bool:
        if self.fg.process in DOCUMENT_PROCESSES:
            return True
        info = self.uia()
        return bool(info and info.is_document and self.fg.process in BROWSERS)

    def selection(self) -> str | None:
        """Selected text; '' when we know nothing is selected; None when we can't tell."""
        if self.edit_hwnd:
            from kyenote.win import edit_control

            got = edit_control.selected_text(self.edit_hwnd, self.rich)
            if got is not None:
                return got[0]
        info = self.uia()
        if info is not None and info.selection is not None:
            return info.selection.replace("\r\n", "\n").replace("\r", "\n")
        return None

    def text(self) -> str | None:
        if self.edit_hwnd:
            from kyenote.win import edit_control

            value = edit_control.get_text(self.edit_hwnd)
            if value is not None:
                return value.replace("\r\n", "\n")
        info = self.uia()
        if info is not None and info.value is not None:
            return info.value.replace("\r\n", "\n").replace("\r", "\n")
        return None

    def contains(self, needle: str) -> bool | None:
        text = self.text() if self.edit_hwnd else None
        if text is None:
            from kyenote.win import uia

            return uia.field_contains(needle)
        return needle in text

    def select(self, needle: str) -> bool:
        if self.edit_hwnd:
            from kyenote.win import edit_control

            if edit_control.find_and_select(self.edit_hwnd, needle, self.rich):
                return True
        from kyenote.win import uia

        return uia.select_text(needle)

    def select_all(self) -> bool:
        if self.edit_hwnd:
            from kyenote.win import edit_control

            if edit_control.select_all(self.edit_hwnd):
                return True
        from kyenote.win import uia

        return uia.select_text("", whole=True)


def refusal(field) -> str:
    if field is None:
        return "Click into the text you want to change first."
    if field.password:
        return "Kyenote doesn't edit password fields."
    if field.elevated:
        return "That window runs as administrator, so Kyenote can't edit it."
    return ""


def choose_target(field, selection: str | None, last: LastPaste | None, now: float | None = None) -> EditTarget | None:
    """1. the selection  2. what Kyenote just typed, if still there  3. a short whole field  4. None (ask)."""
    now = time.time() if now is None else now
    if selection and selection.strip():
        return EditTarget(selection, "selection", field.field_id)
    if last is not None and last.field_id == field.field_id and now - last.at < LAST_PASTE_TTL:
        present = field.contains(last.text)
        if present:
            return EditTarget(last.text, "last_paste", field.field_id)
    if not field.is_document:
        text = field.text()
        if text is not None and text.strip() and len(text) <= WHOLE_FIELD_LIMIT:
            return EditTarget(text, "field", field.field_id)
    return None


# ---------------------------------------------------------------- "is there a text box?"
# Used after Dictate / Smart Write: when Kyenote is SURE nothing editable has focus, the text
# goes on the clipboard with a notice instead of a Ctrl+V into nowhere. When unsure (browsers,
# Electron, terminals, custom-drawn editors report poorly), it pastes exactly as before.
NO_FIELD_WINDOW_CLASSES = frozenset({"progman", "workerw", "shell_traywnd", "shell_secondarytraywnd"})
UNSURE_WINDOW_PREFIXES = (
    "chrome_widgetwin",  # Chrome, Edge, Brave, and every Electron app (VS Code, Slack, Teams...)
    "mozillawindowclass", "mozilladialogclass",
    "consolewindowclass", "cascadia_hosting_window_class", "pseudoconsolewindow",  # terminals
    "sunawtframe", "sunawtdialog",  # Java apps
    "qt", "glfw", "sdl_app", "unitywndclass", "unrealwindow",
)
NON_TEXT_CONTROL_TYPES = frozenset({
    "ButtonControl", "CheckBoxControl", "RadioButtonControl", "HyperlinkControl", "ImageControl",
    "ListControl", "ListItemControl", "TreeControl", "TreeItemControl", "MenuItemControl",
    "MenuBarControl", "MenuControl", "TabControl", "TabItemControl", "ToolBarControl",
    "SplitButtonControl", "HeaderItemControl", "DataItemControl", "SliderControl", "ScrollBarControl",
    "TitleBarControl", "ProgressBarControl", "StatusBarControl",
})


def confident_no_text_field(window_class: str, focus_class: str, control_type: str | None,
                            editable: bool | None) -> bool:
    """True only when Kyenote is sure no editable text field has the focus."""
    wc = (window_class or "").lower()
    if wc in NO_FIELD_WINDOW_CLASSES:
        return True  # the desktop or the taskbar
    fc = (focus_class or "").lower()
    if fc == "edit" or fc.startswith("richedit") or "scintilla" in fc:
        return False
    if wc.startswith(UNSURE_WINDOW_PREFIXES) or fc.startswith(UNSURE_WINDOW_PREFIXES):
        return False
    if control_type is None or editable is None or editable:
        return False
    return control_type in NON_TEXT_CONTROL_TYPES
