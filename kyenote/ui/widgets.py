"""Small building blocks shared by onboarding, the main window and the pill."""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QWheelEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QStyleOptionButton,
    QVBoxLayout,
    QWidget,
)

from kyenote.ui import theme as t


def _button(text: str, kind: str, height: int | None = None) -> QPushButton:
    button = QPushButton(text)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFixedHeight(height or t.BUTTON_HEIGHT)
    button.setFont(t.sans(13, "semibold"))
    button.setProperty("kind", kind)
    # No eager polish: the first polish (on show) then keeps any font set after this (UI2).
    return button


def primary(text: str) -> QPushButton:
    return _button(text, "primary")


def secondary(text: str) -> QPushButton:
    return _button(text, "secondary")


def outline(text: str) -> QPushButton:
    """Low-emphasis bordered button (Cancel, Back)."""
    return _button(text, "outline")


def link(text: str, size: int = 13) -> QPushButton:
    """Small accent-coloured clickable text, e.g. "Change shortcut"."""
    button = QPushButton(text)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFont(t.sans(size, "semibold"))
    button.setProperty("kind", "link")
    button.setFlat(True)
    button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return button


def quiet(text: str, height: int = 32) -> QPushButton:
    button = _button(text, "quiet", height)
    button.setFont(t.sans(13, "medium"))
    return button


def danger(text: str) -> QPushButton:
    return _button(text, "danger")


def danger_fill(text: str) -> QPushButton:
    return _button(text, "dangerFill")


def _role_color(role: str) -> str:
    return {
        "ink": t.P.ink,
        "muted": t.P.muted,
        "deep": t.P.deep,
        "violet": t.P.violet,
        "faint": t.P.faint,
        "link": t.P.link,
        "warn": t.P.warn,
        "ok": t.P.ok,
        "danger": t.P.danger,
    }.get(role, role)


def apply_label_role(widget: QLabel, role: str) -> None:
    widget.setProperty("ky_role", role)
    extra = "letter-spacing: 1px;" if widget.property("ky_eyebrow") else ""
    widget.setStyleSheet(f"color: {_role_color(role)}; {extra}")


def restyle_text_labels(root) -> None:
    """Re-apply role colours after a live theme switch."""
    from PySide6.QtWidgets import QLabel
    widgets = [root] if isinstance(root, QLabel) else []
    widgets.extend(root.findChildren(QLabel))
    for widget in widgets:
        role = widget.property("ky_role")
        if role:
            apply_label_role(widget, role)


def label(text: str = "", size: int = 14, color: str | None = None, weight: str = "regular", wrap: bool = True) -> QLabel:
    widget = QLabel(text)
    widget.setFont(t.sans(size, weight))
    if color in (None, t.INK, t.P.ink):
        role = "ink"
    elif color in (t.SLATE, t.P.muted):
        role = "muted"
    elif color in (t.DEEP_VIOLET, t.P.deep):
        role = "deep"
    else:
        role = color
    apply_label_role(widget, role)
    widget.setWordWrap(wrap)
    widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return widget


def muted(text: str = "", size: int = 13) -> QLabel:
    return label(text, size, "muted")


def title(text: str, size: int = 26) -> QLabel:
    widget = QLabel(text)
    widget.setFont(t.heading(size))
    apply_label_role(widget, "ink")
    widget.setWordWrap(True)
    return widget


def kicker(text: str) -> QLabel:
    """Small uppercase step label (setup "Step 1 of 5")."""
    widget = QLabel(text.upper())
    widget.setFont(t.sans(11, "semibold"))
    widget.setProperty("ky_eyebrow", True)
    apply_label_role(widget, "muted")
    return widget


def eyebrow(text: str) -> QLabel:
    """Section heading inside a page: bigger, bold, ink (never the button colour)."""
    widget = QLabel(text)
    widget.setFont(t.heading(t.TYPE_SECTION))
    widget.setProperty("ky_section", True)
    apply_label_role(widget, "ink")
    widget.setWordWrap(True)
    return widget


class Banner(QLabel):
    def _colors(self, kind: str):
        p = t.P
        return {
            "info": (p.lilac, p.deep),
            "ok": (p.ok_bg, p.ok),
            "error": (p.danger_bg, p.danger),
            "warn": (p.warn_bg, p.warn),
        }.get(kind, (p.lilac, p.deep))

    def __init__(self, text: str = "", kind: str = "info") -> None:
        super().__init__(text)
        self.setWordWrap(True)
        self.setFont(t.sans(12, "medium"))
        self.setOpenExternalLinks(True)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.show_text(text, kind)

    def show_text(self, text: str, kind: str = "info") -> None:
        bg, fg = self._colors(kind)
        self.kind = kind
        self.setText(text)
        self.setStyleSheet(self._sheet(kind))
        self.setVisible(bool(text))

    def set_inline(self, on: bool = True) -> None:
        """Inside Home's NoticeBox: no own box, just amber text on the box's amber."""
        self._inline = bool(on)
        self.restyle()

    def _sheet(self, kind: str) -> str:
        bg, fg = self._colors(kind)
        if getattr(self, "_inline", False):
            if kind in ("warn", "info"):
                bg, fg = t.P.warn_bg, t.P.warn
            return f"background: {bg}; color: {fg}; border: none; padding: 6px 0;"
        line = {"warn": t.P.warn_line, "ok": t.P.ok_line, "error": t.P.danger_line}.get(kind, t.P.chip_line)
        return (f"background: {bg}; color: {fg}; border: 1px solid {line}; border-radius: 9px;"
                " padding: 6px 12px;")

    def restyle(self) -> None:
        self.setStyleSheet(self._sheet(getattr(self, "kind", "info")))


class Card(QFrame):
    def __init__(self, bg: str = t.CLOUD, padding: int = 20, spacing: int = 10, *, panel: bool = False) -> None:
        super().__init__()
        self.setObjectName("card")
        if panel:
            # A section panel (paper) that holds ordinary cards (soft grey) inside it.
            self.setProperty("ky_panel", True)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(padding, padding, padding, padding)
        self.body.setSpacing(spacing)

    def restyle(self) -> None:
        t.restyle_widget(self)


class StatCard(Card):
    def __init__(self, caption: str, value: str, note: str = "", *, compact: bool = False,
                 mini: bool = False) -> None:
        super().__init__(t.WHITE, 10 if compact else 16, 2 if compact else 4)
        self._compact = compact
        self._mini = mini
        self.caption = muted(caption, 11 if (compact or mini) else 12)
        self.value = QLabel(value)
        self.value.setFont(t.heading(self._value_size()))
        self.note = muted(note, 12 if not mini else 11)
        self.value.setStyleSheet(f"color: {t.P.ink};")
        self.body.addWidget(self.caption)
        self.body.addWidget(self.value)
        self.body.addWidget(self.note)
        if mini:
            # UI2 Home: a small tile (label over a Sora number) inside the highlighted card.
            self.setObjectName("statTile")
            self.body.setContentsMargins(11, 4, 11, 5)
            self.body.setSpacing(0)
            self.note.hide()
        elif not compact:
            # UI2 Insights: caption, Sora 26 number, note.
            self.body.setContentsMargins(15, 11, 15, 11)
            self.body.setSpacing(1)
            self.body.addStretch(1)

    def _value_size(self) -> int:
        if getattr(self, "_mini", False):
            return 17
        return 22 if getattr(self, "_compact", False) else t.TYPE_STAT

    def set_value(self, value: str, note: str | None = None) -> None:
        self.value.setText(value)
        if note is not None:
            self.note.setText(note)

    def restyle(self) -> None:
        super().restyle()
        self.caption.setStyleSheet(f"color: {t.P.muted};")
        self.value.setStyleSheet(f"color: {t.P.ink};")
        self.value.setFont(t.heading(self._value_size()))
        self.note.setStyleSheet(f"color: {t.P.muted};")


