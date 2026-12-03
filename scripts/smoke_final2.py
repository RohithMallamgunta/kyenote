"""Final round screenshots (offscreen, dummy key, no Sarvam calls).

    QT_QPA_PLATFORM=offscreen python scripts/smoke_final2.py [--out DIR]
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["KYENOTE_DATA_DIR"] = tempfile.mkdtemp(prefix="kyenote-smoke-final2-")
os.environ.pop("SARVAM_API_KEY", None)  # never use (or show) a real key here


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="/workspace/kyenote-smoke-final2")
    out = Path(parser.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)

    from PySide6.QtCore import QEventLoop, QRect, QTimer
    from PySide6.QtGui import QFontDatabase
    from PySide6.QtWidgets import QApplication, QScrollArea

    from kyenote.app import Controller
    from kyenote.credentials import MemoryCredentialStore
    from kyenote.ui.theme import apply_theme

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    for font_path in Path("/home/box/.local/share/fonts").glob("NotoSans*.ttf"):
        QFontDatabase.addApplicationFont(str(font_path))
    apply_theme(app)
    problems: list[str] = []

    def pump(seconds: float = 0.2) -> None:
        loop = QEventLoop()
        QTimer.singleShot(int(seconds * 1000), loop.quit)
        loop.exec()

    def shot(widget, name: str) -> None:
        pump()
        widget.grab().save(str(out / f"{name}.png"))
        print("  ", name + ".png")

    def scroll_to(ob, widget) -> None:
        page = ob.stack.currentWidget()
        for area in page.findChildren(QScrollArea):
            if area.objectName() == "setupScroll":
                area.ensureWidgetVisible(widget, 8, 40)

    c = Controller(app, credentials=MemoryCredentialStore())
    ob = c.onboarding
    assert ob is not None
    ob.resize(940, 680)
    ob.show()
    from PySide6.QtWidgets import QLabel
    if any("Welcome back" in lab.text() for lab in ob.findChildren(QLabel)):
        problems.append("welcome back on first run")
    shot(ob, "01-onboarding-hello")
    ob.first_name.setText("Rohith")
    ob.last_name.setText("Mallamgunta")
    pump()
    shot(ob, "01b-onboarding-hello-filled")
    ob._next()
    pump()
    shot(ob, "02-onboarding-connect-sarvam")
    ob.key_tested(True, "✓ Key works (offline smoke test).")
    c._key = "sk_dummy_screenshot_key"
    ob.go(2)
    pump(0.4)
    shot(ob, "03-onboarding-dictation-mic")
    scroll_to(ob, ob.silence_box)
    shot(ob, "03b-onboarding-dictation-mic-scrolled")
    names = [e.get("word") if isinstance(e, dict) else getattr(e, "word", e) for e in c.settings.dictionary] \
        if hasattr(c.settings, "dictionary") else []
    print("   dictionary after Hello:", names)
    ob.go(5)
    pump()
    ob.voice_picker.model.set_value("bulbul:v4-flash")
    pump()
    shot(ob, "04-onboarding-read-aloud")
    first = next(iter(ob.read_option_buttons.values()))
    scroll_to(ob, first)
    shot(ob, "04b-onboarding-read-aloud-options")
    scroll_to(ob, ob.voice_picker)
    shot(ob, "04c-onboarding-read-aloud-cost-warning")
    ob.go(6)
    shot(ob, "05-onboarding-mouse-orb")

    c.chooser.popup()
    pump(0.4)
    shot(c.chooser, "06-chooser-4-options")
    c.chooser.close_chooser()

    popup = c.tray_popup
    popup.refresh(c.tray_recent(), False)
    popup.show_near(QRect(1180, 760, 24, 24))
    pump(0.3)
    shot(popup, "07-tray-popup")
    popup.hide()

    from kyenote import splash
    ind = splash.opening_indicator()
    pump(0.3)
    if ind is not None:
        shot(ind.win, "09-opening-kyenote-indicator")
        ind.close()

    ob.hide()
    c.settings.onboarding_complete = True
    c.show_main()
    pump(0.6)
    main = c.main
    main.resize(1100, 720)
    shot(main, "08-main-sidebar-feedback-link")
    # Home: Bulbul credit notice, light and dark (Bulbul v4 flash is the default model).
    main.show_section("home")
    if main.home_cost_notice.isHidden():
        problems.append("Bulbul notice missing on Home")
    shot(main, "10-home-bulbul-notice")
    main.apply_theme_now("dark")
    shot(main, "10b-home-bulbul-notice-dark")
    main.apply_theme_now("light")
    main.resize(820, 620)
    shot(main, "10c-home-bulbul-notice-narrow")
    main.resize(1100, 720)
    main.home_cost_notice.close_btn.click()
    shot(main, "10d-home-bulbul-notice-dismissed")
    if hasattr(main, "show_page"):
        main.show_page("read")
    for name in ("read",):
        try:
            main.pages_stack.setCurrentWidget(main.pages[name])  # best effort
        except Exception:
            pass
    print("problems:", problems or "none")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
