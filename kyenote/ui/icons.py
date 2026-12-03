"""Tinted Lucide SVG icons, rendered through QtSvg.

The SVGs live in assets/icons (ISC License, see LICENSE and NOTICE there).
`currentColor` is replaced with the active theme ink, muted, deep, or danger
colour so the same file works in light and dark mode.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, QSize, QUrl, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from kyenote.resources import resource_path

# Friendly names used in the UI -> vendored Lucide file stems.
ALIASES = {
    "home": "house",
    "user": "circle-user",
    "chart": "chart-column",
    "volume": "volume-2",
    "book": "book-open",
    "retry": "rotate-ccw",
    "edit": "pencil",
    "delete": "trash-2",
    "trash": "trash-2",
    "more": "ellipsis-vertical",
    "remove": "x",
    "summarize": "sparkles",
    "save": "bookmark",
    "saved": "bookmark-filled",
    # UI2 (one-screen redesign) icons, vendored as ui-*.svg.
    "cpu": "ui-cpu", "doc": "ui-doc", "chevron-down": "ui-down", "download": "ui-download",
    "eye-off": "ui-eyeoff", "flask": "ui-flask", "folder": "ui-folder", "globe": "ui-globe",
    "help": "ui-help", "info": "ui-info", "key": "ui-key", "keyboard": "ui-keyboard",
    "pointer": "ui-pointer", "chevron": "ui-right", "scan": "ui-scan", "shield": "ui-shield",
    "sliders": "ui-sliders", "smile": "ui-smile", "text": "ui-text", "type": "ui-type",
    "warn": "ui-warn",
}


def svg_path(name: str) -> Path:
    stem = ALIASES.get(name, name)
    path = resource_path("icons", f"{stem}.svg")
    if not path.is_file():
        raise FileNotFoundError(f"Missing icon: {path}")
    return path


def _device_pixel_ratio() -> float:
    try:
        from PySide6.QtGui import QGuiApplication
        app = QGuiApplication.instance()
        if app is not None:
            return max(1.0, float(app.devicePixelRatio()))
    except Exception:
        pass
    return 2.0


def _tinted_bytes(name: str, color: str) -> bytes:
    raw = svg_path(name).read_text(encoding="utf-8")
    return raw.replace("currentColor", color).encode("utf-8")


def pixmap(name: str, size: int, color: str) -> QPixmap:
    """Render `name` at a logical `size` (px), tinted with a CSS colour."""
    renderer = QSvgRenderer(QByteArray(_tinted_bytes(name, color)))
    dpr = _device_pixel_ratio()
    px = max(1, int(round(size * dpr)))
    image = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    image.setDevicePixelRatio(dpr)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    return QPixmap.fromImage(image)


def qicon(name: str, size: int, color: str) -> QIcon:
    icon = QIcon()
    pix = pixmap(name, size, color)
    icon.addPixmap(pix)
    return icon


def write_chevron(color: str, size: int = 14) -> Path:
    """Write a tinted right-chevron PNG that QComboBox stylesheets can reference."""
    import tempfile

    safe = "".join(ch if ch.isalnum() else "_" for ch in color)
    path = Path(tempfile.gettempdir()) / f"kyenote-chevron-right-{safe}-{size}.png"
    pix = pixmap("chevron-right", size, color)
    # Save the device-pixel image so the arrow stays sharp.
    image = pix.toImage()
    image.setDevicePixelRatio(1.0)
    image.save(str(path), "PNG")
    return path


def _fallback_chevron() -> Path:
    return resource_path("ui", "chevron-right-dark.png")


def chevron_url(color: str, size: int = 14) -> str:
    """Stylesheet URL for the combo chevron. Safe to call before a QApplication exists."""
    try:
        from PySide6.QtGui import QGuiApplication
        if QGuiApplication.instance() is None:
            path = _fallback_chevron()
        else:
            path = write_chevron(color, size)
    except Exception:
        path = _fallback_chevron()
    return QUrl.fromLocalFile(str(path)).toString()


def icon_size() -> QSize:
    return QSize(18, 18)
