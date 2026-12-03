"""A small "Starting Kyenote" window with a progress bar, shown while the app loads.

`python -m kyenote` shows it before the heavy imports (kyenote.app, Sarvam client, audio),
then main() moves the bar along and closes it once the first window is up. Only Qt is
imported here so it appears quickly. If anything fails, Kyenote starts without it.
"""

from __future__ import annotations

import sys


def prepare_process() -> None:
    """Process-wide settings that must happen before QApplication exists (Windows DPI, app id)."""
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(2)
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Kyenote.App")
        except Exception:
            pass


def _set_kyenote_icon(win=None) -> None:
    """Final build (taskbar icon): give the app and the splash the Kyenote icon from the very first
    window. The splash is an unowned popup, so Windows gives it a taskbar button; created with no icon,
    the taskbar kept a blank icon for Kyenote until a later icon change (a theme switch) refreshed it."""
    try:
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import QApplication
        from kyenote.resources import resource_path

        path = resource_path("logo", "kyenote.ico")
        if not path.exists():
            path = resource_path("logo", "kyenote-icon-256.png")
        icon = QIcon(str(path))
        if icon.isNull():
            return
        app = QApplication.instance()
        if app is not None:
            app.setWindowIcon(icon)
        if win is not None:
            win.setWindowIcon(icon)
    except Exception:
        pass


class Splash:
    def __init__(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QPixmap
        from PySide6.QtWidgets import QFrame, QLabel, QProgressBar, QVBoxLayout

        win = QFrame(None, Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint
                     | Qt.WindowType.WindowStaysOnTopHint)
        win.setObjectName("kySplash")
        win.setFixedSize(360, 150)
        win.setStyleSheet(
            "#kySplash { background: #FFFFFF; border: 1px solid #E3E5F0; border-radius: 14px; }"
            "QLabel { color: #12142B; background: transparent; }"
            "QLabel#kySplashNote { color: #5B6078; }"
            "QProgressBar { background: #E3E5F0; border: none; border-radius: 4px; height: 8px; }"
            "QProgressBar::chunk { background: #6D5DFC; border-radius: 4px; }"
        )
        lay = QVBoxLayout(win)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(10)
        logo = QLabel()
        try:
            from kyenote.resources import resource_path
            pix = QPixmap(str(resource_path("logo", "kyenote-logo-ink.png")))
            if not pix.isNull():
                logo.setPixmap(pix.scaledToHeight(30, Qt.TransformationMode.SmoothTransformation))
            else:
                logo.setText("Kyenote")
        except Exception:
            logo.setText("Kyenote")
        lay.addWidget(logo)
        self.note = QLabel("Starting Kyenote…")
        self.note.setObjectName("kySplashNote")
        lay.addWidget(self.note)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        lay.addWidget(self.bar)
        lay.addStretch(1)
        self.win = win
        _set_kyenote_icon(win)

    def show(self) -> None:
        from PySide6.QtGui import QGuiApplication
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            self.win.move(geo.center().x() - self.win.width() // 2, geo.center().y() - self.win.height() // 2)
        self.win.show()
        self.pump()

    def step(self, value: int, text: str = "") -> None:
        try:
            self.bar.setValue(max(self.bar.value(), min(100, int(value))))
            if text:
                self.note.setText(text)
            self.pump()
        except Exception:
            pass

    def pump(self) -> None:
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            app.processEvents()

    def close(self) -> None:
        try:
            self.win.close()
            self.win.deleteLater()
        except Exception:
            pass


def opening_indicator(text: str = "Opening Kyenote…") -> "Splash | None":
    """The same small window, used while the main window is built after setup finishes
    (that takes a second or two; without this it looked like Kyenote had crashed)."""
    try:
        splash = Splash()
        splash.bar.setRange(0, 0)  # a moving bar: no fake percentages
        splash.note.setText(text)
        splash.win.setObjectName("kySplash")
        splash.show()
        return splash
    except Exception:
        return None


def early_splash() -> "Splash | None":
    """Create the QApplication (same settings main() would use) and show the splash."""
    try:
        prepare_process()
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication

        if QApplication.instance() is None:
            QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
            QApplication(sys.argv)
        splash = Splash()
        splash.show()
        splash.step(10, "Starting Kyenote…")
        return splash
    except Exception:
        return None
