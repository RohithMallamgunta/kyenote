"""Screenshots for System default / dark theme and the Dictation emoji banner.

    QT_QPA_PLATFORM=offscreen python scripts/smoke_theme.py [--out DIR]
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["KYENOTE_DATA_DIR"] = tempfile.mkdtemp(prefix="kyenote-theme-smoke-")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="/workspace/kyenote-smoke-beta")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    from PySide6.QtCore import QEventLoop, QPoint, QRect, QTimer, Qt
    from PySide6.QtGui import QFontDatabase, QPainter, QPixmap
    from PySide6.QtWidgets import QApplication, QScrollArea

    from kyenote.app import Controller
    from kyenote.clipboard_store import ClipEntry
    from kyenote.credentials import MemoryCredentialStore
    from kyenote.ui import theme as theme_mod
    from kyenote.ui.theme import apply_theme

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    for font_path in Path("/home/box/.local/share/fonts").glob("NotoSans*.ttf"):
        QFontDatabase.addApplicationFont(str(font_path))
    apply_theme(app, "light")

    def pump(seconds: float = 0.2) -> None:
        loop = QEventLoop()
        QTimer.singleShot(int(seconds * 1000), loop.quit)
        loop.exec()

    def content_scroll(root):
        areas = [a for a in root.findChildren(QScrollArea) if a.isVisible() and a.widget() is not None]
        return max(areas, key=lambda a: a.viewport().width() * a.viewport().height()) if areas else None

    def reveal(root, widget, top: int = 72) -> None:
        for area in root.findChildren(QScrollArea):
            if area.isVisible() and area.isAncestorOf(widget):
                inner = area.widget()
                pos = widget.mapTo(inner, widget.rect().topLeft())
                area.verticalScrollBar().setValue(max(0, pos.y() - top))
        pump(0.08)

    def grab_window_full_scroll(window, path: Path) -> None:
        """Grab the window with the visible page fully unrolled (resize or stitch)."""
        pump(0.15)
        area = content_scroll(window)
        if area is None:
            window.grab().save(str(path))
            return
        inner = area.widget()
        inner.adjustSize()
        QApplication.processEvents()
        needed = max(inner.sizeHint().height(), inner.height(), inner.sizeHint().height())
        gap = needed - area.viewport().height()
        if gap > 0:
            window.resize(window.width(), window.height() + gap + 24)
            pump(0.15)
            area.verticalScrollBar().setValue(0)
            pump(0.08)
        area.verticalScrollBar().setValue(0)
        pump(0.08)
        # If anything still overflows, stitch the full inner into the viewport.
        overflow = inner.grab().height() - area.viewport().height()
        frame = window.grab()
        if overflow <= 2:
            frame.save(str(path))
            return
        content = inner.grab()
        origin = area.viewport().mapTo(window, area.viewport().rect().topLeft())
        height = origin.y() + content.height() + 16
        canvas = QPixmap(frame.width(), height)
        canvas.fill(frame.toImage().pixelColor(0, 0))
        p = QPainter(canvas)
        p.drawPixmap(0, 0, frame)
        p.drawPixmap(origin, content)
        # Keep the sidebar from the tall frame: redraw the left strip full height
        # by stretching the existing sidebar column from `frame`.
        p.end()
        canvas.save(str(path))

    c = Controller(app, credentials=MemoryCredentialStore(), show_window=False)
    c._key = "sk_dummy_screenshot_key"
    s = c.settings
    s.onboarding_complete = True
    s.welcome_seen = True
    s.whats_new_seen = "beta-1"
    s.first_name = "Rohith"
    s.theme = "system"
    today = date.today()
    s.stats_words = 14820
    s.stats_dictation_seconds = 14820 / 132 * 60
    s.stats_days = [(today - timedelta(days=i)).isoformat() for i in range(11, -1, -1) if i != 4]
    s.edits_applied = 36
    s.reads = 18

    now = time.time()
    c.history.add("dictation",
                  "Draft for Priya: the beta build is ready to try. Install it with setup.bat, "
                  "and send anything odd through Settings, Feedback.",
                  now=now - 600)
    c.history.add("edit",
                  "Could you please share the latest figures by Friday? Thank you.",
                  now=now - 300)
    c.history.add("smart",
                  "Subject: Beta testers\n\nHi team, Kyenote is ready for a first look this week. "
                  "A short note on anything that feels off would help a lot.\n\nThanks, Rohith",
                  now=now - 80)
    c.clips = [
        ClipEntry("c1", "jpr7547@gmail.com", now - 120, "focus_changed"),
        ClipEntry("c2", "setup.bat /console", now - 40, "paste_failed"),
    ]

    # ---- tray popup in dark, with a recent entry
    c._on_theme("dark")
    popup = c.tray_popup
    popup.refresh(c.tray_recent(), False)
    popup.show_near(QRect(1180, 770, 24, 24))
    pump()
    popup.grab().save(str(out / "tray-popup-dark.png"))
    popup.hide()
    print("  tray-popup-dark")

    c.show_main()
    m = c.main
    m.resize(1280, 860)
    m.set_history(c.history.entries)
    m.set_clips(c.clips)
    m.refresh_stats()
    pump()

    # ---- full Home in dark
    m.show_section("home")
    pump(0.2)
    grab_window_full_scroll(m, out / "home-dark.png")
    print("  home-dark", QPixmap(str(out / "home-dark.png")).size())
    m.resize(1280, 860)

    # ---- Dictation emoji banner, dark
    m.show_section("dictation")
    pump(0.15)
    reveal(m, m.emoji_card, top=90)
    pump()
    m.grab().save(str(out / "dictation-emoji-banner-dark.png"))
    print("  dictation-emoji-banner-dark")

    # ---- Settings: System default picker (closed combo, clearly selected)
    c._on_theme("system")
    m.resize(1280, 860)
    m.show_section("settings")
    pump(0.15)
    for area in m.findChildren(QScrollArea):
        area.verticalScrollBar().setValue(0)
    pump(0.08)
    m.theme_box.set_value("system")
    pump()
    m.grab().save(str(out / "settings-theme-system-default.png"))
    print("  settings-theme-system-default")

    # ---- Dictation emoji banner, light (match earlier light screenshots)
    c._on_theme("light")
    m.resize(1280, 860)
    m.show_section("dictation")
    pump(0.15)
    reveal(m, m.emoji_card, top=90)
    pump()
    m.grab().save(str(out / "dictation-emoji-banner.png"))
    print("  dictation-emoji-banner")

    c.quit()
    print("screenshots in", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
