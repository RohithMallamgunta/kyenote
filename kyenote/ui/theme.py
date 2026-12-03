"""Kyenote design system: tokens, type, spacing, and the app stylesheet.

The look stays close to the baseline (Sora + Inter, violet accent, quiet
cards). Tokens cover light and dark, and every control should read from them
so a theme change can be applied live without restarting the window.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPixmap

from kyenote.resources import resource_path

# --------------------------------------------------------------------------- spacing / type / radii
# 4px grid.
SPACE_1 = 4
SPACE_2 = 8
SPACE_3 = 12
SPACE_4 = 16
SPACE_5 = 20
SPACE_6 = 24
SPACE_8 = 32
SPACE_10 = 40

TYPE_DISPLAY = 26   # Home hero title (Sora)
TYPE_TITLE = 26     # Page titles
TYPE_HEADING = 15   # Card headings
TYPE_SECTION = 15   # Section headings inside pages (v4: bigger, bolder, ink)
TYPE_BODY = 13      # UI text
TYPE_CAPTION = 11   # Helper text, axis labels
TYPE_STAT = 26      # Big metric numbers
TYPE_KEYCAP = 12

RADIUS_CARD = 12
RADIUS_BUTTON = 8
RADIUS_INPUT = 8
RADIUS_KEYCAP = 7
RADIUS_CHECK = 4

BUTTON_HEIGHT = 32
INPUT_HEIGHT = 32
KEYCAP_HEIGHT = 24
CHECK_SIZE = 16


@dataclass(frozen=True)
class Palette:
    name: str
    violet: str
    deep: str
    cyan: str
    saffron: str
    midnight: str
    ink: str
    muted: str
    mist: str
    paper: str
    card: str
    line: str
    lilac: str
    danger: str
    danger_bg: str
    ok: str
    ok_bg: str
    warn: str
    warn_bg: str
    logo: str
    mark: str
    chevron: str
    heat0: str
    heat1: str
    heat2: str
    heat3: str
    heat4: str
    # Tick on a filled checkbox; always white on violet.
    tick: str
    # Subtle shadow, used sparingly on the hero and dialogs.
    shadow: str
    # v4: one filled button style (white text) with its own colour per theme,
    # link-style text actions, and the page background (flat or gradient).
    button: str = "#6D5DFC"
    button_hover: str = "#4B3FD9"
    link: str = "#4B3FD9"
    page_bg: str = "#EEF0F8"
    hero_start: str = "#ECEAFF"
    danger_fill: str = "#C0352B"
    # UI2 (approved one-screen redesign): highlighted cards, shortcut chips,
    # card-title icon badges, inputs, single-choice tiles, the panel border.
    hl_bg: str = "#F4F2FF"
    chip_bg: str = "#ECEAFF"
    chip_line: str = "#CFC9FA"
    chip_text: str = "#4B3FD9"
    badge_bg: str = "#ECEAFF"
    badge_line: str = "#D9D5FB"
    input_bg: str = "#FFFFFF"
    input_line: str = "#D5D8E8"
    opt_bg: str = "#FFFFFF"
    panel_line: str = "#E3E5F0"
    faint: str = "#6E738C"
    soft_line: str = "#E3E5F0"
    toggle_off: str = "#C9CCDD"
    ghost_bg: str = "#FFFFFF"
    danger_line: str = "#F0C4C0"
    warn_line: str = "#F0D6B2"
    ok_line: str = "#BFE5CF"
    stat_line: str = "#DCD8FA"
    ex_bg: str = "#FFFFFF"
    nav_text: str = "#2A2D45"


# Light: baseline colours. Page is mist, work surface is paper, cards are a
# soft grey so they sit quietly on the white canvas.
LIGHT = Palette(
    name="light",
    violet="#6D5DFC", deep="#4B3FD9", cyan="#22D3EE", saffron="#FF9F43",
    midnight="#0E1230", ink="#12142B", muted="#5B6078",
    mist="#EEF0F8", paper="#FFFFFF", card="#F6F7FC", line="#E3E5F0",
    lilac="#ECEAFF", danger="#C0352B", danger_bg="#FDECEC",
    ok="#1F7A4D", ok_bg="#E6F6EE", warn="#9A5B12", warn_bg="#FFF3E6",
    logo="kyenote-logo-ink.png", mark="kyenote-mark-ink.png",
    chevron="ui/chevron-right-dark.png",
    heat0="#EEF0F8", heat1="#D7D4FB", heat2="#A8A0F5", heat3="#6D5DFC", heat4="#4B3FD9",
    tick="#FFFFFF", shadow="rgba(18, 20, 43, 0.08)",
    button="#5B4CF0", button_hover="#4B3FD9", link="#4B3FD9",
    page_bg="#EEF0F8", hero_start="#ECEAFF",
)

# Dark: elevated surfaces (paper, card, dialogs) must be clearly lighter than
# the page, with a visible border and light text. This is what made earlier
# dialogs unreadable (black on black).
DARK = Palette(
    name="dark",
    # v4: neutral black/grey surfaces (no blue cast) with a teal accent so
    # buttons don't look like the light theme's violet.
    violet="#2BB3B1", deep="#7FDCDA", cyan="#5AE1F5", saffron="#FFB366",
    midnight="#050506", ink="#F4F4F5", muted="#A1A1AA",
    mist="#0C0C0E", paper="#161618", card="#1F1F23", line="#34343B",
    lilac="#1D2F30", danger="#E39A9A", danger_bg="#2A1D1E",
    ok="#6EDC9A", ok_bg="#16261D", warn="#F2C46B", warn_bg="#2C2414",
    logo="kyenote-logo-white.png", mark="kyenote-mark-white.png",
    chevron="ui/chevron-right-light.png",
    heat0="#1F1F23", heat1="#1D3B3B", heat2="#1F6E6D", heat3="#2BB3B1", heat4="#8FE6E4",
    tick="#FFFFFF", shadow="rgba(0, 0, 0, 0.45)",
    button="#14868A", button_hover="#1A9EA3", link="#5FD0CE",
    page_bg="#0C0C0E",
    hero_start="#24242A", danger_fill="#A8474A",
    hl_bg="#172425", chip_bg="#1D3B3B", chip_line="#2F6A68", chip_text="#B7F3F1",
    badge_bg="#1D3B3B", badge_line="#2A5554", input_bg="#141416", input_line="#3A3A42",
    opt_bg="#19191C", panel_line="#26262B", faint="#858587", soft_line="#2A2A30",
    toggle_off="#3F3F46", ghost_bg="#26262B", danger_line="#4A3236", warn_line="#4A3D1F", ok_line="#24432F",
    stat_line="#2F3F40", ex_bg="#141416", nav_text="#D4D4D8",
)

# Back-compat aliases, updated by set_theme().
P = LIGHT
VIOLET = P.violet
DEEP_VIOLET = P.deep
CYAN = P.cyan
SAFFRON = P.saffron
MIDNIGHT = P.midnight
INK = P.ink
SLATE = P.muted
MIST = P.mist
WHITE = P.paper
CLOUD = P.card
HAZE = P.line
LILAC = P.lilac
DANGER = P.danger
DANGER_BG = P.danger_bg
OK = P.ok
OK_BG = P.ok_bg

_FAMILIES: dict[str, str] = {}


def _qt_color_scheme() -> str | None:
    """'light' or 'dark' from Qt 6.5+ QStyleHints, or None if unknown or unavailable."""
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication

        hints = QGuiApplication.styleHints()
        if hints is None or not hasattr(hints, "colorScheme"):
            return None
        scheme = hints.colorScheme()
        ColorScheme = getattr(Qt, "ColorScheme", None)
        if ColorScheme is None:
            return None
        if scheme == ColorScheme.Dark:
            return "dark"
        if scheme == ColorScheme.Light:
            return "light"
    except Exception:
        return None
    return None


def _windows_apps_use_light_theme() -> bool | None:
    """Windows AppsUseLightTheme (True = light). None on non-Windows or on any error."""
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return bool(int(value))
    except Exception:
        return None


def system_prefers_dark() -> bool:
    """True when Windows or Qt says apps should use a dark theme. Defaults to light."""
    scheme = _qt_color_scheme()
    if scheme == "dark":
        return True
    if scheme == "light":
        return False
    registry = _windows_apps_use_light_theme()
    if registry is not None:
        return not registry
    return False


def resolve_theme(preference: str) -> str:
    """Map a stored preference to a palette name: always 'light' or 'dark', never 'system'."""
    name = str(preference or "").strip().lower()
    if name == "dark":
        return "dark"
    if name == "light":
        return "light"
    return "dark" if system_prefers_dark() else "light"


def set_theme(name: str) -> Palette:
    """Switch the active palette and republish the legacy colour aliases.

    `name` should already be the resolved 'light' or 'dark'. If 'system' slips
    through, it is resolved first so P.name is never 'system'.
    """
    global P, VIOLET, DEEP_VIOLET, CYAN, SAFFRON, MIDNIGHT, INK, SLATE, MIST
    global WHITE, CLOUD, HAZE, LILAC, DANGER, DANGER_BG, OK, OK_BG, STYLESHEET
    resolved = resolve_theme(name)
    P = DARK if resolved == "dark" else LIGHT
    VIOLET, DEEP_VIOLET, CYAN, SAFFRON = P.violet, P.deep, P.cyan, P.saffron
    MIDNIGHT, INK, SLATE = P.midnight, P.ink, P.muted
    MIST, WHITE, CLOUD, HAZE, LILAC = P.mist, P.paper, P.card, P.line, P.lilac
    DANGER, DANGER_BG, OK, OK_BG = P.danger, P.danger_bg, P.ok, P.ok_bg
    STYLESHEET = build_stylesheet()
    return P


def load_fonts() -> None:
    fonts = resource_path("fonts")
    if not fonts.exists():
        return
    for path in sorted(fonts.glob("*.ttf")):
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id >= 0:
            for family in QFontDatabase.applicationFontFamilies(font_id):
                _FAMILIES[path.stem] = family


def _family(stem: str, fallback: str) -> str:
    return _FAMILIES.get(stem, fallback)


def sans(size: int, weight: str = "regular") -> QFont:
    font = QFont(_family("Inter-Regular" if weight == "regular" else
                         "Inter-Medium" if weight == "medium" else "Inter-Semibold", "Inter"))
    font.setPixelSize(size)
    font.setWeight({"regular": QFont.Weight.Normal, "medium": QFont.Weight.Medium,
                    "semibold": QFont.Weight.DemiBold, "bold": QFont.Weight.Bold}.get(weight, QFont.Weight.Normal))
    return font


def heading(size: int, weight: str = "semibold") -> QFont:
    font = QFont(_family("Sora", "Sora"))
    font.setPixelSize(size)
    font.setWeight(QFont.Weight.Bold if weight == "bold" else QFont.Weight.DemiBold)
    return font


def pixmap(name: str, height: int = 0) -> QPixmap:
    from PySide6.QtCore import Qt
    if name.startswith("ui/"):
        path = resource_path(*name.split("/"))
    elif name.startswith("logo/"):
        path = resource_path(*name.split("/"))
    else:
        path = resource_path("logo", name)
        if not path.exists():
            path = resource_path(name)
    image = QPixmap(str(path))
    if height and not image.isNull():
        image = image.scaledToHeight(height, Qt.TransformationMode.SmoothTransformation)
    return image


def logo_pixmap(height: int = 28) -> QPixmap:
    return pixmap(P.logo, height)


def mark_pixmap(height: int = 22) -> QPixmap:
    return pixmap(P.mark, height)


def app_icon() -> QIcon:
    path = resource_path("logo", "kyenote.ico")
    if path.exists():
        return QIcon(str(path))
    return QIcon(str(resource_path("logo", "kyenote-icon-256.png")))


class _IconRefresher(QObject):
    """Sets a window's icon again shortly after it is first shown (final build, taskbar icon).

    On Windows the taskbar sometimes kept a blank Kyenote icon until the icon was set again on the
    already-shown window (a light/dark switch did that). This does the same each time the window is
    shown: right away, and again after the start-up splash has closed. Never raises."""

    DELAYS_MS = (0, 700)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        from PySide6.QtCore import QEvent, QTimer
        if event.type() == QEvent.Type.Show:
            for delay in self.DELAYS_MS:
                QTimer.singleShot(delay, obj, lambda w=obj: _set_icon_safely(w))
        return False


def _set_icon_safely(widget) -> None:
    try:
        widget.setWindowIcon(app_icon())
    except Exception:
        pass


def refresh_icon_after_show(widget) -> None:
    try:
        refresher = _IconRefresher(widget)
        widget.installEventFilter(refresher)
    except Exception:
        pass


def color(token: str) -> QColor:
    return QColor(getattr(P, token))


def build_stylesheet() -> str:
    p = P
    return f"""
