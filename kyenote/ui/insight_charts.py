"""Insights charts: a stacked bar chart with an average line, a day-grid heatmap,
and the 7/30-day toggle. Painted by hand so they follow the light and dark themes."""

from __future__ import annotations

import math
from datetime import date, timedelta

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from kyenote.ui import theme as t


def nice_ceiling(value: float) -> float:
    """1, 2, 2.5, 5 or 10 times a power of ten, at or above value."""
    if value <= 0:
        return 1.0
    exp = math.floor(math.log10(value))
    base = 10 ** exp
    for step in (1, 2, 2.5, 5, 10):
        if value <= step * base + 1e-9:
            return step * base
    return 10 * base


def fmt_value(value: float, unit: str) -> str:
    if unit == "hours":
        return f"{value:.1f}".rstrip("0").rstrip(".") + "h"
    return f"{value:.0f}m" if value >= 1 or value == 0 else "<1m"


def day_labels(days: int, today: date | None = None) -> list[tuple[str, str]]:
    """[(iso date, short label)] oldest first."""
    today = today or date.today()
    out = []
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        out.append((d.isoformat(), d.strftime("%a") if days <= 7 else d.strftime("%d").lstrip("0")))
    return out


class RangeToggle(QWidget):
    """Segmented 7 days | 30 days switch."""

    changed = Signal(str)

    def __init__(self, value: str = "7") -> None:
        super().__init__()
        self._value = value
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(2)
        self.setObjectName("rangeToggle")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.buttons: dict[str, QPushButton] = {}
        for key, caption in (("7", "7 days"), ("30", "30 days")):
            b = QPushButton(caption)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(22)
            b.setFont(t.sans(11, "semibold"))
            b.clicked.connect(lambda _=False, k=key: self.set_value(k, emit=True))
            row.addWidget(b)
            self.buttons[key] = b
        self.restyle()
        self.set_value(value)

    def value(self) -> str:
        return self._value

    def set_value(self, value: str, emit: bool = False) -> None:
        value = value if value in self.buttons else "7"
        changed = value != self._value
        self._value = value
        for key, b in self.buttons.items():
            b.setChecked(key == value)
        if changed:
            self.changed.emit(value)

    def restyle(self) -> None:
        P = t.P
        self.setStyleSheet(
            f"QWidget#rangeToggle {{ background: {P.ex_bg}; border: 1px solid {P.line}; border-radius: 8px; }}"
            f"QPushButton {{ background: transparent; color: {P.muted}; border: none; border-radius: 6px;"
            f" padding: 0 9px; min-height: 0; }}"
            f"QPushButton:checked {{ background: {P.button}; color: #FFFFFF; }}"
            f"QPushButton:hover:!checked {{ color: {P.ink}; }}"
        )


