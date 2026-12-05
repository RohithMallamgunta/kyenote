"""The main window: sidebar + workspace, light and dark."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QPoint, QTimer, Qt, Signal, QUrl
from PySide6.QtGui import QDesktopServices, QPainter, QColor, QLinearGradient, QTextCursor
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from kyenote import __version__
from kyenote.charts import chart_unit, friendly_app_name, largest_remainder_percentages, with_other
from kyenote.greeting import greeting_text
from kyenote.ui.dialogs import AppDialog, DELETE_NOTE, EMPTY_ERROR, confirm, confirm_delete, prompt_fields, prompt_text
from kyenote.clock import format_entry_time
from kyenote.dictionary import (
    SOUNDS_LIKE_LIMIT_MESSAGE,
    clean_sounds_like,
    display_label,
    is_protected_entry,
    new_entry,
    protected_name_words,
    remove_entry,
    sounds_like_too_many,
)
from kyenote.history import KIND_LABELS
from kyenote.languages import DICTATE_LANGUAGES, LANGUAGE_NAMES, SCRIPT_MODES, TTS_LANGUAGES, voices_for
from kyenote.sarvam.errors import KEY_URL, TOPUP_URL
from kyenote.readaloud import BUILTIN_PRONUNCIATIONS, is_builtin_pronunciation_word
from kyenote.settings import HOTKEY_LABELS, PACES, PLAYBACK_PACES, THEME_CHOICES
from kyenote.stats import format_minutes, speaking_wpm, streak, time_saved_seconds, word_count
from kyenote.transformers import DEFAULT_TRIGGER_WORD
from kyenote.ui import theme as t
from kyenote.ui import widgets as w
from kyenote.ui.history_tile import HistoryTile

DEVELOPER_URL = "https://blinq.me/rw0Py7OZrcg3fdb6x7Eo?bs=icl&s=s"
REPORT_TEXT = "Report something wrong"  # was "Open feedback form" / "Feedback" (v5)
MEET_TEXT = "Say hi to the developer!"  # UI2 (Rohith); v5 was "Say hi to developer"
DEFAULT_FEEDBACK_MAIL = "mailto:jpr7547@gmail.com?subject=Kyenote%20feedback"

NAV_HEIGHT = 34
NAV_FONT = 14
NAV_ICON = 17

NAV_TOP = (
    ("home", "Home", "house"),
    ("dictation", "Dictation", "mic"),  # v5: Dictate, Voice Edit and Smart Write on one page
    ("read", "Read Aloud", "volume-2"),
    ("history", "History", "bookmark"),
    ("dictionary", "Dictionary", "book-open"),  # v5: Words + Transformers (Snippets, Magic Words)
    ("clipboard", "Clipboard", "clipboard"),
)
NAV_BOTTOM = (
    ("insights", "Insights", "chart-column"),
    ("settings", "Settings", "settings"),
)

SUBLINES = (
    "What's on your mind today?",
    "Hold Ctrl + Win and just talk.",
    "A quiet day is a good day to write.",
    "Your voice, already in the document.",
    "One hold, and the sentence is done.",
    "Still here? There's a thought worth catching.",
)
NIGHT_SUBLINES = (
    "The best lines sometimes arrive after midnight.",
    "When the house is quiet, the words come easier.",
    "One more thought, then a proper rest.",
)


# greeting_text lives in kyenote.greeting


STYLE_OPTIONS = (
    ("clean", "Clean", "Removes fillers, repeats and false starts; keeps only your correction."),
    ("light", "Light", "Keeps every word; adds punctuation, casing and digits."),
)



from kyenote.ui.insight_charts import BarChart, Heatmap, Legend, RangeToggle, day_labels  # noqa: E402


class MainWindow(QWidget):
    changed = Signal()
    test_key = Signal(str)
    remove_key = Signal()
    capture_hotkey = Signal(str)
    reset_hotkeys = Signal()
    insert_text = Signal(str)
    hold_dictate = Signal(bool)
    hold_edit = Signal(bool)
    hold_smart = Signal(bool)  # v5: the Dictation page's shared box has a Smart Write hold too
    sample = Signal(str, str, str)
    history_action = Signal(str, str)
    clear_history = Signal()
    clip_action = Signal(str, str)
    mic_check = Signal(bool)
    open_path = Signal(str)
    pause_toggled = Signal(bool)
    start_with_windows = Signal(bool)
    read_text = Signal(str, bool)
    hear_pronunciation = Signal(str, str)  # word, sounds-like
    theme_changed = Signal(str)
    recordings_changed = Signal(str)
    cleanup_requested = Signal(list)
    feedback_requested = Signal(str, str, bool)  # category, area, include version/OS info
    rating_requested = Signal(float, str)  # Rate Kyenote: rating 0-5 (0.5 steps), optional comment
    meet_requested = Signal()  # Say hi to developer (browser page, or email)
    download_stt = Signal(str)
    delete_stt = Signal(str)
    download_tts = Signal(str)
    delete_tts = Signal(str)
    test_transformer = Signal(str)
    uninstall_requested = Signal(bool)  # True = also delete downloaded models
    cancel_download = Signal(str)  # "stt:tiny", "tts:male"
    switch_stt = Signal(str, str)  # new model, old model to delete once the new one is ready
    shortcuts_toggled = Signal(bool)  # Home: keyboard shortcuts on/off
    incognito_toggled = Signal(bool)  # Home: Incognito Mode on/off
    open_uninstaller = Signal()
    smart_write_toggled = Signal(bool)
    bar_toggled = Signal(bool)

    def __init__(self, settings, devices: list[str], level_source) -> None:
        super().__init__()
        self.settings = settings
        self.level_source = level_source
        self.devices = devices
        # First run stays 'Welcome, …' for this whole session (refresh_stats runs after every dictation).
        self._first_run_session = not bool(getattr(settings, "welcome_seen", False))
        self.setWindowTitle("Kyenote")
        self.setWindowIcon(t.app_icon())
        t.refresh_icon_after_show(self)  # final build: taskbar icon from the first launch
        self.resize(1180, 760)
        self.setMinimumSize(1000, 660)
        self.setObjectName("main")
        self.history_entries: list = []
        self.clip_entries: list = []
        self._playing_id = ""
        self._playing_paused = False
        self._offline = False
        self._offline_has_model = False
        self._disk_low = False

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 12, 12, 12)
        root.setSpacing(0)
        self.sidebar = self._build_sidebar()
        root.addWidget(self.sidebar)

        self.stack = QStackedWidget()
        work = QFrame()
        work.setObjectName("work")
        wl = QVBoxLayout(work)
        wl.setContentsMargins(4, 4, 4, 4)
        wl.addWidget(self.stack)
        root.addWidget(work, 1)

        self.pages: dict[str, QWidget] = {}
        builders = {
            "home": self._home, "dictation": self._dictation,
            "read": self._read, "history": self._history, "dictionary": self._dictionary,
            "clipboard": self._clipboard,
            "insights": self._insights, "settings": self._settings,
        }
        for key, fn in builders.items():
            page = fn()
            self.pages[key] = page
            self.stack.addWidget(page)
        self.apply_chrome()
        self.show_section("home")
        self.refresh_stats()

    # ---------------------------------------------------------------- chrome
    def _build_sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(224)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(12, 4, 12, 2)
        sl.setSpacing(2)
        self.logo = QLabel()
        self.logo.setContentsMargins(8, 0, 0, 0)
        sl.addWidget(self.logo)
        sl.addSpacing(20)
        self.nav_buttons: dict[str, QPushButton] = {}
        for key, text, glyph in NAV_TOP:
            sl.addWidget(self._nav_btn(key, text, glyph))
        sl.addStretch(1)
        for key, text, glyph in NAV_BOTTOM:
            sl.addWidget(self._nav_btn(key, text, glyph))
        sep = QFrame()
        sep.setObjectName("sep")
        sep.setFixedHeight(1)
        sep.setFrameShape(QFrame.Shape.NoFrame)
        self.sidebar_sep = sep
        sl.addSpacing(7)
        sep_row = QHBoxLayout()
        sep_row.setContentsMargins(4, 0, 4, 0)
        sep_row.addWidget(sep)
        sl.addLayout(sep_row)
        sl.addSpacing(7)
        self.profile_btn = QPushButton()
        self.profile_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.profile_btn.setFixedHeight(NAV_HEIGHT)
        self.profile_btn.clicked.connect(self._edit_name)
        sl.addWidget(self.profile_btn)
        foot_box = QWidget()  # its own widget, so the links share one parent layout
        foot_box.setObjectName("sideFoot")
        foot = QVBoxLayout(foot_box)
        foot.setContentsMargins(6, 4, 6, 0)
        foot.setSpacing(1)
        self.credit = QLabel()
        self.credit.setWordWrap(True)
        foot.addWidget(self.credit)
        # v5 order (Rohith): Report something wrong, Rate Kyenote, a small gap, then
        # Say hi to the developer in slightly bigger text.
        # Report something wrong = the feedback form (same form as Settings), one click away.
        fb = QPushButton(REPORT_TEXT)
        fb.setCursor(Qt.CursorShape.PointingHandCursor)
        fb.setFlat(True)
        fb.clicked.connect(self._sidebar_feedback)
        self.side_feedback_btn = fb
        foot.addWidget(fb, 0, Qt.AlignmentFlag.AlignLeft)
        rate = QPushButton("Rate Kyenote")
        rate.setCursor(Qt.CursorShape.PointingHandCursor)
        rate.setFlat(True)
        rate.clicked.connect(self._rate_kyenote)
        self.side_rate_btn = rate
        foot.addWidget(rate, 0, Qt.AlignmentFlag.AlignLeft)
        foot.addSpacing(6)
        meet = QPushButton(MEET_TEXT)
        meet.setCursor(Qt.CursorShape.PointingHandCursor)
        meet.setFlat(True)
        meet.clicked.connect(self._meet_developer)
        self.meet_btn = meet
        foot.addWidget(meet, 0, Qt.AlignmentFlag.AlignLeft)
        self.side_status = w.muted("", 11)
        foot.addWidget(self.side_status)
        sl.addWidget(foot_box)
        return side

    def _nav_btn(self, key: str, text: str, icon_name: str) -> QPushButton:
        from PySide6.QtCore import QSize
        from kyenote.ui import icons

        b = QPushButton(f"  {text}")
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFixedHeight(NAV_HEIGHT)
        b.setFont(t.sans(NAV_FONT, "medium"))
        b.setCheckable(False)
        b.setIconSize(QSize(NAV_ICON, NAV_ICON))
        b.setIcon(icons.qicon(icon_name, NAV_ICON, t.P.muted))
        b.setProperty("icon_name", icon_name)
        b.clicked.connect(lambda _=False, k=key: self.show_section(k))
        self.nav_buttons[key] = b
        return b

    def apply_chrome(self) -> None:
        p = t.P
        self.setStyleSheet(f"#main {{ background: {p.page_bg}; }}")
        self.logo.setPixmap(t.logo_pixmap(26))
        if hasattr(self, "sidebar_sep"):
            self.sidebar_sep.setStyleSheet(f"background: {p.line}; border: none;")
        self._refresh_profile()
        self.credit.setFont(t.sans(10))
        self.credit.setStyleSheet(f"color: {p.faint}; padding: 0; line-height: 1.75;")
        self._set_credit_text()
        sheet = (
            f"QPushButton {{ color: {p.link}; border: none; text-align: left; padding: 1px 0; "
            f"background: transparent; min-height: 0; }}"
            f"QPushButton:hover {{ text-decoration: underline; }}"
        )
        for link_btn in (self.meet_btn, getattr(self, "side_feedback_btn", None), getattr(self, "side_rate_btn", None)):
            if link_btn is None:
                continue
            link_btn.setFont(t.sans(12 if link_btn is self.meet_btn else 10, "medium"))
            link_btn.setStyleSheet(sheet)
        self._style_nav(getattr(self, "_current", "home"))

    def _set_credit_text(self) -> None:
        # UI2: two short lines, "Kyenote beta 1.0.0" over "Powered by Sarvam AI".
        self.credit.setWordWrap(False)
        self.credit.setText(f"Kyenote beta {__version__}\nPowered by Sarvam AI")

    def _refresh_profile(self) -> None:
        from PySide6.QtCore import QSize
        from kyenote.ui import icons

        name = (self.settings.first_name or "").strip() or "Your name"
        self.profile_btn.setText(f"  {name}")
        self.profile_btn.setFont(t.sans(NAV_FONT, "medium"))
        self.profile_btn.setIconSize(QSize(NAV_ICON, NAV_ICON))
        self.profile_btn.setIcon(icons.qicon("circle-user", NAV_ICON, t.P.muted))
        self.profile_btn.setStyleSheet(
            f"QPushButton {{ color: {t.P.nav_text}; border: none; text-align: left; padding: 0 11px; "
            f"background: transparent; border-radius: 9px; }}"
            f"QPushButton:hover {{ background: {t.P.card}; }}"
        )

    def _edit_name(self) -> None:
        result = prompt_fields(
            self,
            "Your name",
            [
                ("first", "First name", self.settings.first_name or "", "Required — used in the greeting"),
                ("last", "Last name (optional)", getattr(self.settings, "last_name", "") or "", ""),
            ],
            ok_label="Save",
        )
        if not result:
            return
        if not result["first"]:
            return
        old = [self.settings.first_name or "", getattr(self.settings, "last_name", "") or ""]
        self._set("first_name", result["first"][:40])
        self._set("last_name", result["last"][:40])
        try:
            # Keep the Dictionary's name words in step with the new name.
            from kyenote.dictionary import add_name_words
            entries, _added = add_name_words(list(self.settings.dictionary or []),
                                             [self.settings.first_name, self.settings.last_name], old)
            if entries != list(self.settings.dictionary or []):
                self._set("dictionary", entries)
                if hasattr(self, "_rebuild_dictionary"):
                    self._rebuild_dictionary()
        except Exception:
            pass
        self._refresh_profile()
        self.refresh_stats()

    def _style_nav(self, current: str) -> None:
        from PySide6.QtCore import QSize
        from kyenote.ui import icons

        p = t.P
        for key, btn in self.nav_buttons.items():
            active = key == current
            color = p.link if active else p.muted
            name = btn.property("icon_name") or ""
            if name:
                btn.setIcon(icons.qicon(name, NAV_ICON, color))
                btn.setIconSize(QSize(NAV_ICON, NAV_ICON))
            if active:
                btn.setStyleSheet(
                    f"QPushButton {{ background: {p.lilac}; color: {p.link}; border: none; border-radius: 9px; text-align: left; padding: 0 11px; }}"
                )
                btn.setFont(t.sans(NAV_FONT, "semibold"))
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ background: transparent; color: {p.nav_text}; border: none; border-radius: 9px; text-align: left; padding: 0 11px; }}"
                    f"QPushButton:hover {{ background: {p.card}; }}"
                )
                btn.setFont(t.sans(NAV_FONT, "medium"))

    def show_section(self, key: str) -> None:
        # v5: Transformers (Snippets and Magic Words) live on the Dictionary page.
        transformers = key in ("snippets", "transformers", "magic_words")
        magic = key == "magic_words"
        if transformers:
            key = "dictionary"
        modes = key in ("edit", "voice_edit", "smart", "smart_write")
        if modes:
            key = "dictation"  # v5: Voice Edit and Smart Write live on the Dictation page
        if key not in self.pages:
            key = "home"
        if key != "settings" and hasattr(self, "stop_mic_test"):
            self.stop_mic_test()
        self._current = key
        self.stack.setCurrentWidget(self.pages[key])
        self._style_nav(key)
        if key in ("home", "history", "insights"):
            self.refresh_stats()
        if key == "home":
            self._refresh_home_cost_notice()
        if modes and "dictation" in getattr(self, "page_tabs", {}):
            self.show_tab("dictation", 0)
        if key == "dictionary":
            target = None
            if transformers:
                target = self.magic_heading if magic else self.snippets_heading
            self._scroll_dictionary_to(target)

    def _scroll_dictionary_to(self, widget) -> None:
        """Dictionary page: the Words tab, or the Snippets / Magic Words tab (UI2 tabs replace scrolling)."""
        if "dictionary" not in getattr(self, "page_tabs", {}):
            return
        index = 0
        if widget is not None:
            index = 2 if widget is getattr(self, "magic_heading", None) else 1
        self.show_tab("dictionary", index)

    def apply_theme_now(self, name: str) -> None:
        from PySide6.QtWidgets import QApplication, QPushButton, QWidget
        from kyenote.ui.widgets import restyle_icon_button

        t.set_theme(name)
        app = QApplication.instance()
        if app is not None:
            t.apply_theme(app, name)
        self.apply_chrome()
        if hasattr(self, "theme_box"):
            # The combo shows the stored preference (light / dark / system),
            # not the resolved palette name passed in as `name`.
            self.theme_box.blockSignals(True)
            self.theme_box.set_value(self.settings.theme)
            self.theme_box.blockSignals(False)
        from kyenote.ui.widgets import restyle_text_labels
        restyle_text_labels(self)
        from PySide6.QtWidgets import QScrollArea
        for area in self.findChildren(QScrollArea):
            # Drop any leftover inline colours from older builds.
            area.setStyleSheet("")
            if area.viewport() is not None:
                area.viewport().setStyleSheet("")
            inner = area.widget()
            if inner is not None and inner.objectName() == "scrollInner":
                inner.setStyleSheet("")
        for widget in [self, *self.findChildren(QWidget)]:
            if hasattr(widget, "restyle"):
                try:
                    widget.restyle()
                except Exception:
                    pass
            elif isinstance(widget, QPushButton) and widget.property("icon_name"):
                restyle_icon_button(widget)
            elif isinstance(widget, QPushButton) and widget.property("kind"):
                t.restyle_widget(widget)
        self._rebuild_history()
        self._rebuild_dictionary()
        if hasattr(self, "act_dict"):
            self._refresh_chart()
        if hasattr(self, "pron_list"):
            self._refresh_pronunciations()
        if hasattr(self, "snip_list"):
            self._rebuild_snippets()
        if hasattr(self, "magic_list"):
            self._rebuild_magic()
        if hasattr(self, "rules_box"):
            self._refresh_rules()
        if hasattr(self, "clip_list"):
            self.set_clips(getattr(self, "clip_entries", []))
        if hasattr(self, "model_rows"):
            self._refresh_model_rows()
        self.refresh_stats()
        self._restyle_tagged()

    def _restyle_tagged(self) -> None:
        from PySide6.QtWidgets import QLabel
        for lab in self.findChildren(QLabel):
            if lab.property("ky_chip"):
                lab.setStyleSheet(
                    f"background: {t.P.paper}; color: {t.P.ink}; border: 1px solid {t.P.line}; "
                    f"border-radius: 16px; padding: 8px 12px;"
                )
            elif lab.property("ky_badge"):
                lab.setStyleSheet(
                    f"background: {t.P.violet}; color: {t.P.paper}; border-radius: 14px;"
                )

    def _page(self, title: str, subtitle: str = "") -> tuple[QWidget, QVBoxLayout]:
        """UI2 page: header (Sora title + lead on the left, an optional widget on the right),
        then the page body. `self._head_right` is the header's right-hand layout."""
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(22, 16, 22, 16)
        lay.setSpacing(12)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(16)
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(4)
        if title:
            left.addWidget(w.title(title, t.TYPE_TITLE))
        if subtitle:
            lead = w.muted(subtitle, 13)
            left.addWidget(lead)
        head.addLayout(left, 1)
        right = QVBoxLayout()
        right.setContentsMargins(0, 2, 0, 0)
        right.setSpacing(5)
        head.addLayout(right, 0)
        self._head_right = right
        if title or subtitle:
            lay.addLayout(head)
        return w.scroll(inner), lay

    def _section(self, lay, title: str, note: str = "") -> None:
        lay.addSpacing(2)
        lay.addWidget(w.h3(title))
        if note:
            lay.addWidget(w.muted(note, 12))

    def _tabbed(self, lay, key: str, labels: list[str], *, in_header: bool = False) -> list[QVBoxLayout]:
        """In-page category tabs (UI2). Each tab is a plain pane in the same page, shown one at a
        time, so every widget stays in the page (and in the tests' and scripts' reach)."""
        tabs = w.SegTabs(labels)
        tabs.setObjectName("segTabs")
        if in_header:
            self._head_right.addWidget(tabs, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        else:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(tabs)
            row.addStretch(1)
            lay.addLayout(row)
        panes, bodies = [], []
        for i in range(len(labels)):
            pane = QWidget()
            pane.setObjectName("tabPane")
            pl = QVBoxLayout(pane)
            pl.setContentsMargins(0, 2, 0, 0)
            pl.setSpacing(12)
            lay.addWidget(pane, 1)
            pane.setVisible(i == 0)
            panes.append(pane)
            bodies.append(pl)
        if not hasattr(self, "page_tabs"):
            self.page_tabs = {}
        self.page_tabs[key] = (tabs, panes)
        tabs.changed.connect(lambda i, k=key: self.show_tab(k, i))
        return bodies

    def show_tab(self, key: str, index: int) -> None:
        """Show one in-page tab (UI2): Dictation, Read Aloud, Dictionary, Insights, Settings."""
        tabs, panes = getattr(self, "page_tabs", {}).get(key, (None, []))
        if tabs is None:
            return
        index = max(0, min(len(panes) - 1, int(index)))
        if tabs.index() != index:
            tabs.set_index(index)
        searching = key == "settings" and bool(getattr(self, "settings_search", None)
                                               and self.settings_search.text().strip())
        if searching:
            self.settings_search.blockSignals(True)
            self.settings_search.clear()
            self.settings_search.blockSignals(False)
            self._filter_settings("")
        for i, pane in enumerate(panes):
            pane.setVisible(i == index)
        area = self.pages.get(key) if hasattr(self, "pages") else None
        if isinstance(area, QScrollArea):
            area.verticalScrollBar().setValue(0)

    def tab_index(self, key: str) -> int:
        tabs, _panes = getattr(self, "page_tabs", {}).get(key, (None, []))
        return tabs.index() if tabs is not None else 0

    def _card(self, title: str = "", icon: str = "", *, padding=(15, 12, 15, 12), spacing: int = 8,
              right: QWidget | None = None, hl: bool = False):
        """A UI2 card: optional [icon badge] Sora title row (with a widget on the right)."""
        card = w.Card(padding=12, spacing=spacing)
        card.body.setContentsMargins(*padding)
        if hl:
            card.setProperty("ky_hl", True)
        if title:
            head = w.card_title(title, icon)
            if right is not None:
                head.row.addWidget(right, 0, Qt.AlignmentFlag.AlignVCenter)
            card.body.addWidget(head)
            card.head = head
        return card

    def _item(self, first: bool = False, margins=(0, 7, 0, 7)) -> tuple[QFrame, QHBoxLayout]:
        """One row under a subheading, with a hairline above it (not above the first)."""
        fr = QFrame()
        fr.setObjectName("item")
        fr.setProperty("ky_first", bool(first))
        row = QHBoxLayout(fr)
        row.setContentsMargins(*margins)
        row.setSpacing(10)
        return fr, row

    def _bar_box_toggled(self, on: bool) -> None:
        self.settings.show_bar = bool(on)
        self.changed.emit()
        self.bar_toggled.emit(bool(on))
        self._sync_home_switches()

    def _set(self, key: str, value) -> None:
        setattr(self.settings, key, value)
        self.changed.emit()

    def _settings_link(self, text: str = "Change in Settings") -> QPushButton:
        btn = w.link(text)
        btn.clicked.connect(lambda: self.show_section("settings"))
        return btn

    def _shortcut_and_change(self, action: str, heading: str = "Shortcut") -> QWidget:
        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        col.addWidget(w.label(heading, 13, t.P.muted, "medium"))
        row = w.shortcut_row(self.settings.hotkeys.get(action, []), "Change in Settings")
        row.button.clicked.connect(lambda: self.show_section("settings"))
        col.addWidget(row)
        if not hasattr(self, "_page_caps"):
            self._page_caps = {}
        self._page_caps[action] = row.caps
        return box


    # ------------------------------------------------------------ Home
    def _home(self) -> QWidget:
        page, lay = self._page("", "")
        lay.setSpacing(8)
        hero = QFrame()
        hero.setObjectName("homeHead")
        hero.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        hrow = QHBoxLayout(hero)
        hrow.setContentsMargins(0, 0, 0, 4)
        hrow.setSpacing(16)
        hl = QVBoxLayout()
        hl.setSpacing(4)
        self.greeting = w.title("Welcome", t.TYPE_DISPLAY)
        self.subline = w.label("", 13, t.P.muted, "regular")
        self.hero_meta = w.label("", 12, "faint", "regular", False)
        hl.addWidget(self.greeting)
        hl.addWidget(self.subline)
        hrow.addLayout(hl, 1)
        hrow.addWidget(self.hero_meta, 0, Qt.AlignmentFlag.AlignTop)
        self.hero_meta.setContentsMargins(0, 8, 0, 0)
        lay.addWidget(hero)

        # UI2: every Home notice sits in one amber box, one row each.
        self.home_notices = w.NoticeBox()
        self.pause_banner = w.Banner()
        self.banner = w.Banner()
        self.offline_banner = w.Banner()
        self.disk_banner = w.Banner()
        self.pause_banner.hide()
        self.offline_banner.hide()
        self.disk_banner.hide()
        # Bulbul costs a lot of credits: a dismissible notice (dismissal is kept for good).
        self.home_cost_notice = w.CostNotice()
        self.home_cost_notice.open_settings.connect(lambda: self.show_section("read"))
        self.home_cost_notice.dismissed.connect(self._dismiss_home_cost_notice)
        for notice in (self.pause_banner, self.banner, self.offline_banner, self.disk_banner,
                       self.home_cost_notice):
            self.home_notices.add(notice)
        lay.addWidget(self.home_notices)
        self._refresh_home_cost_notice()
        self.home_notices.refresh()

        metrics = self._card("Your voice at work", "chart", padding=(15, 9, 15, 10), spacing=8, hl=True)
        metrics.setProperty("ky_tint", "insights")
        metrics.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        more = w.link("View more insights")
        more.clicked.connect(lambda: self.show_section("insights"))
        metrics.head.row.addWidget(more)
        grid = QGridLayout()
        grid.setSpacing(8)
        self.metric_words = w.StatCard("Words dictated", "0", mini=True)
        self.metric_time = w.StatCard("Time saved", "0 min", mini=True)
        self.metric_wpm = w.StatCard("Average speed", "0 wpm", mini=True)
        self.metric_streak = w.StatCard("Streak", "0 days", mini=True)
        for i, card in enumerate((self.metric_words, self.metric_time, self.metric_wpm, self.metric_streak)):
            grid.addWidget(card, 0, i)
        metrics.body.addLayout(grid)
        self.home_metrics = metrics
        lay.addWidget(metrics)

        self.home_new = self._home_whats_new()
        lay.addWidget(self.home_new)

        mid = QHBoxLayout()
        mid.setSpacing(12)
        change = self._settings_link("Change shortcuts in Settings")
        shortcuts = self._card("Shortcuts", "keyboard", spacing=6, right=change)
        self.home_caps: dict[str, w.KeyCaps] = {}
        # Home only shows the three everyday holds; the rest live in Settings.
        for i, action in enumerate(("dictate", "edit", "chooser")):
            fr, row = self._item(first=i == 0, margins=(0, 4, 0, 4))
            row.addWidget(w.label(HOTKEY_LABELS[action], 13, t.P.ink, "medium", False), 1)
            caps = w.KeyCaps(self.settings.hotkeys.get(action, []))
            self.home_caps[action] = caps
            row.addWidget(caps)
            shortcuts.body.addWidget(fr)
        shortcuts.body.addStretch(1)
        self.home_shortcuts = shortcuts
        mid.addWidget(shortcuts, 85)
        mid.addWidget(self._home_switches(), 115)
        lay.addLayout(mid)

        bottom = QHBoxLayout()
        bottom.setSpacing(12)
        view_c = w.link("View all")
        view_c.clicked.connect(lambda: self.show_section("clipboard"))
        clips = self._card("Clipboard", "clipboard", spacing=6, right=view_c)
        self.home_clips = QVBoxLayout()
        self.home_clips.setSpacing(0)
        clips.body.addLayout(self.home_clips)
        clips.body.addStretch(1)
        self.home_clip_card = clips
        bottom.addWidget(clips, 100)
        view_h = w.link("View all")
        view_h.clicked.connect(lambda: self.show_section("history"))
        hist = self._card("History", "bookmark", spacing=6, right=view_h)
        self.home_history = QVBoxLayout()
        self.home_history.setSpacing(0)
        hist.body.addLayout(self.home_history)
        hist.body.addStretch(1)
        self.home_history_card = hist
        bottom.addWidget(hist, 130)
        lay.addLayout(bottom, 1)
        return page

    WHATS_NEW_ID = "beta-1"


    def _home_whats_new(self) -> QWidget:
        """A small 'New in this beta' card, hidden for good once dismissed."""
        card = w.Card(padding=12, spacing=2)
        card.body.setContentsMargins(14, 7, 14, 8)
        card.setProperty("ky_tint", "new")
        card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        row = QHBoxLayout()
        row.setSpacing(12)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(w.label("New in this beta", 13, t.P.ink, "semibold"))
        col.addWidget(w.label(
            "Mouse Orb: drag an option onto the orb for hands-free, or click Read Aloud. "
            "Offline models can be cancelled, resume after a dropped connection, and switch with one click. "
            "Insights now shows your Sarvam usage by feature.",
            12, t.P.ink,
        ))
        row.addLayout(col, 1)
        hide = w.text_button("Got it", 13)
        hide.setFixedHeight(20)
        row.addWidget(hide, 0, Qt.AlignmentFlag.AlignTop)
        card.body.addLayout(row)

        def dismiss() -> None:
            self._set("whats_new_seen", self.WHATS_NEW_ID)
            card.hide()

        hide.clicked.connect(dismiss)
        # Never on a first run (setup just explained everything), and never after "Got it".
        seen = str(getattr(self.settings, "whats_new_seen", "") or "")
        card.setVisible(seen != self.WHATS_NEW_ID and not getattr(self, "_first_run_session", False))
        return card

    def _home_switches(self) -> QWidget:
        """Home: keyboard shortcuts, Mouse Orb and Incognito Mode switches (UI2: three small
        stacked cards beside Shortcuts).

        When shortcuts or the orb are off only the tile's note fades: the switch itself
        always stays fully visible (it used to grey out with the whole tile)."""
        box = QWidget()
        box.setProperty("ky_id", "homeSwitches")
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)

        def tile(title: str, note: str):
            c = w.Card(padding=8, spacing=1)
            c.body.setContentsMargins(12, 7, 12, 7)
            c.setProperty("ky_tint", "toggle")
            toggle = w.Toggle(title)
            toggle.setFont(t.sans(13, "medium"))
            c.body.addWidget(toggle)
            c.note = w.muted(note, 11)
            c.note.setWordWrap(True)
            c.note.setContentsMargins(43, 0, 0, 0)
            c.body.addWidget(c.note)
            col.addWidget(c, 1)
            return c, toggle

        self.home_keys_card, self.home_keys_toggle = tile(
            "Keyboard shortcuts", "Off: no shortcut starts Dictate, Voice Edit, Smart Dictate or Read Aloud.")
        self.home_orb_card, self.home_orb_toggle = tile(
            "Mouse Orb", "Off: the orb is hidden. Shortcuts still work.")
        self.home_incognito_card, self.home_incognito_toggle = tile(
            "Incognito Mode", "On: nothing is saved to History or left on the clipboard.")
        self.home_incognito_toggle.setObjectName("homeIncognitoToggle")
        self.home_incognito_toggle.setToolTip(
            "Dictate, Voice Edit, Smart Dictate and Read Aloud still work, but nothing is kept in History, "
            "as a recording, on Kyenote's Clipboard page or on the clipboard.")
        self.home_keys_toggle.setChecked(not bool(self.settings.paused))
        self.home_orb_toggle.setChecked(bool(getattr(self.settings, "show_bar", True)))
        self.home_keys_toggle.toggled.connect(lambda on: self.shortcuts_toggled.emit(bool(on)))
        self.home_orb_toggle.toggled.connect(self._home_orb_toggled)
        self.home_incognito_toggle.setChecked(bool(getattr(self.settings, "incognito", False)))
        self.home_incognito_toggle.toggled.connect(lambda on: self.incognito_toggled.emit(bool(on)))
        self._sync_home_switches()
        return box

    def set_incognito(self, on: bool) -> None:
        """The app (or the tray) changed Incognito Mode: show it here without re-emitting."""
        self._sync_home_switches()

    def _home_orb_toggled(self, on: bool) -> None:
        if hasattr(self, "bar_box") and self.bar_box.isChecked() != bool(on):
            self.bar_box.setChecked(bool(on))  # its handler saves and refreshes the orb
        else:
            self._bar_box_toggled(bool(on))

    def sync_from_settings(self) -> None:
        """Setup (or anything else) changed shared on/off settings: update the switches here
        without re-emitting their change signals."""
        s = self.settings
        for name, value in (("cleanup_box", bool(getattr(s, "sarvam_cleanup", False))),
                            ("bar_box", bool(getattr(s, "show_bar", True))),
                            ("smart_toggle", bool(getattr(s, "smart_write", True)))):
            box = getattr(self, name, None)
            if box is not None and box.isChecked() != value:
                box.blockSignals(True)
                box.setChecked(value)
                box.blockSignals(False)
                box.update()
        if hasattr(self, "smart_body"):
            w.set_dimmed(self.smart_body, not bool(getattr(s, "smart_write", True)))
        self._sync_home_switches()

    def _sync_home_switches(self) -> None:
        if not hasattr(self, "home_keys_toggle"):
            return
        keys_on = not bool(self.settings.paused)
        orb_on = bool(getattr(self.settings, "show_bar", True))
        switches = [(self.home_keys_toggle, keys_on), (self.home_orb_toggle, orb_on)]
        if hasattr(self, "home_incognito_toggle"):
            switches.append((self.home_incognito_toggle, bool(getattr(self.settings, "incognito", False))))
        for toggle, on in switches:
            if toggle.isChecked() != on:
                toggle.blockSignals(True)
                toggle.setChecked(on)
                toggle.blockSignals(False)
                toggle.update()
        # Off: fade the tile's note only, never the switch (the whole tile used to grey out).
        for card, off in ((self.home_keys_card, not keys_on), (self.home_orb_card, not orb_on)):
            card.setGraphicsEffect(None)
            card.setProperty("ky_off", bool(off))
            note = getattr(card, "note", None)
            if note is not None:
                w.set_dimmed(note, off)
        if hasattr(self, "home_shortcuts"):
            w.set_dimmed(self.home_shortcuts, not keys_on)

    # ------------------------------------------------------------ Dictation
    def _dictation(self) -> QWidget:
        s = self.settings
        page, lay = self._page(
            "Dictation",
            "Dictate, Voice Edit and Smart Dictate. Hold a shortcut, talk, and let go. "
            "The words appear in the field you were in.")
        overview, langstyle = self._tabbed(lay, "dictation", ["Overview", "Language and style"])

        # ---------------- Overview: the three modes, a summary bar, one Try it box
        self.offline_notice = w.Banner(
            "You're offline. Kyenote will use a local model if one is installed — no Indian languages, and accuracy is lower.",
            "warn",
        )
        self.offline_notice.hide()
        overview.addWidget(self.offline_notice)
        modes = QHBoxLayout()
        modes.setSpacing(12)
        modes.addWidget(self._dictate_card(), 92)
        # v5 (Rohith): Voice Edit and Smart Write moved here from their own sidebar pages.
        modes.addWidget(self._voice_edit_card(), 106)
        modes.addWidget(self._smart_write_card(), 104)
        overview.addLayout(modes)

        bar = QFrame()
        bar.setObjectName("sumBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(14, 8, 14, 8)
        bl.setSpacing(10)
        self.dict_summary = {}
        for i, (key, label) in enumerate((("language", "Languages"), ("script", "Script"),
                                          ("style", "Style"), ("rules", "Style rules"))):
            if i:
                div = QFrame()
                div.setObjectName("sumDiv")
                div.setFixedSize(1, 14)
                bl.addWidget(div)
            bl.addWidget(w.label(label, 12, t.P.muted, "regular", False))
            value = w.label("", 12, t.P.ink, "semibold", False)
            self.dict_summary[key] = value
            bl.addWidget(value)
        bl.addStretch(1)
        to_lang = w.link("Change in Language and style  →", 12)
        to_lang.clicked.connect(lambda: self.show_tab("dictation", 1))
        bl.addWidget(to_lang)
        overview.addWidget(bar)

        from kyenote.samples import EDIT_SAMPLES
        self.dictate_test = QPlainTextEdit()
        self.dictate_test.setObjectName("dictationTryBox")
        self.dictate_test.setPlaceholderText(
            "Try it here: say “Let's meet tomorrow at 4 pm”, select it and say “make it more formal”, "
            "or hold Smart Dictate and say “write a thank-you note to my team”.")
        self.dictate_test.setMinimumHeight(60)
        # Fill the card's spare height, never push the page into scrolling (UI2 one screen).
        self.dictate_test.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.edit_test = self.dictate_test  # one shared box (older code and tests use both names)
        self.edit_swap = w.sample_swapper(self.dictate_test, EDIT_SAMPLES, "Put in a sample sentence")
        try_card = self._card("Try it", "flask", spacing=8, right=self.edit_swap)
        try_card.body.addWidget(w.muted(
            "One box for all three. Click in it and hold a shortcut (or a button): dictate, select text and "
            "say how to change it, or ask Smart Dictate to write something. Nothing is sent until you hold.", 12))
        try_card.body.addWidget(self.dictate_test, 1)
        hold = w.HoldButton("Hold to talk")
        hold.held.connect(lambda down: self._hold_into(self.dictate_test, down))
        edit_hold = w.HoldButton("Hold to say your edit")
        edit_hold.held.connect(self._hold_edit_test)
        smart_hold = w.HoldButton("Hold to Smart Dictate")
        smart_hold.held.connect(self._hold_smart_test)
        for btn, icon in ((hold, "mic"), (edit_hold, "sparkles"), (smart_hold, "doc")):
            self._button_icon(btn, icon)
        self.try_holds = {"dictate": hold, "edit": edit_hold, "smart": smart_hold}
        try_card.body.addLayout(w.hold_row(smart_hold, self.dictate_test, before=(hold, edit_hold)))
        overview.addWidget(try_card, 1)

        # ---------------- Language and style
        cols = QHBoxLayout()
        cols.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(12)
        right = QVBoxLayout()
        right.setSpacing(12)
        cols.addLayout(left, 1)
        cols.addLayout(right, 1)
        langstyle.addLayout(cols, 1)

        self.language = w.Combo(DICTATE_LANGUAGES, s.language)
        self.language.setFixedWidth(200)
        self.language.currentIndexChanged.connect(lambda: self._set("language", self.language.value()))
        self.language.currentIndexChanged.connect(lambda _i: self._refresh_dict_summary())
        left.addWidget(self._card("Languages", "globe", right=self.language))

        script = self._card("Script", "type", spacing=6)
        script.body.addWidget(w.muted("How Indian languages are written.", 12))
        short_modes = [
            (code, title, {
                "translit": "Write Indian languages in English letters.",
                "codemix": "Keep Indian words in native script and English words in Latin letters.",
                "transcribe": "Write everything in the language’s own script.",
            }.get(code, note))
            for code, title, note in SCRIPT_MODES
        ]
        self.script_checks = w.ExclusiveChecks(short_modes, s.script_mode, bold_title=True, tiles=True)
        self.script_checks.changed.connect(lambda v: self._set("script_mode", v))
        self.script_checks.changed.connect(lambda _v: self._refresh_dict_summary())
        script.body.addSpacing(4)
        script.body.addWidget(self.script_checks)
        left.addWidget(script)

        style = self._card("Style", "wand", spacing=6)
        self.style_checks = w.ExclusiveChecks(STYLE_OPTIONS, s.style_preset, bold_title=True,
                                              horizontal=True, tiles=True)
        self.style_checks.changed.connect(lambda v: self._set("style_preset", v))
        self.style_checks.changed.connect(lambda _v: self._refresh_dict_summary())
        style.body.addSpacing(4)
        style.body.addWidget(self.style_checks)
        left.addWidget(style)
        left.addStretch(1)

        rules = self._card("Style rules", "sliders", spacing=8)
        rules.body.addWidget(w.muted("Add up to 25 rules. Dictate applies them when it cleans up a transcript.", 12))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.rule_input = QLineEdit()
        self.rule_input.setPlaceholderText("For example: Write amounts with ₹")
        self.rule_input.setMinimumHeight(t.INPUT_HEIGHT)
        self.rule_input.returnPressed.connect(self._add_rule)
        add = w.primary("Add rule")
        add.clicked.connect(self._add_rule)
        row.addWidget(self.rule_input, 1)
        row.addWidget(add)
        rules.body.addLayout(row)
        self.rule_note = w.Banner("", "error")
        rules.body.addWidget(self.rule_note)
        self.rules_box = QVBoxLayout()
        self.rules_box.setSpacing(0)
        rules.body.addLayout(self.rules_box)
        right.addWidget(rules)
        self._refresh_rules()

        # Beta: a minimal highlighted card with a text button at the bottom right.
        emoji_card = self._card("Emoji guide", "smile", spacing=6)
        emoji_card.setProperty("ky_tint", "emoji")
        self.emoji_card = emoji_card
        emoji_card.body.addWidget(w.label(
            "Say the emoji's name followed by “emoji”, like “fire emoji” or “thumbs up emoji”, "
            "and Kyenote types it. Works in every app.", 12, t.P.ink))
        emoji_btn = w.text_button("View emoji guide", 13)
        emoji_btn.setFixedHeight(22)
        emoji_btn.clicked.connect(self._emoji_guide)
        self.emoji_btn = emoji_btn
        foot = QHBoxLayout()
        foot.addStretch(1)
        foot.addWidget(emoji_btn)
        emoji_card.body.addLayout(foot)
        right.addWidget(emoji_card)
        right.addStretch(1)
        self._refresh_dict_summary()
        return page

    def _button_icon(self, btn: QPushButton, icon: str, color: str = "#FFFFFF") -> None:
        from PySide6.QtCore import QSize
        from kyenote.ui import icons
        btn.setIcon(icons.qicon(icon, 14, color))
        btn.setIconSize(QSize(14, 14))
        btn.setProperty("ky_btn_icon", icon)

    def _refresh_dict_summary(self) -> None:
        """Dictation Overview's one-line summary of the Language and style tab (display only)."""
        labels = getattr(self, "dict_summary", None)
        if not labels:
            return
        s = self.settings
        names = dict(DICTATE_LANGUAGES)
        scripts = {code: title for code, title, _n in SCRIPT_MODES}
        styles = {code: title for code, title, _n in STYLE_OPTIONS}
        labels["language"].setText(names.get(s.language, s.language))
        labels["script"].setText(scripts.get(s.script_mode, s.script_mode))
        labels["style"].setText(styles.get(s.style_preset, s.style_preset))
        labels["rules"].setText(str(len(s.style_rule_list or [])))

    def _mode_card(self, name: str, how: str, icon: str, extra: QWidget | None = None):
        """One of the three Dictation mode cards: badge, name over 'Hold to …', optional right widget."""
        card = w.Card(padding=12, spacing=0)
        card.body.setContentsMargins(15, 12, 15, 12)
        card.setProperty("ky_hl", True)
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(w.Badge(icon, 32, 17), 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(1)
        name_row = QHBoxLayout()
        name_row.setSpacing(7)
        title = QLabel(name)
        title.setFont(t.heading(15))
        w.apply_label_role(title, "ink")
        name_row.addWidget(title)
        card.name_row = name_row
        name_row.addStretch(1)
        col.addLayout(name_row)
        col.addWidget(w.muted(how, 11))
        head.addLayout(col, 1)
        if extra is not None:
            head.addWidget(extra, 0, Qt.AlignmentFlag.AlignTop)
        card.body.addLayout(head)
        card.title_label = title
        return card

    def _key_row(self, action: str, change_text: str, on_change) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 12, 0, 10)
        row.setSpacing(10)
        caps = w.KeyCaps(self.settings.hotkeys.get(action, []))
        if not hasattr(self, "_page_caps"):
            self._page_caps = {}
        self._page_caps[action] = caps
        row.addWidget(caps)
        link = w.link(change_text, 12)
        link.clicked.connect(on_change)
        row.addWidget(link)
        row.addStretch(1)
        return row

    def _ex_box(self, heading: str, lines) -> QFrame:
        box = QFrame()
        box.setObjectName("exBox")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(10, 6, 10, 7)
        bl.setSpacing(2)
        head = w.h3(heading)
        head.setProperty("ky_role", "faint")
        w.apply_label_role(head, "faint")
        bl.addWidget(head)
        for line in lines:
            lab = w.label(line, 11, t.P.ink, "regular", True)
            lab.setTextFormat(Qt.TextFormat.RichText)
            bl.addWidget(lab)
        return box

    def _dictate_card(self) -> QWidget:
        card = self._mode_card("Dictate", "Hold to dictate", "mic")
        card.body.addLayout(self._key_row("dictate", "Change in Settings", lambda: self.show_section("settings")))
        self.dictation_caps = self._page_caps["dictate"]
        card.body.addWidget(w.label("Types what you say, cleaned up.", 12, t.P.ink))
        card.body.addSpacing(9)
        card.body.addWidget(self._ex_box("What it does", [
            "•&nbsp; Removes filler words (um, uh, like), repeats and false starts",
            "•&nbsp; Fixes misheard and misspelled words",
            "•&nbsp; Adds punctuation and capital letters",
            "•&nbsp; Keeps only your correction when you change your mind",
        ]))
        card.body.addStretch(1)
        self.dictate_card = card
        return card

    def _hold_smart_test(self, down: bool) -> None:
        if down and not self.dictate_test.hasFocus():
            self.dictate_test.setFocus()
            self.dictate_test.moveCursor(QTextCursor.MoveOperation.End)
        self.hold_smart.emit(down)

    def _smart_write_card(self) -> QWidget:
        s = self.settings
        self.smart_toggle = w.Toggle("On")
        self.smart_toggle.setFont(t.sans(12, "medium"))
        self.smart_toggle.setChecked(bool(getattr(s, "smart_write", True)))
        self.smart_toggle.toggled.connect(self._smart_toggled)
        card = self._mode_card("Smart Dictate", "Hold to Smart Dictate", "doc", extra=self.smart_toggle)
        badge = QLabel("NEW")
        badge.setObjectName("tagNew")
        badge.setFont(t.sans(9, "bold"))
        card.name_row.insertWidget(1, badge, 0, Qt.AlignmentFlag.AlignVCenter)
        self.smart_card = card
        # Everything below the header greys out while Smart Write is off.
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        self.smart_body = body
        card.body.addWidget(body)
        bl.addLayout(self._key_row("smart", "Change shortcut", lambda: self._capture("smart")))
        bl.addWidget(w.label(
            "Hold the shortcut and say what you want, like “write an email to my boss saying I'm on leave today”. "
            "Sarvam writes the finished text and Kyenote pastes it where you were typing. Use Voice Edit to tweak it.",
            12, t.P.ink,
        ))
        card.body.addStretch(1)
        w.set_dimmed(body, not self.smart_toggle.isChecked())
        return card

    def _smart_toggled(self, on: bool) -> None:
        self.settings.smart_write = bool(on)
        if hasattr(self, "smart_body"):
            w.set_dimmed(self.smart_body, not on)
        self.smart_write_toggled.emit(bool(on))
        self.changed.emit()

    def _add_rule(self) -> None:
        text = self.rule_input.text().strip()
        if not text:
            self.rule_note.show_text("This can't be empty. Type a rule first.", "error")
            return
        rules = list(self.settings.style_rule_list or [])
        if text in rules:
            self.rule_note.show_text("That rule is already in the list.", "error")
            return
        if len(rules) >= 25:
            self.rule_note.show_text("You can have up to 25 rules. Delete one to add another.", "error")
            return
        rules.append(text)
        self.settings.set_style_rules(rules)
        self.rule_input.clear()
        self.rule_note.show_text("", "error")
        self.changed.emit()
        self._refresh_rules()

    def _refresh_rules(self) -> None:
        w.clear_layout(self.rules_box)
        self._refresh_dict_summary()
        rules = list(self.settings.style_rule_list or [])
        if not rules:
            self.rules_box.addWidget(w.muted("No extra rules yet.", 12))
            return
        # Show the most recent rules inline, one row each.
        recent = list(enumerate(rules))[-3:]
        recent.reverse()
        for n, (i, rule) in enumerate(recent):
            self.rules_box.addWidget(self._rule_row(i, rule, first=n == 0))
        if len(rules) > 3:
            more = w.link(f"View all {len(rules)} rules", 12)
            more.clicked.connect(self._view_all_rules)
            self.rules_box.addWidget(more, 0, Qt.AlignmentFlag.AlignLeft)

    def _rule_row(self, index: int, rule: str, first: bool = False) -> QWidget:
        box, row = self._item(first=first, margins=(0, 4, 0, 4))
        box.setProperty("ky_rule", True)
        row.setSpacing(4)
        row.addWidget(w.label(rule, 12), 1)
        edit = w.icon_button("pencil", "Edit", size=15, button_size=26)
        edit.clicked.connect(lambda _=False, idx=index: self._edit_rule(idx))
        delete = w.icon_button("trash-2", "Delete", danger=True, size=15, button_size=26)
        delete.clicked.connect(lambda _=False, idx=index: self._delete_rule(idx))
        row.addWidget(edit)
        row.addWidget(delete)
        return box

    def _view_all_rules(self) -> None:
        dlg = AppDialog(self, "Style rules", min_width=560, min_height=420, width=620, height=520)
        dlg.set_subtitle("Edit or delete any rule. New rules are added on the Dictation page.")
        holder = QVBoxLayout()
        holder.setSpacing(8)
        self._rules_dialog_rebuild = None

        def rebuild():
            w.clear_layout(holder)
            rules = list(self.settings.style_rule_list or [])
            if not rules:
                holder.addWidget(w.muted("No extra rules yet."))
                return
            for i, rule in list(enumerate(rules))[::-1]:
                holder.addWidget(self._rule_row(i, rule))

        self._rules_dialog_rebuild = rebuild
        rebuild()
        dlg.body.addLayout(holder)
        dlg.add_stretch()
        dlg.add_ok("Close")
        dlg.exec()
        self._rules_dialog_rebuild = None
        self._refresh_rules()

    def _edit_rule(self, index: int) -> None:
        rules = list(self.settings.style_rule_list or [])
        if index >= len(rules):
            return
        # v4: a one-line rule gets a compact dialog (half the old size) and can't be saved empty.
        text = prompt_text(self, "Edit rule", "Style rule", rules[index], ok_label="Save")
        if text:
            rules[index] = text
            self.settings.set_style_rules(rules)
            self.changed.emit()
            self._refresh_rules()
            if getattr(self, "_rules_dialog_rebuild", None):
                self._rules_dialog_rebuild()

    def _delete_rule(self, index: int) -> None:
        rules = list(self.settings.style_rule_list or [])
        if not (0 <= index < len(rules)):
            return
        if not confirm_delete(self, "Delete style rule", f"Delete this rule?\n\n“{rules[index]}”"):
            return
        rules.pop(index)
        self.settings.set_style_rules(rules)
        self.changed.emit()
        self._refresh_rules()
        if getattr(self, "_rules_dialog_rebuild", None):
            self._rules_dialog_rebuild()

    def _emoji_guide(self) -> None:
        from PySide6.QtCore import QTimer
        from PySide6.QtGui import QFont
        from kyenote.emoji import search_entries

        def _emoji_font(size: int) -> QFont:
            # Inter (the UI font) has no color emoji; without an emoji family the glyph
            # can render as a blank, a box, or the wrong symbol, so the name looks unsynced.
            font = QFont()
            font.setFamilies(["Segoe UI Emoji", "Noto Color Emoji", "Apple Color Emoji",
                              "Noto Emoji", t.sans(size).family()])
            font.setPixelSize(size)
            return font

        dlg = AppDialog(self, "Emoji guide", min_width=640, min_height=520, width=760, height=640)
        dlg.set_subtitle("Say the name followed by “emoji”: “fire emoji” types 🔥. "
                         "Several in a row go together with no spaces or commas. Kyenote never adds an emoji on its own.")
        fav_title = w.label("★  Favourites", 14, t.P.ink, "semibold")
        dlg.body.addWidget(fav_title)
        fav_grid = QGridLayout()
        fav_grid.setSpacing(6)
        dlg.body.addLayout(fav_grid)
        search = QLineEdit()
        search.setPlaceholderText("Search emoji by name, e.g. fire, heart, clap")
        search.setClearButtonEnabled(True)  # beta: an (x) to clear the search
        search.setMinimumHeight(t.INPUT_HEIGHT)
        dlg.body.addWidget(search)
        grid = QGridLayout()
        grid.setSpacing(6)
        dlg.body.addLayout(grid)
        empty = w.muted("No matching emoji.")
        dlg.body.addWidget(empty)
        dlg.add_stretch()
        cols = 7
        self._emoji_dialog = dlg

        def tile(name: str, char: str, is_fav: bool) -> QWidget:
            box = QFrame()
            box.setObjectName("emojiTile")
            box.setToolTip(f"Say “{name} emoji”")
            box.setFixedSize(92, 84)
            box.setStyleSheet(
                f"QFrame#emojiTile {{ background: {t.P.card}; border: 1px solid {t.P.line}; border-radius: 12px; }}"
            )
            col = QVBoxLayout(box)
            col.setContentsMargins(6, 4, 6, 6)
            col.setSpacing(0)
            top = QHBoxLayout()
            top.setContentsMargins(0, 0, 0, 0)
            top.addStretch(1)
            star = w.icon_button("star-filled" if is_fav else "star",
                                 "Remove from favourites" if is_fav else "Add to favourites",
                                 size=13, button_size=22, color=t.P.saffron if is_fav else t.P.muted)
            star.clicked.connect(lambda _=False, c=char: (self._toggle_emoji_fav(c), rebuild()))
            top.addWidget(star)
            col.addLayout(top)
            glyph = QLabel(char)
            glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
            glyph.setFont(_emoji_font(26))
            col.addWidget(glyph)
            cap = QLabel(name)
            cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cap.setFont(t.sans(10))
            cap.setStyleSheet(f"color: {t.P.muted};")
            cap.setWordWrap(False)
            metrics = cap.fontMetrics()
            cap.setText(metrics.elidedText(name, Qt.TextElideMode.ElideRight, 80))
            col.addWidget(cap)
            return box

        def fill(layout: QGridLayout, rows) -> None:
            w.clear_layout(layout)
            for i, (name, char, _group, fav) in enumerate(rows):
                layout.addWidget(tile(name, char, fav), i // cols, i % cols)

        def rebuild(_text: str = "") -> None:
            favs = list(self.settings.emoji_favorites or [])
            rows = search_entries(search.text(), favs)
            fav_rows = [r for r in search_entries("", favs) if r[3]]
            fill(fav_grid, fav_rows)
            fav_title.setText("★  Favourites" if fav_rows else "★  Favourites: tap the star on any emoji to pin it here")
            rest = [r for r in rows if not r[3]] if not search.text().strip() else rows
            fill(grid, rest)
            empty.setVisible(not rest)

        timer = QTimer(dlg)
        timer.setSingleShot(True)
        timer.setInterval(150)
        timer.timeout.connect(rebuild)
        search.textChanged.connect(lambda _t: timer.start())
        self._emoji_rebuild = rebuild
        self._emoji_search = search
        rebuild()
        dlg.add_ok("Close")
        dlg.exec()
        self._emoji_dialog = None

    def _toggle_emoji_fav(self, char: str) -> None:
        favs = list(self.settings.emoji_favorites or [])
        if char in favs:
            favs = [c for c in favs if c != char]
        else:
            favs = [char] + favs
        self.settings.emoji_favorites = favs[:30]
        self.changed.emit()

    # ------------------------------------------------------------ Voice Edit
    def _voice_edit_card(self) -> QWidget:
        """Voice Edit (was its own sidebar page until v5): shortcut, examples, how many edits."""
        card = self._mode_card("Voice Edit", "Hold to edit", "sparkles")
        card.setProperty("ky_id", "voiceEditCard")
        self.voice_edit_card = card
        self.voice_edit_heading = card.title_label
        card.body.addLayout(self._key_row("edit", "Change in Settings", lambda: self.show_section("settings")))
        self.edit_caps = self._page_caps["edit"]
        card.body.addWidget(w.label(
            "Hold the shortcut and tell Kyenote how to change the text. It edits your selection, "
            "or what it just typed.", 12, t.P.ink))
        card.body.addSpacing(9)
        arrow = f'<span style="color:{t.P.faint};">&nbsp;→&nbsp;</span>'
        card.body.addWidget(self._ex_box("Examples", [
            f"<b>“Spell Rohit with an h”</b>{arrow}Rohith",
            f"<b>“Make it more professional”</b>{arrow}formal tone",
            f"<b>“Shorter”</b>{arrow}trims it down",
        ]))
        card.body.addStretch(1)
        self.edit_stats = w.muted("", 11)
        card.body.addSpacing(8)
        card.body.addWidget(self.edit_stats)
        return card

    # ------------------------------------------------------------ Read Aloud
    def _read(self) -> QWidget:
        s = self.settings
        page, lay = self._page("Read Aloud", "Press the chooser keys, then pick: read or summarize, selected text or a screen area.")
        # Header, right: the chooser shortcut.
        chooser_lab = w.label(HOTKEY_LABELS["chooser"], 11, t.P.muted, "regular", False)
        chooser_lab.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._head_right.addWidget(chooser_lab)
        crow = QHBoxLayout()
        crow.setSpacing(8)
        caps = w.KeyCaps(s.hotkeys.get("chooser", []))
        if not hasattr(self, "_page_caps"):
            self._page_caps = {}
        self._page_caps["chooser"] = caps
        crow.addWidget(caps)
        crow.addWidget(self._settings_link("Change in Settings"))
        self._head_right.addLayout(crow)
        voice_tab, pron_tab = self._tabbed(lay, "read", ["Voice and Try it", "Pronunciations and Summary"])

        cols = QHBoxLayout()
        cols.setSpacing(10)
        left = QVBoxLayout()
        left.setSpacing(10)
        cols.addLayout(left, 1)
        voice_tab.addLayout(cols, 1)

        voice = self._card("Voice", "volume-2", padding=(15, 11, 15, 12), spacing=6)
        self.voice_picker = w.VoicePicker(s)
        # The page shows its own ordered rows (Model, Language, Voice) that drive the same settings.
        self.voice_picker.changed.connect(self.changed.emit)
        self.voice_picker.sample.connect(self.sample.emit)
        self.voice_picker.hide()
        self.tts_model = w.Combo(w.TTS_MODEL_OPTIONS, s.tts_model)
        langs = [(c, n) for c, n in TTS_LANGUAGES]
        self.tts_language = w.Combo(langs, s.tts_language)
        self.tts_voice = w.Combo([])
        self.pace = w.Combo([(str(p), f"{p:g}x") for p in PACES], str(s.tts_pace))
        self.pace.currentIndexChanged.connect(lambda: self._set("tts_pace", float(self.pace.value())))
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.setColumnMinimumWidth(0, 96)
        for r, (lab, widget) in enumerate((("Model", self.tts_model), ("Language", self.tts_language),
                                           ("Voice", self.tts_voice), ("Default speed", self.pace))):
            grid.addWidget(w.label(lab, 12, t.P.ink, "medium", False), r, 0)
            grid.addWidget(widget, r, 1)
        grid.setColumnStretch(1, 1)
        voice.body.addSpacing(4)
        voice.body.addLayout(grid)
        speed_note = w.label("Default speed is used everywhere Read Aloud reads: the chooser, the Mouse Orb, "
                             "the tray and History.", 11, "faint")
        speed_note.setContentsMargins(106, 0, 0, 0)
        voice.body.addWidget(speed_note)
        self.piper_note = w.muted("", 12)
        self.piper_note.setWordWrap(True)
        voice.body.addWidget(self.piper_note)
        # Final round: Bulbul v4 Flash and v3 cost Sarvam credit; say so while one is picked.
        self.tts_cost_warn = w.Banner("", "warn")
        voice.body.addWidget(self.tts_cost_warn)
        self._refresh_tts_cost_warn()
        play = w.secondary("Play sample")
        self._button_icon(play, "play")
        play.clicked.connect(self._sample_voice)
        voice.body.addSpacing(2)
        voice.body.addWidget(play, 0, Qt.AlignmentFlag.AlignLeft)
        self.tts_model.currentIndexChanged.connect(self._tts_model_changed)
        self.tts_language.currentIndexChanged.connect(self._tts_language_changed)
        self.tts_voice.currentIndexChanged.connect(self._tts_voice_changed)
        self._fill_tts_voices()

        # Offline voices: one line here; the download rows live in Settings > Offline models.
        off = QFrame()
        off.setObjectName("offRow")
        ol = QHBoxLayout(off)
        ol.setContentsMargins(11, 7, 11, 7)
        ol.setSpacing(10)
        self.offline_voice_icon = QLabel()
        ol.addWidget(self.offline_voice_icon)
        ocol = QVBoxLayout()
        ocol.setSpacing(0)
        ocol.addWidget(w.label("Offline voices", 13, t.P.ink, "medium", False))
        self.offline_voice_summary = w.muted("", 11)
        ocol.addWidget(self.offline_voice_summary)
        ol.addLayout(ocol, 1)
        manage = w.link("Manage  ›", 12)
        manage.setToolTip("Download or delete the offline voices in Settings")
        manage.clicked.connect(lambda: (self.show_section("settings"), self.show_tab("settings", 1)))
        self.offline_voice_manage = manage
        ol.addWidget(manage)
        voice.body.addSpacing(4)
        voice.body.addWidget(off)
        left.addWidget(voice)

        # Kept for older code paths (model_rows); shown in Settings, not here.
        holder = QWidget()
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(0, 0, 0, 0)
        self.model_rows = getattr(self, "model_rows", {})
        self.tts_male_row = w.DownloadRow("Male voice", "Piper · en_US-ryan-medium · English only")
        self.tts_female_row = w.DownloadRow("Female voice", "Piper · en_US-lessac-medium · English only")
        self.tts_male_row.download.connect(lambda: self.download_tts.emit("male"))
        self.tts_female_row.download.connect(lambda: self.download_tts.emit("female"))
        self.tts_male_row.delete.connect(lambda: self._confirm_delete_model("tts:male"))
        self.tts_female_row.delete.connect(lambda: self._confirm_delete_model("tts:female"))
        hl.addWidget(self.tts_male_row)
        hl.addWidget(self.tts_female_row)
        self._add_model_row("tts:male", self.tts_male_row)
        self._add_model_row("tts:female", self.tts_female_row)
        self.offline_tts_status = w.muted("")
        hl.addWidget(self.offline_tts_status)
        holder.hide()
        self.read_offline_holder = holder
        left.addWidget(holder)
        self._refresh_model_rows()

        ocr = self._card("Reading a screen area", "scan", padding=(15, 11, 15, 12), spacing=6)
        self.ocr_checks = w.ExclusiveChecks(
            (("windows", "Windows OCR", "Fast, on this PC. Falls back to Sarvam Vision if it finds nothing."),
             ("vision", "Sarvam Vision", "Best for Indian scripts; a few seconds, uses credit.")),
            s.ocr_engine, bold_title=True, horizontal=True, tiles=True,
        )
        self.ocr_checks.changed.connect(lambda v: self._set("ocr_engine", v))
        ocr.body.addWidget(self.ocr_checks)
        left.addWidget(ocr)
        left.addStretch(1)

        from kyenote.samples import READ_SAMPLES
        self.read_box = QPlainTextEdit(READ_SAMPLES[0])
        self.read_box.setMinimumHeight(70)
        self.read_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.read_swap = w.sample_swapper(self.read_box, READ_SAMPLES)
        try_card = self._card("Try it", "flask", padding=(15, 11, 15, 12), spacing=8, right=self.read_swap)
        try_card.body.addWidget(self.read_box, 1)
        row = QHBoxLayout()
        read = w.secondary("Read this")
        self._button_icon(read, "play")
        read.clicked.connect(lambda: self.read_text.emit(self.read_box.toPlainText(), False))
        summ = w.secondary("Summarize and read")
        self._button_icon(summ, "sparkles")
        summ.clicked.connect(lambda: self.read_text.emit(self.read_box.toPlainText(), True))
        row.addWidget(read)
        row.addWidget(summ)
        row.addStretch(1)
        try_card.body.addLayout(row)
        cols.addWidget(try_card, 1)

        # ---------------- Pronunciations and Summary
        cols2 = QHBoxLayout()
        cols2.setSpacing(10)
        pron_tab.addLayout(cols2)
        pron_card = self._card("Pronunciations", "mic", padding=(15, 11, 15, 12), spacing=8)
        self._pronunciation_section(pron_card.body)
        cols2.addWidget(pron_card, 135, Qt.AlignmentFlag.AlignTop)
        summary = self._card("Summary length", "text", padding=(15, 11, 15, 12), spacing=6)
        summary.body.addWidget(w.muted("Used by Summarize and read.", 12))
        self.summary_checks = w.ExclusiveChecks(
            (("short", "Short", "Two or three sentences"),
             ("detailed", "Detailed", "About a paragraph")),
            s.summary_length, bold_title=True, tiles=True,
        )
        self.summary_checks.changed.connect(lambda v: self._set("summary_length", v))
        summary.body.addSpacing(2)
        summary.body.addWidget(self.summary_checks)
        cols2.addWidget(summary, 100, Qt.AlignmentFlag.AlignTop)
        pron_tab.addStretch(1)
        return page

    def _refresh_offline_voice_summary(self) -> None:
        """Read Aloud's one-line offline voices status (the rows themselves are in Settings)."""
        lab = getattr(self, "offline_voice_summary", None)
        if lab is None:
            return
        try:
            from kyenote import offline as offline_mod
            have = [n for n, k in (("Ryan", "male"), ("Lessac", "female")) if offline_mod.tts_installed(k)]
        except Exception:
            have = []
        if len(have) == 2:
            state = "both downloaded"
        elif have:
            state = f"{have[0]} downloaded"
        else:
            state = "not downloaded"
        lab.setText(f"Ryan and Lessac  ·  English only  ·  {state}")
        try:
            from kyenote.ui import icons
            self.offline_voice_icon.setPixmap(icons.pixmap("download", 15, t.P.muted))
        except Exception:
            pass

    def _fill_tts_voices(self) -> None:
        lang = self.tts_language.value()
        if lang == "auto":
            lang = "en-IN"
        model = self.tts_model.value()
        piper = model == "piper"
        # Piper is English only: lock the language (the saved choice comes back with Bulbul).
        self.tts_language.blockSignals(True)
        if piper:
            self.tts_language.set_value("en-IN")
        else:
            self.tts_language.set_value(self.settings.tts_language)
        self.tts_language.blockSignals(False)
        self.tts_language.setEnabled(not piper)
        self.tts_language.setToolTip("Piper voices read English only" if piper else "")
        if piper:
            self.tts_voice.set_options(w.PIPER_VOICE_OPTIONS, self.settings.tts_piper_voice)
            if hasattr(self, "piper_note"):
                self._refresh_piper_note()
            return
        if hasattr(self, "piper_note"):
            self._refresh_piper_note()
        if model == "bulbul:v3":
            from kyenote.languages import V3_VOICES
            options = [(v, v.title()) for v in V3_VOICES]
            current = self.settings.tts_voices_v3.get(lang)
        else:
            from kyenote.languages import voice_label, default_voice_for
            options = [(v, voice_label(v)) for v in voices_for(lang, model)]
            current = self.settings.tts_voices.get(lang) or default_voice_for(lang, model)
        self.tts_voice.set_options(options, current)

    def sync_read_voice(self) -> None:
        """The tray changed the Read Aloud model or voice: show it here without re-saving."""
        self._refresh_home_cost_notice()
        if not hasattr(self, "tts_model"):
            return
        self.tts_model.blockSignals(True)
        self.tts_model.set_value(self.settings.tts_model)
        self.tts_model.blockSignals(False)
        self._fill_tts_voices()
        self._refresh_tts_cost_warn()

    def _tts_model_changed(self) -> None:
        self._set("tts_model", self.tts_model.value())
        self._fill_tts_voices()
        self._refresh_tts_cost_warn()

    def _refresh_home_cost_notice(self) -> None:
        notice = getattr(self, "home_cost_notice", None)
        if notice is None:
            return
        costly = bool(w.tts_cost_warning(self.settings.tts_model))
        notice.setVisible(costly and not getattr(self.settings, "bulbul_notice_dismissed", False))

    def _dismiss_home_cost_notice(self) -> None:
        self._set("bulbul_notice_dismissed", True)
        self._refresh_home_cost_notice()

    def _refresh_tts_cost_warn(self) -> None:
        self._refresh_home_cost_notice()
        if not hasattr(self, "tts_cost_warn"):
            return
        model = self.tts_model.value() if hasattr(self, "tts_model") else self.settings.tts_model
        self.tts_cost_warn.show_text(w.tts_cost_warning(model), "warn")

    def _tts_language_changed(self) -> None:
        self._set("tts_language", self.tts_language.value())
        self._fill_tts_voices()

    def _tts_voice_changed(self) -> None:
        lang = self.tts_language.value() or "en-IN"
        if lang == "auto":
            lang = "en-IN"
        voice = self.tts_voice.value()
        if not voice:
            return
        if self.tts_model.value() == "piper":
            self.settings.tts_piper_voice = voice
            self._refresh_piper_note()
        elif self.tts_model.value() == "bulbul:v3":
            self.settings.tts_voices_v3[lang] = voice
        else:
            self.settings.tts_voices[lang] = voice
        self.changed.emit()

    def _refresh_piper_note(self) -> None:
        if self.tts_model.value() != "piper":
            self.piper_note.hide()
            return
        from kyenote import offline
        kind = self.tts_voice.value() or self.settings.tts_piper_voice
        if offline.tts_installed(kind):
            self.piper_note.setText("Piper reads on this PC with no internet, in English only. "
                                    "Summarize and Translate still need Sarvam.")
        else:
            self.piper_note.setText(f"The {kind} Piper voice isn't downloaded yet. Download it in "
                                    "Settings, under Offline models (about 60 MB).")
        self.piper_note.show()

    # ------------------------------------------------------------ pronunciations
    def _pronunciation_section(self, lay) -> None:
        lay.addWidget(w.muted(
            "Read Aloud saying a word wrong? Type the word and how it sounds. "
            "Kyenote reads your spelling instead; the text itself never changes.", 12))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.pron_word = QLineEdit()
        self.pron_word.setPlaceholderText("Word, e.g. Rohith")
        self.pron_say = QLineEdit()
        self.pron_say.setPlaceholderText("Sounds like, e.g. Ro hith")
        hear = w.ghost("Hear it", 28)
        hear.setProperty("ky_small", True)
        hear.setToolTip("Hear how Read Aloud will say it")
        hear.clicked.connect(self._hear_new_pronunciation)
        add = w.primary("Add")
        add.setFixedHeight(28)
        add.clicked.connect(self._add_pronunciation)
        self.pron_say.returnPressed.connect(self._add_pronunciation)
        row.addWidget(self.pron_word, 100)
        row.addWidget(self.pron_say, 125)
        row.addWidget(hear)
        row.addWidget(add)
        lay.addSpacing(2)
        lay.addLayout(row)
        self.pron_note = w.muted("")
        self.pron_note.setStyleSheet(f"color: {t.P.danger};")
        self.pron_note.hide()
        lay.addWidget(self.pron_note)
        lay.addWidget(w.label("Example: Rohith → “Ro hith”, SQL → “sequel”. Kyenote is already read as “keynote”.",
                              11, "faint"))
        self.pron_list = QVBoxLayout()
        self.pron_list.setSpacing(0)
        lay.addLayout(self.pron_list)
        self._refresh_pronunciations()

    def _pron_error(self, text: str) -> None:
        self.pron_note.setText(text)
        self.pron_note.setVisible(bool(text))

    def _hear_new_pronunciation(self) -> None:
        word, say = self.pron_word.text().strip(), self.pron_say.text().strip()
        if not say:
            self._pron_error("Type how it sounds first, then press Hear it.")
            return
        self._pron_error("")
        self.hear_pronunciation.emit(word or say, say)

    def _add_pronunciation(self) -> None:
        word, say = self.pron_word.text().strip(), self.pron_say.text().strip()
        if not word or not say:
            self._pron_error("Fill in both the word and how it sounds. " + EMPTY_ERROR)
            return
        items = list(self.settings.pronunciations)
        if any(i["word"].casefold() == word.casefold() for i in items) or is_builtin_pronunciation_word(word):
            self._pron_error(f"“{word}” is already in the list. Edit it below instead.")
            return
        items.insert(0, {"word": word, "say": say})
        self._pron_error("")
        self.settings.pronunciations = items
        self.pron_word.clear()
        self.pron_say.clear()
        self.changed.emit()
        self._refresh_pronunciations()

    def _edit_pronunciation(self, word: str) -> None:
        items = list(self.settings.pronunciations)
        item = next((i for i in items if i["word"] == word), None)
        builtin = is_builtin_pronunciation_word(word)
        if item is None and builtin:
            # Editing the built-in Kyenote row saves the user's own version (it wins over the built-in).
            base = next(b for b in BUILTIN_PRONUNCIATIONS if b["word"].casefold() == word.casefold())
            item = dict(base)
            items.insert(0, item)
        if item is None:
            return
        values = prompt_fields(self, "Edit pronunciation", [
            ("word", "Word", item["word"], ""),
            ("say", "Sounds like", item["say"], "Type it the way it should sound"),
        ], ok_label="Save")
        if not values:
            return
        new_word, new_say = values["word"].strip(), values["say"].strip()
        if builtin:
            new_word = item["word"]  # the built-in word itself stays
        if not new_word or not new_say:
            return
        if any(i is not item and i["word"].casefold() == new_word.casefold() for i in items):
            self._pron_error(f"“{new_word}” already has a pronunciation.")
            return
        item["word"], item["say"] = new_word, new_say
        self.settings.pronunciations = items
        self.changed.emit()
        self._refresh_pronunciations()

    def _delete_pronunciation(self, word: str) -> None:
        if is_builtin_pronunciation_word(word):
            return  # Kyenote -> keynote always stays
        if not confirm_delete(self, "Delete pronunciation",
                              f"Delete the pronunciation for “{word}”? Read Aloud will say it the default way again."):
            return
        self.settings.pronunciations = [i for i in self.settings.pronunciations if i["word"] != word]
        self.changed.emit()
        self._refresh_pronunciations()

    def _refresh_pronunciations(self) -> None:
        w.clear_layout(self.pron_list)
        own = list(self.settings.pronunciations or [])
        have = {str(i.get("word", "")).casefold() for i in own}
        # Built-in rows (Kyenote -> keynote) first, unless the user has their own version.
        items = [dict(b, builtin=True) for b in BUILTIN_PRONUNCIATIONS if b["word"].casefold() not in have] + own
        if not items:
            self.pron_list.addWidget(w.muted("No pronunciations yet.", 12))
            return
        for n, item in enumerate(items):
            card, row = self._item(first=n == 0, margins=(0, 4, 0, 4))
            row.setSpacing(8)
            word = w.label(item["word"], 12, t.P.ink, "semibold", False)
            arrow = w.label("→", 12, "faint", "normal", False)
            say = w.label(f"“{item['say']}”", 12, t.P.ink, "normal", False)
            row.addWidget(word)
            row.addWidget(arrow)
            row.addWidget(say, 1)
            hear = w.icon_button("volume-2", "Hear it", size=15, button_size=26)
            hear.clicked.connect(lambda _=False, i=item: self.hear_pronunciation.emit(i["word"], i["say"]))
            edit = w.icon_button("pencil", "Edit", size=15, button_size=26)
            edit.clicked.connect(lambda _=False, wd=item["word"]: self._edit_pronunciation(wd))
            buttons = [hear, edit]
            if is_builtin_pronunciation_word(item["word"]):
                tag = w.muted("Built in", 11)
                tag.setObjectName("pronBuiltinTag")
                tag.setFixedWidth(62)
                tag.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                tag.setToolTip("Kyenote is always read as “keynote”. You can change how it sounds, not remove it.")
                buttons.append(tag)
            else:
                delete = w.icon_button("trash-2", "Delete", danger=True, size=15, button_size=26)
                delete.clicked.connect(lambda _=False, wd=item["word"]: self._delete_pronunciation(wd))
                buttons.append(delete)
            for b in buttons:
                row.addWidget(b)
            self.pron_list.addWidget(card)

    def _sample_voice(self) -> None:
        lang = self.tts_language.value() or "en-IN"
        if lang == "auto":
            lang = "en-IN"
        self.sample.emit(lang, self.tts_model.value(), self.tts_voice.value() or "")

    # ------------------------------------------------------------ History
    def _history(self) -> QWidget:
        page, lay = self._page("History", "Kept on this PC only. 24 hours by default, unless an entry is saved or Always save is on.")
        lay.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(w.label("Filter", 12, t.P.muted, "regular", False))
        self.history_filter = w.Combo([
            ("everything", "Everything"),
            ("dictations", "Dictations"),
            ("edits", "Voice edits"),
            ("reads", "Read alouds"),
            ("combined", "Dictations & Voice edits"),
        ], "everything")
        self.history_filter.setMinimumWidth(170)
        self.history_filter.currentIndexChanged.connect(self._rebuild_history)
        row.addWidget(self.history_filter)
        clear = w.danger("Clear history")
        clear.clicked.connect(self._confirm_clear)
        row.addWidget(clear)
        self._head_right.addLayout(row)
        self.history_list = QVBoxLayout()
        self.history_list.setSpacing(6)
        lay.addLayout(self.history_list)
        lay.addStretch(1)
        return page

    def set_history(self, entries: list) -> None:
        self.history_entries = list(entries)
        self._rebuild_history()
        if getattr(self, "_current", "home") in ("home", "insights"):
            self.refresh_stats()

    def _rebuild_history(self) -> None:
        w.clear_layout(self.history_list)
        w.clear_layout(self.home_history)
        key = self.history_filter.value() if hasattr(self, "history_filter") else "everything"
        shown = self._filtered(self.history_entries, key)
        if not shown:
            self.history_list.addWidget(w.muted("Nothing here yet."))
        # UI2: entries are grouped under a small day heading (TODAY, YESTERDAY, ...).
        last_day = None
        for entry in shown[:200]:
            day = self._day_heading(getattr(entry, "created", 0))
            if day != last_day:
                head = w.h3(day)
                head.setContentsMargins(0, 8 if last_day is not None else 2, 0, 2)
                self.history_list.addWidget(head)
                last_day = day
            self.history_list.addWidget(self._tile(entry))
        recents = list(self.history_entries)[:3]
        if not recents:
            self.home_history.addWidget(w.muted("No history yet. Dictate something and it will show up here.", 12))
        for i, entry in enumerate(recents):
            tile = self._tile(entry, compact=True)
            tile.setProperty("ky_first", i == 0)
            t.restyle_widget(tile)
            self.home_history.addWidget(tile)
        s = self.settings
        if hasattr(self, "edit_stats"):
            self.edit_stats.setText(f"{s.edits_applied} edits applied  ·  {s.edits_undone} undone")

    @staticmethod
    def _day_heading(created: float) -> str:
        from datetime import date, datetime, timedelta
        try:
            day = datetime.fromtimestamp(float(created or 0)).date()
        except (OverflowError, OSError, ValueError):
            return "Earlier"
        today = date.today()
        if day == today:
            return "Today"
        if day == today - timedelta(days=1):
            return "Yesterday"
        return f"{day.strftime('%A')}, {day.day} {day.strftime('%B')}"

    def _filtered(self, entries, key: str):
        if key in ("", "everything", "all"):
            return list(entries)
        if key == "dictations":
            return [e for e in entries if e.kind in ("dictation", "dictation_edit", "smart")]
        if key == "edits":
            return [e for e in entries if e.kind in ("edit", "dictation_edit")]
        if key == "reads":
            return [e for e in entries if e.kind in ("read", "summary")]
        if key == "combined":
            return [e for e in entries if e.kind == "dictation_edit"]
        return [e for e in entries if e.kind == key]

    def _tile(self, entry, compact: bool = False) -> HistoryTile:
        tile = HistoryTile(entry, compact=compact, always_save=self.settings.always_save,
                           playing=self._playing_id == entry.id,
                           paused=self._playing_id == entry.id and self._playing_paused)
        tile.action.connect(self._on_tile)
        return tile

    def _show_full_text(self, entry) -> None:
        dlg = AppDialog(self, "Full text", min_width=560, min_height=420, width=620, height=500)
        body = QPlainTextEdit(entry.text or "")
        body.setReadOnly(True)
        body.setMinimumHeight(240)
        dlg.body.addWidget(body)
        if entry.kind in ("dictation", "dictation_edit"):
            summ = w.secondary("Summarize")
            summ.clicked.connect(lambda: (self.history_action.emit("summarize", entry.id), dlg.accept()))
            dlg.add_button(summ)
        if entry.kind in ("edit", "dictation_edit") and entry.before_text:
            undo = w.secondary("Undo voice edit")
            undo.clicked.connect(lambda: (self.history_action.emit("undo_edit", entry.id), dlg.accept()))
            dlg.add_button(undo)
        dlg.add_ok("Close")
        dlg.exec()

    def _on_tile(self, action: str, entry_id: str) -> None:
        entry = next((e for e in self.history_entries if e.id == entry_id), None)
        if action == "full_text":
            if entry is None:
                return
            self._show_full_text(entry)
            return
        if action == "voice":
            if entry is not None:
                self._pick_voice_once(entry)
            return
        if action == "delete":
            if not confirm_delete(self, "Delete this entry",
                                  "Delete this history entry? The text and any saved recording will be removed."):
                return
        if action == "delete_audio":
            if not confirm_delete(self, "Delete voice note",
                                  "Delete the recorded audio for this entry?"):
                return
        if action == "save" and entry is not None and entry.saved:
            import time as _time
            if _time.time() - entry.created > 24 * 3600:
                if not confirm(self, "Unsave this entry",
                               "This entry is older than 24 hours. Unsaving it deletes it permanently, with no undo.",
                               confirm_label="Unsave", danger=True):
                    return
        self.history_action.emit(action, entry_id)

    def _confirm_clear(self) -> None:
        if confirm(self, "Clear history",
                   "Clear unsaved history? Saved entries are never wiped. Save anything you want to keep first.",
                   confirm_label="Clear history", danger=True,
                   extra_note="Saved items stay. This cannot be undone for unsaved entries."):
            self.clear_history.emit()

    def set_playing(self, entry_id: str, paused: bool = False) -> None:
        self._playing_id = entry_id
        self._playing_paused = bool(paused)
        self._rebuild_history()

    def _pick_voice_once(self, entry) -> None:
        """Read with a different voice: pick one for this read only; the saved voice stays."""
        dlg = AppDialog(self, "Read with a different voice", min_width=600, width=640, height=380)
        dlg.body.addWidget(w.muted("Pick a voice for this one read. Your Read Aloud voice stays as it is."))
        lang = (entry.extra or {}).get("language") or self.settings.tts_language
        picker = w.VoicePicker(self.settings, persist=False, language=lang if lang != "auto" else "en-IN")
        picker.sample.connect(self.sample.emit)
        dlg.body.addWidget(picker)
        dlg.add_stretch()
        dlg.add_cancel()
        dlg.add_ok("Read")
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        model, language, voice = picker.choice()
        self.history_action.emit(f"voice:{model}|{language}|{voice}", entry.id)

    # ------------------------------------------------------------ Dictionary
    def _dictionary(self) -> QWidget:
        s = self.settings
        page, lay = self._page(
            "Dictionary",
            "Teach Kyenote the names, terms and spellings you care about. It will use them the next time you dictate.",
        )
        # Final build (Rohith): no "Transformers" section; Snippets and Magic Words are their own tabs.
        words_tab, snippets_tab, magic_tab = self._tabbed(lay, "dictionary", ["Words", "Snippets", "Magic Words"])
        # v5 (Rohith): one page. UI2: "Words" (the dictionary) and "Transformers" (Snippets and
        # Magic Words) are two tabs, with one shared "Test your dictionary" box below them.
        add_word = w.primary("Add a word")
        add_word.setFixedHeight(28)
        self._button_icon(add_word, "plus")
        add_word.clicked.connect(self._add_word_dialog)
        add_spell = w.ghost("Correct a spelling", 28)
        add_spell.clicked.connect(self._add_spelling_dialog)
        btns = QWidget()
        br = QHBoxLayout(btns)
        br.setContentsMargins(0, 0, 0, 0)
        br.setSpacing(6)
        br.addWidget(add_word)
        br.addWidget(add_spell)
        words = self._card("Words", "book", spacing=6, right=btns)
        self.words_heading = words.head.label
        self.words_heading.setObjectName("dictWordsHeading")
        # Beta: the dictionary shows the newest words under "Recent words"; View all has
        # the full list with the filter and sort.
        head = QHBoxLayout()
        head.setContentsMargins(0, 8, 0, 0)
        head.addWidget(w.h3("Recent words"))
        head.addStretch(1)
        self.dict_view_all = w.link("View all", 12)
        self.dict_view_all.clicked.connect(self._view_all_dictionary)
        head.addWidget(self.dict_view_all)
        words.body.addLayout(head)
        self.dict_filter = w.Combo([("all", "All"), ("word", "Words"), ("spelling", "Spellings")], "all")
        self.dict_sort = w.Combo(
            [("newest", "Newest"), ("oldest", "Oldest"), ("alpha", "Alphabetical")], "newest"
        )
        self.dict_filter.hide()
        self.dict_sort.hide()
        self._dict_all_rebuild = None
        self.dict_list = QGridLayout()
        self.dict_list.setHorizontalSpacing(28)
        self.dict_list.setVerticalSpacing(0)
        self.dict_list.setColumnStretch(0, 1)
        self.dict_list.setColumnStretch(1, 1)
        words.body.addLayout(self.dict_list)
        words.body.addStretch(1)
        words_tab.addWidget(words, 1)

        # The older Words-only test box (dictionary hits only). Kept, hidden: the shared box
        # below runs the full dictation steps, dictionary fixes included.
        legacy = QWidget()
        ll = QVBoxLayout(legacy)
        ll.setContentsMargins(0, 0, 0, 0)
        self.dict_test = QPlainTextEdit()
        self.dict_test.setPlaceholderText("Try dictating a word from your dictionary")
        from PySide6.QtGui import QKeySequence, QShortcut
        for keys in ("Ctrl+Return", "Ctrl+Enter"):
            sc = QShortcut(QKeySequence(keys), self.dict_test)
            sc.activated.connect(self._test_dictionary)
        ll.addWidget(self.dict_test)
        self.dict_hold = w.HoldButton("Hold to talk")
        self.dict_hold.held.connect(lambda down: self._hold_into(self.dict_test, down))
        ll.addLayout(w.hold_row(self.dict_hold, self.dict_test, lambda: self.dict_test_result.hide()))
        self.dict_test_result = w.label("", 14, t.P.ink, "normal", True)
        self.dict_test_result.setTextFormat(Qt.TextFormat.RichText)
        self.dict_test_result.hide()
        ll.addWidget(self.dict_test_result)
        # Compatibility fields used by the smoke test
        self.dict_word = QLineEdit()
        self.dict_sounds = QLineEdit()
        ll.addWidget(self.dict_word)
        ll.addWidget(self.dict_sounds)
        self.dict_word.hide()
        self.dict_sounds.hide()
        legacy.hide()
        self.dict_legacy_test = legacy
        words_tab.addWidget(legacy)

        self._transformers_into(snippets_tab, magic_tab)
        self._transformer_test_card(lay)
        self._rebuild_dictionary()
        return page

    def _test_dictionary(self) -> None:
        import html
        from kyenote.dictionary import apply_corrections
        text = self.dict_test.toPlainText().strip()
        if not text:
            self.dict_test_result.setText(f'<span style="color:{t.P.danger};">{EMPTY_ERROR}</span>')
            self.dict_test_result.show()
            return
        fixed, count = apply_corrections(text, self.settings.dictionary or [])
        used = self._dictionary_words_in(fixed)
        if used and (not count or fixed == text):
            msg = (f'<span style="color:{t.P.ok};">Found your dictionary word'
                   + ("" if len(used) == 1 else "s") + f':</span> <b>{html.escape(", ".join(used))}</b>')
        elif not count or fixed == text:
            msg = (f'<span style="color:{t.P.muted};">No changes. Nothing in your dictionary matches this.'
                   " Add the word or spelling above, then test again.</span>")
        else:
            msg = (f'<span style="color:{t.P.muted};">Kyenote will write:</span><br>'
                   f'<b>{html.escape(fixed)}</b><br>'
                   f'<span style="color:{t.P.muted};">{count} fix' + ("" if count == 1 else "es") + "</span>")
        self.dict_test_result.setText(msg)
        self.dict_test_result.show()

    def _dictionary_words_in(self, text: str) -> list[str]:
        """Dictionary words (or corrections) that appear in `text`, case-insensitive."""
        import re as _re
        found: list[str] = []
        low = (text or "").casefold()
        for entry in self.settings.dictionary or []:
            word = str(entry.get("correction") or entry.get("word") or "").strip()
            if word and word not in found and _re.search(r"(?<!\w)" + _re.escape(word.casefold()) + r"(?!\w)", low):
                found.append(word)
        return found

    def _sounds_like_problem(self, values: dict, *, word_key: str = "word") -> str | None:
        """Inline message when the Sounds like field lists more than five spellings."""
        sounds = [part.strip() for part in (values.get("sounds") or "").split(",") if part.strip()]
        if sounds_like_too_many(sounds, word=values.get(word_key) or ""):
            return SOUNDS_LIKE_LIMIT_MESSAGE
        return None

    def _add_word_dialog(self) -> None:
        result = prompt_fields(
            self,
            "Add a word",
            [
                ("word", "Word or name", "", "Spell it exactly as it should appear"),
                ("sounds", "Sounds like (optional)", "", "Comma-separated alternatives, up to 5"),
            ],
            ok_label="Add",
            validate=self._sounds_like_problem,
        )
        if not result or not result["word"]:
            return
        sounds = [s.strip() for s in result["sounds"].split(",") if s.strip()]
        self._commit_dict_entry({"kind": "word", "word": result["word"], "sounds_like": sounds})

    def _add_spelling_dialog(self) -> None:
        result = prompt_fields(
            self,
            "Correct a spelling",
            [
                ("heard", "Heard as", "", "The wrong spelling Kyenote might write"),
                ("should", "Should be", "", "The correct spelling"),
            ],
            ok_label="Add",
        )
        if not result or not result["heard"] or not result["should"]:
            return
        self._commit_dict_entry({
            "kind": "spelling",
            "misspelling": result["heard"],
            "correction": result["should"],
            "word": result["should"],
        })

    def _commit_dict_entry(self, entry: dict) -> None:
        from kyenote.dictionary import new_entry
        items = list(self.settings.dictionary or [])
        items.append(new_entry(
            entry.get("kind") or "word",
            word=entry.get("word") or "",
            misspelling=entry.get("misspelling") or "",
            correction=entry.get("correction") or "",
            sounds_like=entry.get("sounds_like") or [],
        ))
        self.settings.dictionary = items
        self.changed.emit()
        self._rebuild_dictionary()

    def _add_word(self) -> None:
        # Kept for smoke / older hooks that fill hidden fields and call this.
        word = self.dict_word.text().strip()
        if not word:
            return
        sounds = [s.strip() for s in self.dict_sounds.text().split(",") if s.strip()]
        self._commit_dict_entry({"kind": "word", "word": word, "sounds_like": sounds})
        self.dict_word.clear()
        self.dict_sounds.clear()

    DICT_RECENTS = 8

    def _rebuild_dictionary(self) -> None:
        items = list(self.settings.dictionary or [])
        w.clear_layout(self.dict_list)
        if not items:
            self.dict_list.addWidget(w.muted("Nothing in the dictionary yet."))
        else:
            self._dict_rows(self.dict_list, list(reversed(items))[: self.DICT_RECENTS])
        if hasattr(self, "dict_view_all"):
            self.dict_view_all.setText(f"View all ({len(items)})" if items else "View all")
            self.dict_view_all.setVisible(bool(items))
        if getattr(self, "_dict_all_rebuild", None):
            self._dict_all_rebuild()

    def _filtered_dictionary(self) -> list[dict]:
        items = list(self.settings.dictionary or [])
        kind = self.dict_filter.value() if hasattr(self, "dict_filter") else "all"
        if kind == "word":
            items = [e for e in items if (e.get("kind") or "word") == "word" and not e.get("misspelling")]
        elif kind == "spelling":
            items = [e for e in items if e.get("kind") == "spelling" or e.get("misspelling")]
        sort = self.dict_sort.value() if hasattr(self, "dict_sort") else "newest"
        if sort == "alpha":
            items = sorted(items, key=lambda e: (e.get("word") or e.get("correction") or e.get("misspelling") or "").casefold())
        elif sort == "oldest":
            items = list(items)
        else:
            items = list(reversed(items))
        return items

    def _view_all_dictionary(self) -> None:
        dlg = AppDialog(self, "Your dictionary", min_width=600, min_height=480, width=660, height=600)
        dlg.set_subtitle("Every word and spelling. Filter, sort, edit or delete.")
        row = QHBoxLayout()
        filt = w.Combo([("all", "All"), ("word", "Words"), ("spelling", "Spellings")], self.dict_filter.value())
        sort = w.Combo([("newest", "Newest"), ("oldest", "Oldest"), ("alpha", "Alphabetical")], self.dict_sort.value())
        row.addWidget(w.label("Filter", 13, t.P.muted, "medium", False))
        row.addWidget(filt)
        row.addWidget(w.label("Sort", 13, t.P.muted, "medium", False))
        row.addWidget(sort)
        row.addStretch(1)
        dlg.body.addLayout(row)
        holder = QVBoxLayout()
        inner = QWidget()
        inner.setLayout(holder)
        dlg.body.addWidget(w.scroll(inner), 1)

        def rebuild() -> None:
            w.clear_layout(holder)
            items = self._filtered_dictionary_with(filt.value(), sort.value())
            if not items:
                holder.addWidget(w.muted("Nothing here yet."))
            else:
                self._dict_rows(holder, items)
            holder.addStretch(1)

        filt.currentIndexChanged.connect(lambda _i: rebuild())
        sort.currentIndexChanged.connect(lambda _i: rebuild())
        self._dict_all_rebuild = rebuild
        rebuild()
        dlg.add_ok("Close")
        try:
            dlg.exec()
        finally:
            self._dict_all_rebuild = None

    def _filtered_dictionary_with(self, kind: str, sort: str) -> list[dict]:
        self.dict_filter.blockSignals(True)
        self.dict_sort.blockSignals(True)
        try:
            self.dict_filter.set_value(kind)
            self.dict_sort.set_value(sort)
            return self._filtered_dictionary()
        finally:
            self.dict_filter.blockSignals(False)
            self.dict_sort.blockSignals(False)

    def _dict_rows(self, layout, items: list[dict]) -> None:
        grid = isinstance(layout, QGridLayout)
        for i, entry in enumerate(items):
            if entry.get("kind") == "spelling" or entry.get("misspelling"):
                label_txt = f"{entry.get('misspelling') or ''}  →  {entry.get('correction') or entry.get('word') or ''}"
                note = "Spelling"
            else:
                label_txt = entry.get("word") or ""
                sounds = ", ".join(entry.get("sounds_like") or [])
                note = f"Sounds like {sounds}" if sounds else "Word"
            first = i < 2 if grid else i == 0
            wrap, row = self._item(first=first, margins=(0, 7, 0, 7))
            row.setSpacing(4)
            col = QVBoxLayout()
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(1)
            col.addWidget(w.label(label_txt, 13, t.P.ink, "medium"))
            col.addWidget(w.muted(note, 11))
            row.addLayout(col, 1)
            edit = w.icon_button("pencil", "Edit", size=15, button_size=26)
            edit.clicked.connect(lambda _=False, e=entry: self._edit_dict(e))
            row.addWidget(edit)
            if is_protected_entry(entry, self._protected_names()):
                # The user's own name (from setup): kept, so it can't be deleted.
                tag = w.muted("Your name", 11)
                tag.setObjectName("dictNameTag")
                tag.setToolTip("Your first and last name stay in the Dictionary. Change them under your name in the sidebar.")
                row.addWidget(tag)
            else:
                delete = w.icon_button("trash-2", "Delete", danger=True, size=15, button_size=26)
                delete.clicked.connect(lambda _=False, e=entry: self._delete_dict(e))
                row.addWidget(delete)
            if grid:
                layout.addWidget(wrap, i // 2, i % 2)
            else:
                layout.addWidget(wrap)

    def _live_dict_entry(self, entry: dict) -> dict | None:
        items = list(self.settings.dictionary or [])
        for e in items:
            if e is entry or e == entry:
                return e
        eid = str(entry.get("id") or "")
        if eid:
            for e in items:
                if str(e.get("id") or "") == eid:
                    return e
        word = str(entry.get("word") or "").strip().casefold()
        miss = str(entry.get("misspelling") or "").strip().casefold()
        for e in items:
            if str(e.get("word") or "").strip().casefold() == word and str(e.get("misspelling") or "").strip().casefold() == miss:
                return e
        return None

    def _edit_dict(self, entry: dict) -> None:
        entry = self._live_dict_entry(entry) or entry
        items = list(self.settings.dictionary or [])
        if entry not in items:
            items.append(entry)
        if entry.get("kind") == "spelling" or entry.get("misspelling"):
            result = prompt_fields(
                self,
                "Edit spelling",
                [
                    ("heard", "Heard as", entry.get("misspelling") or "", ""),
                    ("should", "Should be", entry.get("correction") or entry.get("word") or "", ""),
                ],
                ok_label="Save",
            )
            if not result or not result["heard"] or not result["should"]:
                return
            entry["misspelling"] = result["heard"]
            entry["correction"] = result["should"]
            entry["word"] = result["should"]
            entry["kind"] = "spelling"
        else:
            result = prompt_fields(
                self,
                "Edit word",
                [
                    ("word", "Word or name", entry.get("word") or "", ""),
                    ("sounds", "Sounds like (optional)", ", ".join(entry.get("sounds_like") or []),
                     "Comma-separated alternatives, up to 5"),
                ],
                ok_label="Save",
                validate=self._sounds_like_problem,
            )
            if not result or not result["word"]:
                return
            if is_protected_entry(entry, self._protected_names()):
                result["word"] = entry.get("word") or result["word"]  # your name stays; sounds-like can change
            entry["word"] = result["word"]
            entry["sounds_like"] = clean_sounds_like(
                [part.strip() for part in result["sounds"].split(",") if part.strip()],
                word=result["word"],
            )
        self.settings.dictionary = items
        self.changed.emit()
        self._rebuild_dictionary()

    def _protected_names(self) -> set[str]:
        return protected_name_words(getattr(self.settings, "first_name", ""), getattr(self.settings, "last_name", ""))

    def _delete_dict(self, entry: dict) -> None:
        entry = self._live_dict_entry(entry) or entry
        if is_protected_entry(entry, self._protected_names()):
            return  # the user's own name can't be deleted
        label = entry.get("word") or entry.get("misspelling") or "this entry"
        if not confirm_delete(self, "Delete dictionary entry", f"Delete “{label}” from the dictionary?"):
            return
        self.settings.dictionary = remove_entry(self.settings.dictionary, entry, self._protected_names())
        self.changed.emit()
        self._rebuild_dictionary()

    def _trigger_strip(self) -> tuple[QFrame, QLabel]:
        """The "Your trigger word is ..." strip shown at the top of the Snippets and Magic Words tabs."""
        trig = QFrame()
        trig.setObjectName("trigStrip")
        tl = QHBoxLayout(trig)
        tl.setContentsMargins(12, 7, 12, 7)
        tl.setSpacing(10)
        tl.addWidget(w.label("TRIGGER WORD", 10, t.P.muted, "semibold", False))
        note = w.label(
            f"Your trigger word is “{DEFAULT_TRIGGER_WORD}”. Say it, then a snippet keyword or a Magic Word. Only the result is typed, never the trigger word.",
            12, t.P.ink, "medium", True)
        note.setObjectName("triggerWordNote")
        tl.addWidget(note, 1)
        return trig, note

    def _transformers_into(self, snippets_lay, magic_lay) -> None:
        """The Snippets and Magic Words tabs of the Dictionary page (final build: two tabs, each with
        the trigger-word strip on top; the old combined "Transformers" card is gone)."""
        self._trigger_templates: list[tuple[QLabel, str]] = []
        trig, self.trigger_note = self._trigger_strip()
        trig_magic, self.trigger_note_magic = self._trigger_strip()
        snippets_lay.addWidget(trig)
        magic_lay.addWidget(trig_magic)
        snip_card = self._card("Snippets", "zap", spacing=6)
        magic_card = self._card("Magic Words", "wand", spacing=6)
        self.snippets_card, self.magic_card = snip_card, magic_card

        # ---- 2. Snippets (left) ----
        left = QWidget()
        left.setProperty("ky_id", "snippetsSection")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(6)
        self.snippets_section = left
        self.snippets_heading = snip_card.head.label
        self.snippets_heading.setObjectName("dictSnippetsHeading")
        # Older name for the same place (show_section("transformers") lands on Snippets).
        self.transformers_heading = self.snippets_heading
        ll.addWidget(self._templ(w.muted("", 11),
                     "A keyword and the text it expands to. Saying “{t} my email” types only the expansion."))
        # v5 (Rohith): clearly examples, not working snippets: muted text and an "Example" tag.
        examples = QFrame()
        examples.setObjectName("exBox")
        examples.setProperty("ky_id", "snippetExamples")
        el = QVBoxLayout(examples)
        el.setContentsMargins(10, 7, 10, 7)
        el.setSpacing(2)
        self.snippet_examples_card = examples
        el.addWidget(w.label("Examples only (not set up)", 11, t.P.ink, "semibold"))
        self.snippet_example_lines = []
        for spoken, expansion in (
            ("{t} my email", "user@xyzmail.com"),
            ("{t} my LinkedIn", "www.linkedin.com/in/username"),
        ):
            line = self._templ(w.muted("", 11), f"Example:  {spoken}  →  {expansion}")
            line.setWordWrap(True)
            self.snippet_example_lines.append(line)
            el.addWidget(line)
        ll.addWidget(examples)
        row = QHBoxLayout()
        row.setSpacing(8)
        add = w.primary("Add new snippet")
        add.setFixedHeight(28)
        self._button_icon(add, "plus")
        add.clicked.connect(self._add_snippet)
        self.add_snippet_btn = add
        row.addWidget(add)
        row.addStretch(1)
        self.snip_sort = w.Combo(
            [("newest", "Newest"), ("oldest", "Oldest"), ("alpha", "Alphabetical")], "newest"
        )
        self.snip_sort.setFixedWidth(120)
        self.snip_sort.currentIndexChanged.connect(self._rebuild_snippets)
        row.addWidget(w.label("Sort", 11, t.P.muted, "regular", False))
        row.addWidget(self.snip_sort)
        ll.addSpacing(2)
        ll.addLayout(row)
        self.snip_list = QVBoxLayout()
        self.snip_list.setSpacing(0)
        ll.addLayout(self.snip_list)
        ll.addStretch(1)
        snip_card.body.addWidget(left, 1)

        # ---- 3. Magic Words (right) ----
        right = QWidget()
        right.setProperty("ky_id", "magicWordsSection")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)
        self.magic_section = right
        self.magic_heading = magic_card.head.label
        self.magic_heading.setObjectName("dictMagicHeading")
        rl.addWidget(w.muted(
            "A keyword plus an instruction that rewrites your words. On Add, Sarvam checks it is text-in, "
            "text-out; only workable ones are saved.", 11))
        builtins = QFrame()
        builtins.setObjectName("exBox")
        bl = QVBoxLayout(builtins)
        bl.setContentsMargins(10, 7, 10, 7)
        bl.setSpacing(2)
        bl.addWidget(w.label("Built-in (always on, nothing to set up)", 11, t.P.ink, "semibold"))
        for sample, result in (
            ("{t} write email address user at xyzmail dot com", "user@xyzmail.com"),
            ("{t} do math twenty five plus seventeen", "42"),
        ):
            bl.addWidget(self._templ(w.label("", 11, t.P.ink, "medium", True), f"{sample}  →  {result}"))
        rl.addWidget(builtins)
        # Beta: a "New Magic Word" popup like snippets. The two fields stay (hidden) and hold
        # the draft, so a rejected word reopens with what was typed.
        self.magic_key = QLineEdit()
        self.magic_key.setMinimumHeight(t.INPUT_HEIGHT)
        self._templ_placeholder(self.magic_key, "Keyword, e.g. mention (say “{t} mention”)")
        self.magic_key.hide()
        rl.addWidget(self.magic_key)
        self.magic_ins = QPlainTextEdit()
        self.magic_ins.setPlaceholderText(
            "Instruction, e.g. add @ before the word I dictate, with no space after the @ and no punctuation after the word")
        self.magic_ins.setMinimumHeight(84)
        self.magic_ins.hide()
        rl.addWidget(self.magic_ins)
        add_m = w.primary("New Magic Word")
        add_m.setFixedHeight(28)
        self._button_icon(add_m, "plus")
        add_m.clicked.connect(self._new_magic_dialog)
        self.add_magic_btn = add_m
        rl.addSpacing(2)
        rl.addWidget(add_m, 0, Qt.AlignmentFlag.AlignLeft)
        self.magic_note = w.Banner()
        rl.addWidget(self.magic_note)
        self.magic_list = QVBoxLayout()
        self.magic_list.setSpacing(0)
        rl.addLayout(self.magic_list)
        rl.addStretch(1)
        magic_card.body.addWidget(right, 1)
        snippets_lay.addWidget(snip_card, 1)
        magic_lay.addWidget(magic_card, 1)
        self._magic_pending: dict | None = None
        self._rebuild_snippets()
        self._rebuild_magic()
    def _transformer_test_card(self, lay) -> None:
        """UI2: one "Test your dictionary" box under both Dictionary tabs. It runs the same steps as
        a real dictation (Transformers, then dictionary fixes) and shows what Kyenote would write."""
        card = self._card("Test your dictionary", "flask", spacing=6)
        self.dict_test_card = card
        card.body.addWidget(w.muted(
            "Hold the button and say a phrase with the trigger word. It runs the same steps as a real "
            "dictation and shows what Kyenote would write. You can also type a phrase and press Ctrl+Enter.", 12))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.trans_test = QPlainTextEdit()
        self.trans_test.setMinimumHeight(64)
        self.trans_test.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        row.addWidget(self.trans_test, 1)
        from PySide6.QtGui import QKeySequence, QShortcut
        for keys in ("Ctrl+Return", "Ctrl+Enter"):
            sc = QShortcut(QKeySequence(keys), self.trans_test)
            sc.setContext(Qt.ShortcutContext.WidgetShortcut)
            sc.activated.connect(self._run_transformer_test)
        hold = w.HoldButton("Hold to talk")
        self._button_icon(hold, "mic")
        hold.held.connect(lambda down: self._hold_into(self.trans_test, down, clear_result=True))
        self.trans_hold = hold
        buttons = w.hold_row(hold, self.trans_test, lambda: self.trans_result.setText(""))
        side = QVBoxLayout()
        side.setSpacing(6)
        # hold_row gives [Hold] [Clear] <stretch>; stack them like the design.
        items = [buttons.takeAt(0) for _ in range(buttons.count())]
        for item in items:
            if item.widget() is not None:
                side.addWidget(item.widget())
        side.addStretch(1)
        self.trans_buttons = buttons
        row.addLayout(side)
        card.body.addSpacing(2)
        card.body.addLayout(row, 1)
        self.trans_result = w.label("", 13)
        self.trans_result.setWordWrap(True)
        self.trans_result.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        card.body.addWidget(self.trans_result)
        card.setMinimumHeight(170)
        lay.addWidget(card)
        self._refresh_trigger_texts()

    def _templ(self, label: QLabel, template: str) -> QLabel:
        self._trigger_templates.append((label, template))
        return label

    def _templ_placeholder(self, edit, template: str) -> None:
        self._trigger_templates.append((edit, template))

    def _refresh_trigger_texts(self) -> None:
        trigger = DEFAULT_TRIGGER_WORD
        for widget, template in getattr(self, "_trigger_templates", []):
            text = template.replace("{t}", trigger)
            if isinstance(widget, QLabel):
                widget.setText(text)
            else:
                widget.setPlaceholderText(text)
        if hasattr(self, "trans_test"):
            self.trans_test.setPlaceholderText(f"{trigger} my email")

    def _run_transformer_test(self) -> None:
        text = self.trans_test.toPlainText()
        if not text.strip():
            self.trans_result.setText("This can't be empty. Hold the button and say a phrase, or type one.")
            return
        self._trans_typed = text.strip()
        self.trans_result.setText("Running…")
        self.test_transformer.emit(text)

    # ---- on-screen Hold buttons for the practice boxes
    def _hold_into(self, box, down: bool, clear_result: bool = False) -> None:
        """Put the caret in this box, then behave like the dictation shortcut."""
        if down:
            if not box.hasFocus():
                box.setFocus()
                box.moveCursor(QTextCursor.MoveOperation.End)  # add after what's there
            if clear_result and hasattr(self, "trans_result"):
                self.trans_result.setText("Listening… let go when you're done.")
        elif clear_result and hasattr(self, "trans_result") and self.trans_result.text().startswith("Listening"):
            self.trans_result.setText("Writing…")
        self.hold_dictate.emit(down)

    def _hold_edit_test(self, down: bool) -> None:
        if down:
            self.edit_test.setFocus()
            if not self.edit_test.textCursor().hasSelection():
                self.edit_test.selectAll()
        self.hold_edit.emit(down)

    def dictation_landed(self, widget, raw: str, text: str) -> None:
        """A dictation went into one of this window's boxes. The Transformers box shows the result;
        the Dictionary box says which of your words were used."""
        if widget is getattr(self, "dict_test", None):
            import html
            used = self._dictionary_words_in(text)
            if used:
                msg = (f'<span style="color:{t.P.ok};">Kyenote used your dictionary:</span> '
                       f'<b>{html.escape(", ".join(used))}</b>')
            else:
                msg = (f'<span style="color:{t.P.muted};">None of your dictionary words are in this. '
                       "Try saying one of them, or add it above.</span>")
            self.dict_test_result.setText(msg)
            self.dict_test_result.show()
            return
        if widget is not getattr(self, "trans_test", None):
            return
        import html
        heard = (raw or "").strip()
        wrote = (text or "").strip()
        if heard and heard.rstrip(".").lower() != wrote.rstrip(".").lower():
            msg = (f'<span style="color:{t.P.muted};">You said:</span> {html.escape(heard)}<br>'
                   f'<span style="color:{t.P.muted};">Kyenote wrote:</span> <b>{html.escape(wrote)}</b>')
        else:
            msg = (f'<b>{html.escape(wrote)}</b><br><span style="color:{t.P.muted};">No Transformer changed this. '
                   "Say the trigger word, then a snippet keyword or Magic Word.</span>")
        used = self._dictionary_words_in(wrote)
        if used:
            # UI2: one shared test box, so also say which of your dictionary words it used.
            msg += (f'<br><span style="color:{t.P.ok};">Kyenote used your dictionary:</span> '
                    f'<b>{html.escape(", ".join(used))}</b>')
        self.trans_result.setTextFormat(Qt.TextFormat.RichText)
        self.trans_result.setText(msg)

    def _snippet_dialog(self, title: str, keyword: str = "", expansion: str = "",
                        editing: dict | None = None) -> dict | None:
        """Keyword plus a large, scrollable expansion box (used for Add and Edit)."""
        dlg = AppDialog(self, title, min_width=560, min_height=460, width=620, height=520)
        trigger = DEFAULT_TRIGGER_WORD
        dlg.set_subtitle(f"Say “{trigger} <keyword>” anywhere in a sentence and Kyenote types the expansion instead.")
        dlg.body.addWidget(w.label("Keyword", 13, t.P.muted, "medium"))
        key = QLineEdit(keyword)
        key.setPlaceholderText("For example: my address")
        key.setMinimumHeight(t.INPUT_HEIGHT)
        key.setFont(t.sans(14))
        dlg.body.addWidget(key)
        dlg.body.addWidget(w.label("Expands to", 13, t.P.muted, "medium"))
        body = QPlainTextEdit(expansion)
        body.setPlaceholderText("The full text, e.g. your address on several lines")
        body.setFont(t.sans(14))
        body.setMinimumHeight(170)
        body.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        dlg.body.addWidget(body, 1)
        key.setFocus()

        def check():
            k, x = key.text().strip(), body.toPlainText().strip()
            if not k or not x:
                (key if not k else body).setFocus()
                return "This can't be empty."
            for item in self.settings.snippets or []:
                if item is not editing and str(item.get("trigger") or "").strip().casefold() == k.casefold():
                    return f"You already have a snippet called “{k}”."
            return None

        dlg.set_validator(check)
        dlg.add_cancel()
        dlg.add_ok("Save")
        self._snippet_dlg = dlg
        try:
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return None
        finally:
            self._snippet_dlg = None
        return {"trigger": key.text().strip(), "expansion": body.toPlainText().strip()}

    def _add_snippet(self) -> None:
        result = self._snippet_dialog("Add new snippet")
        if not result:
            return
        item = {**result, "created": __import__("time").time()}
        self.settings.snippets = list(self.settings.snippets) + [item]
        self.changed.emit()
        self._rebuild_snippets()

    def _rebuild_snippets(self) -> None:
        w.clear_layout(self.snip_list)
        items = list(self.settings.snippets or [])
        sort = self.snip_sort.value() if hasattr(self, "snip_sort") else "newest"
        if sort == "oldest":
            items.sort(key=lambda e: e.get("created") or 0)
        elif sort == "alpha":
            items.sort(key=lambda e: str(e.get("trigger") or "").casefold())
        else:
            items.sort(key=lambda e: e.get("created") or 0, reverse=True)
        if not items:
            self.snip_list.addWidget(w.label(
                "No snippets yet. Add your own with “Add new snippet”, e.g. keyword “my email” → your email address.",
                11, "faint"))
            return
        for n, item in enumerate(items):
            card, row = self._item(first=n == 0, margins=(0, 5, 0, 5))
            row.setSpacing(4)
            col = QVBoxLayout()
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(1)
            col.addWidget(w.label(item.get("trigger") or "", 13, t.P.ink, "semibold"))
            expansion = str(item.get("expansion") or "")
            shown = expansion if len(expansion) <= 160 else expansion[:157] + "…"
            col.addWidget(w.muted(shown, 11))
            row.addLayout(col, 1)
            edit = w.icon_button("pencil", "Edit snippet", size=15, button_size=26)
            edit.clicked.connect(lambda _=False, it=item: self._edit_snip(it))
            delete = w.icon_button("trash-2", "Delete snippet", danger=True, size=15, button_size=26)
            delete.clicked.connect(lambda _=False, it=item: self._delete_snip(it))
            row.addWidget(edit, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(delete, 0, Qt.AlignmentFlag.AlignTop)
            self.snip_list.addWidget(card)

    def _live_snippet(self, item: dict) -> dict | None:
        """The snippet currently in settings that matches `item`.

        Saves run settings.normalised(), which used to replace every snippet with a
        new dict. Edit/Delete held the old object, so they looked like they did nothing.
        """
        items = list(self.settings.snippets or [])
        for s in items:
            if s is item or s == item:
                return s
        key = str(item.get("trigger") or "").strip().casefold()
        if not key:
            return None
        for s in items:
            if str(s.get("trigger") or "").strip().casefold() == key:
                return s
        return None

    def _edit_snip(self, item: dict) -> None:
        live = self._live_snippet(item) or item
        result = self._snippet_dialog("Edit snippet", live.get("trigger") or "", live.get("expansion") or "", editing=live)
        if not result:
            return
        live = self._live_snippet(live) or live
        live["trigger"] = result["trigger"]
        live["expansion"] = result["expansion"]
        # Make sure the live dict is the one in settings (it may have been a leftover object).
        snippets = list(self.settings.snippets or [])
        if live not in snippets:
            snippets = [s for s in snippets
                        if str(s.get("trigger") or "").strip().casefold() != result["trigger"].casefold()]
            snippets.append(live)
        self.settings.snippets = snippets
        self.changed.emit()
        self._rebuild_snippets()

    def _delete_snip(self, item: dict) -> None:
        live = self._live_snippet(item) or item
        if not confirm_delete(self, "Delete snippet",
                              f"Delete the snippet “{live.get('trigger') or ''}”?"):
            return
        key = str(live.get("trigger") or item.get("trigger") or "").strip().casefold()
        self.settings.snippets = [
            s for s in (self.settings.snippets or [])
            if s is not live and s != live
            and str(s.get("trigger") or "").strip().casefold() != key
        ]
        self.changed.emit()
        self._rebuild_snippets()

    def _magic_dialog(self, title: str, keyword: str = "", instruction: str = "", note: str = "") -> dict | None:
        dlg = AppDialog(self, title, min_width=560, min_height=440, width=620, height=500)
        trigger = DEFAULT_TRIGGER_WORD
        dlg.set_subtitle(note or f"Say “{trigger} <keyword>” after a sentence and Kyenote rewrites it with "
                                 "your instruction. Sarvam checks it is text-in, text-out before it's saved.")
        dlg.body.addWidget(w.label("Keyword", 13, t.P.muted, "medium"))
        key = QLineEdit(keyword)
        key.setPlaceholderText(f"For example: mention  (you say “{trigger} mention”)")
        key.setMinimumHeight(t.INPUT_HEIGHT)
        key.setFont(t.sans(14))
        dlg.body.addWidget(key)
        dlg.body.addWidget(w.label("Instruction", 13, t.P.muted, "medium"))
        body = QPlainTextEdit(instruction)
        body.setPlaceholderText("For example: add @ before the word I dictate, with no space after the @ "
                                "and no punctuation after the word")
        body.setFont(t.sans(14))
        body.setMinimumHeight(140)
        dlg.body.addWidget(body, 1)
        key.setFocus()

        def check():
            k, x = key.text().strip(), body.toPlainText().strip()
            if not k or not x:
                (key if not k else body).setFocus()
                return "This can't be empty. Add a keyword and an instruction."
            for m in self.settings.magic_words or []:
                if str(m.get("keyword") or "").casefold() == k.casefold() and not m.get("pending"):
                    return f"You already have a Magic Word called “{k}”."
            return None

        dlg.set_validator(check)
        dlg.add_cancel()
        dlg.add_ok("Check and save")
        self._magic_dlg = dlg
        try:
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return None
        finally:
            self._magic_dlg = None
        return {"keyword": key.text().strip(), "instruction": body.toPlainText().strip()}

    def _new_magic_dialog(self) -> None:
        note = ""
        if self.magic_key.text().strip() and getattr(self, "_magic_rejected", ""):
            note = f"Not saved last time: {self._magic_rejected}"
        result = self._magic_dialog("New Magic Word", self.magic_key.text(), self.magic_ins.toPlainText(), note)
        if not result:
            return
        self.magic_key.setText(result["keyword"])
        self.magic_ins.setPlainText(result["instruction"])
        self._add_magic()

    def _add_magic(self) -> None:
        key = self.magic_key.text().strip()
        ins = self.magic_ins.toPlainText().strip()
        if not key or not ins:
            self.magic_note.show_text("This can't be empty. Add a keyword and an instruction.", "error")
            (self.magic_key if not key else self.magic_ins).setFocus()
            return
        clash = [m for m in (self.settings.magic_words or [])
                 if str(m.get("keyword") or "").casefold() == key.casefold() and not m.get("pending")]
        if clash:
            self.magic_note.show_text(f"You already have a Magic Word called “{key}”.", "error")
            return
        self._start_magic_judge({"mode": "add", "keyword": key, "instruction": ins, "item": None})

    def _start_magic_judge(self, pending: dict) -> None:
        self._magic_pending = pending
        self.add_magic_btn.setEnabled(False)
        self.magic_note.show_text(f"Checking “{pending['keyword']}” with Sarvam…", "info")
        self.test_transformer.emit(f"__judge__\n{pending['keyword']}\n{pending['instruction']}")

    def magic_judged(self, keyword: str, ok: bool, reason: str) -> None:
        """Called by the app with Sarvam's verdict. Save (and clear) only if accepted."""
        pending = getattr(self, "_magic_pending", None)
        self._magic_pending = None
        if hasattr(self, "add_magic_btn"):
            self.add_magic_btn.setEnabled(True)
        reason = (reason or "").strip()
        if pending is None or pending.get("keyword") != keyword:
            if reason:
                self.magic_note.show_text(reason, "ok" if ok else "error")
            return
        if not ok:
            # Keep the text so it can be fixed; say why.
            self._magic_rejected = reason or "Sarvam says this one is not a text-to-text instruction."
            self.magic_note.show_text(
                f"Not saved: {self._magic_rejected} Press New Magic Word to fix it.", "error")
            if pending["mode"] == "edit":
                self._edit_magic(pending["item"], pending["keyword"], pending["instruction"])
            return
        item = pending.get("item")
        if pending["mode"] == "edit" and item is not None:
            item["keyword"] = pending["keyword"]
            item["instruction"] = pending["instruction"]
            item["feasible"] = True
            item.pop("pending", None)
        else:
            self.settings.magic_words = [m for m in (self.settings.magic_words or []) if not m.get("pending")] + [{
                "kind": "magic", "keyword": pending["keyword"], "instruction": pending["instruction"],
                "feasible": True, "created": __import__("time").time(),
            }]
            self.magic_key.clear()
            self.magic_ins.clear()
            self._magic_rejected = ""
        note = f"Saved “{pending['keyword']}”."
        if reason:
            note += f" {reason}"
        self.magic_note.show_text(note, "ok")
        self.changed.emit()
        self._rebuild_magic()

    def _rebuild_magic(self) -> None:
        w.clear_layout(self.magic_list)
        items = [m for m in (self.settings.magic_words or []) if not m.get("pending")]
        if not items:
            self.magic_list.addWidget(w.label(
                "No custom Magic Words yet. Add your own, e.g. keyword “formal” → “rewrite this as a polite email”.",
                11, "faint"))
            return
        for n, item in enumerate(items):
            card, row = self._item(first=n == 0, margins=(0, 5, 0, 5))
            row.setSpacing(4)
            col = QVBoxLayout()
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(1)
            col.addWidget(w.label(item.get("keyword") or "", 13, t.P.ink, "semibold"))
            col.addWidget(w.muted(item.get("instruction") or "", 11))
            row.addLayout(col, 1)
            edit = w.icon_button("pencil", "Edit Magic Word", size=15, button_size=26)
            edit.clicked.connect(lambda _=False, it=item: self._edit_magic(it))
            delete = w.icon_button("trash-2", "Delete Magic Word", danger=True, size=15, button_size=26)
            delete.clicked.connect(lambda _=False, it=item: self._delete_magic(it))
            row.addWidget(edit, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(delete, 0, Qt.AlignmentFlag.AlignTop)
            self.magic_list.addWidget(card)

    def _live_magic(self, item: dict) -> dict | None:
        items = [m for m in (self.settings.magic_words or []) if isinstance(m, dict) and not m.get("pending")]
        for m in items:
            if m is item or m == item:
                return m
        key = str(item.get("keyword") or "").strip().casefold()
        if not key:
            return None
        for m in items:
            if str(m.get("keyword") or "").strip().casefold() == key:
                return m
        return None

    def _edit_magic(self, item: dict, keyword: str | None = None, instruction: str | None = None) -> None:
        live = self._live_magic(item) or item
        result = prompt_fields(
            self,
            "Edit Magic Word",
            [
                ("keyword", "Keyword", keyword if keyword is not None else (live.get("keyword") or ""), ""),
                ("instruction", "Instruction", instruction if instruction is not None else (live.get("instruction") or ""), ""),
            ],
            ok_label="Check and save",
        )
        if not result:
            return
        live = self._live_magic(live) or live
        if result["keyword"] == live.get("keyword") and result["instruction"] == live.get("instruction"):
            return
        self._start_magic_judge({"mode": "edit", "keyword": result["keyword"],
                                 "instruction": result["instruction"], "item": live})

    def _delete_magic(self, item: dict) -> None:
        live = self._live_magic(item) or item
        if not confirm_delete(self, "Delete Magic Word",
                              f"Delete the Magic Word “{live.get('keyword') or ''}”?"):
            return
        key = str(live.get("keyword") or item.get("keyword") or "").strip().casefold()
        self.settings.magic_words = [
            m for m in (self.settings.magic_words or [])
            if m is not live and m != live
            and str(m.get("keyword") or "").strip().casefold() != key
        ]
        self.changed.emit()
        self._rebuild_magic()

    def set_transformer_result(self, text: str, ok: bool = True) -> None:
        if not hasattr(self, "trans_result"):
            return
        typed = getattr(self, "_trans_typed", "")
        self.trans_result.setTextFormat(Qt.TextFormat.PlainText)
        if ok and typed and (text or "").strip().rstrip(".").lower() == typed.rstrip(".").lower():
            text = f"{text}\nNo Transformer changed this. Start with the trigger word, then a snippet keyword or Magic Word."
        self.trans_result.setText(text)

    # ------------------------------------------------------------ Clipboard
    def _clipboard(self) -> QWidget:
        page, lay = self._page(
            "Clipboard",
            "Text Kyenote couldn't paste stays here for 24 hours, so you can copy it again.",
        )
        lay.addSpacing(4)
        self.clip_list = QVBoxLayout()
        self.clip_list.setSpacing(8)
        lay.addLayout(self.clip_list)
        lay.addStretch(1)
        return page

    def set_clips(self, entries) -> None:
        self.clip_entries = list(entries or [])
        if hasattr(self, "clip_list"):
            w.clear_layout(self.clip_list)
            if not self.clip_entries:
                self.clip_list.addWidget(w.muted("The clipboard is empty."))
            else:
                for entry in self.clip_entries[:50]:
                    self.clip_list.addWidget(self._clip_row(entry))
        if hasattr(self, "home_clips"):
            w.clear_layout(self.home_clips)
            preview = self.clip_entries[:3]
            if not preview:
                self.home_clips.addWidget(w.muted(
                    "Nothing on the clipboard yet. Dictations that can't be pasted land here for 24 hours.", 12
                ))
            else:
                for i, entry in enumerate(preview):
                    self.home_clips.addWidget(self._clip_row(entry, compact=True, first=i == 0))

    def _clip_row(self, entry, compact: bool = False, first: bool = False) -> QWidget:
        text = (entry.text or "").strip() or "(empty)"
        preview = text.splitlines()[0][:180]
        if compact:
            # Home: a plain row (hairline above), text then Copy / Delete icons.
            card, row = self._item(first=first, margins=(0, 5, 0, 5))
            row.setSpacing(8)
            row.addWidget(w.ElideLabel(preview, 13), 1)
            copy = w.icon_button("copy", "Copy", size=15, button_size=24)
        else:
            card = w.Card(padding=10, spacing=4)
            card.setProperty("ky_tint", "entry")
            card.body.setContentsMargins(14, 9, 12, 9)
            row = QHBoxLayout()
            row.setSpacing(12)
            col = QVBoxLayout()
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(2)
            col.addWidget(w.label(preview, 13, t.P.ink, "regular"))
            if len(text) > len(preview):
                col.addWidget(w.muted("Full text is kept — copy to see all of it.", 11))
            row.addLayout(col, 1)
            copy = w.ghost("Copy", 28)
            copy.setProperty("ky_small", True)
            from PySide6.QtCore import QSize
            from kyenote.ui import icons
            copy.setIcon(icons.qicon("copy", 14, t.P.ink))
            copy.setIconSize(QSize(14, 14))
            copy.setToolTip("Copy")
            card.body.addLayout(row)
        copy.clicked.connect(lambda _=False, i=entry.id: self.clip_action.emit("copy", i))
        remove = w.icon_button("trash-2", "Delete", danger=True, size=15, button_size=26 if not compact else 24)
        remove.clicked.connect(lambda _=False, i=entry.id: self._confirm_clip_delete(i))
        row.addWidget(copy, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(remove, 0, Qt.AlignmentFlag.AlignVCenter)
        return card

    def _confirm_clip_delete(self, entry_id: str) -> None:
        if confirm_delete(self, "Delete clipboard item", "Delete this clipboard item?"):
            self.clip_action.emit("remove", entry_id)

    def _insights(self) -> QWidget:
        page, lay = self._page("Insights", "Just your own use — no comparisons to anyone else.")
        overview, daily, sarvam = self._tabbed(
            lay, "insights", ["Overview", "Daily usage and apps", "Sarvam and storage"], in_header=True)

        # ---------------- Overview
        self._ins_section(overview, "Your voice at work", "mic")
        grid = QGridLayout()
        grid.setSpacing(10)
        self.ins_wpm = w.StatCard("Speed", "0", "spoken words per minute")
        self.ins_wpm.value.setFont(t.heading(t.TYPE_STAT))
        self.ins_words = w.StatCard("Total words dictated", "0", "all time")
        self.ins_words.value.setFont(t.heading(t.TYPE_STAT))
        self.ins_fixes = w.StatCard("Fixes made", "0", "0 words corrected  ·  0 dictionary fixes")
        self.ins_streak = w.StatCard("Streak", "0 days", "days in a row")
        self.ins_streak.note.setTextFormat(Qt.TextFormat.RichText)
        for i, card in enumerate((self.ins_wpm, self.ins_words, self.ins_fixes, self.ins_streak)):
            card.note.setFont(t.sans(11))
            card.caption.setFont(t.sans(11))
            grid.addWidget(card, 0, i)
        overview.addLayout(grid)

        self._ins_section(overview, "Activity", "chart", "Time spent each day. The dashed line is your daily average.")
        row = QHBoxLayout()
        row.setSpacing(12)
        self.act_dict = self._chart_card("Dictation & voice edit", "bar", "dict")
        self.act_read = self._chart_card("Read aloud", "bar", "read")
        row.addWidget(self.act_dict["card"], 1)
        row.addWidget(self.act_read["card"], 1)
        overview.addLayout(row)
        overview.addStretch(1)

        # ---------------- Daily usage and apps
        self._ins_section(daily, "Daily usage", "chart", "Minutes on each day. Darker means more use.")
        row = QHBoxLayout()
        row.setSpacing(12)
        self.day_dict = self._chart_card("Dictation & voice edit", "heat", "dict")
        self.day_read = self._chart_card("Read aloud", "heat", "read")
        row.addWidget(self.day_dict["card"], 1)
        row.addWidget(self.day_read["card"], 1)
        daily.addLayout(row)
        # v3 names, kept for scripts and tests
        self.chart_range = self.act_dict["range"]
        self.bar_chart = self.act_dict["chart"]
        self.heatmap = self.day_dict["chart"]

        self._ins_section(daily, "Where you used your voice", "pointer")
        apps = w.Card(padding=12, spacing=0)
        apps.body.setContentsMargins(15, 8, 15, 8)
        self.app_bars = QVBoxLayout()
        self.app_bars.setSpacing(0)
        apps.body.addLayout(self.app_bars)
        daily.addWidget(apps)
        daily.addStretch(1)

        # ---------------- Sarvam and storage
        cols = QHBoxLayout()
        cols.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(10)
        right = QVBoxLayout()
        right.setSpacing(10)
        cols.addLayout(left, 135)
        cols.addLayout(right, 100)
        sarvam.addLayout(cols)
        sarvam.addStretch(1)
        # Beta: Sarvam usage moved here from Settings (key and billing stay in Settings).
        self._ins_section(left, "Sarvam", "key")
        left.addWidget(w.muted("Estimated from what Kyenote sent on this PC, at Sarvam's list prices. "
                               "Not a bill: your Sarvam dashboard is the real number.", 12))
        grid = QGridLayout()
        grid.setSpacing(10)
        self.usage_card = w.StatCard("Sarvam usage (estimate)", "₹0.00", "Local counter, not a bill.")
        self.usage_detail = w.StatCard("This install", "0 min", "dictated  ·  0 characters read")
        for card in (self.usage_card, self.usage_detail):
            card.note.setFont(t.sans(11))
            card.caption.setFont(t.sans(11))
        grid.addWidget(self.usage_card, 0, 0)
        grid.addWidget(self.usage_detail, 0, 1)
        left.addLayout(grid)
        self.usage_label = w.muted("")
        self.usage_label.hide()  # the cards above say the same (kept for older scripts)
        left.addWidget(self.usage_label)
        feat = w.Card(padding=12, spacing=6)
        feat.body.setContentsMargins(15, 12, 15, 12)
        feat.body.addWidget(w.h3("Credit used by feature (estimate)"))
        self.usage_features = QGridLayout()
        self.usage_features.setHorizontalSpacing(10)
        self.usage_features.setVerticalSpacing(4)
        feat.body.addLayout(self.usage_features)
        feat.body.addWidget(w.label("Counted since this beta was installed; older use is under its total only.",
                                    11, "faint"))
        left.addWidget(feat)
        left.addStretch(1)

        self._ins_section(right, "Remaining Sarvam credit", "info")
        right.addWidget(self._credit_card(compact_links=True))
        self._ins_section(right, "Storage used by recordings", "folder")
        store = w.Card(padding=12, spacing=8)
        store.body.setContentsMargins(15, 12, 15, 12)
        sg = QGridLayout()
        sg.setHorizontalSpacing(10)
        sg.setVerticalSpacing(4)
        self.storage_rows = {}
        r = 0
        for key, name in (("dictation", "Dictation"), ("edit", "Voice edit"), ("read", "Read aloud"),
                          ("total", "Total")):
            if key == "total":
                sep = QFrame()
                sep.setObjectName("sep")
                sg.addWidget(sep, r, 0, 1, 2)
                r += 1
            sg.addWidget(w.label(name, 12, t.P.muted if key == "total" else t.P.ink, "regular", False), r, 0)
            value = w.label("0 B", 12, t.P.ink, "semibold", False)
            value.setAlignment(Qt.AlignmentFlag.AlignRight)
            sg.addWidget(value, r, 1)
            self.storage_rows[key] = value
            r += 1
        sg.setColumnStretch(0, 1)
        store.body.addLayout(sg)
        self.storage_label = w.muted("")
        self.storage_label.hide()  # one-line version, kept for older scripts and tests
        store.body.addWidget(self.storage_label)
        clean = w.secondary("Clean up")
        clean.clicked.connect(self._cleanup_dialog)
        store.body.addWidget(clean, 0, Qt.AlignmentFlag.AlignLeft)
        right.addWidget(store)
        right.addStretch(1)
        return page

    def _ins_section(self, lay, title: str, icon: str, note: str = "") -> None:
        row = QHBoxLayout()
        row.setContentsMargins(0, 4, 0, 0)
        row.setSpacing(12)
        head = w.card_title(title, icon)
        head.row.takeAt(head.row.count() - 1)  # no stretch: the note follows the title
        row.addWidget(head)
        if note:
            row.addWidget(w.label(note, 12, t.P.muted, "regular", False), 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)
        lay.addLayout(row)

    def _refresh_usage_features(self) -> None:
        if not hasattr(self, "usage_features"):
            return
        from kyenote.usage import FEATURES
        w.clear_layout(self.usage_features)
        table = dict(getattr(self.settings, "usage_by_feature", {}) or {})
        total = sum(float(v) for v in table.values()) or 0.0
        order = ["dictation", "cleanup", "smart", "edit", "read", "transformers", "other"]
        for row, key in enumerate(order):
            value = float(table.get(key, 0.0) or 0.0)
            if key == "other" and value <= 0:
                continue
            share = f"{value / total * 100:.0f}%" if total > 0 else "–"
            self.usage_features.addWidget(w.label(FEATURES[key], 12, t.P.ink, "regular", False), row, 0)
            amount = w.label(f"≈ ₹{value:.2f}", 12, t.P.ink, "semibold", False)
            amount.setAlignment(Qt.AlignmentFlag.AlignRight)
            self.usage_features.addWidget(amount, row, 1)
            pct = w.muted(share, 12)
            pct.setAlignment(Qt.AlignmentFlag.AlignRight)
            pct.setMinimumWidth(36)
            self.usage_features.addWidget(pct, row, 2)
        self.usage_features.setColumnStretch(0, 1)

    def _chart_card(self, title: str, kind: str, series: str) -> dict:
        card = w.Card(padding=12, spacing=4)
        card.body.setContentsMargins(15, 12, 15, 12)
        head = QHBoxLayout()
        head.addWidget(w.h3(title), 1)
        rng = RangeToggle("7")
        head.addWidget(rng)
        card.body.addLayout(head)
        summary = w.muted("", 11)
        card.body.addWidget(summary)
        if kind == "bar":
            chart = BarChart()
            chart.setFixedHeight(232)
            if series == "dict":
                card.body.addWidget(Legend([("Dictation", "violet"), ("Voice edit", "saffron")]))
            else:
                card.body.addWidget(Legend([("Read aloud", "violet")]))
        else:
            chart = Heatmap(7)
        card.body.addWidget(chart, 1)
        info = {"card": card, "range": rng, "chart": chart, "summary": summary, "kind": kind, "series": series}
        rng.changed.connect(lambda _v, i=info: self._refresh_one_chart(i))
        return info

    def _series_minutes(self, which: str) -> dict:
        s = self.settings
        if which == "read":
            return {"Read aloud": {d: float(v) / 60.0 for d, v in (s.day_read_seconds or {}).items()}}
        return {
            "Dictation": {d: float(v) / 60.0 for d, v in (s.day_seconds or {}).items()},
            "Voice edit": {d: float(v) / 60.0 for d, v in (s.day_edit_seconds or {}).items()},
        }

    def _refresh_one_chart(self, info: dict) -> None:
        days = int(info["range"].value() or "7")
        labels = day_labels(days)
        data = self._series_minutes(info["series"])
        colours = {"Dictation": t.P.violet, "Voice edit": t.P.saffron, "Read aloud": t.P.violet}
        per_day = [sum(series.get(d, 0.0) for series in data.values()) for d, _ in labels]
        total = sum(per_day)
        active = sum(1 for v in per_day if v > 0)
        if total <= 0:
            info["summary"].setText(f"Nothing in the last {days} days yet.")
        else:
            info["summary"].setText(f"{format_minutes(total * 60)} in the last {days} days  ·  "
                                    f"active on {active} of {days} days")
        if info["kind"] == "bar":
            unit, _ = chart_unit(per_day)
            factor = 1 / 60.0 if unit == "hours" else 1.0
            series = [(name, colours[name], [vals.get(d, 0.0) * factor for d, _ in labels])
                      for name, vals in data.items()]
            info["chart"].set_series([lab for _, lab in labels], series, unit)
        else:
            merged: dict[str, float] = {}
            for vals in data.values():
                for d, v in vals.items():
                    merged[d] = merged.get(d, 0.0) + v
            info["chart"].set_range(days)
            info["chart"].set_days(merged)

    def _refresh_chart(self, _value: str = "") -> None:
        for info in (self.act_dict, self.act_read, self.day_dict, self.day_read):
            self._refresh_one_chart(info)

    def _cleanup_dialog(self) -> None:
        dlg = AppDialog(self, "Clean up recordings", min_width=500, min_height=360, width=540, height=400)
        dlg.set_subtitle("Choose which unsaved recordings to delete.")
        # Keep the existing warning note, then add the History reminder.
        dlg.body.addWidget(w.label(
            "Choose which recordings to delete. Saved history entries keep their audio until you unsaved them.",
            14,
        ))
        dlg.body.addWidget(w.muted(
            "Deleting from here removes all recordings. To keep some, delete them individually from History."
        ))
        checks = {}
        for section, title in (("dictation", "Dictation"), ("edit", "Voice edit"), ("read", "Read aloud")):
            cb = w.TickCheck(title)
            cb.setChecked(True)
            checks[section] = cb
            dlg.body.addWidget(cb)
        dlg.add_cancel()
        ok = dlg.add_ok("Delete recordings", danger=True)
        # Override default accept until we know something is checked.
        ok.clicked.disconnect()
        def accept():
            chosen = [s for s, cb in checks.items() if cb.isChecked()]
            if chosen and confirm_delete(dlg, "Delete recordings",
                                         "Delete the unsaved recordings in the selected sections?"):
                dlg.accept()
                self.cleanup_requested.emit(chosen)
        ok.clicked.connect(accept)
        dlg.exec()

    # ------------------------------------------------------------ Settings layout helpers
    def _group(self, lay, title: str, note: str = "", *, first: bool = False, icon: str = "") -> None:
        """A top-level Settings section (UI2: the card title row, with its note)."""
        start = lay.count()
        head = w.card_title(title, icon)
        head.label.setProperty("ky_group", True)
        lay.addWidget(head)
        if note:
            lay.addWidget(w.muted(note, 12))
        self._mark_settings(lay, "group", start)

    def _sub(self, lay, title: str, note: str = "") -> None:
        """A subheading inside a Settings card (small accent capitals), with an optional note."""
        start = lay.count()
        lay.addSpacing(8)
        lab = w.h3(title)
        lab.setProperty("ky_sub", True)
        lay.addWidget(lab)
        if note:
            lay.addWidget(w.muted(note, 11))
        self._mark_settings(lay, "sub", start)

    def _mark_settings(self, lay, kind: str, start: int) -> None:
        """Remember where a Settings section / sub-section header starts and ends (for search)."""
        if lay is getattr(self, "_settings_lay", None):
            self._settings_marks.append((kind, start, lay.count()))

    # ------------------------------------------------------------ Settings search
    def _settings_search_box(self) -> QWidget:
        box = QWidget()
        box.setObjectName("settingsSearchBox")
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        self.settings_search = QLineEdit()
        self.settings_search.setObjectName("settingsSearch")
        self.settings_search.setPlaceholderText("Search settings")
        self.settings_search.setClearButtonEnabled(True)  # the X button
        self.settings_search.setMinimumHeight(t.INPUT_HEIGHT)
        self.settings_search.setFixedWidth(300)
        self.settings_search.setToolTip("Type to filter. Esc or the X clears it.")
        try:
            from kyenote.ui import icons
            self._search_action = self.settings_search.addAction(
                icons.qicon("search", 14, t.P.faint), QLineEdit.ActionPosition.LeadingPosition)
        except Exception:
            self._search_action = None
        self.settings_search.textChanged.connect(self._filter_settings)
        self.settings_search.installEventFilter(self)  # Esc clears (eventFilter)
        col.addWidget(self.settings_search)
        self.settings_no_match = w.muted("No settings match", 14)
        self.settings_no_match.setObjectName("settingsNoMatch")
        self.settings_no_match.hide()
        return box

    def _settings_card(self, col, title: str, icon: str, note: str = "") -> QVBoxLayout:
        """Start one searchable Settings card in column `col`; fill the returned layout, then
        call _end_settings_card()."""
        card = w.Card(padding=12, spacing=6)
        card.body.setContentsMargins(16, 13, 16, 13)
        col.insertWidget(col.count() - 1, card)  # before the column's closing stretch
        self._settings_lay = card.body
        self._settings_marks = []
        self._settings_card_now = card
        self._group(card.body, title, note, first=True, icon=icon)
        return card.body

    def _end_settings_card(self) -> None:
        card = self._settings_card_now
        lay = card.body
        self._settings_lay = None
        self._make_settings_searchable(lay, card)

    def _settings_row(self, lay, label: str | QWidget, right: QWidget | None = None, *, first: bool = False,
                      note: str = "") -> QFrame:
        fr, row = self._item(first=first, margins=(0, 7, 0, 7))
        if isinstance(label, QWidget):
            row.addWidget(label, 1)
        else:
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addWidget(w.label(label, 13, t.P.ink, "medium", False))
            if note:
                col.addWidget(w.muted(note, 11))
            row.addLayout(col, 1)
        if right is not None:
            row.addWidget(right, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(fr)
        return fr

    def settings_pane_of(self, widget: QWidget) -> QWidget | None:
        """The Settings tab pane that holds `widget` (tests and scripts)."""
        _tabs, panes = getattr(self, "page_tabs", {}).get("settings", (None, []))
        for pane in panes:
            if pane is widget or pane.isAncestorOf(widget):
                return pane
        return None

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        from PySide6.QtCore import QEvent
        if (obj is getattr(self, "settings_search", None) and event.type() == QEvent.Type.KeyPress
                and event.key() == Qt.Key.Key_Escape and obj.text()):
            obj.clear()
            return True
        return super().eventFilter(obj, event)

    @staticmethod
    def _searchable_text(widget: QWidget) -> str:
        """Labels, button and option texts inside one Settings row (what search matches)."""
        import re
        from PySide6.QtWidgets import QAbstractButton, QComboBox
        parts = []
        for child in [widget, *widget.findChildren(QWidget)]:
            if child is not widget and not child.isVisibleTo(widget):
                continue
            if isinstance(child, QLabel):
                parts.append(re.sub(r"<[^>]+>", " ", child.text() or ""))
            elif isinstance(child, QAbstractButton):
                parts.append(child.text() or "")
            elif isinstance(child, QComboBox):
                parts.append(child.currentText() or "")
        return " ".join(p for p in parts if p).casefold()

    def _make_settings_searchable(self, lay, card=None) -> None:
        """Put each Settings row in its own plain wrapper widget, so search can hide a row
        without touching the row's own show/hide state (banners, download rows, ...)."""
        marks = sorted(self._settings_marks, key=lambda m: m[1])
        items = []
        while lay.count():
            item = lay.takeAt(0)
            items.append(item)
        trailing = []
        while items and items[-1].spacerItem() is not None and items[-1].expandingDirections():
            trailing.insert(0, items.pop())  # the closing stretch stays outside
        role = ["row"] * len(items)
        owner = [None] * len(items)
        for kind, start, end in marks:
            for i in range(start, min(end, len(items))):
                role[i] = kind
                owner[i] = (kind, start)
        if not hasattr(self, "_settings_rows"):
            self._settings_rows = []
        group = sub = None
        for i, item in enumerate(items):
            wrap = QWidget()
            wrap.setObjectName("settingsRow")
            wl = QVBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            wl.setSpacing(0)
            if item.widget() is not None:
                wl.addWidget(item.widget(), 0, item.alignment())
            elif item.layout() is not None:
                wl.addLayout(item.layout())
            else:
                wl.addItem(item)
            lay.addWidget(wrap)
            if role[i] == "group":
                if owner[i] != (group or {}).get("key"):
                    group = {"key": owner[i], "head": [], "subs": [], "rows": [], "card": card}
                    self._settings_rows.append(group)
                    sub = None
                group["head"].append(wrap)
            elif role[i] == "sub" and group is not None:
                if sub is None or owner[i] != sub["key"]:
                    sub = {"key": owner[i], "head": [], "rows": []}
                    group["subs"].append(sub)
                sub["head"].append(wrap)
            elif group is not None:
                (sub["rows"] if sub is not None else group["rows"]).append(wrap)
        for item in trailing:
            lay.addItem(item)

    def _filter_settings(self, text: str = "") -> None:
        """Live filter: case-insensitive match on labels and descriptions. Empty = show all.
        UI2: while searching, matches from every Settings tab are shown together."""
        query = " ".join((text or "").split()).casefold()
        groups = getattr(self, "_settings_rows", [])
        any_match = False
        for group in groups:
            def matches(widgets) -> bool:
                return bool(query) and any(query in self._searchable_text(x) for x in widgets)

            show_all = not query or matches(group["head"])
            group_has = show_all
            for row in group["rows"]:
                visible = show_all or matches([row])
                row.setVisible(visible)
                group_has = group_has or visible
            for sub in group["subs"]:
                sub_all = show_all or matches(sub["head"])
                sub_has = sub_all
                for row in sub["rows"]:
                    visible = sub_all or matches([row])
                    row.setVisible(visible)
                    sub_has = sub_has or visible
                for head in sub["head"]:
                    head.setVisible(sub_has)
                group_has = group_has or sub_has
            for head in group["head"]:
                head.setVisible(group_has)
            if group.get("card") is not None:
                group["card"].setVisible(group_has)
            any_match = any_match or group_has
        if hasattr(self, "settings_no_match"):
            self.settings_no_match.setVisible(bool(query) and not any_match)
        tabs, panes = getattr(self, "page_tabs", {}).get("settings", (None, []))
        if tabs is not None:
            for i, pane in enumerate(panes):
                pane.setVisible(bool(query) or i == tabs.index())
            tabs.setEnabled(not query)
        area = self.pages.get("settings") if hasattr(self, "pages") else None
        if isinstance(area, QScrollArea) and query:
            area.verticalScrollBar().setValue(0)

    def _settings(self) -> QWidget:
        s = self.settings
        page, lay = self._page("Settings", "")
        # v5: a search box (UI2: top right) that filters the rows on every tab.
        self._head_right.addWidget(self._settings_search_box())
        self._settings_rows = []
        self._settings_marks: list[tuple[str, int, int]] = []
        lay.addWidget(self.settings_no_match)
        general, dictation, sarvam, help_ = self._tabbed(
            lay, "settings", ["General", "Dictation and offline models", "Sarvam and privacy", "Help and about"])

        def columns(pane, a: int, b: int, *, top: bool = True):
            row = QHBoxLayout()
            row.setSpacing(12)
            left = QVBoxLayout()
            left.setSpacing(12)
            right = QVBoxLayout()
            right.setSpacing(12)
            row.addLayout(left, a)
            row.addLayout(right, b)
            left.addStretch(1)
            right.addStretch(1)
            pane.addLayout(row)
            pane.addStretch(1)
            return left, right

        # ================= General tab
        left, right = columns(general, 100, 115)
        lay_ = self._settings_card(left, "General", "sliders")
        self._sub(lay_, "Appearance")
        self.theme_box = w.Combo(list(THEME_CHOICES), s.theme)
        self.theme_box.setFixedWidth(180)
        self.theme_box.currentIndexChanged.connect(self._theme_changed)
        self._settings_row(lay_, "Theme", self.theme_box, first=True)
        self._sub(lay_, "Start at sign-in")
        self.start_box = w.TickCheck("Start Kyenote when I sign in to Windows")
        self.start_box.set_wrap(True)
        self.start_box.setChecked(s.start_with_windows)
        self.start_box.toggled.connect(self.start_with_windows.emit)
        lay_.addWidget(self.start_box)
        self.windows_note = w.muted("Kyenote then waits quietly in the tray, ready for your shortcuts.", 11)
        self.windows_note.setContentsMargins(25, 0, 0, 0)
        lay_.addWidget(self.windows_note)
        self._end_settings_card()

        lay_ = self._settings_card(left, "History and storage", "bookmark")
        self.always_box = w.TickCheck("Always save dictations, edits and read-alouds (otherwise they expire after 24 hours unless you press Save)")
        self.always_box.set_wrap(True)
        self.always_box.setChecked(s.always_save)
        self.always_box.toggled.connect(lambda on: self._set("always_save", on))
        lay_.addSpacing(6)
        lay_.addWidget(self.always_box)
        self._sub(lay_, "Recordings folder")
        self.recordings_path = w.muted(s.recordings_dir or "Default folder in this account's Kyenote data", 12)
        change = w.secondary("Change recordings folder")
        change.clicked.connect(self._pick_recordings)
        self._settings_row(lay_, self.recordings_path, change, first=True)
        self._end_settings_card()

        lay_ = self._settings_card(right, "Shortcuts and Mouse Orb", "keyboard")
        self._sub(lay_, "Keyboard shortcuts", "Click Change, press the new keys together, then Save.")
        self.hotkey_rows = {}
        self.hotkey_note = w.Banner()
        lay_.addWidget(self.hotkey_note)
        for i, action in enumerate(("dictate", "edit", "smart", "chooser", "pause")):
            block = w.shortcut_row(s.hotkeys.get(action, []), "Change")
            block.layout().setSpacing(14)
            block.layout().takeAt(block.layout().count() - 1)  # no stretch: keys sit on the right
            self.hotkey_rows[action] = block.caps
            block.button.clicked.connect(lambda _=False, a=action: self._capture(a))
            self._settings_row(lay_, HOTKEY_LABELS[action], block, first=i == 0)
        fr, row = self._item(margins=(0, 10, 0, 2))
        row.setSpacing(16)
        reset = w.outline("Reset shortcuts")
        reset.clicked.connect(self._confirm_reset_hotkeys)
        row.addWidget(reset)
        self.pause_box = w.TickCheck("Pause shortcuts")
        self.pause_box.setChecked(s.paused)
        self.pause_box.toggled.connect(self.pause_toggled.emit)
        row.addWidget(self.pause_box)
        row.addStretch(1)
        lay_.addWidget(fr)
        self.pause_warn = w.Banner("", "warn")
        lay_.addWidget(self.pause_warn)
        self._sub(lay_, "Mouse Orb",
                  "A tiny orb that stays on top of every window. Hover it, then click and hold Dictate, Voice Edit "
                  "or Smart Dictate to talk, or click Read Aloud. Drag an option onto the orb for hands-free. "
                  "Drag the orb anywhere.")
        self.bar_box = w.Toggle("Show the Mouse Orb")
        self.bar_box.set_right_switch(True)
        self.bar_box.setChecked(bool(getattr(s, "show_bar", True)))
        self.bar_box.toggled.connect(self._bar_box_toggled)
        self._settings_row(lay_, self.bar_box, first=False)
        self._end_settings_card()

        # ================= Dictation and offline models tab
        left, right = columns(dictation, 100, 115)
        lay_ = self._settings_card(left, "Dictation", "mic")
        self._sub(lay_, "Microphone")
        self.mic_combo = w.Combo([("", "System default")] + [(d, d) for d in self.devices], s.microphone)
        self.mic_combo.currentIndexChanged.connect(self._mic_changed)
        lay_.addWidget(self.mic_combo)
        mic_row = QHBoxLayout()
        mic_row.setSpacing(10)
        self.mic_level = w.LevelBar()
        self.mic_test_btn = w.outline("Check microphone")
        self.mic_test_btn.setFixedHeight(28)
        self.mic_test_btn.clicked.connect(self._toggle_mic_test)
        mic_row.addWidget(self.mic_test_btn)
        mic_row.addWidget(self.mic_level, 1)
        lay_.addLayout(mic_row)
        self.mic_error = w.muted("Speak and watch the bar move. The microphone is only open while checking or holding a Kyenote key.", 11)
        lay_.addWidget(self.mic_error)
        from PySide6.QtCore import QTimer
        self._mic_timer = QTimer(self)
        self._mic_timer.setInterval(60)
        self._mic_timer.timeout.connect(self._tick_mic)
        self._mic_testing = False

        self._sub(lay_, "Silence skip",
                  "If a take is all silence, Kyenote will not send it to Sarvam (silence is billed). Long pauses at the start and end are trimmed.")
        self.silence_box = w.TickCheck("Skip silent takes and trim leading and trailing silence")
        self.silence_box.set_wrap(True)
        self.silence_box.setChecked(s.silence_skip)
        self.silence_box.toggled.connect(lambda on: self._set("silence_skip", on))
        lay_.addWidget(self.silence_box)

        self._sub(lay_, "Sarvam clean-up",
                  "When on, sarvam-105b tidies each dictation (fillers, punctuation, grammar, obvious "
                  "mishearings) and keeps your meaning, language and script. Adds about 2 paise a minute and a "
                  "moment of wait. If it is slow or fails, your text is typed as it was.")
        self.cleanup_box = w.Toggle("Use Sarvam for cleanup")
        self.cleanup_box.set_right_switch(True)
        self.cleanup_box.setChecked(bool(getattr(s, "sarvam_cleanup", False)))
        self.cleanup_box.toggled.connect(lambda on: self._set("sarvam_cleanup", bool(on)))
        self._settings_row(lay_, self.cleanup_box)
        self._sub(lay_, "Done sound",
                  "A very quiet tick after Dictate, Voice Edit or Smart Dictate has written your text.")
        self.done_sound_box = w.Toggle("Play a sound when dictation is written")
        self.done_sound_box.set_right_switch(True)
        self.done_sound_box.setChecked(bool(getattr(s, "done_sound", True)))
        self.done_sound_box.toggled.connect(lambda on: self._set("done_sound", bool(on)))
        self._settings_row(lay_, self.done_sound_box)
        self._end_settings_card()

        from kyenote import offline as offline_mod
        lay_ = self._settings_card(right, "Offline models", "cpu",
                                   "Used only when there's no internet. Sarvam stays the default online. "
                                   "Voice Edit and Smart Dictate always need the internet.")
        self.model_rows = getattr(self, "model_rows", {})
        self._sub(lay_, "Dictation model",
                  "Pick one. Once a model is downloaded the others are greyed out; use ⋮ → Switch to this to change.")
        self.stt_rows = {}
        stt_box = QWidget()
        sb = QVBoxLayout(stt_box)
        sb.setContentsMargins(0, 0, 0, 0)
        sb.setSpacing(0)
        for i, name in enumerate(offline_mod.STT_MODELS):
            info = offline_mod.STT_INFO[name]
            row = w.DownloadRow(info["title"], info["note"], with_menu=True)
            row.download.connect(lambda n=name: self.download_stt.emit(n))
            row.delete.connect(lambda n=name: self._confirm_delete_model(f"stt:{n}"))
            row.cancel.connect(lambda n=name: self.cancel_download.emit(f"stt:{n}"))
            row.switch.connect(lambda n=name: self._confirm_switch_model(n))
            fr, rl = self._item(first=i == 0, margins=(0, 5, 0, 5))
            rl.addWidget(row)
            sb.addWidget(fr)
            self._add_model_row(f"stt:{name}", row)
            self.stt_rows[name] = row
        lay_.addWidget(stt_box)
        self.stt_tiny_row = self.stt_rows["tiny"]
        self.stt_base_row = self.stt_rows["base"]
        self.stt_turbo_row = self.stt_rows["large-v3-turbo"]
        use_row = QHBoxLayout()
        use_row.setContentsMargins(0, 0, 0, 0)
        use_row.addWidget(w.label("Use offline", 12, t.P.muted, "medium", False))
        self.stt_active = w.Combo([], "")
        self.stt_active.currentIndexChanged.connect(self._stt_active_changed)
        use_row.addWidget(self.stt_active)
        use_row.addStretch(1)
        self.stt_active_wrap = QWidget()
        self.stt_active_wrap.setLayout(use_row)
        lay_.addWidget(self.stt_active_wrap)
        self._sub(lay_, "Read Aloud voices", "Piper voices read English only. You can keep both.")
        self.settings_tts_male = w.DownloadRow("Male voice", "Piper · en_US-ryan-medium · English only · about 60 MB")
        self.settings_tts_female = w.DownloadRow("Female voice", "Piper · en_US-lessac-medium · English only · about 60 MB")
        self.settings_tts_male.download.connect(lambda: self.download_tts.emit("male"))
        self.settings_tts_female.download.connect(lambda: self.download_tts.emit("female"))
        self.settings_tts_male.delete.connect(lambda: self._confirm_delete_model("tts:male"))
        self.settings_tts_female.delete.connect(lambda: self._confirm_delete_model("tts:female"))
        self.settings_tts_male.cancel.connect(lambda: self.cancel_download.emit("tts:male"))
        self.settings_tts_female.cancel.connect(lambda: self.cancel_download.emit("tts:female"))
        tts_box = QWidget()
        tb = QVBoxLayout(tts_box)
        tb.setContentsMargins(0, 0, 0, 0)
        tb.setSpacing(0)
        for i, row in enumerate((self.settings_tts_male, self.settings_tts_female)):
            fr, rl = self._item(first=i == 0, margins=(0, 5, 0, 5))
            rl.addWidget(row)
            tb.addWidget(fr)
        lay_.addWidget(tts_box)
        self._add_model_row("tts:male", self.settings_tts_male)
        self._add_model_row("tts:female", self.settings_tts_female)
        self._refresh_model_rows()
        self._end_settings_card()

        # ================= Sarvam and privacy tab
        left, right = columns(sarvam, 120, 100)
        lay_ = self._settings_card(left, "Sarvam account", "key",
                                   "Your API key, credits and billing. Usage estimates are on Insights.")
        self._sub(lay_, "API key")
        self.key_status = w.muted("", 13)
        lay_.addWidget(self.key_status)
        self.new_key = w.SecretField("Paste a new API key")
        lay_.addWidget(self.new_key)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.change_key_btn = w.primary("Test and save key")
        self.change_key_btn.clicked.connect(self._change_key)
        get = w.outline("Get a key")
        get.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(KEY_URL)))
        remove = w.danger("Remove key")
        remove.clicked.connect(self._confirm_remove_key)
        row.addWidget(self.change_key_btn)
        row.addWidget(get)
        row.addStretch(1)
        row.addWidget(remove)
        lay_.addSpacing(2)
        lay_.addLayout(row)
        self.key_result = w.Banner()
        lay_.addWidget(self.key_result)
        self._sub(lay_, "Credits")
        lay_.addWidget(self._credit_card())
        row = QHBoxLayout()
        row.setSpacing(8)
        topup = w.outline("Buy credits")
        topup.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(TOPUP_URL)))
        row.addWidget(topup)
        insights = w.link("See usage in Insights", 12)
        insights.clicked.connect(lambda: self.show_section("insights"))
        row.addWidget(insights)
        row.addStretch(1)
        lay_.addLayout(row)
        self._end_settings_card()

        lay_ = self._settings_card(right, "Privacy", "shield",
                                   "Audio and text go only to Sarvam, with your key, when you're online. "
                                   "History and recordings stay on this PC. Clipboard items Kyenote writes are "
                                   "marked so Windows won't sync them to the cloud.")
        open_data = w.outline("Open data folder")
        self._button_icon(open_data, "folder", t.P.ink)
        open_logs = w.outline("Open logs")
        open_data.clicked.connect(lambda: self.open_path.emit("data"))
        open_logs.clicked.connect(lambda: self.open_path.emit("logs"))
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(open_data)
        row.addWidget(open_logs)
        row.addStretch(1)
        lay_.addSpacing(4)
        lay_.addLayout(row)
        self._end_settings_card()

        # ================= Help and about tab
        left, right = columns(help_, 100, 100)
        lay_ = self._settings_card(left, REPORT_TEXT, "help",
                                   "Opens a short Google Form in your browser with the topic and app version filled in. "
                                   "Keys and your dictations are never included.")
        from kyenote.feedback import AREAS
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.setColumnMinimumWidth(0, 70)
        grid.addWidget(w.label("Topic", 12, t.P.ink, "medium", False), 0, 0)
        self.feedback_cat = w.Combo(
            [("broken", "Something's broken"), ("feature", "Suggest a feature"), ("other", "Something else")],
            "broken",
        )
        grid.addWidget(self.feedback_cat, 0, 1)
        grid.addWidget(w.label("Area", 12, t.P.ink, "medium", False), 1, 0)
        self.feedback_area = w.Combo([(a, a) for a in AREAS], AREAS[0])
        grid.addWidget(self.feedback_area, 1, 1)
        grid.setColumnStretch(1, 1)
        lay_.addSpacing(4)
        lay_.addLayout(grid)
        # The message is written in the form; this box is only used for the email fallback.
        self.feedback_body = QPlainTextEdit()
        self.feedback_body.setPlaceholderText("What happened, or what you'd like to see.")
        self.feedback_body.setMinimumHeight(90)
        self.feedback_body.hide()
        self.feedback_diag = w.TickCheck("Include app version and system info (never keys or what you dictated)")
        self.feedback_diag.set_wrap(True)
        self.feedback_diag.setChecked(True)
        lay_.addSpacing(4)
        lay_.addWidget(self.feedback_diag)
        self.feedback_note = w.Banner("", "error")
        lay_.addWidget(self.feedback_note)
        send = w.primary(REPORT_TEXT)
        send.clicked.connect(self._send_feedback)
        self.feedback_send_btn = send
        lay_.addSpacing(4)
        lay_.addWidget(send, 0, Qt.AlignmentFlag.AlignLeft)
        self._end_settings_card()

        lay_ = self._settings_card(right, "About", "info")
        about = w.label(f"Kyenote beta {__version__}  ·  Powered by Sarvam AI", 13, t.P.ink)
        lay_.addSpacing(4)
        lay_.addWidget(about)
        meet = w.link(MEET_TEXT, 12)
        meet.clicked.connect(self._meet_developer)
        lay_.addWidget(meet, 0, Qt.AlignmentFlag.AlignLeft)
        self._end_settings_card()

        # Uninstall (always last)
        lay_ = self._settings_card(right, "Uninstall", "trash-2",
                                   "Opens the Kyenote uninstaller. You choose what to keep before anything is removed.")
        uninstall = w.danger("Uninstall Kyenote…")
        uninstall.clicked.connect(self._confirm_uninstall)
        self.uninstall_btn = uninstall
        lay_.addSpacing(4)
        lay_.addWidget(uninstall, 0, Qt.AlignmentFlag.AlignLeft)
        self._end_settings_card()
        # UI2: compact buttons inside the Settings cards.
        for button in (change, reset, self.mic_test_btn, self.change_key_btn, get, remove, topup,
                       open_data, open_logs, send, uninstall):
            button.setFixedHeight(30)
            button.setFont(t.sans(12, "semibold"))
        self._refresh_stt_active()
        return page

    def _credit_card(self, compact_links: bool = False) -> QWidget:
        """Remaining credit. Sarvam has no public balance API (checked Nov 2026), so link to the dashboard."""
        note = ("Sarvam doesn't let apps read your balance, so Kyenote can't show it here. "
                "Check balance opens your Sarvam billing page.")
        check = w.secondary("Check balance")
        check.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(TOPUP_URL)))
        if compact_links:
            # Insights: a small card (note, button, link to Settings).
            card = w.Card(padding=12, spacing=10)
            card.body.setContentsMargins(15, 12, 15, 12)
            card.body.addWidget(w.muted(note, 12))
            card.body.addWidget(check, 0, Qt.AlignmentFlag.AlignLeft)
            more = w.link("API key and buying credits are in Settings", 12)
            more.clicked.connect(lambda: (self.show_section("settings"), self.show_tab("settings", 2)))
            card.body.addWidget(more, 0, Qt.AlignmentFlag.AlignLeft)
            return card
        # Settings: one row (title and note on the left, the button on the right).
        box, row = self._item(first=True, margins=(0, 2, 0, 2))
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(w.label("Remaining Sarvam credit", 13, t.P.ink, "medium"))
        col.addWidget(w.muted(note, 11))
        row.addLayout(col, 1)
        row.addWidget(check, 0, Qt.AlignmentFlag.AlignTop)
        return box

    def _confirm_reset_hotkeys(self) -> None:
        if confirm(self, "Reset shortcuts", "Put every shortcut back to its default?",
                   confirm_label="Reset", danger=False, extra_note=None):
            self.reset_hotkeys.emit()

    def _confirm_remove_key(self) -> None:
        if confirm_delete(self, "Remove key", "Remove the saved Sarvam key from this PC?",
                          extra_note="Kyenote can't dictate or read aloud until you add a key again."):
            self.remove_key.emit()

    def _mic_changed(self) -> None:
        self._set("microphone", self.mic_combo.value())
        if self._mic_testing:
            self.mic_check.emit(False)
            self.mic_check.emit(True)

    def _toggle_mic_test(self) -> None:
        self._mic_testing = not self._mic_testing
        self.mic_check.emit(self._mic_testing)
        self.mic_test_btn.setText("Stop checking" if self._mic_testing else "Check microphone")
        if self._mic_testing:
            self._mic_timer.start()
        else:
            self._mic_timer.stop()
            self.mic_level.set_level(0.0)

    def _tick_mic(self) -> None:
        try:
            self.mic_level.set_level(float(self.level_source() or 0.0))
        except Exception:
            self.mic_level.set_level(0.0)

    def stop_mic_test(self) -> None:
        if getattr(self, "_mic_testing", False):
            self._toggle_mic_test()

    def _refresh_stt_active(self) -> None:
        if not hasattr(self, "stt_active"):
            return
        from kyenote import offline as offline_mod
        installed = offline_mod.installed_stt_models()
        options = [(n, offline_mod.STT_INFO[n]["title"]) for n in installed]
        current = self.settings.offline_stt_model if self.settings.offline_stt_model in installed else (installed[0] if installed else "")
        self.stt_active.set_options(options, current)
        self.stt_active_wrap.setVisible(len(installed) > 1)

    def _stt_active_changed(self) -> None:
        value = self.stt_active.value()
        if value:
            self._set("offline_stt_model", value)

    def _theme_changed(self) -> None:
        name = self.theme_box.value()
        self._set("theme", name)
        self.theme_changed.emit(name)

    def _pick_recordings(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Recordings folder")
        if path:
            self._set("recordings_dir", path)
            self.recordings_path.setText(path)
            self.recordings_changed.emit(path)

    def show_notice(self, text: str, kind: str = "ok") -> None:
        """Short confirmation after opening a form or email (also used as a toast)."""
        if hasattr(self, "side_status") and self.side_status is not None:
            self.side_status.setText(text or "")
            self.side_status.setVisible(bool(text))
        banner = getattr(self, "feedback_note", None)
        if banner is not None and text:
            banner.show_text(text, kind if kind in ("ok", "error", "warn", "info") else "ok")

    def _meet_developer(self) -> None:
        self.meet_requested.emit()

    def _rate_kyenote(self) -> None:
        """Sidebar: the Rate Kyenote form (slider 0-5 in 0.5 steps + optional comment)."""
        from kyenote.ui.rating import ask_rating
        result = ask_rating(self)
        if result is not None:
            self.rating_requested.emit(float(result[0]), result[1])

    def _sidebar_feedback(self) -> None:
        """Sidebar link: the same Google Form as Settings → Feedback, with the default topic."""
        if hasattr(self, "feedback_cat"):
            self._send_feedback()
        else:
            self.feedback_requested.emit("other", "Other", True)

    def _send_feedback(self) -> None:
        """Opens the feedback form with the topic, area (and version info if ticked) filled in;
        the message itself is written in the form."""
        self.feedback_note.show_text("", "error")
        self.feedback_requested.emit(
            self.feedback_cat.value(), self.feedback_area.value(), self.feedback_diag.isChecked()
        )

    def _confirm_uninstall(self) -> None:
        """Opens the uninstall window, which offers every choice (data, key, models) and
        asks for confirmation before anything is removed."""
        self.open_uninstaller.emit()

    def _change_key(self) -> None:
        key = self.new_key.text()
        if not key:
            self.key_result.show_text("Paste the new key first.", "error")
            return
        self.change_key_btn.setEnabled(False)
        self.key_result.show_text("Testing…", "info")
        self.test_key.emit(key)

    def key_tested(self, ok: bool, message: str) -> None:
        self.change_key_btn.setEnabled(True)
        if ok:
            self.new_key.clear()
        self.key_result.show_text(message, "ok" if ok else "error")

    def set_key_status(self, masked: str) -> None:
        if masked:
            self.key_status.setText(f"Key saved: {masked}")
        else:
            self.key_status.setText("No key saved. Kyenote can't dictate or read until you add one.")
        self.side_status.setText("" if masked else "No Sarvam key")

    def _capture(self, action: str) -> None:
        """Opens the Change shortcut dialog (the app owns the keyboard hook)."""
        self.hotkey_note.show_text("", "info")
        self.capture_hotkey.emit(action)

    def hotkey_result(self, action: str, error: str) -> None:
        if error:
            self.hotkey_note.show_text(error, "error")
        else:
            self.hotkey_note.show_text(f"Saved: {HOTKEY_LABELS.get(action, action)}.", "ok")
        self.refresh_hotkeys()

    def refresh_hotkeys(self) -> None:
        for action, caps in self.hotkey_rows.items():
            caps.set_keys(self.settings.hotkeys.get(action, []))
        if hasattr(self, "_page_caps"):
            for action, caps in self._page_caps.items():
                caps.set_keys(self.settings.hotkeys.get(action, []))
        if hasattr(self, "home_caps"):
            for action, caps in self.home_caps.items():
                caps.set_keys(self.settings.hotkeys.get(action, []))
        self.refresh_stats()

    def set_windows_note(self, text: str) -> None:
        self.windows_note.setText(text)

    def set_paused(self, paused: bool) -> None:
        self.settings.paused = bool(paused)
        self.pause_box.blockSignals(True)
        self.pause_box.setChecked(paused)
        self.pause_box.blockSignals(False)
        self._refresh_banners()
        self._sync_home_switches()

    def set_banner(self, text: str, kind: str = "info") -> None:
        self.banner.show_text(text, kind)

    def set_offline(self, offline: bool, has_model: bool = False) -> None:
        self._offline = offline
        self._offline_has_model = has_model
        if hasattr(self, "offline_notice"):
            self.offline_notice.setVisible(offline)
        self._refresh_banners()

    def set_disk_low(self, low: bool, message: str = "") -> None:
        self._disk_low = low
        if low:
            self.disk_banner.show_text(message or "This disk is running low. Clean up recordings from Insights when you can.", "warn")
        else:
            self.disk_banner.hide()

    def _refresh_banners(self) -> None:
        pause_text = "Shortcuts are paused. Resume them from the tray, Settings, or the pause shortcut."
        if self.settings.paused:
            self.pause_banner.show_text(pause_text, "warn")
            if hasattr(self, "pause_warn"):
                self.pause_warn.show_text(pause_text, "warn")
        else:
            self.pause_banner.hide()
            if hasattr(self, "pause_warn"):
                self.pause_warn.show_text("", "warn")
        # Offline sits in its own banner so pause/offline can both be visible.
        if self._offline:
            if self._offline_has_model:
                msg = "You're offline. Kyenote is using a local model - accuracy is lower, and there are no Indian languages."
            else:
                msg = "You're offline and no local model is installed. Download one in Settings to keep dictating. Voice Edit needs internet."
            self.offline_banner.show_text(msg, "warn")
        else:
            self.offline_banner.hide()

    def set_mic_error(self, text: str) -> None:
        self.mic_error.setText(text or "Speak and watch the bar move. The microphone is only open while checking or holding a Kyenote key.")

    def refresh_stats(self) -> None:
        s = self.settings
        first_run = getattr(self, "_first_run_session", False) or not bool(s.welcome_seen)
        title, meta, sub = greeting_text(s.first_name, first_run=first_run)
        self.greeting.setText(title)
        if hasattr(self, "hero_meta"):
            self.hero_meta.setText(meta)
        self.subline.setText(sub)
        if not s.welcome_seen:
            s.welcome_seen = True
            self.changed.emit()
        words = s.stats_words
        seconds = s.stats_dictation_seconds
        saved = time_saved_seconds(words, seconds) if words else 0
        wpm = speaking_wpm(s.stats_spoken_words, s.stats_spoken_seconds)
        days = streak(s.stats_days)
        self.metric_words.set_value(f"{words:,}")
        self.metric_time.set_value(format_minutes(saved))
        self.metric_wpm.set_value(f"{wpm:.0f} wpm" if wpm else "0 wpm")
        self.metric_streak.set_value(f"{days} day" + ("" if days == 1 else "s"))
        # Insights
        self.ins_wpm.set_value(f"{wpm:.0f}" if wpm else "0")
        self.ins_words.set_value(f"{words:,}")
        self.ins_fixes.set_value(
            f"{s.words_corrected + s.dictionary_fixes:,}",
            f"{s.words_corrected:,} words corrected  ·  {s.dictionary_fixes:,} dictionary fixes",
        )
        longest = self._longest_streak(s.stats_days)
        self.ins_streak.set_value(f"{days} day" + ("" if days == 1 else "s"),
                                  f"Longest streak: <b>{longest} day" + ("" if longest == 1 else "s") + "</b>")
        self._refresh_chart()
        w.clear_layout(self.app_bars)
        usage = s.app_usage or {}
        if not usage:
            self.app_bars.addWidget(w.muted("App breakdown will appear once you've dictated into a few apps."))
        else:
            merged: dict[str, float] = {}
            for app, count in usage.items():
                name = friendly_app_name(app)
                merged[name] = merged.get(name, 0.0) + float(count)
            rows = largest_remainder_percentages(with_other(merged))
            top_pct = max([pct for _n, pct in rows] + [1])
            for name, pct in rows:
                fill_share = int(round(1000 * pct / top_pct * 0.92))  # longest bar fills most of the track
                row = QHBoxLayout()
                row.setContentsMargins(0, 6, 0, 6)
                row.setSpacing(12)
                name_lab = w.label(name, 12, t.P.ink, "medium", False)
                name_lab.setFixedWidth(110)
                row.addWidget(name_lab, 0)
                bar_host = QWidget()
                bar_host.setFixedHeight(9)
                bar_host.setObjectName("appTrack")
                bar_host.setStyleSheet(f"QWidget#appTrack {{ background: {t.P.ex_bg}; border-radius: 4px; }}")
                bar_lay = QHBoxLayout(bar_host)
                bar_lay.setContentsMargins(0, 0, 0, 0)
                bar_lay.setSpacing(0)
                fill_w = QFrame()
                fill_w.setFixedHeight(9)
                fill_w.setStyleSheet(f"background: {t.P.violet}; border-radius: 4px;")
                fill_w.setMinimumWidth(0)
                bar_lay.addWidget(fill_w, max(fill_share, 0))
                spacer = QFrame()
                spacer.setFixedHeight(9)
                spacer.setStyleSheet("background: transparent;")
                bar_lay.addWidget(spacer, max(1000 - fill_share, 0))
                row.addWidget(bar_host, 1)
                pct_lab = w.label(f"{pct}%", 12, t.P.ink, "semibold")
                pct_lab.setFixedWidth(44)
                pct_lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                row.addWidget(pct_lab)
                wrap = QWidget()
                wrap.setLayout(row)
                self.app_bars.addWidget(wrap)
        try:
            from kyenote.recordings import format_size, size_bytes
            sizes = size_bytes(s.recordings_dir)
            for key, lab in getattr(self, "storage_rows", {}).items():
                lab.setText(format_size(sizes.get(key, 0)))
            self.storage_label.setText(
                f"Dictation {format_size(sizes['dictation'])}  ·  "
                f"Voice edit {format_size(sizes['edit'])}  ·  "
                f"Read aloud {format_size(sizes['read'])}  ·  "
                f"Total {format_size(sizes['total'])}"
            )
        except Exception:
            self.storage_label.setText("")
        try:
            from kyenote.stats import estimate_rupees
            rupees = estimate_rupees(s)
            minutes = (s.usage_audio_seconds or 0) / 60.0
            chars = (s.usage_tts_chars_v4 or 0) + (s.usage_tts_chars_v3 or 0)
            if hasattr(self, "usage_card"):
                self.usage_card.set_value(f"₹{rupees:.2f}", "Local counter, not a bill.")
            if hasattr(self, "usage_detail"):
                self.usage_detail.set_value(
                    f"{minutes:.1f} min",
                    f"dictated  ·  {chars:,} characters read",
                )
            if hasattr(self, "usage_label"):
                self.usage_label.setText(
                    f"Estimated Sarvam usage this install: about ₹{rupees:.2f} "
                    f"({minutes:.1f} min dictated · {chars:,} chars read). Local counter, not a bill."
                )
            self._refresh_usage_features()
        except Exception:
            pass
        self._refresh_profile()

    def _longest_streak(self, days: list[str]) -> int:
        from datetime import date, timedelta
        have = sorted(set(days or []))
        if not have:
            return 0
        best = cur = 1
        prev = date.fromisoformat(have[0])
        for day in have[1:]:
            d = date.fromisoformat(day)
            if d == prev + timedelta(days=1):
                cur += 1
                best = max(best, cur)
            else:
                cur = 1
            prev = d
        return best

    def set_offline_tts_status(self, text: str) -> None:
        if hasattr(self, "offline_tts_status"):
            self.offline_tts_status.setText(text)

    def set_stt_status(self, text: str) -> None:
        if hasattr(self, "stt_status"):
            self.stt_status.setText(text)


    def _confirm_delete_model(self, key: str) -> None:
        name = key.split(":", 1)[-1]
        label = {"male": "the male Piper voice", "female": "the female Piper voice",
                 "tiny": "Faster-Whisper Tiny", "base": "Faster-Whisper Base",
                 "large-v3-turbo": "Faster-Whisper large-v3-turbo"}.get(name, name)
        if not confirm_delete(self, "Delete download", f"Delete {label}?"):
            return
        if key.startswith("tts:"):
            self.delete_tts.emit(name)
        else:
            self.delete_stt.emit(name)

    def _add_model_row(self, key: str, row) -> None:
        rows = getattr(self, "model_rows", None)
        if rows is None:
            self.model_rows = {}
            rows = self.model_rows
        rows.setdefault(key, []).append(row)

    def set_download_progress(self, key: str, fraction: float, message: str = "") -> None:
        if fraction >= 0 and key.startswith("stt:"):
            self._stt_downloading = key.split(":", 1)[1] if fraction < 1.0 else ""
        elif fraction < 0 and key.startswith("stt:"):
            self._stt_downloading = ""
        for row in getattr(self, "model_rows", {}).get(key, []) or []:
            row.set_progress(fraction, message)
        if fraction >= 1.0 or fraction < 0:
            self._refresh_stt_active()
        self._refresh_stt_locks()

    def set_download_paused(self, key: str, message: str = "") -> None:
        if key.startswith("stt:"):
            self._stt_downloading = key.split(":", 1)[1]  # still owns the slot until Retry or Cancel
        for row in getattr(self, "model_rows", {}).get(key, []) or []:
            row.set_paused(message)
        self._refresh_stt_locks()

    def set_model_row(self, key: str, installed: bool, message: str = "") -> None:
        if key.startswith("stt:") and getattr(self, "_stt_downloading", "") == key.split(":", 1)[1]:
            self._stt_downloading = ""
        for row in getattr(self, "model_rows", {}).get(key, []) or []:
            row.set_installed(installed, message)
        self._refresh_offline_voice_summary()
        self._refresh_stt_active()
        self._refresh_stt_locks()

    def active_stt_model(self) -> str:
        """The one offline dictation model in use: the chosen one if installed, else any installed one."""
        from kyenote import offline as offline_mod
        installed = offline_mod.installed_stt_models()
        if self.settings.offline_stt_model in installed:
            return self.settings.offline_stt_model
        return installed[0] if installed else ""

    def _refresh_stt_locks(self) -> None:
        """Only one offline dictation model: once one is downloaded (or downloading), the others grey out."""
        rows = getattr(self, "stt_rows", None)
        if not rows:
            return
        try:
            active = self.active_stt_model()
        except Exception:
            active = ""
        busy = getattr(self, "_stt_downloading", "")
        from kyenote import offline as offline_mod
        for name, row in rows.items():
            if offline_mod.stt_installed(name) or name == busy:
                row.set_locked(False)
                continue
            if busy:
                row.set_locked(True, "Another model is downloading")
            elif active:
                row.set_locked(True, "")
            else:
                row.set_locked(False)

    def _confirm_switch_model(self, name: str) -> None:
        from kyenote import offline as offline_mod
        old = self.active_stt_model()
        new_title = offline_mod.STT_INFO.get(name, {}).get("title", name)
        if getattr(self, "_stt_downloading", ""):
            return
        if old:
            old_title = offline_mod.STT_INFO.get(old, {}).get("title", old)
            if not confirm(
                    self, "Switch offline model",
                    f"Download {new_title} and use it offline?\n\n{old_title} is deleted once "
                    f"{new_title} is ready. If the download fails, {old_title} stays.",
                    confirm_label="Switch", danger=True):
                return
        self.switch_stt.emit(name, old)

    def _refresh_model_rows(self) -> None:
        try:
            from kyenote import offline as offline_mod
        except Exception:
            return
        rows = getattr(self, "model_rows", {})
        for key, widgets in rows.items():
            kind, name = key.split(":", 1)
            installed = offline_mod.tts_installed(name) if kind == "tts" else offline_mod.stt_installed(name)
            for row in widgets:
                row.set_installed(installed)
        self._refresh_stt_active()
        self._refresh_stt_locks()
        if hasattr(self, "piper_note"):
            self._refresh_piper_note()
        self._refresh_offline_voice_summary()