QWidget {{ color: {p.ink}; }}
QLabel {{ background: transparent; color: {p.ink}; }}
QLineEdit, QTextEdit, QPlainTextEdit {{
    background: {p.input_bg}; color: {p.ink}; border: 1px solid {p.input_line};
    border-radius: {RADIUS_INPUT}px; padding: 5px 10px; min-height: 20px; font-size: 13px;
    selection-background-color: {p.lilac}; selection-color: {p.ink};
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {{ border: 1px solid {p.violet}; }}
QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled {{
    color: {p.muted}; background: {p.card};
}}
QComboBox {{
    background: {p.input_bg}; color: {p.ink}; border: 1px solid {p.input_line};
    border-radius: {RADIUS_INPUT}px;
    padding: 4px 30px 4px 10px; min-height: 22px; font-size: 13px;
}}
QComboBox:focus {{ border: 1px solid {p.violet}; }}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 24px;
    border: none;
    margin: 0 8px 0 0;
}}
QComboBox::down-arrow {{
    image: none;
    width: 0;
    height: 0;
}}
QComboBox QAbstractItemView {{
    background: {p.paper}; color: {p.ink}; selection-background-color: {p.lilac};
    selection-color: {p.ink}; border: 1px solid {p.line}; outline: 0;
}}
QCheckBox, QRadioButton {{ spacing: 9px; background: transparent; color: {p.ink}; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: {CHECK_SIZE}px; height: {CHECK_SIZE}px; }}
QCheckBox::indicator {{ border: 1px solid {p.line}; border-radius: {RADIUS_CHECK}px; background: {p.paper}; }}
QCheckBox::indicator:checked {{ background: {p.violet}; border: 1px solid {p.violet}; }}
QRadioButton::indicator {{ border: 1px solid {p.line}; border-radius: 8px; background: {p.paper}; }}
QRadioButton::indicator:checked {{ background: {p.violet}; border: 1px solid {p.violet}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea#pageScroll, QScrollArea#pageScroll > QWidget, QWidget#scrollInner {{
    background: {p.paper}; border: none;
}}
QScrollBar:vertical {{ width: 10px; background: transparent; }}
QScrollBar::handle:vertical {{ background: {p.line}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ height: 10px; background: transparent; }}
QScrollBar::handle:horizontal {{ background: {p.line}; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QSlider::groove:horizontal {{ height: 4px; background: {p.line}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 16px; margin: -6px 0; border-radius: 8px; background: {p.violet}; }}
QProgressBar {{
    background: {p.line}; border: none; border-radius: 5px; height: 10px;
    text-align: center; color: {p.ink}; font-size: 11px;
}}
QProgressBar::chunk {{ background: {p.violet}; border-radius: 5px; }}
QToolTip {{ background: {p.midnight}; color: #FFFFFF; border: none; padding: 6px 8px; }}
QMenu {{ background: {p.paper}; color: {p.ink}; border: 1px solid {p.line}; padding: 4px; }}
QMenu::item {{ padding: 7px 16px; border-radius: 6px; }}
QMenu::item:selected {{ background: {p.lilac}; color: {p.ink}; }}
QFrame#card, QWidget#card {{
    background: {p.card}; border: 1px solid {p.line}; border-radius: {RADIUS_CARD}px;
}}
QFrame#card[ky_tint="insights"] {{
    background: {p.lilac}; border: 1px solid {p.line}; border-left: 3px solid {p.violet};
}}
QFrame#card[ky_tint="new"] {{
    background: {p.ok_bg}; border: 1px solid {p.ok_line}; border-left: 3px solid {p.ok}; border-radius: 10px;
}}
QFrame#card[ky_tint="switches"] {{
    background: {p.warn_bg}; border: 1px solid {p.line}; border-left: 3px solid {p.warn};
}}
QFrame#card[ky_tint="plain"] {{
    background: {p.paper}; border: 1px solid {p.line}; border-radius: 10px;
}}
QFrame#card[ky_panel="true"] {{
    background: {p.paper}; border: 1px solid {p.line}; border-radius: {RADIUS_CARD}px;
}}
QWidget#main, QWidget#onboarding {{ background: {p.page_bg}; }}
QFrame#work {{ background: {p.paper}; border: 1px solid {p.panel_line}; border-radius: 16px; }}
QFrame#sidebar {{ background: transparent; }}
QFrame#sep {{
    background: {p.line};
    border: none;
    min-height: 1px;
    max-height: 1px;
}}
QFrame#hero {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {p.hero_start}, stop:0.6 {p.card}, stop:1 {p.paper});
    border: 1px solid {p.line};
        border-radius: {RADIUS_CARD}px;
}}
QScrollArea#setupScroll, QScrollArea#setupScroll > QWidget, QWidget#setupScrollInner {{
    background: transparent;
    border: none;
}}
QToolButton::menu-indicator {{ image: none; width: 0; height: 0; }}