class BarChart(QWidget):
    """Stacked bars, one per day, with gridlines, rounded tops and a dashed average line.

    A day with nothing shows no bar (not a flat sliver).
    """

    def __init__(self) -> None:
        super().__init__()
        self.labels: list[str] = []
        self.series: list[tuple[str, str, list[float]]] = []  # name, colour, values
        self.unit = "minutes"
        self.setMinimumHeight(190)

    # v3-compatible single-series API
    def set_values(self, values: list[tuple[str, float]], unit: str = "minutes") -> None:
        self.set_series([lab for lab, _ in values], [("Use", t.P.violet, [v for _, v in values])], unit)

    def set_series(self, labels: list[str], series: list[tuple[str, str, list[float]]], unit: str) -> None:
        self.labels = list(labels)
        self.series = [(n, c, [max(0.0, float(v)) for v in vals]) for n, c, vals in series]
        self.unit = unit
        self.update()

    def totals(self) -> list[float]:
        n = len(self.labels)
        return [sum(vals[i] for _, _, vals in self.series if i < len(vals)) for i in range(n)]

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        P = t.P
        totals = self.totals()
        if not self.labels or not any(v > 0 for v in totals):
            p.setPen(QColor(P.muted))
            p.setFont(t.sans(12))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Nothing here yet.\nUse it and your days fill in.")
            return
        left, right, top, bottom = 40, 46, 14, 24
        wdt = max(1, self.width() - left - right)
        hgt = max(1, self.height() - top - bottom)
        peak = nice_ceiling(max(totals))
        # gridlines + y labels
        p.setFont(t.sans(10))
        for i in range(5):
            frac = i / 4
            y = top + hgt - hgt * frac
            pen = QPen(QColor(P.line))
            pen.setWidthF(1)
            if i:
                pen.setStyle(Qt.PenStyle.DotLine)
            p.setPen(pen)
            p.drawLine(int(left), int(y), int(left + wdt), int(y))
            p.setPen(QColor(P.muted))
            p.drawText(QRectF(0, y - 8, left - 6, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       fmt_value(peak * frac, self.unit))
        n = len(self.labels)
        slot = wdt / n
        bar_w = max(4.0, min(28.0, slot * (0.62 if n <= 7 else 0.7)))
        for i in range(n):
            x = left + i * slot + (slot - bar_w) / 2
            base = top + hgt
            stack = [(c, vals[i]) for _, c, vals in self.series if i < len(vals) and vals[i] > 0]
            for j, (colour, value) in enumerate(stack):
                h = hgt * value / peak
                if h < 1:
                    h = 1
                rect = QRectF(x, base - h, bar_w, h)
                radius = min(4.0, bar_w / 2, h / 2)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(colour))
                if j == len(stack) - 1:
                    # rounded top; square bottom so stacked parts join cleanly
                    p.drawRoundedRect(rect, radius, radius)
                    p.drawRect(QRectF(x, base - min(h, radius), bar_w, min(h, radius)))
                else:
                    p.drawRect(rect)
                base -= h
            if n <= 7 and totals[i] > 0:
                p.setPen(QColor(P.ink))
                p.setFont(t.sans(10, "semibold"))
                p.drawText(QRectF(x - 12, base - 16, bar_w + 24, 14), Qt.AlignmentFlag.AlignCenter,
                           fmt_value(totals[i], self.unit))
            if n <= 7 or i % 5 == 0 or i == n - 1:
                p.setPen(QColor(P.muted))
                p.setFont(t.sans(10))
                p.drawText(QRectF(left + i * slot - 6, top + hgt + 4, slot + 12, 16), Qt.AlignmentFlag.AlignCenter,
                           self.labels[i])
        active = [v for v in totals if v > 0]
        if active:
            avg = sum(totals) / n
            y = top + hgt - hgt * avg / peak
            pen = QPen(QColor(P.ink))
            pen.setStyle(Qt.PenStyle.DashLine)
            pen.setWidthF(1.2)
            p.setPen(pen)
            p.drawLine(int(left), int(y), int(left + wdt), int(y))
            p.setFont(t.sans(10, "semibold"))
            p.drawText(QRectF(left + wdt + 4, y - 14, right - 4, 14), Qt.AlignmentFlag.AlignLeft, "avg")
            p.drawText(QRectF(left + wdt + 4, y, right - 4, 14), Qt.AlignmentFlag.AlignLeft,
                       fmt_value(avg, self.unit))