class Combo(QComboBox):
    """A combo box of (value, label) pairs."""

    def __init__(self, options: list[tuple[str, str]], value: str | None = None) -> None:
        super().__init__()
        self.setFont(t.sans(13))
        self.set_options(options, value)

    def set_options(self, options: list[tuple[str, str]], value: str | None = None) -> None:
        self.blockSignals(True)
        self.clear()
        for code, text in options:
            self.addItem(text, code)
        if value is not None:
            self.set_value(value)
        self.blockSignals(False)

    def set_value(self, value: str) -> None:
        index = self.findData(value)
        if index >= 0:
            self.setCurrentIndex(index)

    def value(self) -> str:
        return self.currentData()

    def restyle(self) -> None:
        t.restyle_widget(self)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        # Draw a theme-tinted Lucide chevron ourselves so it stays right-aligned
        # and vertically centred (stylesheet file:// arrows are unreliable).
        from kyenote.ui import icons
        pix = icons.pixmap("chevron-down", 13, t.P.muted)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        x = self.width() - 10 - 13
        y = (self.height() - 13) // 2
        painter.drawPixmap(x, y, pix)
        painter.end()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        # A closed dropdown must not change when the page is scrolled.
        # Scrolling the open list itself is handled by the popup view.
        if self.view() is None or not self.view().isVisible():
            event.ignore()
            return
        super().wheelEvent(event)


class SecretField(QWidget):
    """A masked paste box with a show/hide toggle."""

    textChanged = Signal(str)

    def __init__(self, placeholder: str = "") -> None:
        super().__init__()
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit.setFont(t.sans(13))
        self.edit.setMinimumHeight(t.INPUT_HEIGHT)
        self.edit.textChanged.connect(self.textChanged.emit)
        self.toggle = outline("Show")
        # Wide enough for "Show"/"Hide" plus the outline button padding (a fixed 52 px clipped "Show").
        self.toggle.setMinimumWidth(max(64, self.toggle.sizeHint().width()))
        self.toggle.clicked.connect(self._toggle)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.edit, 1)
        row.addWidget(self.toggle)

    def _toggle(self) -> None:
        hidden = self.edit.echoMode() == QLineEdit.EchoMode.Password
        self.edit.setEchoMode(QLineEdit.EchoMode.Normal if hidden else QLineEdit.EchoMode.Password)
        self.toggle.setText("Hide" if hidden else "Show")

    def text(self) -> str:
        return self.edit.text().strip()

    def clear(self) -> None:
        self.edit.clear()


class LevelBar(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.level = 0.0
        self.setFixedHeight(6)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_level(self, level: float) -> None:
        self.level = max(0.0, min(1.0, level))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.HAZE))
        p.drawRoundedRect(0, 0, self.width(), self.height(), 3, 3)
        p.setBrush(QColor(t.VIOLET))
        p.drawRoundedRect(0, 0, int(self.width() * self.level), self.height(), 3, 3)


class KeyCaps(QWidget):
    """Shows a shortcut as one accent chip: "Ctrl + Win" (UI2 one-screen design)."""

    def __init__(self, keys: list[str]) -> None:
        super().__init__()
        self._keys = list(keys or [])
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(0)
        self.chip = QLabel()
        self.chip.setObjectName("chip")
        self.chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.chip.setFont(t.sans(t.TYPE_KEYCAP, "semibold"))
        self.chip.setFixedHeight(t.KEYCAP_HEIGHT)
        self.row.addWidget(self.chip)
        self.row.addStretch(1)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.set_keys(self._keys)

    def text(self) -> str:
        return self.chip.text()

    def set_keys(self, keys: list[str]) -> None:
        self._keys = list(keys or [])
        from kyenote.hotkey import ORDER, pretty_key

        ordered = sorted(self._keys, key=lambda k: ORDER.index(k) if k in ORDER else 10)
        self.chip.setText(" + ".join(pretty_key(k) for k in ordered))
        self.chip.setVisible(bool(ordered))

    def restyle(self) -> None:
        t.restyle_widget(self.chip)


def shortcut_row(keys: list[str], change_label: str = "Change in Settings"):
    """Keycaps with a small accent "Change" link beside them."""
    wrap = QWidget()
    row = QHBoxLayout(wrap)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(8)
    caps = KeyCaps(keys)
    button = link(change_label, 12)
    row.addWidget(caps, 0, Qt.AlignmentFlag.AlignVCenter)
    row.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
    row.addStretch(1)
    wrap.caps = caps  # type: ignore[attr-defined]
    wrap.button = button  # type: ignore[attr-defined]
    return wrap


