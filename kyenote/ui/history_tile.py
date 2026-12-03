"""History entry tile, shared by Home and the History page."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from kyenote.history import KIND_LABELS, HistoryEntry
from kyenote.languages import DICTATE_LANGUAGES
from kyenote.ui import theme as t
from kyenote.ui import widgets as w


class HistoryTile(QFrame):
    """Clean, well-spaced row: when + type on the left, actions on the right, text below."""

    action = Signal(str, str)  # action, entry id

    def __init__(self, entry: HistoryEntry, *, compact: bool = False, always_save: bool = False,
                 playing: bool = False, paused: bool = False) -> None:
        super().__init__()
        self.entry = entry
        self._compact = compact
        # UI2: History page entries are soft cards; Home's are plain rows with a hairline.
        if compact:
            self.setObjectName("item")
            self.setProperty("ky_first", False)
        else:
            self.setObjectName("card")
            self.setProperty("ky_tint", "entry")
        self._btn = 24 if compact else 26
        body = QVBoxLayout(self)
        if compact:
            body.setContentsMargins(0, 3, 0, 4)
        else:
            body.setContentsMargins(12, 7, 12, 8)
        body.setSpacing(1 if compact else 3)

        top = QHBoxLayout()
        top.setSpacing(8)
        when = QLabel(entry.when())
        when.setFont(t.sans(12))
        when.setStyleSheet(f"color: {t.P.muted};")
        kind = w.tag(KIND_LABELS.get(entry.kind, entry.kind))
        top.addWidget(when, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(kind, 0, Qt.AlignmentFlag.AlignVCenter)
        extra0 = entry.extra or {}
        summarized = entry.kind == "summary" or bool(extra0.get("showing_summary"))
        tags = []
        if summarized:
            tags.append("Summarized")
        if extra0.get("translated_to"):
            from kyenote.languages import LANGUAGE_NAMES
            tags.append(f"Translated · {LANGUAGE_NAMES.get(extra0['translated_to'], extra0['translated_to'])}")
        for tag_text in tags:
            tag = QLabel(tag_text)
            tag.setObjectName("statusTag")
            tag.setFont(t.sans(11, "semibold"))
            tag.setStyleSheet(
                f"color: {t.P.link}; border: 1px solid {t.P.chip_line}; border-radius: 6px; padding: 0 6px;"
            )
            top.addWidget(tag, 0, Qt.AlignmentFlag.AlignVCenter)
        if entry.saved:
            saved = QLabel("Saved")
            saved.setFont(t.sans(11, "medium"))
            saved.setStyleSheet(f"color: {t.P.ok};")
            top.addWidget(saved)
        top.addStretch(1)

        is_read = entry.kind in ("read", "summary")
        running = playing and not paused
        play_icon, play_action = ("pause", "pause") if running else ("play", "pause" if playing else "play")
        play_tip = "Pause" if running else ("Resume" if playing else "Play recording")
        if is_read:
            self._icon(top, play_icon, play_action, play_tip)
            summ = self._icon(top, "sparkles", "summarize",
                              "View original" if summarized else "Summarize",
                              color=t.P.button if summarized else None)
            if summarized:
                summ.setObjectName("summarizedButton")
                summ.setStyleSheet(f"QPushButton {{ background: {t.P.lilac}; border-radius: 8px; }}")
            self._icon(top, "trash-2", "delete", "Delete", danger=True)
            top.addWidget(self._more_read())
        else:
            self._icon(top, play_icon, play_action, play_tip)
            self._icon(top, "copy", "copy", "Copy")
            if not always_save:
                self._icon(
                    top,
                    "bookmark-filled" if entry.saved else "bookmark",
                    "save",
                    "Unsave" if entry.saved else "Save beyond 24 hours",
                )
            if entry.kind != "smart":  # its recording is the instruction, not the text shown
                self._icon(top, "rotate-ccw", "retry", "Retry transcription")
            self._icon(top, "trash-2", "delete", "Delete", danger=True)
            top.addWidget(self._more_dictation())
        body.addLayout(top)

        lines = (entry.text or "").strip().splitlines() or [""]
        preview = lines[0][:160] if compact else "\n".join(lines[:3])
        if compact:
            text = w.ElideLabel(preview, 13)  # one line ending in “…” (UI2 Home)
        else:
            text = QLabel(preview)
            text.setFont(t.sans(13))
            text.setStyleSheet(f"color: {t.P.ink};")
            text.setWordWrap(True)
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.addWidget(text)
        if not compact and (len(lines) > 3 or len(entry.text or "") > 280):
            more = w.link("View full text", 12)
            more.clicked.connect(lambda: self.action.emit("full_text", entry.id))
            body.addWidget(more, 0, Qt.AlignmentFlag.AlignLeft)

        meta_bits = []
        extra = entry.extra or {}
        if extra.get("instruction") and not compact:
            label = "You asked" if entry.kind == "smart" else "Edit"
            ins = QLabel(f"{label}: “{str(extra['instruction'])[:160]}”")
            ins.setWordWrap(True)
            ins.setFont(t.sans(12))
            ins.setStyleSheet(f"color: {t.P.muted};")
            body.addWidget(ins)
        if extra.get("app"):
            meta_bits.append(str(extra["app"]))
        if extra.get("language"):
            from kyenote.languages import LANGUAGE_NAMES
            meta_bits.append(LANGUAGE_NAMES.get(extra["language"], extra["language"]))
        if extra.get("cleaned"):
            meta_bits.append("Cleaned by Sarvam")
        if meta_bits and not compact:
            meta = QLabel(" · ".join(meta_bits))
            meta.setFont(t.sans(11))
            meta.setStyleSheet(f"color: {t.P.faint};")
            body.addWidget(meta)

    def _icon(self, layout, name: str, action: str, tip: str, danger: bool = False, color: str | None = None):
        b = w.icon_button(name, tip, danger=danger, color=color, size=15, button_size=self._btn)
        b.setAccessibleName(tip)
        b.clicked.connect(lambda _=False, a=action: self.action.emit(a, self.entry.id))
        layout.addWidget(b)
        return b

    def _more_dictation(self) -> QToolButton:
        menu = QMenu(self)
        entry = self.entry
        showing_raw = bool(entry.extra.get("showing_raw"))
        if showing_raw or (entry.raw_text and entry.raw_text != entry.text):
            # After Undo the raw words show, so offer Redo; otherwise offer Undo.
            label = "Redo AI edits" if showing_raw else "Undo AI edits"
            menu.addAction(label, lambda: self.action.emit("undo_ai", entry.id))
        trans = menu.addMenu("Translate")
        for code, name in DICTATE_LANGUAGES:
            if code == "auto":
                continue
            trans.addAction(name, lambda c=code: self.action.emit(f"translate:{c}", entry.id))
        menu.addAction("Read aloud", lambda: self.action.emit("read", entry.id))
        if entry.kind in ("dictation", "dictation_edit"):
            menu.addAction("Summarize", lambda: self.action.emit("summarize", entry.id))
        if entry.extra.get("edit_audio"):
            menu.addAction("Play voice edit", lambda: self.action.emit("play_edit", entry.id))
        menu.addSeparator()
        menu.addAction("Delete voice note only", lambda: self.action.emit("delete_audio", entry.id))
        if entry.kind in ("edit", "dictation_edit") and entry.before_text:
            showing_before = bool(entry.extra.get("showing_before"))
            menu.addAction("Redo voice edit" if showing_before else "Undo voice edit",
                           lambda: self.action.emit("undo_edit", entry.id))
        btn = self._kebab(menu)
        return btn

    def _more_read(self) -> QToolButton:
        menu = QMenu(self)
        entry = self.entry  # v3 bug: this was missing, so Translate and the voice option did nothing
        trans = menu.addMenu("Translate")
        for code, name in DICTATE_LANGUAGES:
            if code == "auto":
                continue
            trans.addAction(name, lambda c=code: self.action.emit(f"translate:{c}", entry.id))
        menu.addAction("Read with a different voice", lambda: self.action.emit("voice", entry.id))
        return self._kebab(menu)

    def _kebab(self, menu: QMenu) -> QToolButton:
        from PySide6.QtCore import QSize
        from kyenote.ui import icons

        btn = QToolButton()
        btn.setToolTip("More")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFixedSize(self._btn, self._btn)
        btn.setIconSize(QSize(15, 15))
        btn.setIcon(icons.qicon("ellipsis-vertical", 15, t.P.muted))
        btn.setAutoRaise(True)
        btn.setArrowType(Qt.ArrowType.NoArrow)
        btn.setStyleSheet(
            f"QToolButton {{ border: none; background: transparent; border-radius: 8px; padding: 0; }}"
            f"QToolButton:hover {{ background: {t.P.lilac}; }}"
            f"QToolButton::menu-indicator {{ image: none; width: 0px; }}"
        )
        btn.setMenu(menu)
        btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        return btn