/* Buttons: kind property, so a theme change restyles them from the sheet. */
QPushButton[kind="primary"], QPushButton[kind="secondary"] {{
    background: {p.button}; color: #FFFFFF; border: 1px solid {p.button};
    border-radius: {RADIUS_BUTTON}px; padding: 0 13px; min-height: {BUTTON_HEIGHT}px;
}}
QPushButton[kind="primary"]:hover, QPushButton[kind="secondary"]:hover {{
    background: {p.button_hover}; border-color: {p.button_hover};
}}
QPushButton[kind="primary"]:disabled, QPushButton[kind="secondary"]:disabled {{
    background: {p.line}; color: {p.muted}; border: 1px solid {p.line};
}}
QPushButton[kind="primary"][active="true"], QPushButton[kind="secondary"][active="true"] {{
    background: {p.button_hover}; border: 2px solid {p.link};
}}
QPushButton[kind="outline"] {{
    background: {p.ghost_bg}; color: {p.ink}; border: 1px solid {p.input_line};
    border-radius: {RADIUS_BUTTON}px; padding: 0 12px; min-height: {BUTTON_HEIGHT}px;
}}
QPushButton[kind="outline"]:hover {{ background: {p.card}; border-color: {p.muted}; }}
QPushButton[kind="outline"][ky_small="true"] {{
    min-height: 0; padding: 0 7px; border-radius: 7px; border-color: {p.chip_line};
}}
QPushButton[kind="link"] {{
    background: transparent; color: {p.link}; border: none; padding: 2px 2px;
    text-align: left;
}}
QPushButton[kind="link"]:hover {{ text-decoration: underline; }}
QPushButton[kind="link"]:disabled {{ color: {p.muted}; }}
QPushButton[kind="link"][ky_quiet_link="true"] {{ color: {p.muted}; font-weight: 400; }}
QPushButton[kind="danger"] {{
    background: transparent; color: {p.danger}; border: 1px solid {p.danger_line};
    border-radius: {RADIUS_BUTTON}px; padding: 0 12px; min-height: {BUTTON_HEIGHT}px;
}}
QPushButton[kind="danger"]:hover {{ background: {p.danger_bg}; border-color: {p.danger}; }}
QPushButton[kind="dangerFill"] {{
    background: {p.danger_fill}; color: #FFFFFF; border: 1px solid {p.danger_fill};
    border-radius: {RADIUS_BUTTON}px; padding: 0 16px; min-height: {BUTTON_HEIGHT}px;
}}
QPushButton[kind="dangerFill"]:hover {{ border-color: {p.ink}; }}
QPushButton[kind="quiet"] {{
    background: transparent; color: {p.muted}; border: 1px solid transparent;
    border-radius: {RADIUS_BUTTON}px; padding: 0 12px; min-height: 32px;
}}
QPushButton[kind="quiet"]:hover {{ background: {p.lilac}; color: {p.ink}; }}
QPushButton[kind="icon"] {{
    background: transparent; border: none; border-radius: 8px; padding: 0;
}}
QPushButton[kind="icon"]:hover {{ background: {p.lilac}; }}