def scroll(inner: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setObjectName("pageScroll")
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    inner.setObjectName("scrollInner")
    area.setWidget(inner)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    return area


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


class Sep(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("sep")
        self.setFixedHeight(1)
        self.restyle()

    def restyle(self) -> None:
        self.setStyleSheet(f"background: {t.P.line}; border: none;")


def hline() -> QFrame:
    return Sep()


class HoldButton(QPushButton):
    """Press and hold with the mouse: an on-screen stand-in for a hold shortcut."""

    held = Signal(bool)

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # keep the caret in the practice box
        self.setFixedHeight(t.BUTTON_HEIGHT)
        self.restyle()
        self.setFont(t.sans(13, "semibold"))  # same size as the buttons next to it
        self.pressed.connect(lambda: self.held.emit(True))
        self.released.connect(lambda: self.held.emit(False))

    def restyle(self) -> None:
        p = t.P
        # Same filled style as every other button (white text, theme colour); darker while held.
        self.setStyleSheet(
            f"QPushButton {{ background: {p.button}; color: #FFFFFF; border: 1px solid {p.button};"
            f" border-radius: {t.RADIUS_BUTTON}px; padding: 0 12px; font-size: 13px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {p.button_hover}; border-color: {p.button_hover}; }}"
            f"QPushButton:pressed {{ background: {p.button_hover}; border: 2px solid {p.link}; }}"
        )


def clear_button(field, on_clear=None) -> QPushButton:
    """'Clear' next to a practice box's Hold button: empties that box only (no saved data)."""
    button = outline("Clear")
    button.setObjectName("clearButton")
    button.setToolTip("Clear this box")

    def clear() -> None:
        field.clear()
        if on_clear is not None:
            on_clear()

    button.clicked.connect(clear)
    return button


def hold_row(hold: QPushButton, field, on_clear=None, before=(), *, clear: bool = True,
             after=()) -> QHBoxLayout:
    """[optional buttons] [Hold to talk] [Clear] ——— [optional right-side buttons]"""
    row = QHBoxLayout()
    row.setSpacing(8)
    for widget in before:
        row.addWidget(widget)
    row.addWidget(hold)
    if clear:
        row.addWidget(clear_button(field, on_clear))
    row.addStretch(1)
    for widget in after:
        row.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
    return row


def text_button(text: str, size: int = 14) -> QPushButton:
    """A plain text button (no box), e.g. setup's Skip."""
    button = link(text, size)
    button.setObjectName("textButton")
    button.setFixedHeight(t.BUTTON_HEIGHT)
    return button


def sample_swapper(field, samples, label: str = "Try different text") -> QPushButton:
    """Right-aligned text button that swaps the prefilled sample in `field` for the next one."""
    button = link(label, 13)
    button.setObjectName("trySample")
    button.setToolTip("Put a different sample sentence in the box")
    items = [str(x) for x in samples if str(x).strip()]
    state = {"i": 0}

    def current() -> str:
        return field.toPlainText() if hasattr(field, "toPlainText") else field.text()

    def swap() -> None:
        if not items:
            return
        now = current().strip()
        if now in items:
            state["i"] = items.index(now)
        state["i"] = (state["i"] + 1) % len(items)
        text = items[state["i"]]
        if text == now and len(items) > 1:
            state["i"] = (state["i"] + 1) % len(items)
            text = items[state["i"]]
        if hasattr(field, "setPlainText"):
            field.setPlainText(text)
        else:
            field.setText(text)
            field.setCursorPosition(0)

    button.clicked.connect(swap)
    button.samples = items  # type: ignore[attr-defined]
    return button


def swap_row(button: QPushButton) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.addStretch(1)
    row.addWidget(button)
    return row


class Toggle(QCheckBox):
    """An on/off switch (pill track with a round knob). Same API as a checkbox."""

    def __init__(self, text: str = "") -> None:
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(t.sans(13, "medium"))
        self.setStyleSheet(self._sheet())
        self.setMinimumHeight(22)

    TRACK_W, TRACK_H = 34, 19

    def _sheet(self) -> str:
        return (
            f"QCheckBox {{ color: {t.P.ink}; spacing: 10px; background: transparent; }}"
            f"QCheckBox::indicator {{ width: {self.TRACK_W}px; height: {self.TRACK_H}px; border: none; background: transparent; }}"
        )

    def restyle(self) -> None:
        self.setStyleSheet(self._sheet())
        self.update()

    right_switch = False  # UI2 settings rows: label on the left, switch on the far right

    def set_right_switch(self, on: bool = True) -> None:
        self.right_switch = bool(on)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if self.right_switch:
            p = QPainter(self)
            p.setFont(self.font())
            p.setPen(QColor(t.P.ink))
            text_rect = QRect(0, 0, self.width() - self.TRACK_W - 12, self.height())
            p.drawText(text_rect, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), self.text())
            p.end()
            rect = QRect(self.width() - self.TRACK_W, (self.height() - self.TRACK_H) // 2, self.TRACK_W, self.TRACK_H)
        else:
            super().paintEvent(event)
            opt = QStyleOptionButton()
            self.initStyleOption(opt)
            rect = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, opt, self)
            if not rect.isValid():
                rect = QRect(0, (self.height() - self.TRACK_H) // 2, self.TRACK_W, self.TRACK_H)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRect(rect.x(), rect.y() + (rect.height() - self.TRACK_H) // 2, self.TRACK_W, self.TRACK_H)
        on = self.isChecked()
        p.setPen(Qt.PenStyle.NoPen)
        if on:
            p.setBrush(QColor(t.P.violet))
        else:
            # Off must still read as a real switch: a solid grey track (the pale "line" colour
            # made an off switch look disabled, especially on Home's tiles).
            p.setBrush(QColor(t.P.toggle_off))
        if not self.isEnabled():
            c = QColor(t.P.line)
            p.setBrush(c)
        p.drawRoundedRect(track, self.TRACK_H / 2, self.TRACK_H / 2)
        knob = self.TRACK_H - 4
        x = track.right() - knob - 1 if on else track.x() + 2
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRect(x, track.y() + 2, knob, knob))
        p.end()

    def hitButton(self, pos) -> bool:  # noqa: N802
        return self.rect().contains(pos)


def set_dimmed(widget: QWidget, dimmed: bool) -> None:
    """Grey a card out (but keep it clickable where it must be, e.g. its own toggle)."""
    from PySide6.QtWidgets import QGraphicsOpacityEffect
    if dimmed:
        effect = QGraphicsOpacityEffect(widget)
        effect.setOpacity(0.45)
        widget.setGraphicsEffect(effect)
    else:
        widget.setGraphicsEffect(None)
    widget.setProperty("ky_off", bool(dimmed))


TTS_MODEL_OPTIONS = [
    ("bulbul:v4-flash", "Bulbul v4 flash (best)"),
    ("bulbul:v3", "Bulbul v3"),
    ("piper", "Piper (offline, English only)"),
]
PIPER_VOICE_OPTIONS = [("female", "Female (Piper)"), ("male", "Male (Piper)")]
# Read Aloud models that spend a lot of Sarvam credit (Rohith: warn while one is picked).
COSTLY_TTS_MODELS = ("bulbul:v4-flash", "bulbul:v3")
TTS_COST_WARNING = ("This model uses a lot of Sarvam credits. Use it for complex jobs only; "
                    "use the free models for everyday reading.")


HOME_BULBUL_NOTICE = ("Read Aloud is using Bulbul, which uses a lot of Sarvam credits. "
                      "Switch to a free model for everyday reading.")


class CostNotice(QFrame):
    """Home's dismissible amber notice (same colours as the warning Banner), with a link to the
    Read Aloud settings and a ✕. The buttons are styled by this frame, so the theme's link
    restyle never repaints them in the wrong colour."""

    open_settings = Signal()
    dismissed = Signal()

    def __init__(self, text: str = HOME_BULBUL_NOTICE) -> None:
        super().__init__()
        self.setObjectName("homeCostNotice")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 8, 8, 8)
        row.setSpacing(10)
        self.text = QLabel(text)
        self.text.setObjectName("costNoticeText")
        self.text.setWordWrap(True)
        self.text.setFont(t.sans(13, "medium"))
        row.addWidget(self.text, 1)
        self.settings_btn = QPushButton("Read Aloud settings")
        self.settings_btn.setObjectName("costNoticeLink")
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.setFont(t.sans(13, "semibold"))
        self.settings_btn.setFlat(True)
        self.settings_btn.clicked.connect(self.open_settings.emit)
        row.addWidget(self.settings_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self.close_btn = QPushButton("✕")
        self.close_btn.setObjectName("costNoticeClose")
        self.close_btn.setToolTip("Dismiss")
        self.close_btn.setAccessibleName("Dismiss")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setFixedSize(28, 28)
        self.close_btn.setFlat(True)
        self.close_btn.clicked.connect(self.dismissed.emit)
        row.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self.restyle()

    def set_inline(self, on: bool = True) -> None:
        """Inside Home's NoticeBox (UI2): one compact row, the box draws the border."""
        self._inline = bool(on)
        self.layout().setContentsMargins(*((0, 1, 0, 1) if on else (12, 8, 8, 8)))
        self.text.setFont(t.sans(12 if on else 13, "medium"))
        self.settings_btn.setFont(t.sans(12 if on else 13, "semibold"))
        self.close_btn.setFixedSize(*((22, 22) if on else (28, 28)))
        self.restyle()

    def restyle(self) -> None:
        p = t.P
        radius = 0 if getattr(self, "_inline", False) else 10
        self.setStyleSheet(
            f"QFrame#homeCostNotice {{ background: {p.warn_bg}; border-radius: {radius}px; }}"
            f"QLabel#costNoticeText {{ color: {p.warn}; background: transparent; }}"
            f"QPushButton#costNoticeLink {{ color: {p.warn}; background: transparent; border: none;"
            f" text-decoration: underline; padding: 0 4px; min-height: 0; }}"
            f"QPushButton#costNoticeClose {{ color: {p.warn}; background: transparent; border: none;"
            f" border-radius: 14px; padding: 0; min-height: 0; font-size: 14px; }}"
            f"QPushButton#costNoticeClose:hover {{ background: rgba(127, 127, 127, 0.18); }}"
        )


def tts_cost_warning(model: str) -> str:
    """The yellow warning text for a Read Aloud model, or '' for the free (offline) ones."""
    return TTS_COST_WARNING if model in COSTLY_TTS_MODELS else ""


class VoicePicker(QWidget):
    """Model → language → voice with a sample button.

    Piper is the offline model: English only, so the language locks to English
    and the voices are the two downloadable Piper voices (male, female).
    persist=False leaves the saved settings alone (a one-off voice for one read).
    """

    changed = Signal()
    sample = Signal(str, str, str)  # language, model, voice

    def __init__(self, settings, show_model: bool = True, show_play: bool = True, persist: bool = True,
                 language: str = "", cost_warning: bool = False) -> None:
        super().__init__()
        self._cost_warning = cost_warning
        from kyenote.languages import TTS_LANGUAGES, V3_VOICES, voice_label, voices_for
        from PySide6.QtWidgets import QSizePolicy

        self._voices_for = voices_for
        self._label = voice_label
        self._v3 = V3_VOICES
        self.settings = settings
        self.persist = persist
        self._last_lang = ""
        langs = [(c, n) for c, n in TTS_LANGUAGES if c != "auto"]
        start_lang = language if language in [c for c, _ in langs] else "en-IN"
        self.language = Combo(langs, start_lang)
        self.model = Combo(TTS_MODEL_OPTIONS, settings.tts_model)
        self.voice = Combo([])
        self.play = secondary("▶  Play sample")
        self.note = label("", 12, t.SLATE, "normal", True)
        self.note.hide()
        for box in (self.language, self.model, self.voice):
            box.setMinimumWidth(0)
            box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        grid = QVBoxLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(8)
        # One combo per row so labels like "Bulbul v4 flash (best)" don't clip at a small size.
        for caption, widget, visible in (
            ("Model", self.model, show_model),
            ("Language", self.language, True),
        ):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            cap = label(caption, 13, t.SLATE, "medium", False)
            cap.setFixedWidth(72)
            row.addWidget(cap)
            row.addWidget(widget, 1)
            wrap = QWidget()
            wrap.setLayout(row)
            wrap.setVisible(visible)
            grid.addWidget(wrap)
        self.model.setVisible(show_model)
        row2 = QHBoxLayout()
        cap = label("Voice", 13, t.SLATE, "medium", False)
        cap.setFixedWidth(72)
        row2.addWidget(cap)
        row2.addWidget(self.voice, 1)
        if show_play:
            row2.addWidget(self.play)
        else:
            self.play.hide()
        grid.addLayout(row2)
        grid.addWidget(self.note)
        self.cost_warn = Banner("", "warn")
        self.cost_warn.hide()
        grid.addWidget(self.cost_warn)
        self.language.currentIndexChanged.connect(self._fill)
        self.model.currentIndexChanged.connect(self._model_changed)
        self.voice.currentIndexChanged.connect(self._voice_changed)
        self.play.clicked.connect(lambda: self.sample.emit(self.language.value(), self.model.value(), self.voice.value()))
        self._fill()

    def choice(self) -> tuple[str, str, str]:
        """(model, language, voice) currently picked."""
        return self.model.value(), self.language.value(), self.voice.value()

    def _fill(self) -> None:
        model = self.model.value()
        if model == "piper":
            if self.language.value() != "en-IN":
                self._last_lang = self.language.value()
            self.language.blockSignals(True)
            self.language.set_value("en-IN")
            self.language.blockSignals(False)
            self.language.setEnabled(False)
            self.language.setToolTip("Piper voices read English only")
            self.voice.set_options(PIPER_VOICE_OPTIONS, self.settings.tts_piper_voice)
        else:
            if not self.language.isEnabled():
                self.language.setEnabled(True)
                self.language.setToolTip("")
                if self._last_lang:
                    self.language.blockSignals(True)
                    self.language.set_value(self._last_lang)
                    self.language.blockSignals(False)
            lang = self.language.value()
            if model == "bulbul:v3":
                options = [(v, v.title()) for v in self._v3]
                current = self.settings.tts_voices_v3.get(lang)
            else:
                options = [(v, self._label(v)) for v in self._voices_for(lang)]
                current = self.settings.tts_voices.get(lang)
            self.voice.set_options(options, current)
        self._update_note()

    def _update_note(self) -> None:
        if getattr(self, "cost_warn", None) is not None:
            text = tts_cost_warning(self.model.value()) if self._cost_warning else ""
            self.cost_warn.show_text(text, "warn")
        if self.model.value() != "piper":
            self.note.hide()
            return
        from kyenote import offline

        kind = self.voice.value() or "female"
        if offline.tts_installed(kind):
            self.note.setText("Works with no internet. English only.")
        else:
            self.note.setText(f"The {kind} Piper voice isn't downloaded yet (about 60 MB). "
                              "Download it in Settings, Offline models.")
        self.note.show()

    def _model_changed(self) -> None:
        if self.persist:
            self.settings.tts_model = self.model.value()
        self._fill()
        self.changed.emit()

    def _voice_changed(self) -> None:
        lang, voice = self.language.value(), self.voice.value()
        self._update_note()
        if not voice or not self.persist:
            self.changed.emit()
            return
        if self.model.value() == "piper":
            self.settings.tts_piper_voice = voice
        elif self.model.value() == "bulbul:v3":
            self.settings.tts_voices_v3[lang] = voice
        else:
            self.settings.tts_voices[lang] = voice
        self.changed.emit()


class TickCheck(QCheckBox):
    """A checkbox that shows a proper blue tick, never a filled square alone."""

    def __init__(self, text: str = "") -> None:
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(t.sans(13))
        self.setStyleSheet(self._sheet())

    def _sheet(self) -> str:
        p = t.P
        # Hide the default indicator image; we paint the box and tick ourselves.
        return (
            f"QCheckBox {{ color: {p.ink}; spacing: 10px; background: transparent; }}"
            f"QCheckBox::indicator {{ width: {t.CHECK_SIZE}px; height: {t.CHECK_SIZE}px; border: none; background: transparent; }}"
        )

    def restyle(self) -> None:
        self.setStyleSheet(self._sheet())
        self.setFont(t.sans(13))
        self.update()

    wrap = False  # UI2: long labels wrap onto more lines (narrow two-column Settings cards)
    _TEXT_GAP = 10

    def set_wrap(self, on: bool = True) -> None:
        self.wrap = bool(on)
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(self.wrap)
        self.setSizePolicy(policy)
        self.updateGeometry()

    def _text_rect(self, width: int) -> QRect:
        left = t.CHECK_SIZE + self._TEXT_GAP
        return QRect(left, 0, max(10, width - left), 10000)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return self.wrap or super().hasHeightForWidth()

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        if not self.wrap:
            return super().heightForWidth(width)
        from PySide6.QtGui import QFontMetrics
        r = QFontMetrics(self.font()).boundingRect(self._text_rect(width), int(Qt.TextFlag.TextWordWrap), self.text())
        return max(t.CHECK_SIZE + 4, r.height() + 4)

    def minimumSizeHint(self):  # noqa: N802
        if not self.wrap:
            return super().minimumSizeHint()
        return QSize(t.CHECK_SIZE + 80, t.CHECK_SIZE + 4)

    def sizeHint(self):  # noqa: N802
        if not self.wrap:
            return super().sizeHint()
        hint = super().sizeHint()
        return QSize(min(hint.width(), 320), self.heightForWidth(min(hint.width(), 320)))

    def hitButton(self, pos) -> bool:  # noqa: N802
        if self.wrap:
            return self.rect().contains(pos)
        return super().hitButton(pos)

    def paintEvent(self, event) -> None:  # noqa: N802
        if self.wrap:
            p = QPainter(self)
            p.setFont(self.font())
            p.setPen(QColor(t.P.ink if self.isEnabled() else t.P.faint))
            p.drawText(self._text_rect(self.width()).adjusted(0, 1, 0, 0),
                       int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop), self.text())
            p.end()
            line = self.fontMetrics().height()
            rect = QRect(0, max(0, (line - t.CHECK_SIZE) // 2 + 1), t.CHECK_SIZE, t.CHECK_SIZE)
        else:
            super().paintEvent(event)
            opt = QStyleOptionButton()
            self.initStyleOption(opt)
            rect = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, opt, self)
            if not rect.isValid():
                rect = QRect(0, (self.height() - t.CHECK_SIZE) // 2, t.CHECK_SIZE, t.CHECK_SIZE)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = t.CHECK_SIZE
        box = QRect(rect.x() + (rect.width() - size) // 2, rect.y() + (rect.height() - size) // 2, size, size)
        if getattr(self, "radio", False):
            # Single-choice tile dot (UI2): ring when off, thick accent ring + white centre when on.
            ring = box.adjusted(1, 1, -1, -1)
            if self.isChecked():
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(t.P.violet))
                p.drawEllipse(ring)
                p.setBrush(QColor("#FFFFFF"))
                c = ring.width() * 0.34
                p.drawEllipse(QRectF(ring.center().x() - c / 2 + 0.5, ring.center().y() - c / 2 + 0.5, c, c))
            else:
                p.setPen(QPen(QColor(t.P.faint), 1.5))
                p.setBrush(QColor(t.P.input_bg))
                p.drawEllipse(ring)
            p.end()
            return
        if self.isChecked():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.P.violet))
            p.drawRoundedRect(box, t.RADIUS_CHECK, t.RADIUS_CHECK)
            # White tick.
            tick = QPen(QColor(t.P.tick), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            p.setPen(tick)
            p.setBrush(Qt.BrushStyle.NoBrush)
            path = QPainterPath()
            x, y, s = box.x(), box.y(), box.width()
            path.moveTo(x + s * 0.22, y + s * 0.52)
            path.lineTo(x + s * 0.42, y + s * 0.72)
            path.lineTo(x + s * 0.78, y + s * 0.30)
            p.drawPath(path)
        else:
            p.setPen(QPen(QColor(t.P.faint), 1.5))
            p.setBrush(QColor(t.P.input_bg))
            p.drawRoundedRect(box.adjusted(1, 1, -1, -1), t.RADIUS_CHECK, t.RADIUS_CHECK)
        p.end()


class MultiChecks(QWidget):
    """Independent tick checkboxes (for choosing both, e.g. male and female voices)."""

    changed = Signal()

    def __init__(self, options: list[tuple[str, str]], selected: list[str] | None = None) -> None:
        super().__init__()
        self._boxes: dict[str, TickCheck] = {}
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)
        chosen = set(selected or [])
        for code, title in options:
            box = TickCheck(title)
            box.setChecked(code in chosen)
            box.toggled.connect(lambda _on: self.changed.emit())
            col.addWidget(box)
            self._boxes[code] = box

    def values(self) -> list[str]:
        return [code for code, box in self._boxes.items() if box.isChecked()]

    def set_values(self, selected: list[str]) -> None:
        chosen = set(selected or [])
        for code, box in self._boxes.items():
            box.blockSignals(True)
            box.setChecked(code in chosen)
            box.blockSignals(False)


