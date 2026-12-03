"""Floating windows: the pill (listening, working, edited+Undo, reading, messages),
the small status pill, the Mouse Orb, the read-aloud chooser, the area-drag
screen and the block outline.

Listening, Writing and short messages use the small flat MiniPill, anchored to the
Mouse Orb (or bottom-centre when the bar is off). The big Pill is kept for the
states that need buttons: Undo, reading controls, choices and links. No overlay
ever shows words while you are still speaking.

None of them take keyboard focus (WS_EX_NOACTIVATE via WindowDoesNotAcceptFocus),
so the app you are typing into keeps its caret. Only the area screen activates,
because it is a deliberate full-screen drag.
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QImage, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from kyenote.ui import theme as t


def float_flags(widget: QWidget, focusable: bool = False) -> None:
    flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
    if not focusable:
        flags |= Qt.WindowType.WindowDoesNotAcceptFocus
    widget.setWindowFlags(flags)
    if not focusable:
        widget.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    widget.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)


def _current_screen():
    return QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()


def _style_pill_button(button: QPushButton, accent: bool = False) -> None:
    bg = t.VIOLET if accent else "#262A52"
    hover = t.DEEP_VIOLET if accent else "#33386A"
    button.setStyleSheet(
        f"QPushButton {{ background: {bg}; color: #FFFFFF; border: none; border-radius: 9px; padding: 0 12px; }}"
        f"QPushButton:hover {{ background: {hover}; }}"
    )


def _pill_button(text: str, accent: bool = False) -> QPushButton:
    b = QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    b.setFixedHeight(30)
    b.setFont(t.sans(13, "semibold"))
    b.setProperty("pill_accent", bool(accent))
    _style_pill_button(b, accent)
    return b


class Pill(QWidget):
    undo_clicked = Signal()
    pause_clicked = Signal()
    stop_clicked = Signal()
    speed_clicked = Signal()
    link_clicked = Signal(str)
    choice_clicked = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        float_flags(self)
        self.state = "hidden"
        self.kind = "dictate"
        self.level = 0.0
        self.started = 0.0
        self._phase = 0.0
        self._countdown_total = 0.0
        self._countdown_end = 0.0
        self._link_url = ""
        self.setMinimumWidth(380)
        self.setMaximumWidth(620)

        self.title = QLabel("")
        self.title.setFont(t.sans(14, "semibold"))
        self.title.setStyleSheet(f"color: #FFFFFF;")
        self.text = QLabel("")
        self.text.setFont(t.sans(13))
        self.text.setStyleSheet("color: #C9CCE6;")
        self.text.setWordWrap(True)
        self.text.setMaximumWidth(440)
        self.clock = QLabel("")
        self.clock.setFont(t.sans(13, "semibold"))
        self.clock.setStyleSheet(f"color: #FFFFFF;")

        self.undo = _pill_button("Undo", accent=True)
        self.undo.clicked.connect(self.undo_clicked.emit)
        self.pause = _pill_button("Pause")
        self.pause.clicked.connect(self.pause_clicked.emit)
        self.speed = _pill_button("1×")
        self.speed.clicked.connect(self.speed_clicked.emit)
        self.stop = _pill_button("Stop")
        self.stop.clicked.connect(self.stop_clicked.emit)
        self.link = _pill_button("Top up", accent=True)
        self.link.clicked.connect(lambda: self.link_clicked.emit(self._link_url))
        self.choice_a = _pill_button("", accent=True)
        self.choice_b = _pill_button("")
        self._choices: list[str] = []
        self.choice_a.clicked.connect(lambda: self._choose(0))
        self.choice_b.clicked.connect(lambda: self._choose(1))
        self.close_btn = _pill_button("✕")
        self.close_btn.setFixedWidth(30)
        self.close_btn.clicked.connect(self.hide_pill)

        col = QVBoxLayout()
        col.setSpacing(2)
        col.setContentsMargins(0, 0, 0, 0)
        col.addWidget(self.title)
        col.addWidget(self.text)
        row = QHBoxLayout(self)
        row.setContentsMargins(52, 12, 14, 12)
        row.setSpacing(8)
        row.addLayout(col, 1)
        row.addWidget(self.clock)
        for b in self._all_buttons():
            row.addWidget(b)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide_pill)
        self._anim = QTimer(self)
        self._anim.setInterval(50)
        self._anim.timeout.connect(self._tick)
        self.mini = MiniPill()
        self.mini.closed.connect(self._mini_closed)

    def set_anchor(self, anchor) -> None:
        """`anchor()` returns the Mouse Orb's screen rect (or None): the small pill sits next to it."""
        self.mini.anchor = anchor

    def _mini_closed(self) -> None:
        if self.state in ("listening", "working", "message") and not self.isVisible():
            self.state = "hidden"

    def _to_mini(self, state: str, kind: str, title: str, text: str = "", seconds: float = 0.0) -> None:
        if self.isVisible():
            self._anim.stop()
            self._hide_timer.stop()
            self.hide()
        self.state = state
        self.title.setText(title)
        self.text.setText(text)
        self.mini.show_state(state, kind, text or title, seconds)

    # ------------------------------------------------------------ states
    def _show(self, state: str, title: str, text: str = "", buttons: tuple = (), clock: bool = False) -> None:
        self.state = state
        self._hide_timer.stop()
        self.title.setText(title)
        self.text.setText(text)
        self.text.setVisible(bool(text))
        self.clock.setVisible(clock)
        for b in self._all_buttons():
            b.setVisible(b in buttons)
        self.mini.hide_now()
        self._anim.start()
        self.adjustSize()
        self._place()
        self.show()
        self.raise_()
        self.update()

    def _all_buttons(self) -> tuple:
        return (self.undo, self.pause, self.speed, self.stop, self.link, self.choice_a, self.choice_b, self.close_btn)

    def restyle(self) -> None:
        """Refresh accent colours after a live theme switch. The pill stays a dark HUD."""
        for b in self._all_buttons():
            _style_pill_button(b, bool(b.property("pill_accent")))
        self.update()
        mini = getattr(self, "mini", None)
        if mini is not None:
            mini.update()

    def _choose(self, index: int) -> None:
        if index < len(self._choices):
            value = self._choices[index]
            self.hide_pill()
            self.choice_clicked.emit(value)

    def show_choice(self, title: str, text: str, options: list[tuple[str, str]], seconds: float = 12.0) -> None:
        """Up to two buttons, e.g. Bulbul can't speak Urdu: [Read in English] [Read in Hindi]."""
        self._choices = [value for _, value in options[:2]]
        buttons = []
        for button, (caption, _value) in zip((self.choice_a, self.choice_b), options[:2]):
            button.setText(caption)
            buttons.append(button)
        self.kind = "warn"
        self._show("message", title, text, (*buttons, self.close_btn))
        self._hide_timer.start(int(seconds * 1000))

    def show_listening(self, kind: str, hint: str = "") -> None:
        """The small pill: 'Listening…' (the hint is no longer shown, to keep it tiny)."""
        self.kind = kind
        self.started = time.monotonic()
        self.level = 0.0
        title = "Listening…" if kind == "dictate" else "Say your edit…"
        self._to_mini("listening", "listening", title)

    def update_listening(self, level: float, partial: str = "") -> None:
        """Only the level moves. Words are never shown while you speak (`partial` is ignored)."""
        if self.state != "listening":
            return
        self.level = level
        self.mini.level = level
        self.mini.update()

    def show_working(self, title: str, text: str = "") -> None:
        """The small pill: 'Writing…'. Any text (old live words) is deliberately not shown."""
        self._to_mini("working", "working", title)

    def show_message(self, text: str, kind: str = "info", seconds: float = 3.5, title: str | None = None,
                     link: tuple[str, str] | None = None) -> None:
        titles = {"info": "Kyenote", "error": "Something went wrong", "ok": "Done", "warn": "Heads up"}
        if not link and seconds > 0 and len(text or "") <= MiniPill.MAX_CHARS:
            self.kind = kind
            self._to_mini("message", kind, title or titles.get(kind, "Kyenote"), text, seconds)
            return
        buttons = [self.close_btn]
        self._link_url = ""
        if link:
            self.link.setText(link[0])
            self._link_url = link[1]
            buttons.insert(0, self.link)
        self.kind = kind
        self._show("message", title or titles.get(kind, "Kyenote"), text, tuple(buttons))
        if seconds > 0:
            self._hide_timer.start(int(seconds * 1000))

    def show_edited(self, seconds: float, text: str = "") -> None:
        self._countdown_total = seconds
        self._countdown_end = time.monotonic() + seconds
        self._show("edited", "Edited", text, (self.undo,), clock=True)
        self._hide_timer.start(int(seconds * 1000))

    def show_reading(self, title: str, text: str, paused: bool, pace: float) -> None:
        self.pause.setText("Resume" if paused else "Pause")
        self.speed.setText(f"{pace:g}×")
        if self.state == "reading":
            self.title.setText(title)
            self.set_reading_text(text)
            return
        self._show("reading", title, text, (self.pause, self.speed, self.stop))

    def set_reading_text(self, text: str) -> None:
        shown = text.replace("\n", " ").strip()
        if len(shown) > 160:
            shown = shown[:159] + "…"
        self.text.setText(shown)
        self.text.setVisible(bool(shown))
        self.adjustSize()
        self._place()

    def hide_pill(self) -> None:
        self.state = "hidden"
        self.level = 0.0
        self._anim.stop()
        self._hide_timer.stop()
        self.hide()
        self.mini.hide_now()

    # ------------------------------------------------------------ drawing
    def _place(self) -> None:
        screen = _current_screen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.bottom() - self.height() - 56)

    def _tick(self) -> None:
        self._phase += 0.35
        if self.state == "listening":
            secs = time.monotonic() - self.started
            self.clock.setText(f"{int(secs // 60)}:{int(secs % 60):02d}")
        elif self.state == "edited":
            left = max(0.0, self._countdown_end - time.monotonic())
            self.clock.setText(f"{math.ceil(left)}s")
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.MIDNIGHT))
        r = min(28, self.height() // 2)
        p.drawRoundedRect(self.rect(), r, r)
        cx, cy = 28, self.height() // 2
        if self.state == "listening":
            grad = QLinearGradient(14, 0, 42, 0)
            grad.setColorAt(0, QColor(t.VIOLET))
            grad.setColorAt(0.5, QColor(t.CYAN))
            grad.setColorAt(1, QColor(t.SAFFRON))
            p.setBrush(grad)
            for i in range(5):
                amp = max(0.15, min(1.0, self.level * 6)) * (0.55 + 0.45 * math.sin(self._phase + i * 1.3))
                h = max(4, int(26 * amp))
                p.drawRoundedRect(14 + i * 6, cy - h // 2, 4, h, 2, 2)
        elif self.state == "working" or self.state == "reading":
            p.setBrush(QColor(t.CYAN if self.state == "reading" else t.VIOLET))
            for i in range(3):
                a = 0.4 + 0.6 * abs(math.sin(self._phase / 2 + i * 0.8))
                c = QColor(t.CYAN if self.state == "reading" else t.VIOLET)
                c.setAlphaF(a)
                p.setBrush(c)
                p.drawEllipse(QPoint(16 + i * 10, cy), 4, 4)
        elif self.state == "edited":
            frac = max(0.0, (self._countdown_end - time.monotonic()) / max(0.1, self._countdown_total))
            p.setPen(QPen(QColor("#33386A"), 3))
            p.drawEllipse(QPoint(cx, cy), 11, 11)
            p.setPen(QPen(QColor(t.CYAN), 3))
            p.drawArc(QRect(cx - 11, cy - 11, 22, 22), 90 * 16, int(360 * 16 * frac))
        else:
            colour = {"error": t.DANGER, "ok": "#3DD68C", "warn": t.SAFFRON}.get(self.kind, t.VIOLET)
            p.setBrush(QColor(colour))
            p.drawEllipse(QPoint(cx, cy), 6, 6)


class MiniPill(QWidget):
    """A small, flat status pill: Listening…, Writing…, and short messages.

    Solid colour, no gradient, no buttons, never focused. It sits just above the
    Mouse Orb (or below it when the bar is at the top of the screen), or at the
    bottom centre when the bar is hidden.
    """

    closed = Signal()
    confirm = Signal()  # hands-free ✓: stop and insert
    discard = Signal()  # hands-free ✕: stop and copy to the clipboard instead
    MAX_CHARS = 90
    BG = "#1E2140"
    BTN = 22  # hands-free button diameter

    def __init__(self) -> None:
        super().__init__()
        float_flags(self)
        self.anchor = None  # callable -> QRect | None
        self.anchor_side = None  # callable -> "", "left" or "right" (orb docked on an edge)
        self.handsfree = False
        self.state = "hidden"
        self.kind = "info"
        self.level = 0.0
        self._phase = 0.0
        self.label = QLabel("")
        self.label.setFont(t.sans(12, "medium"))
        self.label.setStyleSheet("color: #FFFFFF; background: transparent;")
        self.label.setWordWrap(True)
        self.label.setMaximumWidth(300)
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(30, 6, 14, 6)
        self._row.addWidget(self.label)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._timeout)
        self._anim = QTimer(self)
        self._anim.setInterval(60)
        self._anim.timeout.connect(self._tick)

    # ------------------------------------------------------------ hands-free buttons
    def set_handsfree(self, on: bool) -> None:
        """Listening hands-free: ✕ on the left, ✓ on the right."""
        self.handsfree = bool(on)
        if self.handsfree:
            self._row.setContentsMargins(8 + self.BTN + 26, 6, 10 + self.BTN + 8, 6)
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self._row.setContentsMargins(30, 6, 14, 6)
            self.unsetCursor()
        self.adjustSize()
        if self.isVisible():
            self.place()
        self.update()

    def discard_rect(self) -> QRect:
        return QRect(6, (self.height() - self.BTN) // 2, self.BTN, self.BTN)

    def confirm_rect(self) -> QRect:
        return QRect(self.width() - self.BTN - 6, (self.height() - self.BTN) // 2, self.BTN, self.BTN)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self.handsfree or event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position().toPoint()
        if self.confirm_rect().adjusted(-4, -4, 4, 4).contains(pos):
            self.confirm.emit()
        elif self.discard_rect().adjusted(-4, -4, 4, 4).contains(pos):
            self.discard.emit()

    def show_state(self, state: str, kind: str, text: str, seconds: float = 0.0) -> None:
        if state != "listening" and self.handsfree:
            self.set_handsfree(False)
        if state != "listening" or self.state != "listening":
            self.level = 0.0  # a new take never starts with the last take's level
        self.state = state
        self.kind = kind
        self._hide_timer.stop()
        self.label.setText(text)
        self.adjustSize()
        self.place()
        self.show()
        self.raise_()
        if state in ("listening", "working"):
            self._anim.start()
        else:
            self._anim.stop()
        if seconds > 0:
            self._hide_timer.start(int(seconds * 1000))
        self.update()

    def hide_now(self) -> None:
        if self.handsfree:
            self.set_handsfree(False)
        self.level = 0.0
        self.state = "hidden"
        self._anim.stop()
        self._hide_timer.stop()
        self.hide()

    def _timeout(self) -> None:
        self.hide_now()
        self.closed.emit()

    def _paint_handsfree(self, p: QPainter) -> None:
        _paint_mini_buttons(p, self.discard_rect(), self.confirm_rect())

    def place(self) -> None:
        rect = None
        if self.anchor is not None:
            try:
                rect = self.anchor()
            except Exception:
                rect = None
        if rect is not None and rect.isValid():
            screen = QGuiApplication.screenAt(rect.center()) or QGuiApplication.primaryScreen()
            area = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
            side = ""
            if self.anchor_side is not None:
                try:
                    side = self.anchor_side() or ""
                except Exception:
                    side = ""
            if side in ("left", "right"):
                # Orb docked on an edge: sit beside it, not above.
                x = rect.right() + 8 if side == "left" else rect.left() - self.width() - 8
                y = rect.center().y() - self.height() // 2
                y = max(area.top() + 4, min(y, area.bottom() - self.height() - 4))
                x = max(area.left() + 4, min(x, area.right() - self.width() - 4))
                self.move(x, y)
                return
            x = rect.center().x() - self.width() // 2
            y = rect.top() - self.height() - 6
            if y < area.top() + 4:
                y = rect.bottom() + 6
            x = max(area.left() + 4, min(x, area.right() - self.width() - 4))
            self.move(x, y)
            return
        screen = _current_screen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.bottom() - self.height() - 56)

    def _tick(self) -> None:
        self._phase += 0.4
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self.BG))
        r = self.height() // 2
        p.drawRoundedRect(self.rect(), r, r)
        cy = self.height() // 2
        if self.state == "listening":
            p.setBrush(QColor("#7C83FF"))
            x0 = 10 + (self.BTN + 4 if self.handsfree else 0)
            for i in range(3):
                amp = max(0.25, min(1.0, self.level * 6)) * (0.6 + 0.4 * math.sin(self._phase + i * 1.4))
                h = max(3, int(14 * amp))
                p.drawRoundedRect(x0 + i * 5, cy - h // 2, 3, h, 1, 1)
            if self.handsfree:
                self._paint_handsfree(p)
        elif self.state == "working":
            for i in range(3):
                c = QColor("#7C83FF")
                c.setAlphaF(0.35 + 0.65 * abs(math.sin(self._phase / 2 + i * 0.8)))
                p.setBrush(c)
                p.drawEllipse(QPoint(12 + i * 6, cy), 2, 2)
        else:
            colour = {"error": "#FF5A6E", "ok": "#3DD68C", "warn": "#FFB547"}.get(self.kind, "#7C83FF")
            p.setBrush(QColor(colour))
            p.drawEllipse(QPoint(16, cy), 4, 4)


def _paint_mini_buttons(p: QPainter, discard: QRect, confirm: QRect) -> None:
    pen = QPen(QColor("#FFFFFF"), 2)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#3A3F70"))
    p.drawEllipse(discard)
    p.setBrush(QColor("#5B5FEF"))
    p.drawEllipse(confirm)
    p.setPen(pen)
    d = discard.adjusted(7, 7, -7, -7)
    p.drawLine(d.topLeft(), d.bottomRight())
    p.drawLine(d.topRight(), d.bottomLeft())
    c = confirm.adjusted(6, 6, -6, -6)
    p.drawLine(QPoint(c.left(), c.center().y()), QPoint(c.left() + c.width() // 3, c.bottom()))
    p.drawLine(QPoint(c.left() + c.width() // 3, c.bottom()), QPoint(c.right(), c.top()))


class FloatBar(QWidget):
    """The Mouse Orb: a tiny always-on-top orb (like Wispr Flow's Flow Bar).

    Collapsed it is a small lozenge. Hovering opens four options in an even arc around
    it: Dictate, Voice Edit, Smart Dictate and Read Aloud. Click-and-hold one of the first
    three to record; release to run it, exactly like the hold shortcuts. Drag one of them
    onto the orb and let go for hands-free: it keeps listening until you press ✓ / ✕ on
    the listening pill, or click the orb. Read Aloud is click-only (opens the chooser).
    Drag the lozenge to move the orb; its place is remembered. Docked on the left or
    right screen edge, the layout turns 90° (the options fan out vertically). It never
    takes keyboard focus (Tool window, WS_EX_NOACTIVATE, no taskbar button), so text
    still goes to the app you were typing in, and it re-asserts "topmost" every few seconds.
    """

    hold = Signal(str, bool)  # kind, down
    moved = Signal(int, int)  # centre of the lozenge
    handsfree = Signal(str)  # an option was dropped on the orb: keep listening
    orb_clicked = Signal()  # the orb was clicked (stops hands-free, like ✓)
    read_clicked = Signal()  # Read Aloud option clicked
    hint = Signal(str)  # a short message for the status pill

    OPTIONS = (("dictate", "Dictate"), ("edit", "Voice Edit"), ("smart", "Smart Dictate"), ("read", "Read Aloud"))
    HOLD_KINDS = ("dictate", "edit", "smart")
    READ_HINT = "Hold isn't available for Read Aloud, just click"
    PILL_W, PILL_H = 44, 12
    COLLAPSED = (60, 24)
    EXPANDED = (340, 170)
    OPTION_R = 22
    RADIUS = 84
    ANGLES = (155.0, 111.67, 68.33, 25.0)  # evenly spread over the arc
    DOCK_PX = 40  # this close to the left/right edge = docked
    BG = "#1E2140"
    # Hands-free: the dropped option bubble sits inside a slightly larger orb (icon + level bars).
    HANDSFREE_COLLAPSED = (88, 32)
    HANDSFREE_PILL = (76, 26)
    DOCKED_R = 11
    FLY_MS = 220  # bubble flying back to its place

    def __init__(self) -> None:
        super().__init__()
        float_flags(self)
        self.setMouseTracking(True)
        self.setWindowTitle("Kyenote Mouse Orb")
        self.expanded = False
        self.flip = False  # options below the lozenge (orb near the top of the screen)
        self.side = ""  # "", "left" or "right": docked on a screen edge (vertical layout)
        self.hover = ""
        self.holding = ""
        self.drop_hot = False  # a held option is over the orb (release = hands-free)
        self.handsfree_kind = ""
        self.drag_pos: QPoint | None = None  # local cursor position while an option is held
        self._fly = None  # (kind, start global, end global, started, duration ms) while flying back
        self._fly_timer = QTimer(self)
        self._fly_timer.setInterval(16)
        self._fly_timer.timeout.connect(self._fly_step)
        self.listening = False
        self.level = 0.0
        self._phase = 0.0
        self._centre = QPoint(0, 0)
        self.state_source = None  # callable -> (listening: bool, level: float)
        self._press = None
        self._dragging = False
        self._read_press = None  # (global pos) while Read Aloud is pressed
        self._read_hinted = False
        self._read_timer = QTimer(self)
        self._read_timer.setSingleShot(True)
        self._read_timer.timeout.connect(self._read_held_too_long)
        self._collapse_timer = QTimer(self)
        self._collapse_timer.setSingleShot(True)
        self._collapse_timer.timeout.connect(self._collapse_if_out)
        self._top_timer = QTimer(self)
        self._top_timer.setInterval(3000)
        self._top_timer.timeout.connect(self.keep_on_top)
        self._anim = QTimer(self)
        self._anim.setInterval(60)
        self._anim.timeout.connect(self._tick)
        self.resize(*self.COLLAPSED)

    # ------------------------------------------------------------ sizes (rotate when docked)
    @property
    def vertical(self) -> bool:
        return self.side in ("left", "right")

    def _collapsed(self) -> tuple[int, int]:
        w, h = self.HANDSFREE_COLLAPSED if self.handsfree_kind else self.COLLAPSED
        return (h, w) if self.vertical else (w, h)

    def _expanded(self) -> tuple[int, int]:
        w, h = self.EXPANDED
        return (h, w) if self.vertical else (w, h)

    def _pill_size(self) -> tuple[int, int]:
        pw, ph = self.HANDSFREE_PILL if self.handsfree_kind else (self.PILL_W, self.PILL_H)
        return (ph, pw) if self.vertical else (pw, ph)

    # ------------------------------------------------------------ placement
    def default_centre(self) -> QPoint:
        screen = QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        return QPoint(area.center().x(), area.bottom() - 18)

    def place_at(self, centre: QPoint | None) -> None:
        """Puts the lozenge's centre at `centre` (clamped onto a visible screen). Near the left
        or right edge it docks there and turns vertical."""
        c = QPoint(centre) if centre is not None else self.default_centre()
        screen = QGuiApplication.screenAt(c)
        if screen is None:
            c = self.default_centre()
            screen = QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        if c.x() - area.left() < self.DOCK_PX:
            self.side = "left"
        elif area.right() - c.x() < self.DOCK_PX:
            self.side = "right"
        else:
            self.side = ""
        cw, ch = self._collapsed()
        if self.side == "left":
            c.setX(area.left() + cw // 2 + 2)
        elif self.side == "right":
            c.setX(area.right() - cw // 2 - 2)
        c.setX(max(area.left() + cw // 2, min(c.x(), area.right() - cw // 2)))
        c.setY(max(area.top() + ch // 2, min(c.y(), area.bottom() - ch // 2)))
        if self.vertical:
            # keep the fanned-out options on screen
            half = self._expanded()[1] // 2
            if self.expanded:
                c.setY(max(area.top() + half, min(c.y(), area.bottom() - half)))
        self._centre = c
        self.flip = (not self.vertical) and c.y() - area.top() < self.EXPANDED[1]
        self._apply_geometry()

    def centre(self) -> QPoint:
        return QPoint(self._centre)

    def _apply_geometry(self) -> None:
        w, h = self._expanded() if self.expanded else self._collapsed()
        cw, ch = self._collapsed()
        if not self.expanded:
            x, y = self._centre.x() - w // 2, self._centre.y() - h // 2
        elif self.side == "right":
            x, y = self._centre.x() + cw // 2 - w, self._centre.y() - h // 2
        elif self.side == "left":
            x, y = self._centre.x() - cw // 2, self._centre.y() - h // 2
        elif self.flip:
            x, y = self._centre.x() - w // 2, self._centre.y() - ch // 2
        else:
            x, y = self._centre.x() - w // 2, self._centre.y() + ch // 2 - h
        self.setGeometry(x, y, w, h)
        self.update()

    def pill_rect(self) -> QRect:
        """The lozenge, in widget coordinates."""
        cw, ch = self._collapsed()
        if not self.expanded:
            local = QPoint(self.width() // 2, self.height() // 2)
        elif self.side == "right":
            local = QPoint(self.width() - cw // 2, self.height() // 2)
        elif self.side == "left":
            local = QPoint(cw // 2, self.height() // 2)
        elif self.flip:
            local = QPoint(self.width() // 2, ch // 2)
        else:
            local = QPoint(self.width() // 2, self.height() - ch // 2)
        pw, ph = self._pill_size()
        return QRect(local.x() - pw // 2, local.y() - ph // 2, pw, ph)

    def anchor_rect(self) -> QRect | None:
        """Screen rect the small status pill sits next to (the lozenge)."""
        if not self.isVisible():
            return None
        c = self._centre
        pw, ph = self._pill_size()
        return QRect(c.x() - pw // 2, c.y() - ph // 2, pw, ph)

    def option_centres(self) -> dict[str, QPoint]:
        pill = self.pill_rect().center()
        out = {}
        for (kind, _), deg in zip(self.OPTIONS, self.ANGLES):
            rad = math.radians(deg)
            along = math.cos(rad) * self.RADIUS * (1.5 if not self.vertical else 1.4)
            away = math.sin(rad) * self.RADIUS * 1.1  # distance away from the edge / bottom
            if self.side == "right":
                out[kind] = QPoint(int(pill.x() - away), int(pill.y() + along))
            elif self.side == "left":
                out[kind] = QPoint(int(pill.x() + away), int(pill.y() + along))
            else:
                dy = away if self.flip else -away
                out[kind] = QPoint(int(pill.x() + along), int(pill.y() + dy))
        return out

    def option_at(self, pos: QPoint) -> str:
        if not self.expanded:
            return ""
        for kind, c in self.option_centres().items():
            if (pos - c).manhattanLength() <= self.OPTION_R + 14:
                return kind
        return ""

    def over_orb(self, pos: QPoint) -> bool:
        return self.pill_rect().adjusted(-16, -16, 16, 16).contains(pos)

    # ------------------------------------------------------------ visibility
    def show_bar(self) -> None:
        if self._centre == QPoint(0, 0):
            self.place_at(None)
        self.show()
        self.keep_on_top()
        if not self._top_timer.isActive():
            self._top_timer.start()
        if not self._anim.isActive():
            self._anim.start()

    def hide_bar(self) -> None:
        self._top_timer.stop()
        self._anim.stop()
        self.hide()

    def keep_on_top(self) -> None:
        """Re-asserts topmost without activating (other topmost windows can cover it)."""
        if not self.isVisible():
            return
        import sys

        if sys.platform == "win32":  # pragma: no cover - Windows only
            try:
                import ctypes

                HWND_TOPMOST = -1
                SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
                GWL_EXSTYLE = -20
                WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_TOPMOST = 0x08000000, 0x00000080, 0x00000008
                hwnd = int(self.winId())
                user32 = ctypes.windll.user32
                user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
                user32.GetWindowLongPtrW.argtypes = (ctypes.c_void_p, ctypes.c_int)
                user32.SetWindowLongPtrW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t)
                style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
                want = style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST
                if want != style:
                    user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, want)
                user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
                return
            except Exception:
                pass
        self.raise_()

    def set_listening(self, on: bool) -> None:
        self.listening = bool(on)
        if not self.listening:
            self.level = 0.0
        self.update()

    def set_handsfree(self, kind: str) -> None:
        """App → orb. kind: the dropped option now sits inside the orb (listening).
        "" (✓, ✕, orb click, Esc, error): the bubble flies back to its place."""
        kind = kind or ""
        old = self.handsfree_kind
        if kind == old:
            self.update()
            return
        self._stop_fly()
        self.handsfree_kind = kind
        self.holding = ""
        self.drop_hot = False
        self.drag_pos = None
        self.hover = ""
        if kind:
            self.expanded = False
            self.place_at(self._centre)  # the larger hands-free orb, re-clamped on screen
            return
        if not self.isVisible():
            self.expanded = False
            self.place_at(self._centre)
            return
        # Ended: open the options for a moment and fly the bubble from the orb to its slot.
        self.expanded = False
        self.place_at(self._centre)
        start = self.mapToGlobal(self.pill_rect().center()) if old in dict(self.OPTIONS) else None
        self.expanded = True
        self.place_at(self._centre)
        if start is not None:
            self._start_fly(old, start)
        else:
            self._collapse_timer.start(400)

    # ------------------------------------------------------------ bubble flight
    def _slot_global(self, kind: str) -> QPoint:
        return self.mapToGlobal(self.option_centres()[kind])

    def _start_fly(self, kind: str, start_global: QPoint) -> None:
        """The option bubble glides from `start_global` back to its slot, then the orb may collapse."""
        if not self.expanded:
            self.expanded = True
            self.place_at(self._centre)
        self._fly = (kind, QPoint(start_global), self._slot_global(kind), time.monotonic(), self.FLY_MS)
        self._fly_timer.start()
        self.update()

    def _stop_fly(self) -> None:
        self._fly = None
        self._fly_timer.stop()

    def flying(self) -> bool:
        return self._fly is not None

    def _fly_point(self) -> tuple[str, QPoint] | None:
        """(kind, local point) of the flying bubble, eased."""
        if self._fly is None:
            return None
        kind, start, end, started, duration = self._fly
        f = min(1.0, (time.monotonic() - started) * 1000.0 / max(1, duration))
        f = 1 - (1 - f) ** 3  # ease out
        g = QPoint(int(start.x() + (end.x() - start.x()) * f), int(start.y() + (end.y() - start.y()) * f))
        return kind, self.mapFromGlobal(g)

    def _fly_step(self) -> None:
        if self._fly is None:
            self._fly_timer.stop()
            return
        _kind, _start, _end, started, duration = self._fly
        if (time.monotonic() - started) * 1000.0 >= duration:
            self._stop_fly()
            self.update()
            self._collapse_timer.start(250)
            return
        self.update()

    def finish_fly(self) -> None:
        """Ends a flight at once (tests, or a new press)."""
        if self._fly is not None:
            self._stop_fly()
            self.update()

    def cancel_drag(self) -> None:
        """Esc / a cancelled take while an option is being dragged: it flies back, nothing runs."""
        if not self.holding:
            return
        kind = self.holding
        pos = self.drag_pos
        self.holding = ""
        self.drop_hot = False
        self.drag_pos = None
        if pos is not None and self.expanded:
            self._start_fly(kind, self.mapToGlobal(pos))
        else:
            self.update()

    # ------------------------------------------------------------ hover / mouse
    def expand(self) -> None:
        if self.expanded or self._dragging or self.handsfree_kind:
            return
        self.expanded = True
        if self.vertical:
            self.place_at(self._centre)  # re-clamp so every option is on screen
        else:
            self._apply_geometry()

    def collapse(self) -> None:
        if not self.expanded or self.holding or self._fly is not None:
            return
        self.expanded = False
        self.hover = ""
        self._apply_geometry()

    def _collapse_if_out(self) -> None:
        if self.holding:
            return
        if not self.geometry().contains(QCursor.pos()):
            self.collapse()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._collapse_timer.stop()
        self.expand()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._collapse_timer.start(250)

    def _read_held_too_long(self) -> None:
        if self._read_press is not None and not self._read_hinted:
            self._read_hinted = True
            self.hint.emit(self.READ_HINT)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position().toPoint()
        self.finish_fly()
        kind = self.option_at(pos)
        if kind == "read":
            # Click-only: decide on release. Holding or dragging it just explains that.
            self._read_press = event.globalPosition().toPoint()
            self._read_hinted = False
            self._read_timer.start(600)
            self.hover = "read"
            self.update()
            return
        if kind:
            self.holding = kind
            self.drop_hot = False
            self.drag_pos = QPoint(pos)
            self.update()
            self.hold.emit(kind, True)
            return
        self._press = (event.globalPosition().toPoint(), QPoint(self._centre))
        self._dragging = False

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._read_press is not None:
            if (event.globalPosition().toPoint() - self._read_press).manhattanLength() > 8:
                self._read_held_too_long()
            return
        if self.holding:
            pos = event.position().toPoint()
            self.drag_pos = QPoint(pos)  # the bubble follows the cursor
            self.drop_hot = self.over_orb(pos)
            self.update()
            return
        if self._press is not None:
            start, centre = self._press
            delta = event.globalPosition().toPoint() - start
            if self._dragging or delta.manhattanLength() > 4:
                if not self._dragging:
                    self._dragging = True
                    self.expanded = False
                self.place_at(centre + delta)
            return
        hover = self.option_at(event.position().toPoint())
        if hover != self.hover:
            self.hover = hover
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._read_press is not None:
            self._read_timer.stop()
            hinted = self._read_hinted
            self._read_press = None
            self._read_hinted = False
            self.update()
            if not hinted:
                self.read_clicked.emit()
            return
        if self.holding:
            kind, self.holding = self.holding, ""
            pos = event.position().toPoint()
            dragged_from = self.option_centres().get(kind) if self.expanded else None
            moved = dragged_from is not None and (pos - dragged_from).manhattanLength() > 6
            dropped = self.over_orb(pos) and kind in self.HOLD_KINDS
            self.drop_hot = False
            self.drag_pos = None
            self.update()
            if dropped:
                self.handsfree.emit(kind)  # keep listening; ✓ / ✕ / an orb click ends it
                if self.handsfree_kind != kind and self.isVisible():
                    # The app didn't start hands-free (offline, no key, cancelled): fly back.
                    self._start_fly(kind, self.mapToGlobal(pos))
            else:
                self.hold.emit(kind, False)
                if moved and self.isVisible() and self.expanded:
                    self._start_fly(kind, self.mapToGlobal(pos))  # dropped elsewhere: back home
            if self.handsfree_kind != kind:
                self._collapse_timer.start(400)
            return
        if self._dragging:
            self._dragging = False
            self.moved.emit(self._centre.x(), self._centre.y())
        elif self._press is not None and self.over_orb(event.position().toPoint()):
            self.orb_clicked.emit()
        self._press = None

    # ------------------------------------------------------------ drawing
    LEVEL_DECAY = 0.6  # per tick: the bars settle smoothly when speech stops

    def _tick(self) -> None:
        """Pulls (listening, level) from the app every 60 ms.

        Always repaints on a listening change: before, the frame where listening turned
        off was never repainted (only listening/expanded frames were), so the last
        "voice" bars stayed frozen on the orb until something else (a hover) redrew it.
        """
        self._phase += 0.35
        was_listening, was_level = self.listening, self.level
        if self.state_source is not None:
            try:
                listening, level = self.state_source()
                listening = bool(listening)
                level = max(0.0, float(level or 0.0)) if listening else 0.0
            except Exception:
                listening, level = False, 0.0  # never keep a stale "listening" frame
            self.listening = listening
            self.level = max(level, was_level * self.LEVEL_DECAY) if listening else 0.0
            if self.level < 0.001:
                self.level = 0.0
        if self.listening or self.expanded or was_listening != self.listening or was_level != self.level:
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.expanded:
            # An almost invisible backdrop keeps the hover alive between the options.
            back = QColor(self.BG)
            back.setAlpha(3)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(back)
            p.drawRoundedRect(self.rect(), 18, 18)
        pill = self.pill_rect()
        ring = "#5B5FEF" if (self.drop_hot or self.handsfree_kind) else "#3A3F70"
        p.setPen(QPen(QColor(ring), 2 if self.drop_hot else 1))
        p.setBrush(QColor(self.BG))
        radius = min(pill.width(), pill.height()) / 2
        p.drawRoundedRect(pill, radius, radius)
        centre = pill.center()
        if self.handsfree_kind:
            self._paint_docked(p, pill)
        elif self.listening:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#7C83FF"))
            for i in range(5):
                amp = max(0.25, min(1.0, self.level * 6)) * (0.6 + 0.4 * math.sin(self._phase + i * 1.3))
                if self.vertical:
                    # Vertical orb: the bars stack top to bottom and grow sideways.
                    size = max(2, int((pill.width() - 4) * amp))
                    p.drawRoundedRect(centre.x() - size // 2, centre.y() - 12 + i * 5, size, 3, 1, 1)
                else:
                    size = max(2, int((pill.height() - 4) * amp))
                    p.drawRoundedRect(centre.x() - 12 + i * 5, centre.y() - size // 2, 3, size, 1, 1)
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#8A8FB8"))
            for i in range(3):
                if self.vertical:
                    p.drawEllipse(QPoint(centre.x(), centre.y() - 6 + i * 6), 1, 1)
                else:
                    p.drawEllipse(QPoint(centre.x() - 6 + i * 6, centre.y()), 1, 1)
        if not self.expanded:
            return
        font = t.sans(10, "semibold")
        p.setFont(font)
        centres = self.option_centres()
        flight = self._fly_point()
        for kind, label in self.OPTIONS:
            c = centres[kind]
            moving = (kind == self.holding and self.drag_pos is not None) or (flight is not None and flight[0] == kind)
            if moving:
                # Its slot shows a faint outline while the bubble is away.
                ghost = QPen(QColor("#5B5FEF"), 1.2, Qt.PenStyle.DashLine)
                p.setPen(ghost)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(c, self.OPTION_R, self.OPTION_R)
                continue
            active = kind == self.holding or (kind == "read" and self._read_press is not None)
            hot = kind == self.hover
            fill = QColor("#5B5FEF" if active else ("#2C3060" if hot else self.BG))
            p.setPen(QPen(QColor("#5B5FEF" if (hot or active) else "#3A3F70"), 1.5))
            p.setBrush(fill)
            p.drawEllipse(c, self.OPTION_R, self.OPTION_R)
            p.setPen(QColor("#FFFFFF"))
            _draw_option_icon(p, kind, c)
            below = not self.flip
            text_rect = QRect(c.x() - 46, c.y() + (self.OPTION_R + 2 if below else -self.OPTION_R - 16), 92, 14)
            shadow = QColor(self.BG)
            shadow.setAlpha(210)
            p.setBrush(shadow)
            p.setPen(Qt.PenStyle.NoPen)
            metrics_w = p.fontMetrics().horizontalAdvance(label) + 10
            p.drawRoundedRect(QRect(c.x() - metrics_w // 2, text_rect.y(), metrics_w, 14), 7, 7)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, label)
        if self.holding and self.holding in self.HOLD_KINDS:
            # While an option is held: "drop on the orb for hands-free".
            tip = "Let go on the orb for hands-free" if not self.drop_hot else "Let go: hands-free"
            p.setFont(t.sans(9, "semibold"))
            tw = p.fontMetrics().horizontalAdvance(tip) + 12
            if self.vertical:
                tx = pill.center().x() - tw // 2
                tx = max(2, min(tx, self.width() - tw - 2))
                ty = pill.top() - 22 if pill.top() > 24 else pill.bottom() + 6
            else:
                tx = max(2, min(pill.center().x() - tw // 2, self.width() - tw - 2))
                ty = pill.top() - 18 if not self.flip else pill.bottom() + 4
            bg = QColor(self.BG)
            bg.setAlpha(230)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(QRect(tx, ty, tw, 14), 7, 7)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(QRect(tx, ty, tw, 14), Qt.AlignmentFlag.AlignCenter, tip)
        # The moving bubble is drawn last, on top of everything else.
        if self.holding and self.drag_pos is not None:
            self._paint_bubble(p, self.holding, self._clamped(self.drag_pos), active=True, hot=self.drop_hot)
        elif flight is not None:
            self._paint_bubble(p, flight[0], self._clamped(flight[1]), active=False, hot=False)

    def _clamped(self, pos: QPoint) -> QPoint:
        r = self.OPTION_R + 1
        return QPoint(max(r, min(pos.x(), self.width() - r)), max(r, min(pos.y(), self.height() - r)))

    def _paint_bubble(self, p: QPainter, kind: str, c: QPoint, active: bool, hot: bool) -> None:
        """An option bubble away from its slot (dragged, or flying back)."""
        fill = QColor("#5B5FEF" if (active or hot) else self.BG)
        p.setPen(QPen(QColor("#7C83FF" if hot else "#5B5FEF"), 2 if hot else 1.5))
        p.setBrush(fill)
        p.drawEllipse(c, self.OPTION_R, self.OPTION_R)
        _draw_option_icon(p, kind, c)

    def _paint_docked(self, p: QPainter, pill: QRect) -> None:
        """Hands-free: the dropped option's bubble sits inside the orb, with live level bars beside it."""
        r = self.DOCKED_R
        if self.vertical:
            bc = QPoint(pill.center().x(), pill.top() + r + 2)
        else:
            bc = QPoint(pill.left() + r + 2, pill.center().y())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#5B5FEF"))
        p.drawEllipse(bc, r, r)
        p.save()
        p.translate(bc)
        p.scale(0.72, 0.72)
        _draw_option_icon(p, self.handsfree_kind, QPoint(0, 0))
        p.restore()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#7C83FF"))
        level = self.level if self.listening else 0.0
        for i in range(5):
            amp = max(0.2, min(1.0, level * 6)) * (0.6 + 0.4 * math.sin(self._phase + i * 1.3))
            if self.vertical:
                size = max(2, int((pill.width() - 8) * amp))
                y = bc.y() + r + 6 + i * 5
                p.drawRoundedRect(pill.center().x() - size // 2, y, size, 3, 1, 1)
            else:
                size = max(2, int((pill.height() - 8) * amp))
                x = bc.x() + r + 8 + i * 6
                p.drawRoundedRect(x, pill.center().y() - size // 2, 3, size, 1, 1)


def _draw_option_icon(p: QPainter, kind: str, c: QPoint) -> None:
    """Simple line icons: a mic (Dictate), a pencil (Voice Edit), a sparkle (Smart Dictate),
    a speaker (Read Aloud)."""
    pen = QPen(QColor("#FFFFFF"), 1.8)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    x, y = c.x(), c.y()
    if kind == "dictate":
        p.drawRoundedRect(QRect(x - 4, y - 9, 8, 12), 4, 4)
        p.drawArc(QRect(x - 7, y - 6, 14, 12), 200 * 16, 140 * 16)
        p.drawLine(x, y + 6, x, y + 9)
    elif kind == "edit":
        p.drawLine(x - 6, y + 6, x + 5, y - 5)
        p.drawLine(x - 3, y + 8, x + 8, y - 3)
        p.drawLine(x + 5, y - 5, x + 8, y - 3)
        p.drawLine(x - 6, y + 6, x - 7, y + 9)
        p.drawLine(x - 7, y + 9, x - 3, y + 8)
    elif kind == "read":
        p.drawLine(x - 8, y - 3, x - 4, y - 3)
        p.drawLine(x - 8, y + 3, x - 4, y + 3)
        p.drawLine(x - 8, y - 3, x - 8, y + 3)
        p.drawLine(x - 4, y - 3, x + 1, y - 8)
        p.drawLine(x - 4, y + 3, x + 1, y + 8)
        p.drawLine(x + 1, y - 8, x + 1, y + 8)
        p.drawArc(QRect(x - 1, y - 5, 8, 10), -60 * 16, 120 * 16)
        p.drawArc(QRect(x - 1, y - 9, 13, 18), -60 * 16, 120 * 16)
    else:
        p.drawLine(x, y - 9, x, y + 9)
        p.drawLine(x - 9, y, x + 9, y)
        p.drawLine(x - 5, y - 5, x + 5, y + 5)
        p.drawLine(x - 5, y + 5, x + 5, y - 5)


class Chooser(QWidget):
    """Shift+Alt+Win: four options, picked with 1-4 (or a click). Esc or the ✕ closes."""

    chosen = Signal(str)
    closed = Signal()
    OPTIONS = (
        ("selection", "1", "Read selected text"),
        ("area", "2", "Read a screen area"),
        ("summary_selection", "3", "Summarize and read selected text"),
        ("summary_area", "4", "Summarize and read a screen area"),
    )
    KEYS = {key: value for value, key, _text in OPTIONS}

    def __init__(self) -> None:
        super().__init__()
        float_flags(self)
        col = QVBoxLayout(self)
        col.setContentsMargins(14, 12, 12, 14)
        col.setSpacing(6)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        head = QLabel("Read aloud")
        head.setFont(t.heading(15))
        head.setStyleSheet("color: #FFFFFF;")
        top.addWidget(head, 1)
        # The same white ✕ as the listening pill, so it can be closed with the mouse too.
        self.close_btn = _pill_button("✕")
        self.close_btn.setFixedWidth(30)
        self.close_btn.setToolTip("Close (Esc)")
        self.close_btn.clicked.connect(self.close_chooser)
        top.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignTop)
        col.addLayout(top)
        self.buttons = {}
        for value, key, text in self.OPTIONS:
            b = QPushButton(f"  {key}   {text}")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setFixedHeight(40)
            b.setFont(t.sans(14, "medium"))
            b.setStyleSheet(self._button_sheet())
            b.clicked.connect(lambda _=False, v=value: self.chosen.emit(v))
            self.buttons[value] = b
            col.addWidget(b)
        self.hint = QLabel("Press 1, 2, 3 or 4 · Esc to close")
        self.hint.setFont(t.sans(12))
        self.hint.setStyleSheet("color: #9EA3C7;")
        col.addWidget(self.hint)
        self.setFixedWidth(340)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.close_chooser)

    def close_chooser(self) -> None:
        self.hide()
        self.closed.emit()

    def _button_sheet(self) -> str:
        return (
            f"QPushButton {{ text-align: left; background: #1B1F45; color: #FFFFFF; border: none; border-radius: 10px; padding-left: 8px; }}"
            f"QPushButton:hover {{ background: {t.VIOLET}; }}"
        )

    def restyle(self) -> None:
        """Refresh the hover accent after a live theme switch. The chooser stays a dark HUD."""
        sheet = self._button_sheet()
        for b in self.buttons.values():
            b.setStyleSheet(sheet)
        try:
            _style_pill_button(self.close_btn, False)
        except Exception:
            pass
        self.update()

    def popup(self) -> None:
        self.adjustSize()
        screen = _current_screen()
        area = screen.availableGeometry() if screen else QRect(0, 0, 1280, 800)
        self.move(area.center().x() - self.width() // 2, area.center().y() - self.height() // 2)
        self.show()
        self.raise_()
        self._timer.start(15000)

    def key(self, name: str) -> bool:
        """Called from the keyboard hook's modal handler (any thread → queued by the caller)."""
        if name in self.KEYS:
            self.chosen.emit(self.KEYS[name])
            return True
        if name == "esc":
            self.close_chooser()
            return True
        return False

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.MIDNIGHT))
        p.drawRoundedRect(self.rect(), 16, 16)


class AreaScreen(QWidget):
    """One per monitor: the frozen screen, dimmed; drag a rectangle. Esc cancels."""

    picked = Signal(object, object)  # QImage crop, QRect (global, logical)
    cancelled = Signal()

    def __init__(self, screen, title: str) -> None:
        super().__init__()
        float_flags(self, focusable=True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.screen_ref = screen
        self.title = title
        self.frozen = screen.grabWindow(0)
        self.origin: QPoint | None = None
        self.current: QPoint | None = None
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(screen.geometry())

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self.cancelled.emit()
            return
        self.origin = event.position().toPoint()
        self.current = self.origin
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self.origin is not None:
            self.current = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self.origin is None:
            return
        rect = QRect(self.origin, event.position().toPoint()).normalized()
        self.origin = None
        if rect.width() < 12 or rect.height() < 12:
            self.update()
            return
        dpr = self.frozen.devicePixelRatio() or 1.0
        src = QRect(int(rect.x() * dpr), int(rect.y() * dpr), int(rect.width() * dpr), int(rect.height() * dpr))
        image = self.frozen.copy(src).toImage().convertToFormat(QImage.Format.Format_ARGB32)
        global_rect = QRect(self.geometry().topLeft() + rect.topLeft(), rect.size())
        self.picked.emit(image, global_rect)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.drawPixmap(self.rect(), self.frozen)
        p.fillRect(self.rect(), QColor(14, 18, 48, 110))
        if self.origin is not None and self.current is not None:
            rect = QRect(self.origin, self.current).normalized()
            dpr = self.frozen.devicePixelRatio() or 1.0
            src = QRect(int(rect.x() * dpr), int(rect.y() * dpr), int(rect.width() * dpr), int(rect.height() * dpr))
            p.drawPixmap(rect, self.frozen, src)
            p.setPen(QPen(QColor(t.CYAN), 2))
            p.drawRect(rect)
        p.setPen(QColor("#FFFFFF"))
        p.setFont(t.sans(15, "semibold"))
        banner = QRect(self.width() // 2 - 260, 24, 520, 40)
        p.fillRect(banner, QColor(14, 18, 48, 220))
        p.drawText(banner, Qt.AlignmentFlag.AlignCenter, f"{self.title} · drag a box · Esc to cancel")


class AreaPicker:
    """Covers every monitor with an AreaScreen and reports one pick."""

    def __init__(self, title: str, on_pick, on_cancel) -> None:
        self.on_pick = on_pick
        self.on_cancel = on_cancel
        self.screens: list[AreaScreen] = []
        self.done = False
        for screen in QGuiApplication.screens():
            overlay = AreaScreen(screen, title)
            overlay.picked.connect(self._picked)
            overlay.cancelled.connect(self.cancel)
            self.screens.append(overlay)
        for overlay in self.screens:
            overlay.show()
            overlay.raise_()
        under = _current_screen()
        for overlay in self.screens:
            if overlay.screen_ref is under:
                overlay.activateWindow()
                overlay.setFocus()

    def _close(self) -> None:
        for overlay in self.screens:
            overlay.hide()
            overlay.deleteLater()
        self.screens = []

    def _picked(self, image, rect) -> None:
        if self.done:
            return
        self.done = True
        self._close()
        self.on_pick(image, rect)

    def cancel(self) -> None:
        if self.done:
            return
        self.done = True
        self._close()
        self.on_cancel()


class Outline(QWidget):
    """A click-through outline around the block being read."""

    def __init__(self) -> None:
        super().__init__()
        float_flags(self)
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def show_rect(self, rect: QRect) -> None:
        self.setGeometry(rect.adjusted(-6, -6, 6, 6))
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(t.CYAN), 3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(self.rect().adjusted(2, 2, -2, -2), 8, 8)


class PlaybackBar(QWidget):
    """Floating player for read aloud and saved recordings.

    Back 10s, play/pause, forward 10s, speed and close (close stops playback),
    plus the sentence being spoken, highlighted. Never takes keyboard focus.
    """

    toggle_clicked = Signal()
    back_clicked = Signal()
    forward_clicked = Signal()
    speed_clicked = Signal()
    close_clicked = Signal()

    def __init__(self) -> None:
        super().__init__()
        float_flags(self)
        self.setObjectName("playbackBar")
        self.setFixedWidth(560)
        self._phase = 0.0
        self.paused = False

        self.title = QLabel("Reading")
        self.title.setFont(t.sans(14, "semibold"))
        self.title.setStyleSheet(f"color: #FFFFFF;")
        self.clock = QLabel("0:00")
        self.clock.setFont(t.sans(12, "semibold"))
        self.clock.setStyleSheet("color: #C9CCE6;")
        self.close_btn = self._button("x", "Close (stops playback)", 30)
        self.close_btn.clicked.connect(self.close_clicked.emit)

        top = QHBoxLayout()
        top.setSpacing(8)
        top.addSpacing(30)
        top.addWidget(self.title, 1)
        top.addWidget(self.clock)
        top.addWidget(self.close_btn)

        self.text = QLabel("")
        self.text.setTextFormat(Qt.TextFormat.RichText)
        self.text.setWordWrap(True)
        self.text.setFont(t.sans(13))
        self.text.setMinimumHeight(40)
        self.text.setStyleSheet("color: #C9CCE6;")

        self.back = self._button("rotate-ccw", "Back 10 seconds", 0, "10s")
        self.back.clicked.connect(self.back_clicked.emit)
        self.toggle = self._button("pause", "Pause", 40, accent=True)
        self.toggle.clicked.connect(self.toggle_clicked.emit)
        self.forward = self._button("rotate-cw", "Forward 10 seconds", 0, "10s")
        self.forward.clicked.connect(self.forward_clicked.emit)
        self.speed = self._button("", "Playback speed", 0, "1×")
        self.speed.setMinimumWidth(56)
        self.speed.clicked.connect(self.speed_clicked.emit)
        self.progress = _ProgressLine()

        controls = QHBoxLayout()
        controls.setSpacing(10)
        controls.addStretch(1)
        controls.addWidget(self.back)
        controls.addWidget(self.toggle)
        controls.addWidget(self.forward)
        controls.addSpacing(8)
        controls.addWidget(self.speed)
        controls.addStretch(1)

        col = QVBoxLayout(self)
        col.setContentsMargins(16, 12, 14, 12)
        col.setSpacing(8)
        col.addLayout(top)
        col.addWidget(self.text)
        col.addWidget(self.progress)
        col.addLayout(controls)

        self._anim = QTimer(self)
        self._anim.setInterval(60)
        self._anim.timeout.connect(self._tick)

    def _button(self, icon: str, tip: str, size: int = 0, text: str = "", accent: bool = False) -> QPushButton:
        from PySide6.QtCore import QSize

        from kyenote.ui import icons

        b = QPushButton(text)
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setFont(t.sans(12, "semibold"))
        if icon:
            b.setIcon(icons.qicon(icon, 18, "#FFFFFF"))
            b.setIconSize(QSize(18, 18))
        h = size or 34
        b.setFixedHeight(h)
        if size:
            b.setFixedWidth(size)
        bg = t.VIOLET if accent else "#262A52"
        hover = t.DEEP_VIOLET if accent else "#33386A"
        radius = h // 2
        b.setStyleSheet(
            f"QPushButton {{ background: {bg}; color: #FFFFFF; border: none; border-radius: {radius}px;"
            f" padding: 0 {0 if size else 12}px; }}"
            f"QPushButton:hover {{ background: {hover}; }}"
        )
        return b

    def _icon_for(self, name: str) -> None:
        from kyenote.ui import icons

        self.toggle.setIcon(icons.qicon(name, 18, "#FFFFFF"))

    def restyle(self) -> None:
        self._apply_colors()
        self.update()

    def _apply_colors(self) -> None:
        """Follow the current theme's button colour (the bar may outlive a theme switch)."""
        P = t.P
        for b, accent in ((self.toggle, True), (self.back, False), (self.forward, False),
                          (self.speed, False), (self.close_btn, False)):
            h = b.height()
            fixed = b.minimumWidth() == b.maximumWidth()
            bg = P.button if accent else "#262A52" if P.name != "dark" else "#2A2A30"
            hover = P.button_hover if accent else "#33386A" if P.name != "dark" else "#3A3A42"
            b.setStyleSheet(
                f"QPushButton {{ background: {bg}; color: #FFFFFF; border: none; border-radius: {h // 2}px;"
                f" padding: 0 {0 if fixed else 12}px; }}"
                f"QPushButton:hover {{ background: {hover}; }}"
            )

    def open(self, title: str, html: str, pace: float) -> None:
        self._apply_colors()
        self.title.setText(title)
        self.text.setText(html)
        self.set_paused(False)
        self.set_speed(pace)
        self.progress.set(0.0, False)
        self.clock.setText("0:00")
        self._anim.start()
        self.adjustSize()
        self._place()
        self.show()
        self.raise_()

    def set_title(self, title: str) -> None:
        self.title.setText(title)

    def set_text(self, html: str) -> None:
        if html != self.text.text():
            self.text.setText(html)
            self.adjustSize()
            self._place()

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        self._icon_for("play" if paused else "pause")
        tip = "Play" if paused else "Pause"
        self.toggle.setToolTip(tip)
        self.toggle.setAccessibleName(tip)

    def set_speed(self, pace: float) -> None:
        self.speed.setText(f"{pace:g}×")

    def set_time(self, elapsed: float, total: float, total_known: bool) -> None:
        def fmt(sec: float) -> str:
            sec = max(0, int(sec))
            return f"{sec // 60}:{sec % 60:02d}"

        self.clock.setText(f"{fmt(elapsed)} / {fmt(total)}" if total_known else fmt(elapsed))
        self.progress.set(elapsed / total if total > 0 else 0.0, total_known)

    def close_bar(self) -> None:
        self._anim.stop()
        self.hide()

    def _place(self) -> None:
        screen = _current_screen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.bottom() - self.height() - 56)

    def _tick(self) -> None:
        self._phase += 0.35
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.MIDNIGHT))
        p.drawRoundedRect(self.rect(), 20, 20)
        cy = 12 + 15
        for i in range(3):
            c = QColor(t.CYAN)
            c.setAlphaF(0.35 if self.paused else 0.4 + 0.6 * abs(math.sin(self._phase / 2 + i * 0.8)))
            p.setBrush(c)
            p.drawEllipse(QPoint(20 + i * 9, cy), 3, 3)


class _ProgressLine(QWidget):
    """Thin progress line; striped while the length is still unknown (audio streaming in)."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(4)
        self.fraction = 0.0
        self.known = False

    def set(self, fraction: float, known: bool) -> None:
        self.fraction = max(0.0, min(1.0, fraction))
        self.known = known
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#33386A"))
        p.drawRoundedRect(self.rect(), 2, 2)
        c = QColor(t.CYAN)
        if not self.known:
            c.setAlphaF(0.7)
        p.setBrush(c)
        p.drawRoundedRect(QRect(0, 0, int(self.width() * self.fraction), self.height()), 2, 2)