/* ---- UI2 one-screen redesign ---- */
QFrame#card[ky_hl="true"] {{ background: {p.hl_bg}; border: 1.5px solid {p.violet}; }}
QFrame#card[ky_tint="soft"] {{ background: {p.card}; border: 1px solid {p.line}; border-radius: 9px; }}
QLabel#chip {{
    background: {p.chip_bg}; color: {p.chip_text}; border: 1px solid {p.chip_line};
    border-radius: {RADIUS_KEYCAP}px; padding: 2px 8px; font-size: 12px; font-weight: 600;
}}
QLabel#chip[ky_tight="true"] {{ padding: 2px 5px; }}
QLabel#chip[ky_big="true"] {{ padding: 3px 10px; font-size: 13px; }}
QLabel#badge {{
    background: {p.badge_bg}; border: 1px solid {p.badge_line}; border-radius: 8px;
}}
QLabel#h3 {{ color: {p.link}; }}
QLabel#tag {{
    background: {p.chip_bg}; color: {p.chip_text}; border-radius: 6px; padding: 1px 7px;
    font-size: 11px; font-weight: 600;
}}
QFrame#segTabs {{
    background: {p.card}; border: 1px solid {p.line}; border-radius: 10px;
}}
QPushButton[kind="tab"] {{
    background: transparent; color: {p.muted}; border: 1px solid transparent; border-radius: 7px;
    padding: 0 12px; min-height: 26px; font-size: 12.5px; font-weight: 500;
}}
QPushButton[kind="tab"]:hover {{ color: {p.ink}; }}
QPushButton[kind="tab"]:checked {{
    background: {p.lilac}; color: {p.link}; border: 1px solid {p.chip_line}; font-weight: 600;
}}
QPushButton[kind="tabSmall"] {{
    background: transparent; color: {p.ink}; border: none; border-radius: 6px;
    padding: 0 9px; min-height: 22px; font-size: 11.5px; font-weight: 600;
}}
QPushButton[kind="tabSmall"]:checked {{ background: {p.button}; color: #FFFFFF; }}
QFrame#segSmall {{ background: {p.paper}; border: 1px solid {p.line}; border-radius: 8px; }}
QFrame#noticeBox {{ background: {p.warn_bg}; border: 1px solid {p.warn_line}; border-radius: 10px; }}
QFrame#noticeRow {{ background: transparent; border: none; border-top: 1px solid {p.warn_line}; }}
QFrame#noticeRow[ky_first="true"] {{ border-top: none; }}
QFrame#statTile {{ background: {p.card}; border: 1px solid {p.stat_line}; border-radius: 9px; }}
QFrame#sumBar {{ background: {p.card}; border: 1px solid {p.line}; border-radius: 10px; }}
QFrame#sumDiv {{ background: {p.input_line}; border: none; }}
QFrame#exBox {{ background: {p.ex_bg}; border: 1px solid {p.line}; border-radius: 8px; }}
QFrame#trigStrip {{ background: {p.hl_bg}; border: 1px solid {p.chip_line}; border-radius: 9px; }}
QFrame#offRow {{ background: {p.ex_bg}; border: 1px solid {p.input_line}; border-radius: 9px; }}
QFrame#item {{ background: transparent; border: none; border-top: 1px solid {p.soft_line}; }}
QFrame#item[ky_first="true"] {{ border-top: none; }}
QFrame#vline {{ background: {p.soft_line}; border: none; min-width: 1px; max-width: 1px; }}
QFrame#card[ky_tint="entry"] {{ background: {p.card}; border: 1px solid {p.line}; border-radius: 11px; }}
QFrame#card[ky_tint="toggle"] {{ background: {p.card}; border: 1px solid {p.line}; border-radius: 12px; }}
QFrame#card[ky_tint="emoji"] {{ background: {p.hl_bg}; border: 1.5px solid {p.violet}; border-left: 3px solid {p.violet}; }}
QLabel#tagNew {{ background: {p.button}; color: #FFFFFF; border-radius: 6px; padding: 1px 6px; font-size: 9px; font-weight: 700; }}
QLabel#numDot {{ background: {p.violet}; color: {p.paper}; border-radius: 12px; font-weight: 700; }}
/* Themed dialog: always paper on mist, never inherit a black default. */
QDialog#appDialog {{
    background: {p.paper}; color: {p.ink}; border: 1px solid {p.line};
}}
QDialog#appDialog QLabel {{ color: {p.ink}; background: transparent; }}
QDialog#appDialog QFrame#dialogFooter {{
    background: {p.card}; border-top: 1px solid {p.line};
}}
QDialog#appDialog QFrame#dialogBody, QDialog#appDialog QWidget#dialogBody {{
    background: {p.paper}; border: none;
}}
QDialog#appDialog QScrollArea, QDialog#appDialog QScrollArea > QWidget,
QDialog#appDialog QWidget#scrollInner {{
    background: {p.paper}; border: none;
}}
"""


def dialog_stylesheet() -> str:
    """Standalone sheet for top-level dialogs (they may not inherit the app sheet fully)."""
    return build_stylesheet()


STYLESHEET = build_stylesheet()


def apply_theme(app, name: str | None = None) -> None:
    load_fonts()
    set_theme(resolve_theme(name) if name else P.name)
    app.setFont(sans(TYPE_BODY))
    app.setStyleSheet(STYLESHEET)
    app.setWindowIcon(app_icon())


def restyle_widget(widget) -> None:
    """Force Qt to pick up kind/property changes after a live theme switch."""
    # Qt's style-sheet style restores the font it saw at the first polish; record the
    # widget's current font first, so a size set in code survives a restyle (UI2).
    try:
        widget.ensurePolished()  # so showing it later does not polish (and reset the font) again
        widget.setProperty("_q_styleSheetWidgetFont", widget.font())
    except Exception:
        pass
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()
