"""Screenshots of the tray popup (offscreen, dummy key, no Sarvam calls).

    QT_QPA_PLATFORM=offscreen python scripts/smoke_tray.py [--out DIR]
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["KYENOTE_DATA_DIR"] = tempfile.mkdtemp(prefix="kyenote-tray-smoke-")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="/workspace/kyenote-smoke-beta")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    from PySide6.QtCore import QEventLoop, QRect, QTimer
    from PySide6.QtGui import QFontDatabase
    from PySide6.QtWidgets import QApplication

    from kyenote.app import Controller
    from kyenote.credentials import MemoryCredentialStore
    from kyenote.ui.theme import apply_theme

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    for font_path in Path("/home/box/.local/share/fonts").glob("NotoSans*.ttf"):
        QFontDatabase.addApplicationFont(str(font_path))
    apply_theme(app)

    def pump(seconds: float = 0.2) -> None:
        loop = QEventLoop()
        QTimer.singleShot(int(seconds * 1000), loop.quit)
        loop.exec()

    c = Controller(app, credentials=MemoryCredentialStore(), show_window=False)
    c._key = "sk_dummy_screenshot_key"
    c.settings.onboarding_complete = True
    popup = c.tray_popup
    anchor = QRect(1180, 770, 24, 24)

    popup.refresh(c.tray_recent(), False)
    popup.show_near(anchor)
    pump()
    popup.grab().save(str(out / "tray-popup-empty.png"))
    popup.hide()

    c.history.add("dictation", "Draft for Priya: the beta build is ready to try. Install it with setup.bat, "
                  "and send anything odd through Settings, Feedback. Thanks for testing this week.",
                  now=time.time())
    popup.refresh(c.tray_recent(), False)
    popup.show_near(anchor)
    pump()
    popup.grab().save(str(out / "tray-popup.png"))
    popup.hide()
    print("tray-popup.png, tray-popup-empty.png in", out)
    c.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
