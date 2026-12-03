"""One themed dialog used everywhere: readable in light and dark, decent size,
with a scrolling body and always-visible footer buttons.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from kyenote.ui import theme as t
from kyenote.ui import widgets as w

EMPTY_ERROR = "This can't be empty."
DELETE_NOTE = "This is permanent. You'll have to re-add or re-download it to use it again."


class AppDialog(QDialog):
    """A resizable modal dialog with a title, scrollable body and a footer."""

    def __init__(
        self,
        parent=None,
        title: str = "Kyenote",
        *,
        min_width: int = 520,
        min_height: int = 360,
        width: int = 560,
        height: int = 420,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("appDialog")
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumSize(min_width, min_height)
        self.resize(width, height)
        self.setSizeGripEnabled(True)
        self.setStyleSheet(t.dialog_stylesheet())

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QFrame()
        header.setObjectName("dialogBody")
        head = QVBoxLayout(header)
        head.setContentsMargins(24, 20, 24, 8)
        head.setSpacing(4)
        self.title_label = QLabel(title)
        self.title_label.setFont(t.heading(18))
        self.title_label.setStyleSheet(f"color: {t.P.ink};")
        self.title_label.setWordWrap(True)
        head.addWidget(self.title_label)
        self.subtitle_label = QLabel("")
        self.subtitle_label.setFont(t.sans(13))
        self.subtitle_label.setStyleSheet(f"color: {t.P.muted};")
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setVisible(False)
        head.addWidget(self.subtitle_label)
        root.addWidget(header)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setObjectName("dialogScroll")
        self.body_host = QFrame()
        self.body_host.setObjectName("dialogBody")
        self.body = QVBoxLayout(self.body_host)
        self.body.setContentsMargins(24, 8, 24, 16)
        self.body.setSpacing(12)
        self._scroll.setWidget(self.body_host)
        root.addWidget(self._scroll, 1)

        self.footer = QFrame()
        self.footer.setObjectName("dialogFooter")
        self.footer_row = QHBoxLayout(self.footer)
        self.footer_row.setContentsMargins(24, 12, 24, 16)
        self.footer_row.setSpacing(8)
        self.error_label = QLabel("")
        self.error_label.setObjectName("dialogError")
        self.error_label.setFont(t.sans(13, "medium"))
        self.error_label.setStyleSheet(f"color: {t.P.danger};")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        self.footer_row.addWidget(self.error_label, 1)
        self.footer_row.addStretch(0)
        root.addWidget(self.footer)
        self._validator = None

    def set_validator(self, fn) -> None:
        """fn() returns an error message (kept open, shown in the footer) or None/"" to accept."""
        self._validator = fn

    def show_error(self, text: str) -> None:
        self.error_label.setText(text or "")
        self.error_label.setVisible(bool(text))

    def accept(self) -> None:  # noqa: D401 - Qt override
        if self._validator is not None:
            problem = self._validator()
            if problem:
                self.show_error(problem)
                return
        self.show_error("")
        super().accept()

    def set_subtitle(self, text: str) -> None:
        self.subtitle_label.setText(text or "")
        self.subtitle_label.setVisible(bool(text))

    def add_stretch(self) -> None:
        self.body.addStretch(1)

    def add_button(self, button, *, default: bool = False) -> None:
        button.setDefault(default)
        button.setAutoDefault(default)
        self.footer_row.addWidget(button)

    def add_cancel(self, text: str = "Cancel") -> "QPushButton":
        button = w.outline(text)
        button.clicked.connect(self.reject)
        self.add_button(button)
        return button

    def add_ok(self, text: str = "OK", *, danger: bool = False) -> "QPushButton":
        button = w.danger_fill(text) if danger else w.primary(text)
        button.clicked.connect(self.accept)
        self.add_button(button, default=not danger)
        return button


def confirm(
    parent,
    title: str,
    text: str,
    *,
    confirm_label: str = "Delete",
    cancel_label: str = "Cancel",
    danger: bool = True,
    extra_note: str | None = DELETE_NOTE,
) -> bool:
    """Ask before a destructive action. Returns True only if confirmed."""
    dlg = AppDialog(parent, title, min_width=460, min_height=260, width=500, height=300)
    body = w.label(text, 14)
    body.setWordWrap(True)
    dlg.body.addWidget(body)
    if extra_note:
        note = w.muted(extra_note, 13)
        note.setWordWrap(True)
        dlg.body.addWidget(note)
    dlg.add_stretch()
    dlg.add_cancel(cancel_label)
    dlg.add_ok(confirm_label, danger=danger)
    return dlg.exec() == QDialog.DialogCode.Accepted


def confirm_delete(parent, title: str, text: str, *, extra_note: str | None = DELETE_NOTE) -> bool:
    return confirm(parent, title, text, confirm_label="Delete", danger=True, extra_note=extra_note)


def prompt_text(
    parent,
    title: str,
    label: str,
    value: str = "",
    *,
    placeholder: str = "",
    multiline: bool = False,
    ok_label: str = "OK",
    required: bool = True,
) -> str | None:
    """A single field dialog. Returns the text, or None if cancelled."""
    dlg = AppDialog(
        parent,
        title,
        min_width=520,
        min_height=420 if multiline else 280,
        width=600 if multiline else 540,
        height=480 if multiline else 300,
    )
    dlg.body.addWidget(w.label(label, 13, t.P.muted, "medium"))
    if multiline:
        field = QPlainTextEdit()
        field.setPlainText(value)
        field.setPlaceholderText(placeholder)
        field.setFont(t.sans(14))
        field.setMinimumHeight(180)
        field.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        dlg.body.addWidget(field, 1)
        getter = field.toPlainText
    else:
        field = QLineEdit()
        field.setText(value)
        field.setPlaceholderText(placeholder)
        field.setFont(t.sans(14))
        field.setMinimumHeight(t.INPUT_HEIGHT)
        dlg.body.addWidget(field)
        dlg.add_stretch()
        getter = field.text
        field.setFocus()
        field.selectAll()
    if required:
        dlg.set_validator(lambda: EMPTY_ERROR if not getter().strip() else None)
    dlg.add_cancel()
    dlg.add_ok(ok_label)
    if dlg.exec() != QDialog.DialogCode.Accepted:
        return None
    return getter().strip()


def prompt_fields(
    parent,
    title: str,
    fields: list[tuple[str, str, str, str]],
    *,
    ok_label: str = "OK",
    required: tuple[str, ...] | None = None,
    validate=None,
) -> dict[str, str] | None:
    """Several labelled fields. Each item is (key, label, value, placeholder).

    `validate(values) -> str | None` runs after the required-field check; a
    message keeps the dialog open and is shown in the footer.
    """
    dlg = AppDialog(parent, title, min_width=520, min_height=320, width=560, height=380)
    editors: dict[str, QLineEdit] = {}
    for key, lab, value, placeholder in fields:
        dlg.body.addWidget(w.label(lab, 13, t.P.muted, "medium"))
        edit = QLineEdit()
        edit.setText(value)
        edit.setPlaceholderText(placeholder)
        edit.setFont(t.sans(14))
        edit.setMinimumHeight(t.INPUT_HEIGHT)
        dlg.body.addWidget(edit)
        editors[key] = edit
    if fields:
        editors[fields[0][0]].setFocus()
    if required is None:  # every field except ones labelled "(optional)"
        must = tuple(k for k, lab, _v, _p in fields if "optional" not in lab.lower())
    else:
        must = required

    def _check():
        for key in must:
            if key in editors and not editors[key].text().strip():
                editors[key].setFocus()
                return EMPTY_ERROR
        if validate is not None:
            values = {key: edit.text().strip() for key, edit in editors.items()}
            problem = validate(values)
            if problem:
                if "sounds" in editors:
                    editors["sounds"].setFocus()
                return problem
        return None

    dlg.set_validator(_check)
    dlg.add_stretch()
    dlg.add_cancel()
    dlg.add_ok(ok_label)
    if dlg.exec() != QDialog.DialogCode.Accepted:
        return None
    return {key: edit.text().strip() for key, edit in editors.items()}


def empty_state(text: str) -> QLabel:
    lab = w.muted(text, 13)
    lab.setWordWrap(True)
    lab.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return lab
