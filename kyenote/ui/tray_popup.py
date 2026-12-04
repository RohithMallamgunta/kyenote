"""The tray popup: a small panel near the tray icon (left- or right-click).

Kyenote logo · Quick toggles (Mouse Orb, Pause shortcuts) · Recent (one entry,
Copy, View more in History) · Read Aloud (button + Model/Voice, the same settings as
the Read Aloud page) · Open Kyenote · Quit Kyenote.
It closes on Esc and when it loses focus (a click anywhere else). It never shows
the API key. If it can't be built or shown, the app falls back to the plain menu.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QFontMetrics, QGuiApplication
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from kyenote import tray as tray_logic
from kyenote.ui import theme as t
from kyenote.ui import widgets as w

WIDTH = 350
COPIED_MS = 450  # how long "Copied" shows before the popup closes
BRAND_HEIGHT = 24  # logo + wordmark at the top of the popup
MARGIN = 8  # gap between the panel and the tray icon / screen edge


# The Read Aloud chooser's four options, with short labels for the tray's 2 x 2 grid.
# Short labels so all four fit the 2x2 grid; the tooltips say what each one does.
TRAY_READ_OPTIONS = (
    ("selection", "Read text", "Read the text selected in the app you were using"),
    ("area", "Read area", "Drag a box around anything on screen"),
    ("summary_selection", "Summarize text", "Summarize the selected text, then read it"),
    ("summary_area", "Summarize area", "Drag a box, then hear a summary"),
)


OFFLINE_TEXT = ("Internet is off. Kyenote is offline: Voice Edit, Smart Dictate and Sarvam voices "
                "need a connection.")


def missing_models_text(stt_missing: bool, tts_missing: bool) -> str:
    """'' when both local models are on this PC, else which one(s) aren't downloaded."""
    if stt_missing and tts_missing:
        what = "Local dictation (Faster-Whisper) and local Read Aloud (Piper) aren't downloaded"
    elif stt_missing:
        what = "Local dictation (Faster-Whisper) isn't downloaded"
    elif tts_missing:
        what = "Local Read Aloud (Piper) isn't downloaded"
    else:
        return ""
    return what + ", so they can't work without internet. Get them in Settings → Offline models."


def popup_position(size: QSize, anchor: QRect, screen: QRect, margin: int = MARGIN) -> QPoint:
    """Top-left for a panel of `size` next to the tray `anchor`, kept on `screen`.

    The panel opens above the icon when the icon is in the lower half of the screen
    (taskbar at the bottom), otherwise below it; horizontally it centres on the icon.
    A side taskbar puts it beside the icon instead."""
    if not anchor.isValid() or anchor.isEmpty():
        p = QCursor.pos()
        anchor = QRect(p.x(), p.y(), 1, 1)
    cx, cy = anchor.center().x(), anchor.center().y()
    if anchor.left() <= screen.left() + 2 or anchor.right() >= screen.right() - 2 or \
            (anchor.height() > anchor.width() * 3):
        # Taskbar on the left or right edge.
        y = cy - size.height() // 2
        x = anchor.right() + margin if cx < screen.center().x() else anchor.left() - margin - size.width()
    else:
        x = cx - size.width() // 2
        y = anchor.top() - margin - size.height() if cy > screen.center().y() else anchor.bottom() + margin
    x = max(screen.left() + margin, min(x, screen.right() - margin - size.width() + 1))
    y = max(screen.top() + margin, min(y, screen.bottom() - margin - size.height() + 1))
    return QPoint(x, y)


class _ClickFrame(QFrame):
    clicked = Signal()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
            return
        super().mouseReleaseEvent(event)


