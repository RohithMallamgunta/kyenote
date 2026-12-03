"""Screenshots of the floating bar and the small listening pill (no key needed; nothing is sent)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/workspace/kyenote-smoke-final")


def desk(w=760, h=420) -> QPixmap:
    pm = QPixmap(w, h)
    pm.fill(QColor("#DCE3EE"))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor("#FFFFFF"))
    p.setPen(QColor("#C5CCD8"))
    p.drawRoundedRect(QRect(60, 40, w - 120, 230), 10, 10)
    p.setPen(QColor("#5A6275"))
    p.setFont(QFont("DejaVu Sans", 11))
    p.drawText(QRect(80, 52, 400, 24), Qt.AlignmentFlag.AlignLeft, "New message")
    p.setPen(QColor("#20242E"))
    p.drawText(QRect(80, 90, w - 160, 24), Qt.AlignmentFlag.AlignLeft, "Hi team, quick update on the launch|")
    p.setBrush(QColor("#2B2F3A"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRect(0, h - 36, w, 36)  # taskbar
    p.end()
    return pm


def compose(widgets, name):
    pm = desk()
    p = QPainter(pm)
    for widget, pos in widgets:
        p.drawPixmap(pos, widget.grab())
    p.end()
    path = OUT / name
    pm.save(str(path))
    print("saved", path)


def main():
    app = QApplication.instance() or QApplication([])
    from kyenote.ui import theme
    from kyenote.ui.overlays import FloatBar, MiniPill

    theme.apply_theme(app)
    OUT.mkdir(parents=True, exist_ok=True)
    bar = FloatBar()
    bar.resize(*bar.COLLAPSED)
    centre = QPoint(380, 360)

    def at(w):
        return QPoint(centre.x() - w.width() // 2, centre.y() - w.height() // 2)

    compose([(bar, at(bar))], "bar-collapsed.png")

    bar.expanded = True
    bar.resize(*bar.EXPANDED)
    bar.hover = "dictate"
    pos = QPoint(centre.x() - bar.width() // 2, centre.y() + bar.COLLAPSED[1] // 2 - bar.height())
    compose([(bar, pos)], "bar-hover-three-options.png")

    bar.expanded = False
    bar.hover = ""
    bar.resize(*bar.COLLAPSED)
    bar.listening, bar.level = True, 0.12
    mini = MiniPill()
    mini.state, mini.level = "listening", 0.12
    mini.label.setText("Listening…")
    mini.adjustSize()
    mp = QPoint(centre.x() - mini.width() // 2, centre.y() - bar.PILL_H // 2 - mini.height() - 6)
    compose([(bar, at(bar)), (mini, mp)], "listening-pill.png")

    bar.listening = False
    mini.state = "working"
    mini.label.setText("Writing…")
    mini.adjustSize()
    mp = QPoint(centre.x() - mini.width() // 2, centre.y() - bar.PILL_H // 2 - mini.height() - 6)
    compose([(bar, at(bar)), (mini, mp)], "writing-pill.png")

    mini.state, mini.kind = "message", "warn"
    mini.label.setText("Couldn't type it, press Ctrl+V")
    mini.adjustSize()
    mp = QPoint(centre.x() - mini.width() // 2, centre.y() - bar.PILL_H // 2 - mini.height() - 6)
    compose([(bar, at(bar)), (mini, mp)], "notice-pill.png")


if __name__ == "__main__":
    main()