class Heatmap(QWidget):
    """Daily usage as a grid of days. 7 days: one row of big cells with minutes.
    30 days: a Monday-first calendar of the last 30 days. Darker means more use."""

    def __init__(self, days: int = 30) -> None:
        super().__init__()
        self.days: dict[str, float] = {}
        self.range = days
        self.unit_word = "min"
        self.setMinimumHeight(170)

    def set_days(self, days: dict) -> None:
        self.days = {k: float(v) for k, v in (days or {}).items()}
        self.update()

    def set_range(self, days: int) -> None:
        self.range = 7 if int(days) <= 7 else 30
        self.update()

    def _colour(self, value: float, peak: float) -> QColor:
        P = t.P
        colours = [P.heat0, P.heat1, P.heat2, P.heat3, P.heat4]
        if value <= 0:
            return QColor(colours[0])
        level = min(4, 1 + int(3.999 * value / peak)) if peak > 0 else 1
        return QColor(colours[level])

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        P = t.P
        today = date.today()
        span = [today - timedelta(days=i) for i in range(self.range - 1, -1, -1)]
        peak = max((self.days.get(d.isoformat(), 0.0) for d in span), default=0.0)
        legend_h = 20
        if self.range <= 7:
            gap = 8
            cell = min(56.0, (self.width() - gap * 6) / 7)
            x0 = (self.width() - (cell * 7 + gap * 6)) / 2
            y0 = 18
            for i, d in enumerate(span):
                v = self.days.get(d.isoformat(), 0.0)
                x = x0 + i * (cell + gap)
                p.setPen(QColor(P.muted))
                p.setFont(t.sans(10, "medium"))
                p.drawText(QRectF(x, 0, cell, 16), Qt.AlignmentFlag.AlignCenter, d.strftime("%a"))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(self._colour(v, peak))
                p.drawRoundedRect(QRectF(x, y0, cell, cell), 8, 8)
                p.setPen(QColor(P.ink))
                p.setFont(t.sans(10, "semibold"))
                p.drawText(QRectF(x, y0 + cell + 4, cell, 16), Qt.AlignmentFlag.AlignCenter,
                           f"{v:.0f}m" if v >= 1 else ("<1m" if v > 0 else "–"))
        else:
            first = span[0]
            start = first - timedelta(days=first.weekday())
            weeks = ((today - start).days // 7) + 1
            gap = 4
            avail_h = self.height() - legend_h - 20
            cell = min((self.width() - 30 - gap * 6) / 7, (avail_h - gap * (weeks - 1)) / max(1, weeks), 34.0)
            x0 = 30 + ((self.width() - 30) - (cell * 7 + gap * 6)) / 2
            p.setFont(t.sans(10, "medium"))
            for c, name in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")):
                p.setPen(QColor(P.muted))
                p.drawText(QRectF(x0 + c * (cell + gap) - 4, 0, cell + 8, 16), Qt.AlignmentFlag.AlignCenter, name[:2])
            for wk in range(weeks):
                for c in range(7):
                    d = start + timedelta(days=wk * 7 + c)
                    x = x0 + c * (cell + gap)
                    y = 18 + wk * (cell + gap)
                    if d < first or d > today:
                        continue
                    v = self.days.get(d.isoformat(), 0.0)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(self._colour(v, peak))
                    p.drawRoundedRect(QRectF(x, y, cell, cell), 5, 5)
                    if d == today:
                        pen = QPen(QColor(P.button))
                        pen.setWidthF(2)
                        p.setPen(pen)
                        p.setBrush(Qt.BrushStyle.NoBrush)
                        p.drawRoundedRect(QRectF(x + 1, y + 1, cell - 2, cell - 2), 5, 5)
                    if cell >= 18:
                        level_dark = v > 0 and peak > 0 and v / peak > 0.5
                        p.setPen(QColor("#FFFFFF" if level_dark and P.name != "dark" else
                                        ("#0C0C0E" if level_dark else P.muted)))
                        p.setFont(t.sans(9))
                        p.drawText(QRectF(x, y, cell, cell), Qt.AlignmentFlag.AlignCenter, str(d.day))
                row_days = [start + timedelta(days=wk * 7 + c) for c in range(7)]
                row_days = [d for d in row_days if first <= d <= today]
                new_month = [d for d in row_days if d.day == 1]
                if row_days and (wk == 0 or new_month):
                    month_day = new_month[0] if (new_month and wk) else row_days[0]
                    p.setPen(QColor(P.muted))
                    p.setFont(t.sans(9))
                    p.drawText(QRectF(0, 18 + wk * (cell + gap), 28, cell), Qt.AlignmentFlag.AlignVCenter,
                               month_day.strftime("%b"))
        # legend
        y = self.height() - 14
        p.setFont(t.sans(10))
        p.setPen(QColor(P.muted))
        x = self.width() / 2 - 70
        p.drawText(QRectF(x - 40, y - 4, 36, 14), Qt.AlignmentFlag.AlignRight, "Less")
        for i, c in enumerate((P.heat0, P.heat1, P.heat2, P.heat3, P.heat4)):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(c))
            p.drawRoundedRect(QRectF(x + i * 16, y - 3, 12, 12), 3, 3)
        p.setPen(QColor(P.muted))
        p.drawText(QRectF(x + 5 * 16 + 4, y - 4, 40, 14), Qt.AlignmentFlag.AlignLeft, "More")


class Legend(QWidget):
    """Coloured dots + names. Colours are palette field names so a theme switch repaints them."""

    def __init__(self, items: list[tuple[str, str]]) -> None:
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.items = items
        self.dots: list[tuple[QLabel, str]] = []
        self.labels: list[QLabel] = []
        for name, attr in items:
            dot = QLabel()
            dot.setFixedSize(10, 10)
            lab = QLabel(name)
            lab.setFont(t.sans(12))
            row.addWidget(dot)
            row.addWidget(lab)
            row.addSpacing(8)
            self.dots.append((dot, attr))
            self.labels.append(lab)
        row.addStretch(1)
        self.restyle()

    def restyle(self) -> None:
        for dot, attr in self.dots:
            dot.setStyleSheet(f"background: {getattr(t.P, attr)}; border-radius: 5px;")
        for lab in self.labels:
            lab.setStyleSheet(f"color: {t.P.muted};")