class TrayPopup(QWidget):
    open_main = Signal()
    copy_text = Signal(str)
    view_history = Signal()
    read_aloud = Signal()  # older entry point: the full chooser
    read_option = Signal(str)  # one of the four Read Aloud options (same as the chooser)
    voice_changed = Signal()  # the Read Aloud model or voice changed in settings
    pause_toggled = Signal(bool)  # True = pause shortcuts (Home's "Keyboard shortcuts" off)
    orb_toggled = Signal(bool)  # True = show the Mouse Orb (same as Home)
    incognito_toggled = Signal(bool)  # True = Incognito Mode on (same switch as Home)
    quit_requested = Signal()

    def __init__(self, settings) -> None:
        super().__init__(None, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.setObjectName("trayPopup")
        self.settings = settings
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._recent: tray_logic.RecentItem | None = None
        self._paused = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.panel = QFrame()
        self.panel.setObjectName("trayPanel")
        outer.addWidget(self.panel)
        col = QVBoxLayout(self.panel)
        col.setContentsMargins(14, 12, 14, 12)
        col.setSpacing(8)

        # 1. The Kyenote logo and wordmark (final build, Rohith; "Open Kyenote" moved to the bottom).
        self.brand = QLabel()
        self.brand.setObjectName("trayBrand")
        self.brand.setContentsMargins(6, 2, 0, 2)
        self.brand.setAccessibleName("Kyenote")
        self.brand.setPixmap(t.logo_pixmap(BRAND_HEIGHT))
        col.addWidget(self.brand)
        self.open_button = self._row_button("Open Kyenote")
        self.open_button.clicked.connect(lambda: self._then(self.open_main.emit))

        # Status: "Internet is off" and which local (offline) models are missing.
        # Filled by set_status() each time the popup opens; hidden when there's nothing to say.
        self.offline_note = QLabel("")
        self.offline_note.setObjectName("trayOffline")
        self.offline_note.setFont(t.sans(12, "semibold"))
        self.offline_note.setWordWrap(True)
        self.offline_note.hide()
        col.addWidget(self.offline_note)
        self.models_note = QLabel("")
        self.models_note.setObjectName("trayModels")
        self.models_note.setFont(t.sans(12))
        self.models_note.setWordWrap(True)
        self.models_note.hide()
        col.addWidget(self.models_note)
        self._offline = False
        self._anchor = QRect()
        col.addWidget(self._rule())

        # 2. Quick toggles: Mouse Orb and Pause shortcuts, the same settings as the Home
        # switches (Pause is Home's "Keyboard shortcuts" inverted). Flipping one keeps the popup open.
        col.addWidget(self._heading("Quick toggles"))
        self.orb_toggle = w.Toggle("Mouse Orb")
        self.orb_toggle.setObjectName("trayOrbToggle")
        self.orb_toggle.setToolTip("Off: the orb is hidden. Shortcuts still work.")
        self.pause_toggle = w.Toggle("Pause shortcuts")
        self.pause_toggle.setObjectName("trayPauseToggle")
        self.pause_toggle.setToolTip("On: no shortcut starts Dictate, Voice Edit, Smart Dictate or Read Aloud.")
        self.incognito_toggle = w.Toggle("Incognito Mode")
        self.incognito_toggle.setObjectName("trayIncognitoToggle")
        self.incognito_toggle.setToolTip("On: nothing you dictate, edit, write or read aloud is kept in History "
                                         "or left on the clipboard.")
        for toggle in (self.orb_toggle, self.pause_toggle, self.incognito_toggle):
            toggle.setFont(t.sans(13, "medium"))
            col.addWidget(toggle)
        self.incognito_toggle.setChecked(bool(getattr(settings, "incognito", False)))
        self.orb_toggle.toggled.connect(lambda on: self.orb_toggled.emit(bool(on)))
        self.pause_toggle.toggled.connect(lambda on: self.pause_toggled.emit(bool(on)))
        self.incognito_toggle.toggled.connect(lambda on: self.incognito_toggled.emit(bool(on)))
        col.addWidget(self._rule())

        # 3. Recent: one entry; clicking anywhere on it copies it (its main job).
        self.recent_title = self._heading("Recent")
        col.addWidget(self.recent_title)
        self.recent_entry = _ClickFrame()
        self.recent_entry.setObjectName("trayRecentEntry")
        self.recent_entry.setCursor(Qt.CursorShape.PointingHandCursor)
        self.recent_entry.setToolTip("Click to copy")
        self.recent_entry.clicked.connect(self._copy)
        entry = QVBoxLayout(self.recent_entry)
        entry.setContentsMargins(10, 8, 10, 8)
        entry.setSpacing(4)
        chip_row = QHBoxLayout()
        self.recent_kind = QLabel("")
        self.recent_kind.setObjectName("trayChip")
        self.recent_kind.setFont(t.sans(11, "semibold"))
        chip_row.addWidget(self.recent_kind)
        chip_row.addStretch(1)
        self.recent_hint = QLabel("Click to copy")
        self.recent_hint.setObjectName("trayMuted")
        self.recent_hint.setFont(t.sans(11))
        chip_row.addWidget(self.recent_hint)
        entry.addLayout(chip_row)
        self.recent_text = QLabel("")
        self.recent_text.setObjectName("trayRecentText")
        self.recent_text.setWordWrap(True)
        self.recent_text.setFont(t.sans(13))
        self.recent_text.setTextFormat(Qt.TextFormat.PlainText)
        entry.addWidget(self.recent_text)
        for child in (self.recent_kind, self.recent_hint, self.recent_text):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        col.addWidget(self.recent_entry)
        self.recent_empty = QLabel("Nothing yet. Your latest dictation, Voice Edit, Smart Dictate "
                                   "or clipboard text shows up here.")
        self.recent_empty.setObjectName("trayMuted")
        self.recent_empty.setWordWrap(True)
        self.recent_empty.setFont(t.sans(12))
        col.addWidget(self.recent_empty)
        links = QHBoxLayout()
        self.copy_button = QPushButton("Copy")
        self.copy_button.setObjectName("trayCopy")
        self.copy_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_button.setFont(t.sans(12, "semibold"))
        self.copy_button.setFixedHeight(28)
        self.copy_button.setMinimumWidth(72)
        self.copy_button.clicked.connect(self._copy)
        self.history_button = w.link("View more in History", 12)
        self.history_button.setObjectName("trayHistory")
        self.history_button.clicked.connect(lambda: self._then(self.view_history.emit))
        links.addWidget(self.copy_button)
        links.addStretch(1)
        links.addWidget(self.history_button)
        col.addLayout(links)
        col.addWidget(self._rule())

        # 4. Read Aloud
        col.addWidget(self._heading("Read Aloud"))
        # The same four options as the Read Aloud chooser, as a 2 x 2 grid.
        from PySide6.QtWidgets import QGridLayout
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        self.read_buttons = {}
        for i, (value, text, tip) in enumerate(TRAY_READ_OPTIONS):
            b = w.secondary(text)
            b.setObjectName("trayRead")
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, v=value: self._then(lambda v=v: self.read_option.emit(v)))
            self.read_buttons[value] = b
            grid.addWidget(b, i // 2, i % 2)
        col.addLayout(grid)
        self.read_button = self.read_buttons["selection"]  # kept for older callers and tests
        self.model_combo = w.Combo(w.TTS_MODEL_OPTIONS, settings.tts_model)
        self.voice_combo = w.Combo([])
        for text, combo in (("Model", self.model_combo), ("Voice", self.voice_combo)):
            row = QHBoxLayout()
            lab = QLabel(text)
            lab.setObjectName("trayMuted")
            lab.setFont(t.sans(12, "medium"))
            lab.setFixedWidth(46)
            row.addWidget(lab)
            row.addWidget(combo, 1)
            col.addLayout(row)
        self.cost_hint = QLabel("")
        self.cost_hint.setObjectName("trayCost")
        self.cost_hint.setFont(t.sans(11))
        self.cost_hint.setWordWrap(True)
        col.addWidget(self.cost_hint)
        self.model_combo.currentIndexChanged.connect(self._model_changed)
        self.voice_combo.currentIndexChanged.connect(self._voice_changed)
        col.addWidget(self._rule())

        # 5. Open Kyenote, then Quit right under it
        col.addWidget(self.open_button)
        self.quit_button = self._row_button("Quit Kyenote")
        self.quit_button.setObjectName("trayQuit")
        self.quit_button.clicked.connect(lambda: self._then(self.quit_requested.emit))
        col.addWidget(self.quit_button)

        self.setFixedWidth(WIDTH)
        self.refresh(None, False)

    # ------------------------------------------------------------ building blocks
    def _row_button(self, text: str) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("trayRow")
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFont(t.sans(14, "semibold"))
        b.setFixedHeight(36)
        return b

    def _heading(self, text: str) -> QLabel:
        lab = QLabel(text.upper())
        lab.setObjectName("trayHeading")
        lab.setFont(t.sans(11, "semibold"))
        return lab

    def _rule(self) -> QFrame:
        line = QFrame()
        line.setObjectName("trayRule")
        line.setFixedHeight(1)
        return line

    def _style(self) -> None:
        p = t.P
        self.panel.setStyleSheet(
            f"QFrame#trayPanel {{ background: {p.paper}; border: 1px solid {p.line}; border-radius: 14px; }}"
            f"QFrame#trayRule {{ background: {p.line}; border: none; }}"
            f"QLabel {{ color: {p.ink}; background: transparent; }}"
            f"QLabel#trayHeading, QLabel#trayMuted {{ color: {p.muted}; }}"
            f"QLabel#trayCost {{ color: {p.warn}; }}"
            f"QLabel#trayOffline {{ color: {p.warn}; }}"
            f"QLabel#trayModels {{ color: {p.muted}; }}"
            f"QLabel#trayModels[offline=\"true\"] {{ color: {p.warn}; }}"
            f"QLabel#trayChip {{ color: {p.muted}; background: {p.card}; border: 1px solid {p.line};"
            f" border-radius: 8px; padding: 1px 7px; }}"
            f"QPushButton#trayRow {{ text-align: left; color: {p.ink}; background: transparent; border: none;"
            f" border-radius: 9px; padding: 0 8px; }}"
            f"QFrame#trayRecentEntry {{ background: {p.card}; border: 1px solid {p.line}; border-radius: 10px; }}"
            f"QFrame#trayRecentEntry:hover {{ border: 1px solid {p.violet}; }}"
            f"QPushButton#trayCopy {{ color: {p.ink}; background: {p.card}; border: 1px solid {p.line};"
            f" border-radius: 8px; padding: 0 12px; }}"
            f"QPushButton#trayCopy:hover {{ border: 1px solid {p.violet}; }}"
            f"QPushButton#trayRow:hover, QPushButton#trayQuit:hover {{ background: {p.card}; }}"
            f"QPushButton#trayQuit {{ text-align: left; color: {p.ink}; background: transparent; border: none;"
            f" border-radius: 9px; padding: 0 8px; }}"
        )

    def apply_theme(self) -> None:
        """Re-apply colours after a live theme switch, including while the popup is hidden."""
        self._style()
        self.brand.setPixmap(t.logo_pixmap(BRAND_HEIGHT))
        for toggle in (self.orb_toggle, self.pause_toggle, self.incognito_toggle):
            toggle.restyle()
        for b in self.read_buttons.values():
            t.restyle_widget(b)
        t.restyle_widget(self.history_button)
        t.restyle_widget(self.model_combo)
        t.restyle_widget(self.voice_combo)
        t.restyle_widget(self.open_button)
        t.restyle_widget(self.quit_button)
        t.restyle_widget(self.copy_button)
        t.restyle_widget(self.recent_entry)
        t.restyle_widget(self.panel)
        self.update()
        self.panel.update()
        self.recent_entry.update()
        self.model_combo.update()
        self.voice_combo.update()
        for b in self.read_buttons.values():
            b.update()

    # ------------------------------------------------------------ state
    def refresh(self, recent: tray_logic.RecentItem | None, paused: bool) -> None:
        """Fill the panel from the stores and settings (called every time it opens)."""
        self._recent = recent
        self._paused = bool(paused)
        has = recent is not None
        self.recent_entry.setVisible(has)
        self.copy_button.setVisible(has)
        self.copy_button.setText("Copy")
        self.copy_button.setEnabled(True)
        self.recent_empty.setVisible(not has)
        if has:
            self.recent_kind.setText(recent.label)
            self.recent_text.setText(self._two_lines(tray_logic.preview(recent.text)))
            self.recent_text.setToolTip("")
        self.set_toggles(not self._paused, bool(getattr(self.settings, "show_bar", True)))
        self.set_incognito(bool(getattr(self.settings, "incognito", False)))
        self.apply_theme()
        self.sync_voice()
        self.adjustSize()

    def set_status(self, offline: bool, stt_missing: bool, tts_missing: bool) -> None:
        """Internet-off warning, and which local models (dictation / Read Aloud) aren't downloaded."""
        self._offline = bool(offline)
        self.offline_note.setText(OFFLINE_TEXT)
        self.offline_note.setVisible(self._offline)
        text = missing_models_text(stt_missing, tts_missing)
        self.models_note.setText(text)
        self.models_note.setVisible(bool(text))
        self.models_note.setProperty("offline", "true" if self._offline else "false")
        self._style()
        # Wrapped labels in a fixed-width popup: give them their real wrapped height, or the
        # popup's adjustSize() under-counts and the sections below overlap.
        inner = WIDTH - 30  # panel margins (14 + 14) and border
        for label in (self.offline_note, self.models_note):
            label.setMinimumHeight(label.heightForWidth(inner) if label.text() and label.isVisibleTo(self) else 0)
        self.panel.layout().invalidate()
        self.adjustSize()
        if self.isVisible():
            if self._anchor.isValid():
                screen = QGuiApplication.screenAt(self._anchor.center()) or QGuiApplication.primaryScreen()
                area = screen.availableGeometry() if screen is not None else QRect(0, 0, 1280, 800)
                self.move(popup_position(self.sizeHint().expandedTo(self.size()), self._anchor, area))

    def set_toggles(self, keys_on: bool, orb_on: bool) -> None:
        """Show the current state without re-emitting (Home or Settings changed it)."""
        self._paused = not bool(keys_on)
        for toggle, on in ((self.pause_toggle, not bool(keys_on)), (self.orb_toggle, bool(orb_on))):
            if toggle.isChecked() != on:
                toggle.blockSignals(True)
                toggle.setChecked(on)
                toggle.blockSignals(False)
                toggle.update()

    def set_incognito(self, on: bool) -> None:
        """Show Incognito Mode's state without re-emitting (Home changed it)."""
        on = bool(on)
        if self.incognito_toggle.isChecked() != on:
            self.incognito_toggle.blockSignals(True)
            self.incognito_toggle.setChecked(on)
            self.incognito_toggle.blockSignals(False)
            self.incognito_toggle.update()

    def _two_lines(self, text: str) -> str:
        """Wrap to at most two lines at the panel's width; the second is elided."""
        fm = QFontMetrics(self.recent_text.font())
        width = WIDTH - 2 * 14 - 2 * 10 - 6
        words = text.split(" ")
        first = ""
        i = 0
        while i < len(words):
            trial = f"{first} {words[i]}".strip()
            if first and fm.horizontalAdvance(trial) > width:
                break
            first = trial
            i += 1
        if fm.horizontalAdvance(first) > width:
            return fm.elidedText(text, Qt.TextElideMode.ElideRight, width)
        rest = " ".join(words[i:])
        if not rest:
            return first
        return first + "\n" + fm.elidedText(rest, Qt.TextElideMode.ElideRight, width)

    def sync_voice(self) -> None:
        """Show the saved Read Aloud model and voice (the page may have changed them)."""
        self.model_combo.set_options(w.TTS_MODEL_OPTIONS, self.settings.tts_model)
        options, current = tray_logic.voice_choices(self.settings)
        self.voice_combo.set_options(options, current)
        self._refresh_cost_hint()

    def _refresh_cost_hint(self) -> None:
        costly = self.model_combo.value() in w.COSTLY_TTS_MODELS
        self.cost_hint.setText("Uses a lot of Sarvam credits. Pick Piper for everyday reading." if costly else "")
        self.cost_hint.setVisible(costly)

    def _model_changed(self) -> None:
        model = self.model_combo.value()
        if not model or model == self.settings.tts_model:
            return
        self.settings.tts_model = model
        options, current = tray_logic.voice_choices(self.settings)
        self.voice_combo.set_options(options, current)
        self._refresh_cost_hint()
        self.adjustSize()
        self.voice_changed.emit()

    def _voice_changed(self) -> None:
        voice = self.voice_combo.value()
        if not voice:
            return
        tray_logic.set_voice(self.settings, voice)
        self.voice_changed.emit()

    def _copy(self) -> None:
        """Copy the Recent entry, say so for a moment, then close."""
        if self._recent is None or not self.copy_button.isEnabled():
            return
        self.copy_text.emit(self._recent.text)
        self.copy_button.setText("Copied")
        self.copy_button.setEnabled(False)
        self.recent_hint.setText("Copied")
        QTimer.singleShot(COPIED_MS, self._after_copy)

    def _after_copy(self) -> None:
        self.hide()
        self.copy_button.setText("Copy")
        self.copy_button.setEnabled(True)
        self.recent_hint.setText("Click to copy")

    def _then(self, action) -> None:
        """Close first, then act (so the chooser or window isn't fighting the popup for focus)."""
        self.hide()
        QTimer.singleShot(0, action)

    # ------------------------------------------------------------ showing
    def show_near(self, anchor: QRect) -> None:
        self._anchor = QRect(anchor)
        self.adjustSize()
        screen = None
        if anchor.isValid() and not anchor.isEmpty():
            screen = QGuiApplication.screenAt(anchor.center())
        screen = screen or QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen is not None else QRect(0, 0, 1280, 800)
        self.move(popup_position(self.sizeHint().expandedTo(self.size()), anchor, area))
        self.show()
        self.raise_()
        self.activateWindow()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isVisible() and not self.isActiveWindow():
            QTimer.singleShot(0, self._close_if_unfocused)

    def _close_if_unfocused(self) -> None:
        if not self.isVisible() or self.isActiveWindow():
            return
        active = QApplication.activePopupWidget()
        if active is not None and active is not self:
            return  # a combo's drop-down opened from this panel: still in use
        self.hide()