class ExclusiveChecks(QWidget):
    """A group of checkboxes where only one can be on (used instead of radio buttons)."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str, str]], value: str = "", bold_title: bool = False,
                 *, horizontal: bool = False, tiles: bool = False) -> None:
        super().__init__()
        self._boxes: dict[str, TickCheck] = {}
        self._value = value
        self.tiles: dict[str, RadioTile] = {}
        col = QHBoxLayout(self) if horizontal else QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(22 if horizontal else 4)
        if tiles:
            col.setSpacing(6)
        for code, title, note in options:
            box = TickCheck()
            if tiles:
                tile = RadioTile(box, title, note)
                self.tiles[code] = tile
                col.addWidget(tile, 1 if horizontal else 0)
            elif note:
                if bold_title:
                    box.setText("")
                    row = QVBoxLayout()
                    row.setContentsMargins(0, 0, 0, 0)
                    row.setSpacing(0)
                    head = label(title, 14, t.INK, "semibold", False)
                    body = muted(note, 12)
                    wrap = QWidget()
                    inner = QHBoxLayout(wrap)
                    inner.setContentsMargins(0, 0, 0, 0)
                    inner.addWidget(box, 0, Qt.AlignmentFlag.AlignTop)
                    texts = QVBoxLayout()
                    texts.setContentsMargins(0, 0, 0, 0)
                    texts.setSpacing(0)
                    texts.addWidget(head)
                    texts.addWidget(body)
                    inner.addLayout(texts, 1)
                    col.addWidget(wrap)
                else:
                    box.setText(f"{title}  -  {note}")
                    col.addWidget(box)
            else:
                box.setText(title)
                col.addWidget(box)
            box.setChecked(code == value)
            box.toggled.connect(lambda on, c=code: self._toggled(c, on))
            self._boxes[code] = box
        if horizontal and not tiles:
            col.addStretch(1)

    def _toggled(self, code: str, on: bool) -> None:
        if not on:
            if self._value == code and not self._boxes[code].isChecked():
                # Keep at least one selected.
                self._boxes[code].blockSignals(True)
                self._boxes[code].setChecked(True)
                self._boxes[code].blockSignals(False)
            self._restyle_tiles()
            return
        self._value = code
        for other, box in self._boxes.items():
            if other != code and box.isChecked():
                box.blockSignals(True)
                box.setChecked(False)
                box.blockSignals(False)
        self._restyle_tiles()
        self.changed.emit(code)

    def _restyle_tiles(self) -> None:
        # Unchecking the others is done with signals blocked, so repaint every tile here.
        for tile in self.tiles.values():
            tile.restyle()

    def value(self) -> str:
        return self._value

    def set_value(self, value: str) -> None:
        if value in self._boxes:
            self._boxes[value].setChecked(True)

    def restyle(self) -> None:
        for box in self._boxes.values():
            box.restyle()
        for tile in self.tiles.values():
            tile.restyle()


def icon_button(name: str, tip: str = "", danger: bool = False, *, color: str | None = None,
                size: int = 18, button_size: int = 32) -> QPushButton:
    """A square button that shows a tinted Lucide SVG, with a tooltip and no text."""
    from PySide6.QtCore import QSize
    from kyenote.ui import icons

    button = QPushButton()
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFixedSize(button_size, button_size)
    button.setToolTip(tip or name)
    button.setIconSize(QSize(size, size))
    tint = color or (t.P.danger if danger else t.P.ink)
    button.setIcon(icons.qicon(name, size, tint))
    button.setProperty("kind", "icon")
    button.setProperty("icon_name", name)
    button.setProperty("icon_danger", danger)
    button.setProperty("icon_color", color or "")
    button.setFlat(True)
    t.restyle_widget(button)
    return button


def restyle_icon_button(button: QPushButton) -> None:
    from PySide6.QtCore import QSize
    from kyenote.ui import icons

    name = button.property("icon_name") or ""
    if not name:
        return
    danger = bool(button.property("icon_danger"))
    color = button.property("icon_color") or ""
    tint = color or (t.P.danger if danger else t.P.ink)
    size = button.iconSize().width() or 18
    button.setIcon(icons.qicon(name, size, tint))
    button.setIconSize(QSize(size, size))
    t.restyle_widget(button)



class DownloadRow(QWidget):
    """One offline model or voice: title, status, progress, download, cancel, retry and delete.

    With `with_menu=True` (dictation models) a vertical three-dot menu sits next to the
    Download button: Delete for the downloaded model, "Switch to this" for the others.
    """

    download = Signal()
    delete = Signal()
    cancel = Signal()
    switch = Signal()

    def __init__(self, title: str, subtitle: str = "", *, with_menu: bool = False) -> None:
        super().__init__()
        self._title = title
        self._subtitle = subtitle
        self._installed = False
        self._busy = False
        self._paused = False
        self._locked = False
        self._with_menu = with_menu
        self._menu_actions: list[tuple[str, str]] = []
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 2, 0, 2)
        root.setSpacing(6)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(1)
        self.title_lab = label(title, 13, None, "semibold")
        self.sub_lab = muted(subtitle, 11)
        col.addWidget(self.title_lab)
        col.addWidget(self.sub_lab)
        top.addLayout(col, 1)
        self.status = muted("", 13)
        top.addWidget(self.status, 0, Qt.AlignmentFlag.AlignVCenter)
        self.cancel_btn = link("Cancel", 13)
        self.cancel_btn.setObjectName("cancelDownload")
        self.cancel_btn.clicked.connect(self._cancel)
        self.cancel_btn.hide()
        top.addWidget(self.cancel_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self.download_btn = secondary("Download")
        self.download_btn.setFixedHeight(28)
        self.download_btn.setFont(t.sans(12, "semibold"))
        try:
            from kyenote.ui import icons as _icons
            self.download_btn.setIcon(_icons.qicon("download", 14, "#FFFFFF"))
            self.download_btn.setIconSize(QSize(14, 14))
        except Exception:
            pass
        self.download_btn.clicked.connect(self._start)
        self.trash = icon_button("trash-2", "Delete this download", danger=True)
        self.trash.clicked.connect(self.delete.emit)
        self.trash.hide()
        top.addWidget(self.download_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(self.trash, 0, Qt.AlignmentFlag.AlignVCenter)
        self.menu_btn = icon_button("ellipsis-vertical", "More options")
        self.menu_btn.clicked.connect(self._open_menu)
        self.menu_btn.setVisible(with_menu)
        top.addWidget(self.menu_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        self.bar.setRange(0, 100)
        self.bar.hide()
        root.addWidget(self.bar)

    # ------------------------------------------------------------ menu
    def menu_items(self) -> list[tuple[str, str]]:
        """[(action, label)] the three-dot menu shows right now."""
        if self._busy:
            return [("cancel", "Cancel download")]
        if self._installed:
            return [("delete", "Delete")]
        if self._locked:
            return [("switch", "Switch to this")]
        return [("download", "Download")]

    def trigger(self, action: str) -> None:
        if action == "delete":
            self.delete.emit()
        elif action == "switch":
            self.switch.emit()
        elif action == "download":
            self._start()
        elif action == "cancel":
            self._cancel()

    def _open_menu(self) -> None:
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        for action, text in self.menu_items():
            act = menu.addAction(text)
            act.triggered.connect(lambda _=False, a=action: self.trigger(a))
        menu.exec(self.menu_btn.mapToGlobal(self.menu_btn.rect().bottomLeft()))

    # ------------------------------------------------------------ states
    def _start(self) -> None:
        if (self._busy and not self._paused) or self._installed or self._locked:
            return
        self._paused = False
        self.set_progress(max(0.0, self.bar.value() / 100.0 if self.bar.isVisible() else 0.0), "Starting…")
        self.download.emit()

    def _cancel(self) -> None:
        if not (self._busy or self._paused):
            return
        self.status.setText("Cancelling…")
        self.cancel.emit()

    def set_locked(self, locked: bool, reason: str = "") -> None:
        """Greyed out because another model is the active one (or is downloading)."""
        self._locked = bool(locked) and not self._installed
        self.title_lab.setStyleSheet(f"color: {t.P.muted if self._locked else t.P.ink};")
        if not self._busy:
            self.download_btn.setEnabled(not self._locked)
            if self._locked and reason:
                self.status.setText(reason)
                self.status.setStyleSheet(f"color: {t.P.muted};")
            elif not self._installed and not self._paused:
                self.status.setText("")

    def set_installed(self, installed: bool, message: str = "") -> None:
        self._installed = bool(installed)
        self._busy = False
        self._paused = False
        self.bar.hide()
        self.bar.setValue(0)
        self.cancel_btn.hide()
        self.download_btn.setText("Download")
        self.download_btn.setVisible(not self._installed)
        self.download_btn.setEnabled(not self._locked)
        self.trash.setVisible(self._installed and not self._with_menu)
        if self._installed:
            self._locked = False
            self.title_lab.setStyleSheet(f"color: {t.P.ink};")
            self.status.setText(message or "Downloaded")
            self.status.setStyleSheet(f"color: {t.P.ok};")
        else:
            self.status.setText(message or "")
            self.status.setStyleSheet(f"color: {t.P.muted};")

    def set_paused(self, message: str = "") -> None:
        """No internet: keep the bar where it stopped and offer Retry (and Cancel)."""
        self._busy = False
        self._paused = True
        self.bar.show()
        self.bar.setRange(0, 100)
        self.download_btn.setText("Retry")
        self.download_btn.setVisible(True)
        self.download_btn.setEnabled(True)
        self.cancel_btn.show()
        self.status.setText(message or "No internet. Download paused.")
        self.status.setStyleSheet(f"color: {t.P.warn};")

    def set_progress(self, fraction: float, message: str = "") -> None:
        if fraction < 0:
            self._busy = False
            self._paused = False
            self.bar.hide()
            self.cancel_btn.hide()
            self.download_btn.setText("Retry")
            self.download_btn.setVisible(True)
            self.download_btn.setEnabled(True)
            self.status.setText(message or "Download failed. Check your connection and retry.")
            self.status.setStyleSheet(f"color: {t.P.danger};")
            return
        self._busy = fraction < 1.0
        self._paused = False
        self.bar.show()
        if fraction < 0.01:
            self.bar.setRange(0, 0)  # busy pulse when we don't know the size yet
        else:
            self.bar.setRange(0, 100)
            self.bar.setValue(int(max(0.0, min(1.0, fraction)) * 100))
        self.download_btn.setEnabled(False)
        self.download_btn.setVisible(not self._with_menu or not self._busy)
        self.cancel_btn.setVisible(self._busy)
        self.status.setText(message or (f"{int(fraction * 100)}%" if fraction >= 0 else ""))
        self.status.setStyleSheet(f"color: {t.P.ink};")
        if fraction >= 1.0:
            self.set_installed(True, message or "Downloaded")

    def restyle(self) -> None:
        self.title_lab.setStyleSheet(f"color: {t.P.muted if self._locked else t.P.ink};")
        self.sub_lab.setStyleSheet(f"color: {t.P.muted};")
        restyle_icon_button(self.trash)
        restyle_icon_button(self.menu_btn)


# --------------------------------------------------------------------------- UI2 building blocks
# The approved one-screen redesign (Light.pdf / Dark.pdf / Setup.pdf). Layout and look only.

class Badge(QLabel):
    """A small rounded square holding a tinted Lucide icon (card-title icon)."""

    def __init__(self, icon: str, size: int = 26, icon_size: int = 14) -> None:
        super().__init__()
        self.setObjectName("badge")
        self._icon, self._icon_size = icon, icon_size
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.restyle()

    def restyle(self) -> None:
        from kyenote.ui import icons
        t.restyle_widget(self)
        try:
            self.setPixmap(icons.pixmap(self._icon, self._icon_size, t.P.link))
        except Exception:
            self.clear()


def card_title(text: str, icon: str = "", size: float = 15.5) -> QWidget:
    """L2 heading: [icon badge] Title (Sora). Returns the row; .label is the text label."""
    wrap = QWidget()
    row = QHBoxLayout(wrap)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(9)
    if icon:
        wrap.badge = Badge(icon)  # type: ignore[attr-defined]
        row.addWidget(wrap.badge, 0, Qt.AlignmentFlag.AlignVCenter)
    lab = QLabel(text)
    lab.setFont(t.heading(int(round(size))))
    apply_label_role(lab, "ink")
    row.addWidget(lab, 0, Qt.AlignmentFlag.AlignVCenter)
    row.addStretch(1)
    wrap.label = lab  # type: ignore[attr-defined]
    wrap.row = row  # type: ignore[attr-defined]
    return wrap


def h3(text: str) -> QLabel:
    """L3 subheading: small uppercase accent letters (APPEARANCE, KEYBOARD SHORTCUTS…)."""
    widget = QLabel(text)
    widget.setObjectName("h3")
    font = t.sans(10, "bold")
    font.setPixelSize(10)
    font.setCapitalization(font.Capitalization.AllUppercase)  # text() keeps its own case
    font.setLetterSpacing(font.SpacingType.AbsoluteSpacing, 1.3)
    widget.setFont(font)
    widget.setProperty("ky_h3", True)
    return widget


def chip(text: str) -> QLabel:
    """A static accent chip, e.g. a shortcut written out ("Ctrl + Win")."""
    widget = QLabel(text)
    widget.setObjectName("chip")
    widget.setFont(t.sans(12, "semibold"))
    widget.setFixedHeight(t.KEYCAP_HEIGHT)
    widget.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return widget


def tag(text: str) -> QLabel:
    widget = QLabel(text)
    widget.setObjectName("tag")
    widget.setFont(t.sans(11, "semibold"))
    widget.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return widget


def ghost(text: str, height: int | None = None) -> QPushButton:
    """Bordered low-emphasis button (the design's .btn.ghost)."""
    return _button(text, "outline", height)


def set_highlight(card: QFrame, on: bool = True) -> None:
    """Accent-bordered, tinted card (the design's .card.hl)."""
    card.setProperty("ky_hl", bool(on))
    t.restyle_widget(card)


class SegTabs(QFrame):
    """The in-page category switcher (segmented pill). Emits changed(index)."""

    changed = Signal(int)

    def __init__(self, labels: list[str], small: bool = False) -> None:
        super().__init__()
        self.setObjectName("segSmall" if small else "segTabs")
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        row = QHBoxLayout(self)
        pad = 2 if small else 3
        row.setContentsMargins(pad, pad, pad, pad)
        row.setSpacing(2)
        self.buttons: list[QPushButton] = []
        for i, text in enumerate(labels):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setProperty("kind", "tabSmall" if small else "tab")
            b.setFont(t.sans(11 if small else 12, "semibold" if small else "medium"))
            b.setFixedHeight(22 if small else 26)
            b.clicked.connect(lambda _=False, j=i: self.set_index(j, emit=True))
            row.addWidget(b)
            self.buttons.append(b)
        self._index = -1
        self.set_index(0)

    def index(self) -> int:
        return self._index

    def set_index(self, index: int, emit: bool = False) -> None:
        index = max(0, min(len(self.buttons) - 1, index))
        for j, b in enumerate(self.buttons):
            b.setChecked(j == index)
            b.setFont(t.sans(b.font().pixelSize(), "semibold" if (j == index or b.property("kind") == "tabSmall") else "medium"))
        self._index = index
        if emit:
            self.changed.emit(index)

    def restyle(self) -> None:
        t.restyle_widget(self)
        for b in self.buttons:
            t.restyle_widget(b)


class RadioTile(QFrame):
    """One single-choice tile: round dot, bold title, muted note; the whole tile is clickable.

    Wraps a TickCheck (radio look) so code and tests that toggle `.box` keep working."""

    def __init__(self, box: "TickCheck", title: str, note: str = "") -> None:
        super().__init__()
        self.setObjectName("radioTile")
        self.box = box
        box.radio = True
        box.setText("")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(3)
        lay.addWidget(box, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(1)
        self.head = label(title, 12, t.INK, "semibold", True)
        texts.addWidget(self.head)
        self.note = muted(note, 11) if note else None
        if self.note is not None:
            texts.addWidget(self.note)
        lay.addLayout(texts, 1)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        box.toggled.connect(lambda _on: self.restyle())
        self.restyle()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.box.isEnabled():
            self.box.setChecked(True)
        super().mousePressEvent(event)

    def restyle(self) -> None:
        p = t.P
        on = self.box.isChecked()
        bg = p.lilac if on else p.opt_bg
        line = p.violet if on else p.line
        self.setStyleSheet(f"QFrame#radioTile {{ background: {bg}; border: 1px solid {line}; border-radius: 9px; }}")
        self.box.restyle()


class PillToggle(Toggle):
    """Setup's Mouse Orb switch drawn as one pill: [● Mouse Orb] (UI2). Same API as Toggle."""

    def sizeHint(self) -> QSize:  # noqa: N802
        fm = self.fontMetrics()
        return QSize(fm.horizontalAdvance(self.text()) + 6 + 18 + 8 + 14, 28)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        on = self.isChecked()
        if on:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.P.button))
        else:
            p.setPen(QPen(QColor(t.P.line), 1))
            p.setBrush(QColor(t.P.card))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        knob = 18
        y = (self.height() - knob) / 2
        x = 6 if on else self.width() - 6 - knob
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FFFFFF") if on else QColor(t.P.toggle_off))
        p.drawEllipse(QRectF(x, y, knob, knob))
        p.setPen(QColor("#FFFFFF") if on else QColor(t.P.muted))
        p.setFont(self.font())
        text_rect = QRectF(6 + knob + 8, 0, self.width() - knob - 26, self.height()) if on else \
            QRectF(14, 0, self.width() - knob - 26, self.height())
        p.drawText(text_rect, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), self.text())
        p.end()


