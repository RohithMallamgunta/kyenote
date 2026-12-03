"""Draws the setup pictures for the Mouse Orb step into assets/setup/.

They are plain PNGs (520 x 200): replace any of them with your own picture of the same
name to change what setup shows. Run:  python scripts/make_setup_images.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "assets" / "setup"
W, H = 520, 200


def canvas() -> tuple[QImage, QPainter]:
    img = QImage(W * 2, H * 2, QImage.Format.Format_ARGB32)
    img.setDevicePixelRatio(2)
    img.fill(QColor("#EEF0F8"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    # a faint "desktop window" behind the orb
    p.setPen(QColor("#E3E5F0"))
    p.setBrush(QColor("#FFFFFF"))
    p.drawRoundedRect(QRect(18, 14, W - 36, H - 28), 12, 12)
    return img, p


def render(widget, p: QPainter, at: QPoint) -> None:
    widget.render(p, at)


def main() -> int:
    app = QApplication.instance() or QApplication([])
    from kyenote.ui import theme as t
    t.apply_theme(app)
    from kyenote.ui.overlays import FloatBar, MiniPill

    OUT.mkdir(parents=True, exist_ok=True)

    # 1. the four options
    bar = FloatBar()
    bar.place_at(QPoint(800, 600))
    bar.expanded = True
    bar.hover = "dictate"
    bar._apply_geometry()
    img, p = canvas()
    render(bar, p, QPoint((W - bar.width()) // 2, H - bar.height() - 22))
    p.end()
    img.save(str(OUT / "mouse-orb-options.png"))

    # 2. hands-free: an option dragged onto the orb, then the listening pill with ✕ / ✓
    bar.holding = "smart"
    bar.drop_hot = True
    img, p = canvas()
    render(bar, p, QPoint(30, H - bar.height() - 22))
    bar.holding = ""
    bar.drop_hot = False
    pill = MiniPill()
    pill.show_state("listening", "listening", "Listening…")
    pill.set_handsfree(True)
    pill.level = 0.12
    pill.adjustSize()
    render(pill, p, QPoint(W - pill.width() - 50, H // 2 - pill.height() // 2))
    p.setPen(QColor("#5B6078"))
    p.setFont(t.sans(11))
    p.drawText(QRect(W - 250, H // 2 + 22, 210, 40), Qt.AlignmentFlag.AlignHCenter,
               "✕ copies  ·  ✓ inserts")
    p.end()
    pill.hide_now()
    img.save(str(OUT / "mouse-orb-handsfree.png"))

    # 3. docked on the right edge: the options fan out vertically
    screen = QApplication.primaryScreen().availableGeometry()
    side = FloatBar()
    side.place_at(QPoint(screen.right() - 4, screen.center().y()))
    side.expanded = True
    side.hover = "read"
    side._apply_geometry()
    img, p = canvas()
    scale = min(1.0, (H - 10) / side.height())
    p.save()
    p.translate(W - 30 - side.width() * scale, (H - side.height() * scale) / 2)
    p.scale(scale, scale)
    render(side, p, QPoint(0, 0))
    p.restore()
    p.setPen(QColor("#C9CCE6"))
    p.drawLine(W - 24, 20, W - 24, H - 20)
    p.end()
    img.save(str(OUT / "mouse-orb-edge.png"))
    print("wrote", ", ".join(sorted(x.name for x in OUT.glob("*.png"))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
