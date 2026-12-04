"""First run, five steps (v5, Rohith: short enough to finish in about a minute):
Hello! (first name required, last name optional, microphone and speaker test)
→ Connect Sarvam (key must pass Test key; the only hard gate besides the first name)
→ Dictation (Dictate, Voice Edit and Smart Write on one page with one shared try-it box)
→ Read aloud (chooser shortcut and a try-it) → Mouse Orb (the last step; Finish).
Every try-it is optional and never blocks Next. Less-used choices sit under "More options".
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, QUrl, Signal, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QSizePolicy,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from kyenote.languages import DICTATE_LANGUAGES, SCRIPT_MODES
from kyenote.sarvam.errors import KEY_URL
from kyenote.ui import theme as t
from kyenote.ui import widgets as w

QUIET_TIP = "Tip: Kyenote works best in a quiet environment."
# Setup Dictation step: how each of the three works (final build, Rohith: filler words, clean-up, Indian languages).
FEATURE_HOW = {
    "dictate": ("Types what you say, cleaned up. Removes filler words like “um” and “uh”, fixes punctuation, "
                "and works with Indian languages too."),
    "edit": "Select text, or use what you just dictated, and say the change, like “make it more formal”.",
    "smart": "Say what you want written, like “a thank-you note to my team”, and Kyenote writes it for you.",
}

STEPS = ("Hello!", "Connect Sarvam", "Dictation", "Read aloud", "Mouse Orb")
# Setup pictures for the Mouse Orb step. Swap the files in assets/setup/ to change them
# (same names; PNG; about 520 x 200). An animated .gif with the same base name is used
# instead of the PNG when present (it loops while the step is open). A missing file just
# hides its picture.
MOUSE_ORB_IMAGES = (
    ("setup/mouse-orb-options.png", "Hover the orb to see the four options. Click and hold one to talk."),
    ("setup/mouse-orb-handsfree.png", "Drag an option onto the orb for hands-free. Press the tick to insert, the cross to copy instead."),
    ("setup/mouse-orb-edge.png", "Dock it on the left or right edge and the options fan out vertically."),
)
SMART_EXAMPLE = "write a short thank-you note to my team for finishing the launch on time"
EDIT_SAMPLE = "hey can u send me the report by tmrw, its kinda urgent. thanks"
# Read Aloud samples never use the app's own name (Rohith: it can sound wrong on a first try).
READ_SAMPLE = "This sentence can be read aloud."
from kyenote.samples import PRACTICE_READ_SAMPLES as _PRACTICE  # noqa: E402

READ_PRACTICE = _PRACTICE[0]
MIC_NOTE = ("Say something: the bar should move. The microphone is only open while you hold "
            "a Kyenote key (and on this screen).")
SPEAKER_NOTE = "Plays a short “Hello, hello”. Works before your key is set up and without internet."
SPEAKER_PLAYING = "Playing “Hello, hello”… If you heard it, your speakers work."
# Step indexes
HELLO, CONNECT, DICTATION = 0, 1, 2
READ_ALOUD = STEPS.index("Read aloud")
MOUSE_ORB = STEPS.index("Mouse Orb")
TRY_BOX_HEIGHT = 124
ORB_SWITCH_TEXT = {True: "On", False: "Off"}  # setup Mouse Orb switch (final build)
MIC_STEP = HELLO  # the microphone check (picker + level meter) lives on the Hello step

# Short greeting-style phrases, native script + romanization. Not "namaste".
SCRIPT_EXAMPLES = (
    ("Hindi", "कैसे हैं आप", "kaise hain aap"),
    ("Telugu", "ఎలా ఉన్నారు", "ela unnaaru"),
    ("Tamil", "எப்படி இருக்கிறீர்கள்", "eppadi irukkirargal"),
    ("Kannada", "ಹೇಗಿದ್ದೀರಿ", "hegiddeeri"),
    ("Malayalam", "സുഖമാണോ", "sukhamaano"),
    ("Bengali", "কেমন আছেন", "kemon achen"),
)


class _WrapHeightGuard(QObject):
    """Keeps a word-wrapped label at least as tall as its text at its real width.

    Final build (Rohith, Hello step on Windows): nested in a side-by-side row, a wrapped label could be
    given a one-line height, so the mic note ran into the quiet tip below it."""

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        from PySide6.QtCore import QEvent
        if event.type() in (QEvent.Type.Resize, QEvent.Type.FontChange, QEvent.Type.StyleChange) \
                and isinstance(obj, QLabel) and obj.wordWrap() and obj.width() > 0:
            old = obj.minimumHeight()
            if old:
                obj.setMinimumHeight(0)  # heightForWidth() is clamped by the minimum; measure without it
            need = obj.heightForWidth(obj.width())
            obj.setMinimumHeight(need if need > 0 else old)
        return False


class _SetupScrollPage(QWidget):
    """Keeps the inner width equal to the viewport so body text wraps instead of clipping."""

    def __init__(self) -> None:
        super().__init__()
        self._scroll: QScrollArea | None = None
        self._inner: QWidget | None = None

    def attach(self, scroll: QScrollArea, inner: QWidget) -> None:
        self._scroll = scroll
        self._inner = inner
        # A hidden step gets its viewport size late; refit whenever the viewport itself resizes.
        scroll.viewport().installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        from PySide6.QtCore import QEvent
        if event.type() == QEvent.Type.Resize and self._scroll is not None and obj is self._scroll.viewport():
            self._fit()
        return False

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        if self._scroll is None or self._inner is None or self._scroll.viewport() is None:
            return
        width = self._scroll.viewport().width()
        if width > 40:
            self._inner.setMaximumWidth(width)
            self._inner.setMinimumWidth(min(width, 160))


class OnboardingWindow(QWidget):
    test_key = Signal(str)
    mic_changed = Signal(str)
    mic_check = Signal(bool)
    hold_dictate = Signal(bool)
    hold_edit = Signal(bool)
    hold_smart = Signal(bool)
    sample = Signal(str, str, str)
    try_read = Signal(str)
    try_chooser = Signal()
    try_area = Signal()
    try_summary = Signal(str)  # summarize this text, then read it
    try_area_summary = Signal()
    download_tts = Signal(str)
    settings_changed = Signal()
    finished = Signal()
    capture_hotkey = Signal(str)
    speaker_test = Signal()  # play the bundled "Hello, hello" clip (no key, no internet)

    def __init__(self, settings, devices: list[str], level_source, key_already_saved: bool = False) -> None:
        super().__init__()
        self.settings = settings
        self.level_source = level_source
        self.key_ok = key_already_saved
        self.setWindowTitle("Set up Kyenote")
        self.setWindowIcon(t.app_icon())
        t.refresh_icon_after_show(self)  # final build: taskbar icon from the first launch
        self.resize(940, 640)
        # Small enough that a non-maximised window still works; pages scroll.
        self.setMinimumSize(720, 520)
        self.setObjectName("onboarding")
        self.setStyleSheet(f"#onboarding {{ background: {t.P.mist}; }}")

        # UI2 (approved Setup.pdf): step list on the left, one white panel, footer inside it.
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(176)
        side.setStyleSheet(f"#side {{ background: {t.P.mist}; }}")
        sl = QVBoxLayout(side)
        sl.setContentsMargins(18, 6, 10, 4)
        sl.setSpacing(3)
        self.logo = QLabel()
        self.logo.setPixmap(t.logo_pixmap(26))
        sl.addWidget(self.logo)
        sl.addSpacing(14)
        self.step_labels = []
        for i, name in enumerate(STEPS):
            lab = QLabel(f"{i + 1}   {name}")
            lab.setFont(t.sans(13))
            lab.setWordWrap(False)
            self.step_labels.append(lab)
            sl.addWidget(lab)
        sl.addStretch(1)
        self.powered = w.label("Powered by Sarvam AI", 11, "faint")
        self.powered.setContentsMargins(10, 0, 0, 0)
        sl.addWidget(self.powered)

        self.stack = QStackedWidget()
        card = QFrame()
        card.setObjectName("work")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 16, 20, 14)
        cl.setSpacing(10)
        cl.addWidget(self.stack, 1)
        skip_note = w.label("Trying things here is optional. You can change everything later in Settings.",
                            11, "faint", wrap=False)
        self.skip_note = skip_note
        nav = QHBoxLayout()
        nav.setSpacing(12)
        self.back = w.secondary("Back")
        self.back.setFixedHeight(36)
        self.back.clicked.connect(lambda: self.go(self.stack.currentIndex() - 1))
        self.skip = w.text_button("Skip", 13)  # beta: a plain text button, no box
        self.skip.setProperty("ky_quiet_link", True)
        self.skip.setFont(t.sans(13))
        self.skip.clicked.connect(self._skip)
        self.next = w.primary("Next")
        self.next.setFixedHeight(36)
        self.next.setMinimumWidth(64)
        self.next.clicked.connect(self._next)
        nav.addWidget(self.back)
        nav.addWidget(self.skip)
        nav.addWidget(skip_note)
        nav.addStretch(1)
        nav.addWidget(self.next)
        cl.addLayout(nav)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 14, 14, 14)
        outer.setSpacing(0)
        outer.addWidget(side)
        outer.addWidget(card, 1)

        self._setup_names: list[str] = []  # names the Hello step put in the Dictionary
        self.stack.addWidget(self._hello(devices))
        self.stack.addWidget(self._connect())
        self.stack.addWidget(self._dictation(devices))
        self.stack.addWidget(self._read())
        self.stack.addWidget(self._mouse_orb())
        assert self.stack.count() == len(STEPS)
        self._meter = QTimer(self)
        self._meter.setInterval(60)
        self._meter.timeout.connect(lambda: self.level.set_level(min(1.0, self.level_source() * 5)))
        self.go(0)


    def _page(self, eyebrow: str, title: str, body: str) -> tuple[QWidget, QVBoxLayout]:
        page = _SetupScrollPage()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        head = QVBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(3)
        kick = w.kicker(eyebrow)
        kfont = t.sans(10, "semibold")
        kfont.setLetterSpacing(kfont.SpacingType.AbsoluteSpacing, 1.5)
        kick.setFont(kfont)
        kick.setProperty("ky_eyebrow", False)
        w.apply_label_role(kick, "faint")
        head.addWidget(kick)
        head.addWidget(w.title(title, 24))
        if body:
            note = w.label(body, 13, t.P.muted)
            note.setWordWrap(True)
            head.addWidget(note)
        lay.addLayout(head)
        inner.setObjectName("setupScrollInner")
        scroll = QScrollArea()
        scroll.setObjectName("setupScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Do not set a widget stylesheet here: in Qt that isolates children from the
        # application sheet, which left the Try it primary button looking empty.
        # Transparency comes from the #setupScroll / #setupScrollInner theme rules.
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)
        page.attach(scroll, inner)
        return page, lay

    def _hello(self, devices: list[str] | None = None) -> QWidget:
        page, lay = self._page(
            "Step 1",
            "Hello!",
            "Welcome to Kyenote. What should we call you? Then check your microphone and speakers.",
        )
        devices = list(devices or [])
        names = QHBoxLayout()
        names.setSpacing(12)
        self.first_name = QLineEdit(self.settings.first_name)
        self.first_name.setPlaceholderText("First name")
        self.first_name.setMinimumHeight(38)
        self.first_name.setFont(t.sans(14))
        self.first_name.textChanged.connect(self._name_changed)
        self.first_name.returnPressed.connect(self._next)
        names.addWidget(self.first_name, 1)
        self.last_name = QLineEdit(getattr(self.settings, "last_name", "") or "")
        self.last_name.setPlaceholderText("Last name (optional)")
        self.last_name.setMinimumHeight(38)
        self.last_name.setFont(t.sans(14))
        self.last_name.textChanged.connect(self._name_changed)
        self.last_name.returnPressed.connect(self._next)
        names.addWidget(self.last_name, 1)
        self.name_note = w.Banner("", "error")
        hint = w.label("First name is required. Last name is optional. Your name is added to the Dictionary, "
                       "so Kyenote spells it right when you dictate it.", 12, "faint")
        hint.setWordWrap(True)
        block = QVBoxLayout()
        block.setSpacing(6)
        block.addLayout(names)
        block.addWidget(self.name_note)
        block.addWidget(hint)
        lay.addLayout(block)
        # Keep a .name alias so older smoke hooks that type a first name still work.
        self.name = self.first_name
        pair = QHBoxLayout()
        pair.setSpacing(12)
        pair.addWidget(self._mic_card(devices), 135)
        pair.addWidget(self._speaker_card(), 85)
        lay.addLayout(pair)
        lay.addStretch(1)
        return page

    def _mic_card(self, devices: list[str]) -> QWidget:
        """Microphone picker and live level bar (the meter runs while the Hello step is open)."""
        mic_card = w.Card(padding=12, spacing=8)
        mic_card.body.setContentsMargins(14, 12, 14, 12)
        mic_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        mic_card.body.addWidget(w.label("Check your microphone", 14, t.P.ink, "semibold"))
        mic_row = QHBoxLayout()
        mic_row.setSpacing(10)
        mic_row.addWidget(w.label("Microphone", 13, t.P.muted, "regular", False))
        self.mic = w.Combo([("", "Windows default")] + [(d, d) for d in devices], self.settings.microphone)
        # A long device name must not widen the card (it squeezed the speaker card on Windows).
        self.mic.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.mic.setMinimumContentsLength(14)
        self.mic.view().setMinimumWidth(self.mic.view().sizeHintForColumn(0) + 24)  # full names in the list
        self.mic.currentIndexChanged.connect(self._mic)
        mic_row.addWidget(self.mic, 1)
        mic_card.body.addLayout(mic_row)
        self.level = w.LevelBar()
        self.level.setFixedHeight(8)
        mic_card.body.addWidget(self.level)
        self.mic_note = w.muted(MIC_NOTE, 12)
        self.mic_note.setWordWrap(True)
        mic_card.body.addWidget(self.mic_note)
        # Just under the microphone test (Rohith, v5): a warning-style tip, inside the card (UI2).
        self.quiet_tip = w.Banner(QUIET_TIP, "warn")
        self.quiet_tip.setObjectName("quietTip")
        # Final build: the note and the tip never overlap (each keeps its full wrapped height).
        self._wrap_guard = _WrapHeightGuard(self)
        for lab in (self.mic_note, self.quiet_tip):
            lab.installEventFilter(self._wrap_guard)
        mic_card.body.addSpacing(6)
        mic_card.body.addWidget(self.quiet_tip)
        return mic_card

    def _speaker_card(self) -> QWidget:
        """Speaker test: plays a short bundled "Hello, hello" clip on the default output."""
        card = w.Card(padding=12, spacing=8)
        card.body.setContentsMargins(14, 12, 14, 12)
        card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        card.body.addWidget(w.label("Check your speakers", 14, t.P.ink, "semibold"))
        row = QHBoxLayout()
        row.setSpacing(10)
        self.speaker_btn = w.secondary("Play test sound")
        self.speaker_btn.setFixedHeight(34)
        self.speaker_btn.clicked.connect(self._speaker_test)
        row.addWidget(self.speaker_btn)
        row.addStretch(1)
        card.body.addLayout(row)
        self.speaker_note = w.muted(SPEAKER_NOTE, 12)
        self.speaker_note.setWordWrap(True)
        card.body.addSpacing(2)
        card.body.addWidget(self.speaker_note)
        card.body.addStretch(1)
        return card

    def _speaker_test(self) -> None:
        self.speaker_note.setText(SPEAKER_PLAYING)
        self.speaker_test.emit()

    def speaker_test_result(self, message: str = "") -> None:
        """Called by the app: '' = playing, else a short problem description."""
        self.speaker_note.setText(message or SPEAKER_PLAYING)

    def _add_names_to_dictionary(self) -> None:
        from kyenote.dictionary import add_name_words
        names = [self.first_name.text(), self.last_name.text()]
        entries, added = add_name_words(list(self.settings.dictionary or []), names, self._setup_names)
        self._setup_names = added
        if entries != list(self.settings.dictionary or []):
            self.settings.dictionary = entries
            self.settings_changed.emit()

    def _connect(self) -> QWidget:
        page, lay = self._page(
            "Step 2",
            "Connect Sarvam",
            "Kyenote runs on Sarvam AI. One key powers dictation, edits, summaries and voices.",
        )
        lay.addSpacing(4)
        row = QHBoxLayout()
        get = w.primary("Get your key")
        get.setFixedHeight(34)
        get.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(KEY_URL)))
        row.addWidget(get)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(w.muted("₹100 starter credit, then pay-as-you-go.", 12))
        warn = w.Banner("Copy your key when you create it. The Sarvam dashboard shows it only once.", "warn")
        warn.setFont(t.sans(13))
        lay.addWidget(warn)
        paste = QVBoxLayout()
        paste.setSpacing(8)
        paste.addWidget(w.label("Paste your API key", 13, t.P.ink))
        self.key_field = w.SecretField("sk_…")
        self.key_field.edit.setMinimumHeight(38)
        self.key_field.edit.setFont(t.sans(14))
        self.key_field.toggle.setFixedHeight(38)
        self.key_field.toggle.setFixedWidth(64)
        self.key_field.textChanged.connect(self._key_edited)
        paste.addWidget(self.key_field)
        lay.addLayout(paste)
        row2 = QHBoxLayout()
        self.test_btn = w.secondary("Test key")
        self.test_btn.setFixedHeight(34)
        self.test_btn.clicked.connect(self._test)
        row2.addWidget(self.test_btn)
        row2.addStretch(1)
        lay.addLayout(row2)
        self.key_result = w.Banner("", "info")
        self.key_result.setFont(t.sans(13))
        lay.addWidget(self.key_result)
        if self.key_ok:
            self.key_result.show_text(
                "A working key is already saved on this PC. You can paste a new one or continue.", "ok"
            )
        lay.addWidget(w.label(
            "Your key is stored in Windows Credential Manager under “Kyenote”. "
            "It never goes into files or logs and is sent only to Sarvam.",
            12, "faint",
        ))
        lay.addStretch(1)
        return page

    def _key_edited(self) -> None:
        if self.key_field.text():
            self.key_result.show_text("", "info")

    def _test(self) -> None:
        key = self.key_field.text()
        if not key:
            self.key_result.show_text("Paste your key first.", "error")
            return
        self.test_btn.setEnabled(False)
        self.key_result.show_text("Testing…", "info")
        self.test_key.emit(key)

    def key_tested(self, ok: bool, message: str) -> None:
        self.test_btn.setEnabled(True)
        if ok:
            self.key_ok = True
            self.key_field.clear()
        self.key_result.show_text(message, "ok" if ok else "error")
        self._update_nav()

    def _mic(self) -> None:
        self.settings.microphone = self.mic.value()
        self.settings_changed.emit()
        self.mic_changed.emit(self.mic.value())

    def _silence(self, on: bool) -> None:
        self.settings.silence_skip = bool(on)
        self.settings_changed.emit()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._play_orb_movies(False)
        self._meter.stop()
        self.mic_check.emit(False)
        super().closeEvent(event)

    def _name_changed(self, _text: str = "") -> None:
        self.settings.first_name = self.first_name.text().strip()[:40]
        self.settings.last_name = self.last_name.text().strip()[:40]
        self.settings_changed.emit()
        if self._first_name_ok():
            self.name_note.show_text("", "info")
        self._update_nav()

    def _first_name_ok(self) -> bool:
        return bool(self.first_name.text().strip())

    def set_mic_error(self, text: str) -> None:
        self.mic_note.setText(text or MIC_NOTE)

    def _shortcut_block(self, action: str, label: str = "", *, boxed_change: bool = True) -> QWidget:
        """[label] [Ctrl + Win chip] [Change shortcut] in one row (UI2). .caps/.button as before."""
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5 if boxed_change else 10)
        if label:
            lay.addWidget(w.label(label, 13, t.P.ink, "regular", False))
        caps = w.KeyCaps(self.settings.hotkeys[action])
        if boxed_change:
            button = w.ghost("Change shortcut", 24)
            button.setProperty("ky_small", True)
            button.setFont(t.sans(11, "medium"))
            t.restyle_widget(button)
            button.setFixedWidth(button.fontMetrics().horizontalAdvance("Change shortcut") + 14)
            caps.chip.setProperty("ky_tight", True)
            t.restyle_widget(caps.chip)
        else:
            caps.chip.setFixedHeight(28)
            caps.chip.setProperty("ky_big", True)
            caps.chip.setFont(t.sans(13, "semibold"))
            t.restyle_widget(caps.chip)
            button = w.link("Change shortcut", 13)
            button.setFont(t.sans(13, "medium"))
        button.clicked.connect(lambda _=False, a=action: self.capture_hotkey.emit(a))
        lay.addWidget(caps, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addStretch(1)
        row.caps = caps  # type: ignore[attr-defined]
        row.button = button  # type: ignore[attr-defined]
        if not hasattr(self, "_cap_rows"):
            self._cap_rows = {}
        # Keep every row per action, so a shortcut change refreshes all of them.
        self._cap_rows.setdefault(action, []).append(row)
        return row

    def _feature_card(self, action: str, icon: str, name: str, how: str, desc: str,
                      examples: tuple[str, ...] = ()) -> QWidget:
        """One of the three highlighted cards on the Dictation step (all highlighted, side by side)."""
        card = w.Card(padding=10, spacing=0)
        card.body.setContentsMargins(9, 10, 9, 10)
        w.set_highlight(card, True)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        head = QHBoxLayout()
        head.setSpacing(8)
        badge = w.Badge(icon, 32, 17)
        head.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(1)
        title = QLabel(name)
        title.setFont(t.heading(15, "bold"))
        w.apply_label_role(title, "ink")
        names.addWidget(title)
        hl = w.label(how, 11, t.P.muted)
        names.addWidget(hl)
        head.addLayout(names, 1)
        card.body.addLayout(head)
        card.body.addSpacing(8)
        card.body.addWidget(self._shortcut_block(action))
        card.body.addSpacing(8)
        d = w.label(desc, 12, t.P.ink)
        card.body.addWidget(d)
        if examples:
            card.body.addSpacing(6)
            card.body.addWidget(w.label("Try saying:", 12, t.P.ink, "semibold"))
            card.body.addSpacing(4)
        for line in examples:
            bullet = QHBoxLayout()
            bullet.setSpacing(6)
            dot = w.label("•", 12, "link", "bold", False)
            bullet.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
            bullet.addWidget(w.label(line, 12, t.P.ink), 1)
            card.body.addLayout(bullet)
            card.body.addSpacing(3)
        card.body.addStretch(1)
        card.feature = action  # type: ignore[attr-defined]
        return card

    @staticmethod
    def _more_options(label: str = "More options") -> tuple[QWidget, QWidget, QVBoxLayout]:
        """A plain "More options" text button and the hidden box it opens (collapsed by default)."""
        box = QWidget()
        box.setObjectName("setupMoreOptions")
        body = QVBoxLayout(box)
        body.setContentsMargins(0, 4, 0, 0)
        body.setSpacing(8)
        box.hide()
        button = w.text_button(f"{label} ▾", 13)

        def flip() -> None:
            box.setVisible(box.isHidden())
            button.setText(f"{label} {'▴' if box.isVisible() else '▾'}")

        button.clicked.connect(flip)
        return box, button, body

    def _dictation(self, devices: list[str]) -> QWidget:
        page, lay = self._page(
            "Step 3",
            "Dictate, edit and write by voice",
            "Three ways to use your voice. Try them in the box below, or just press Next.",
        )
        lay.setSpacing(10)
        # UI2 (Rohith): three shortcut cards side by side, all highlighted.
        cards = QHBoxLayout()
        cards.setSpacing(9)
        self.feature_cards = [
            # Final build (Rohith): each card explains how it works instead of "Try saying" lines.
            self._feature_card("dictate", "mic", "Dictate", "Hold, speak, let go", FEATURE_HOW["dictate"]),
            self._feature_card("edit", "sparkles", "Voice Edit", "Hold and say the change", FEATURE_HOW["edit"]),
            self._feature_card("smart", "doc", "Smart Dictate", "Hold and say what you want to write",
                               FEATURE_HOW["smart"]),
        ]
        widest = max(card.minimumSizeHint().width() for card in self.feature_cards)
        for card in self.feature_cards:
            card.setMinimumWidth(widest)  # equal widths, side by side
            cards.addWidget(card, 1)
        lay.addLayout(cards)
        # Rohith (v5): the Sarvam clean-up choice as a tick box, on by default for new users.
        # Same setting as Settings → Dictation → Sarvam clean-up.
        self.cleanup_box = w.TickCheck("Use Sarvam clean-up (fixes grammar, fillers and punctuation)")
        self.cleanup_box.setChecked(bool(getattr(self.settings, "sarvam_cleanup", False)))
        self.cleanup_box.toggled.connect(self._cleanup)
        lay.addWidget(self.cleanup_box)

        # One shared try-it box for all three (Rohith, v5).
        from kyenote.samples import EDIT_SAMPLES
        trybox = QVBoxLayout()
        trybox.setSpacing(5)
        tryhead = QHBoxLayout()
        tryhead.setSpacing(4)
        tlabel = QLabel(f"Try it here <span style='color:{t.P.faint}; font-weight:400'>(optional)</span>")
        tlabel.setTextFormat(Qt.TextFormat.RichText)
        tlabel.setFont(t.sans(13, "semibold"))
        self.try_label = tlabel
        tryhead.addWidget(tlabel)
        tryhead.addStretch(1)
        self.try_box = QPlainTextEdit()
        self.try_box.setObjectName("setupTryBox")
        self.try_box.setPlaceholderText(
            "Click here, hold a shortcut and talk. Say “Let's meet tomorrow at 4 pm”, "
            "then hold Voice Edit: “make it more formal”.")
        self.try_box.setFixedHeight(TRY_BOX_HEIGHT)  # final build (Rohith): 2x the old 62 px
        # Older names for the same box (smoke scripts and tests use them).
        self.dictate_box = self.edit_box = self.smart_box = self.try_box
        self.edit_swap = w.sample_swapper(self.try_box, EDIT_SAMPLES, "Put in a sample sentence")
        self.edit_swap.setFont(t.sans(12, "medium"))
        tryhead.addWidget(self.edit_swap)
        trybox.addLayout(tryhead)
        trybox.addWidget(self.try_box)
        hold_dictate = w.HoldButton("Hold to dictate")
        hold_dictate.held.connect(self._hold_dictate)
        hold_edit = w.HoldButton("Hold to edit")
        hold_edit.held.connect(self._hold_edit)
        hold_smart = w.HoldButton("Hold to Smart Dictate")
        hold_smart.held.connect(self._hold_smart)
        self.try_holds = {"dictate": hold_dictate, "edit": hold_edit, "smart": hold_smart}
        trybox.addSpacing(3)
        trybox.addLayout(w.hold_row(hold_smart, self.try_box, before=(hold_dictate, hold_edit)))
        trybox.addSpacing(1)
        trybox.addWidget(w.label("Voice Edit changes the selected text, or what you just dictated. "
                                 "Saying “undo” right after works too.", 11, "faint"))
        lay.addLayout(trybox)

        # Final build (Rohith): the script choice sits on the page, not inside "More options".
        # One compact row (label, three choices, then the More options link) keeps the step on one screen.
        script_notes = {
            "translit": "Indian languages in English letters, like “kal milte hain”.",
            "codemix": "Indian words in native script, English words in English letters.",
            "transcribe": "Everything in the language’s own script.",
        }
        self.script_heading = w.label("Write Indian languages in:", 13, t.P.ink, "semibold", False)
        self.script_heading.setToolTip("How should Indian languages be written?")
        self.script_checks = w.ExclusiveChecks([(code, title, "") for code, title, _note in SCRIPT_MODES],
                                               self.settings.script_mode, horizontal=True)
        self.script_checks.layout().setSpacing(16)
        for code, box in self.script_checks._boxes.items():
            box.setToolTip(script_notes.get(code, ""))
        self.script_checks.changed.connect(self._script)

        # Less-used choices: still here, folded away so the page stays short.
        more, more_btn, body = self._more_options()
        self.dictation_more = more
        self.dictation_more_button = more_btn
        row = QHBoxLayout()
        row.setSpacing(14)
        more_btn.setFont(t.sans(12, "medium"))
        more_btn.setFixedHeight(18)
        row.addWidget(self.script_heading)
        row.addWidget(self.script_checks)
        row.addStretch(1)
        row.addWidget(more_btn)
        lay.addLayout(row)
        self.silence_box = w.TickCheck("Skip silence (recommended)")
        self.silence_box.setChecked(self.settings.silence_skip)
        self.silence_box.toggled.connect(self._silence)
        body.addWidget(self.silence_box)
        silence_note = w.muted("Skips takes with no speech, and trims silence at the start and end. "
                               "Sarvam bills silence too, so this saves credit.", 12)
        silence_note.setWordWrap(True)
        silence_note.setContentsMargins(30, 0, 0, 0)
        body.addWidget(silence_note)
        lang_row = QHBoxLayout()
        lang_row.addWidget(w.label("Language", 13, t.P.muted, "medium", False))
        self.language = w.Combo(DICTATE_LANGUAGES, self.settings.language)
        self.language.currentIndexChanged.connect(self._language)
        lang_row.addWidget(self.language, 1)
        body.addLayout(lang_row)
        body.addWidget(self._script_examples())
        body.addWidget(w.label("Offline backup (a local speech model)", 13, t.P.ink, "semibold"))
        body.addWidget(w.muted(
            "Used only if the internet drops. Tiny and Base are English only; large-v3-turbo understands "
            "Hindi, Tamil, Telugu and more. All are less accurate than Sarvam. You can download one later in Settings.", 12))
        self.ob_stt = w.ExclusiveChecks(
            [
                ("", "None — I'll stay with Sarvam for now", "You can download a model later in Settings."),
                ("tiny", "Faster-Whisper Tiny", "About 75 MB. Faster, slightly less accurate. English only."),
                ("base", "Faster-Whisper Base", "About 145 MB. A bit slower, usually clearer. English only."),
                ("large-v3-turbo", "Whisper large-v3-turbo",
                 "About 1.6 GB. Multilingual (Hindi, Tamil, Telugu and more), but slower and less accurate than Sarvam."),
            ],
            self.settings.offline_stt_model or "",
            bold_title=True,
        )
        self.ob_stt.changed.connect(self._ob_stt)
        body.addWidget(self.ob_stt)
        lay.addWidget(more)
        lay.addStretch(1)
        return page

    def _script_examples(self) -> QWidget:
        card = w.Card(padding=10, spacing=4)
        card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        card.body.addWidget(w.label("Examples", 13, t.P.ink, "semibold"))
        card.body.addWidget(w.muted("A short greeting in six languages, in native script and in English letters."))
        grid = QGridLayout()
        grid.setContentsMargins(0, 2, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(3)
        # Beta: a real table with headings.
        self.example_headers = []
        for col, head in enumerate(("Language", "Native script", "English letters")):
            lab = w.label(head, 12, t.P.ink, "semibold", False)
            self.example_headers.append(lab)
            grid.addWidget(lab, 0, col)
        rule = QFrame()
        rule.setObjectName("sep")
        rule.setFixedHeight(1)
        grid.addWidget(rule, 1, 0, 1, 3)
        script_fonts = {
            "Hindi": ["Nirmala UI", "Segoe UI", "Noto Sans Devanagari", "Noto Serif Devanagari"],
            "Telugu": ["Nirmala UI", "Segoe UI", "Noto Sans Telugu", "Hind Guntur"],
            "Tamil": ["Nirmala UI", "Segoe UI", "Noto Sans Tamil", "Hind Madurai"],
            "Kannada": ["Nirmala UI", "Segoe UI", "Noto Sans Kannada"],
            "Malayalam": ["Nirmala UI", "Segoe UI", "Noto Sans Malayalam", "Manjari"],
            "Bengali": ["Nirmala UI", "Segoe UI", "Noto Sans Bengali", "Mina"],
        }
        from PySide6.QtGui import QFont
        for i, (lang, native, roman) in enumerate(SCRIPT_EXAMPLES):
            lang_l = w.label(lang, 12, t.P.muted, "medium", False)
            native_l = w.label(native, 14, t.P.ink, "medium", False)
            families = script_fonts.get(lang, ["Nirmala UI", "Segoe UI", "Noto Sans"])
            font = QFont(native_l.font())
            font.setFamilies(families)
            font.setPixelSize(14)
            native_l.setFont(font)
            roman_l = w.muted(roman, 12)
            grid.addWidget(lang_l, i + 2, 0)
            grid.addWidget(native_l, i + 2, 1)
            grid.addWidget(roman_l, i + 2, 2)
        grid.setColumnStretch(2, 1)
        card.body.addLayout(grid)
        return card

    def _cleanup(self, on: bool) -> None:
        self.settings.sarvam_cleanup = bool(on)
        self.settings_changed.emit()

    def _mouse_orb(self) -> QWidget:
        page, lay = self._page(
            "Step 5",
            "Meet the Mouse Orb",
            "A small orb that floats over every app, for when your hands are on the mouse. "
            "Hover it for Dictate, Voice Edit, Smart Dictate and Read Aloud. Drag the orb anywhere.",
        )
        # Final build (Rohith): "Mouse Orb" is the title, and the switch itself reads On / Off.
        self.orb_title = w.label("Mouse Orb", 14, t.P.ink, "semibold", False)
        self.orb_box = w.Toggle()
        self.orb_box.setChecked(bool(getattr(self.settings, "show_bar", True)))
        self.orb_box.setText(ORB_SWITCH_TEXT[self.orb_box.isChecked()])
        self.orb_box.setAccessibleName("Mouse Orb")
        self.orb_box.toggled.connect(lambda on: self.orb_box.setText(ORB_SWITCH_TEXT[bool(on)]))
        self.orb_box.toggled.connect(self._orb_toggled)
        top = QVBoxLayout()
        top.setSpacing(6)
        orow = QHBoxLayout()
        orow.setSpacing(14)
        orow.addWidget(self.orb_title)
        orow.addWidget(self.orb_box)
        orow.addStretch(1)
        top.addLayout(orow)
        top.addWidget(w.muted("On: the orb floats over your apps. Off: it's hidden. "
                              "Change it any time on Home, in Settings or from the tray.", 12))
        lay.addLayout(top)
        from kyenote.resources import resource_path
        from PySide6.QtGui import QPixmap
        self.orb_images = []
        self.orb_movies = []  # QMovie per animated picture; played only while this step is open
        # UI2: the three pictures sit side by side at equal heights (full frame, no crop).
        grid = QHBoxLayout()
        grid.setSpacing(10)
        self.orb_cards = []
        for name, caption in MOUSE_ORB_IMAGES:
            path = resource_path(*name.split("/"))
            pic = self._orb_movie_label(path.with_suffix(".gif"))
            if pic is None:
                if not path.is_file():
                    continue
                pix = QPixmap(str(path))
                if pix.isNull():
                    continue
                pic = w.OrbPicture(pix.width() / max(1, pix.height()))
                pic.setPixmap(pix)
            card = w.Card(padding=8, spacing=8)
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
            pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
            card.body.addWidget(pic)
            card.body.addWidget(w.label(caption, 12, t.P.ink))
            grid.addWidget(card, 1, Qt.AlignmentFlag.AlignTop)
            self.orb_images.append(pic)
            self.orb_cards.append(card)
        lay.addSpacing(2)
        lay.addLayout(grid)
        lay.addStretch(1)
        return page

    def _orb_movie_label(self, gif) -> QLabel | None:
        """A picture playing `gif` (full frame, scaled to its card, looping), or None to use the PNG."""
        if not gif.is_file():
            return None
        from PySide6.QtGui import QMovie
        movie = QMovie(str(gif), parent=self)
        if not movie.isValid() or not movie.jumpToFrame(0):
            movie.deleteLater()
            return None
        size = movie.currentImage().size()
        if size.width() <= 0 or size.height() <= 0:
            movie.deleteLater()
            return None
        movie.finished.connect(movie.start)  # loop even if the GIF says play once
        pic = w.OrbPicture(size.width() / size.height())
        pic.setMovie(movie)
        self.orb_movies.append(movie)
        return pic

    def _play_orb_movies(self, on: bool) -> None:
        for movie in getattr(self, "orb_movies", []):
            if on:
                movie.start()
            else:
                movie.stop()

    def _orb_toggled(self, on: bool) -> None:
        self.settings.show_bar = bool(on)
        self.settings_changed.emit()

    def _hold_dictate(self, down: bool) -> None:
        if down:
            self.try_box.setFocus()
        self.hold_dictate.emit(down)

    def _script(self, code: str) -> None:
        self.settings.script_mode = code
        self.settings_changed.emit()

    def _language(self) -> None:
        self.settings.language = self.language.value()
        self.settings_changed.emit()

    def _select_sample(self) -> None:
        self.try_box.setFocus()
        self.try_box.selectAll()

    def _hold_edit(self, down: bool) -> None:
        if down:
            self.try_box.setFocus()
            if not self.try_box.textCursor().hasSelection():
                self.try_box.selectAll()
        self.hold_edit.emit(down)

    def _hold_smart(self, down: bool) -> None:
        if down:
            self.try_box.setFocus()
        self.hold_smart.emit(down)

    def _read(self) -> QWidget:
        page, lay = self._page(
            "Step 4",
            "Read aloud",
            "Hear selected text or any area of the screen, or a summary of it. Trying it is optional.",
        )
        from kyenote.settings import HOTKEY_LABELS
        from kyenote.hotkey import describe

        intro = QVBoxLayout()
        intro.setSpacing(8)
        intro.addWidget(self._shortcut_block("chooser", HOTKEY_LABELS["chooser"], boxed_change=False))
        intro.addWidget(w.muted("The chooser has four options: 1 Read selected text, 2 Read a screen area, "
                                "3 Summarize and read selected text, 4 Summarize and read a screen area.", 12))
        lay.addLayout(intro)

        # Practice area (UI2: its own highlighted "Try it here" section): the four chooser options as buttons.
        tryc = w.Card(padding=12, spacing=0)
        tryc.body.setContentsMargins(14, 12, 14, 12)
        w.set_highlight(tryc, True)
        self.read_try_card = tryc
        top = QHBoxLayout()
        th = QLabel("Try it here")
        th.setFont(t.sans(15, "bold"))
        w.apply_label_role(th, "ink")
        top.addWidget(th)
        top.addStretch(1)
        tryc.body.addLayout(top)
        tryc.body.addSpacing(6)
        self.read_practice_hint = w.label(
            f"Select some text below and press {describe(self.settings.hotkeys.get('chooser', []))}, then pick an "
            "option. For a screen area, drag a box around the paragraph. The buttons do the same.", 12, t.P.ink)
        self.read_practice_hint.setWordWrap(True)
        tryc.body.addWidget(self.read_practice_hint)
        tryc.body.addSpacing(8)
        from kyenote.samples import PRACTICE_READ_SAMPLES, SETUP_READ_SAMPLES
        self.read_practice = QPlainTextEdit(READ_PRACTICE)
        self.read_practice.setMinimumHeight(96)
        self.read_practice.setMaximumHeight(110)
        self.read_practice_swap = w.sample_swapper(self.read_practice, PRACTICE_READ_SAMPLES)
        self.read_practice_swap.setFont(t.sans(12, "medium"))
        top.addWidget(self.read_practice_swap)
        tryc.body.addWidget(self.read_practice)
        tryc.body.addSpacing(8)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        self.read_option_buttons = {}
        for i, (value, text, slot) in enumerate((
            ("selection", "1 Read selected text", self._practice_selection),
            ("area", "2 Read a screen area", self.try_area.emit),
            ("summary_selection", "3 Summarize and read\nselected text", self._practice_summary),
            ("summary_area", "4 Summarize and read a\nscreen area", self.try_area_summary.emit),
        )):
            b = w.secondary(text)
            b.setFixedHeight(40)
            b.setFont(t.sans(11, "semibold"))
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.setMinimumWidth(60)
            b.clicked.connect(lambda _=False, f=slot: f())
            self.read_option_buttons[value] = b
            grid.addWidget(b, 0, i)
        tryc.body.addLayout(grid)
        lay.addWidget(tryc)
        crow = QHBoxLayout()
        crow.setSpacing(18)
        cho = w.text_button("Open the chooser", 12)
        cho.setFont(t.sans(12, "medium"))
        cho.setFixedHeight(18)
        cho.clicked.connect(self.try_chooser.emit)
        crow.addWidget(cho)
        self.practice_note = w.muted("", 12)
        self.practice_note.hide()

        # Voices and offline voices: still here, folded away so the step stays short.
        more, more_btn, body = self._more_options("Voices and more")
        self.read_more = more
        self.read_more_button = more_btn
        more_btn.setFont(t.sans(12, "medium"))
        more_btn.setFixedHeight(18)
        crow.addWidget(more_btn)
        crow.addStretch(1)
        lay.addLayout(crow)
        lay.addWidget(self.practice_note)
        body.addWidget(w.label("Hear it", 14, t.P.ink, "semibold"))
        hear = QHBoxLayout()
        hear.setSpacing(10)
        self.read_box = QLineEdit(READ_SAMPLE)
        self.read_box.setMinimumHeight(t.INPUT_HEIGHT)
        self.read_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.read_box.setCursorPosition(0)
        play = w.primary("Play sample")
        play.setMinimumWidth(130)
        play.clicked.connect(lambda: self.try_read.emit(self.read_box.text().strip() or READ_SAMPLE))
        hear.addWidget(self.read_box, 1)
        hear.addWidget(play, 0, Qt.AlignmentFlag.AlignTop)
        body.addLayout(hear)
        self.read_box_swap = w.sample_swapper(self.read_box, SETUP_READ_SAMPLES)
        body.addLayout(w.swap_row(self.read_box_swap))

        # Stacked combos, no second Play sample — Hear it already covers a trial.
        self.voice_picker = w.VoicePicker(self.settings, show_play=False, cost_warning=True)
        self.voice_picker.changed.connect(self.settings_changed.emit)
        self.voice_picker.changed.connect(self._refresh_piper_try)
        self.voice_picker.sample.connect(self.sample.emit)
        body.addWidget(self.voice_picker)
        # Piper (offline, English): download the picked voice right here and try it.
        self.piper_try = QWidget()
        prow2 = QHBoxLayout(self.piper_try)
        prow2.setContentsMargins(72, 0, 0, 0)
        prow2.setSpacing(8)
        self.piper_download = w.primary("Download this voice")
        self.piper_download.clicked.connect(self._download_piper)
        self.piper_play = w.secondary("Try it")
        self.piper_play.clicked.connect(
            lambda: self.sample.emit("en-IN", "piper", self.voice_picker.voice.value() or "female"))
        prow2.addWidget(self.piper_download)
        prow2.addWidget(self.piper_play)
        prow2.addStretch(1)
        body.addWidget(self.piper_try)
        self._refresh_piper_try()

        body.addWidget(w.label("Optional offline voices", 14, t.P.ink, "semibold"))
        body.addWidget(w.muted(
            "Piper English voices (Ryan, male, and Lessac, female). "
            "Offline voices can read English only. You can pick both, and download them later on the Read Aloud page."
        ))
        wanted = list(getattr(self.settings, "offline_tts_wanted", None) or [])
        if not wanted and getattr(self.settings, "offline_tts_voice", ""):
            wanted = [self.settings.offline_tts_voice]
        self.offline_voices = w.MultiChecks(
            [("male", "Male voice (Piper, en_US-ryan-medium)"),
             ("female", "Female voice (Piper, en_US-lessac-medium)")],
            wanted,
        )
        self.offline_voices.changed.connect(self._offline_voices)
        body.addWidget(self.offline_voices)
        lay.addWidget(more)
        lay.addStretch(1)
        return page

    def _practice_text(self) -> str:
        """The selected practice text, or '' with the usual notice (nothing is read)."""
        text = self.read_practice.textCursor().selectedText().replace("\u2029", "\n").strip()
        if not text:
            self.practice_note.setText("No text selected. Select some text and try again.")
            self.practice_note.show()
            return ""
        self.practice_note.hide()
        return text

    def _practice_selection(self) -> None:
        text = self._practice_text()
        if text:
            self.try_read.emit(text)

    def _practice_summary(self) -> None:
        text = self._practice_text()
        if text:
            self.try_summary.emit(text)

    def _refresh_piper_try(self) -> None:
        if not hasattr(self, "piper_try"):
            return
        piper = self.voice_picker.model.value() == "piper"
        self.piper_try.setVisible(piper)
        if not piper:
            return
        from kyenote import offline
        kind = self.voice_picker.voice.value() or "female"
        ready = offline.tts_installed(kind)
        downloading = getattr(self, "_piper_downloading", "") == kind
        self.piper_download.setVisible(not ready)
        self.piper_download.setEnabled(not downloading)
        self.piper_download.setText("Downloading…" if downloading else "Download (60 MB)")
        self.piper_play.setEnabled(ready)
        self.voice_picker._update_note()
        if not ready:
            self.voice_picker.note.setText(
                f"The {kind} Piper voice isn't on this PC yet. Download it here to try it; "
                "it reads English with no internet.")

    def _download_piper(self) -> None:
        kind = self.voice_picker.voice.value() or "female"
        self._piper_downloading = kind
        self._refresh_piper_try()
        self.download_tts.emit(kind)

    def tts_download_finished(self, kind: str, ok: bool, message: str = "") -> None:
        if getattr(self, "_piper_downloading", "") == kind:
            self._piper_downloading = ""
        self._refresh_piper_try()
        if not ok and message:
            self.voice_picker.note.setText(message)
            self.voice_picker.note.show()

    def _offline_voices(self) -> None:
        wanted = self.offline_voices.values()
        self.settings.offline_tts_wanted = wanted
        self.settings.offline_tts_voice = wanted[0] if len(wanted) == 1 else (wanted[-1] if wanted else "")
        self.settings_changed.emit()

    def go(self, index: int) -> None:
        index = max(0, min(len(STEPS) - 1, index))
        if index > HELLO and not self._first_name_ok():
            index = HELLO
        if index > CONNECT and not self.key_ok:
            index = CONNECT
        self.stack.setCurrentIndex(index)
        page = self.stack.currentWidget()
        if page is not None:
            from PySide6.QtWidgets import QScrollArea
            for area in page.findChildren(QScrollArea):
                area.verticalScrollBar().setValue(0)
        for i, lab in enumerate(self.step_labels):
            colour = t.P.link if i == index else t.P.muted
            bg = t.P.lilac if i == index else "transparent"
            lab.setStyleSheet(f"color: {colour}; background: {bg}; border-radius: 9px; padding: 8px 10px;")
        self._play_orb_movies(index == MOUSE_ORB)
        if index == MIC_STEP:
            self.mic_check.emit(True)
            self._meter.start()
        else:
            self._meter.stop()
            self.mic_check.emit(False)
        self._update_nav()

    def apply_theme_now(self, name: str) -> None:
        """Live theme switch for the setup window (labels, cards, buttons, step list)."""
        from PySide6.QtWidgets import QApplication, QPushButton, QWidget
        from kyenote.ui.widgets import restyle_icon_button, restyle_text_labels

        t.set_theme(name)
        app = QApplication.instance()
        if app is not None:
            t.apply_theme(app, name)
        self.setStyleSheet(f"#onboarding {{ background: {t.P.mist}; }}")
        for frame in self.findChildren(QFrame, "side"):
            frame.setStyleSheet(f"#side {{ background: {t.P.mist}; }}")
        self.logo.setPixmap(t.logo_pixmap(26))
        restyle_text_labels(self)
        if hasattr(self, "try_label"):
            self.try_label.setText(
                f"Try it here <span style='color:{t.P.faint}; font-weight:400'>(optional)</span>")
        for widget in self.findChildren(QWidget):
            if hasattr(widget, "restyle"):
                try:
                    widget.restyle()
                except Exception:
                    pass
            elif isinstance(widget, QPushButton) and widget.property("icon_name"):
                restyle_icon_button(widget)
            elif isinstance(widget, QPushButton) and widget.property("kind"):
                t.restyle_widget(widget)
        self.go(self.stack.currentIndex())

    def _update_nav(self) -> None:
        index = self.stack.currentIndex()
        self.back.setVisible(index > 0)
        self.next.setText("Finish" if index == len(STEPS) - 1 else "Next")
        can_leave_name = self._first_name_ok()
        if index == HELLO:
            self.next.setEnabled(can_leave_name)
        elif index == CONNECT:
            self.next.setEnabled(self.key_ok)
        else:
            self.next.setEnabled(True)
        # Skip is for practice steps only. Hello, the key step and the final step cannot be skipped.
        last = index == len(STEPS) - 1
        self.skip.setVisible(index > CONNECT and not last)
        self.skip.setText("Skip")
        self.skip.setEnabled(self.key_ok and can_leave_name)

    def _next(self) -> None:
        index = self.stack.currentIndex()
        if index == HELLO:
            if not self._first_name_ok():
                self.name_note.show_text("Please enter a first name so Kyenote knows what to call you.", "error")
                return
            self._add_names_to_dictionary()
        if index == CONNECT and not self.key_ok:
            self.key_result.show_text("Test your key first. Kyenote needs a working Sarvam key.", "error")
            return
        if index == len(STEPS) - 1:
            self.settings.onboarding_complete = True
            self.settings_changed.emit()
            self.finished.emit()
            return
        self.go(index + 1)

    def _skip(self) -> None:
        if not self.key_ok:
            return
        index = self.stack.currentIndex()
        if index <= CONNECT:
            return
        if index >= len(STEPS) - 1:
            return
        self.go(index + 1)

    def _ob_stt(self, _value: str = "") -> None:
        self.settings.offline_stt_model = self.ob_stt.value()
        self.settings_changed.emit()

    def refresh_hotkeys(self) -> None:
        rows = getattr(self, "_cap_rows", {})
        for action, action_rows in rows.items():
            keys = self.settings.hotkeys.get(action) or []
            for row in action_rows:
                row.caps.set_keys(keys)

    def hotkey_result(self, action: str, error: str) -> None:
        self.refresh_hotkeys()