class OrbPicture(QLabel):
    """A Mouse Orb setup picture that fills its card's width at the GIF's own aspect ratio.

    The animated GIF stays attached with setMovie() (so .movie() works and QMovie drives the
    frames), but each frame is drawn here, smoothly scaled from the full-size frame at the
    screen's pixel ratio: no side crop, no blocky upscaling on 125-150% displays."""

    def __init__(self, aspect: float) -> None:
        super().__init__()
        self._aspect = max(0.1, float(aspect))
        self._cache: tuple | None = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(60)
        self.setFixedHeight(int(round(200 / self._aspect)))

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return int(round(width / self._aspect))

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(200, self.heightForWidth(200))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(60, self.height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        h = self.heightForWidth(self.width())
        if h != self.height():
            self.setFixedHeight(h)

    def _source(self):
        movie = self.movie()
        if movie is not None:
            return movie.currentImage(), ("m", movie.currentFrameNumber())
        pix = self.pixmap()
        if pix is not None and not pix.isNull():
            return pix.toImage(), ("p", pix.cacheKey())
        return None, None

    def paintEvent(self, event) -> None:  # noqa: N802
        image, key = self._source()
        if image is None or image.isNull():
            return
        dpr = max(1.0, self.devicePixelRatioF())
        w_, h_ = self.width(), self.height()
        ck = (key, w_, h_, dpr)
        if self._cache is None or self._cache[0] != ck:
            from PySide6.QtGui import QPixmap
            scaled = image.scaled(max(1, int(w_ * dpr)), max(1, int(h_ * dpr)),
                                  Qt.AspectRatioMode.KeepAspectRatio,
                                  Qt.TransformationMode.SmoothTransformation)
            pm = QPixmap.fromImage(scaled)
            pm.setDevicePixelRatio(dpr)
            self._cache = (ck, pm)
        pm = self._cache[1]
        lw, lh = pm.width() / dpr, pm.height() / dpr
        x, y = (w_ - lw) / 2, (h_ - lh) / 2
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(x, y, lw, lh), 8, 8)
        p.setClipPath(path)
        p.drawPixmap(QRectF(x, y, lw, lh), pm, QRectF(0, 0, pm.width(), pm.height()))
        p.end()


class NoticeBox(QFrame):
    """Home's single amber notice box (UI2): each notice is one row with a warning icon and a
    thin divider. A row is shown only while its notice wants to be visible, so the notices keep
    their own show()/hide() logic (Banner.show_text, CostNotice) exactly as before."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("noticeBox")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(12, 1, 8, 1)
        self._lay.setSpacing(0)
        self._rows: list[tuple[QFrame, QWidget, QLabel]] = []
        self.hide()

    def add(self, notice: QWidget) -> None:
        row = QFrame()
        row.setObjectName("noticeRow")
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(9)
        icon = QLabel()
        icon.setObjectName("noticeIcon")
        icon.setFixedSize(16, 16)
        rl.addWidget(icon, 0, Qt.AlignmentFlag.AlignVCenter)
        rl.addWidget(notice, 1)
        if hasattr(notice, "set_inline"):
            notice.set_inline(True)
        self._lay.addWidget(row)
        self._rows.append((row, notice, icon))
        notice.installEventFilter(self)
        self.restyle()

    def notices(self) -> list[QWidget]:
        return [n for _r, n, _i in self._rows]

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        from PySide6.QtCore import QEvent
        if event.type() in (QEvent.Type.ShowToParent, QEvent.Type.HideToParent):
            self.refresh()
        return False

    def refresh(self) -> None:
        any_on = False
        first = True
        for row, notice, _icon in self._rows:
            on = not notice.isHidden()
            row.setVisible(on)
            if on:
                if row.property("ky_first") != first:
                    row.setProperty("ky_first", first)
                    t.restyle_widget(row)
                first = False
                any_on = True
        self.setVisible(any_on)

    def restyle(self) -> None:
        from kyenote.ui import icons
        t.restyle_widget(self)
        for row, notice, icon in self._rows:
            t.restyle_widget(row)
            try:
                icon.setPixmap(icons.pixmap("warn", 14, t.P.warn))
            except Exception:
                icon.clear()
        self.refresh()



class ElideLabel(QLabel):
    """One-line label that ends in “…” when it is too wide (UI2 Home rows). text() stays whole."""

    def __init__(self, text: str = "", size: int = 13, role: str = "ink", weight: str = "regular") -> None:
        super().__init__(text)
        self.setFont(t.sans(size, weight))
        apply_label_role(self, role)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(40)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setFont(self.font())
        p.setPen(self.palette().color(self.foregroundRole()))
        r = self.contentsRect()
        text = self.fontMetrics().elidedText((self.text() or "").replace("\n", " "),
                                             Qt.TextElideMode.ElideRight, r.width())
        p.drawText(r, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), text)
        p.end()
