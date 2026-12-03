"""Rate Kyenote: a 0-5 slider in 0.5 steps (with stars) and an optional comment.

Sending is done by the app (feedback.rating_url): a prefilled email to RATING_EMAIL, or the
prefilled Google Form once RATING_FORM_URL is set.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QSlider

from kyenote.feedback import RATING_STEPS, clamp_rating, rating_label, rating_stars
from kyenote.ui import theme as t
from kyenote.ui.dialogs import AppDialog

RATING_QUESTION = "How much do you rate Kyenote?"
COMMENT_QUESTION = "What do you like or dislike?"
DEFAULT_RATING = 2.5  # the middle: nothing is picked for the user


class RatingDialog(AppDialog):
    def __init__(self, parent=None, value: float = DEFAULT_RATING) -> None:
        super().__init__(parent, "Rate Kyenote", min_width=460, min_height=380, width=520, height=420)
        # Keeps AppDialog's objectName ("appDialog"): the dialog stylesheet targets it, and renaming
        # it left the header and footer unstyled (light) in dark theme.
        self.setProperty("ky_dialog", "rating")
        self.set_subtitle("Your rating opens as an email to the developer, ready to send.")
        question = QLabel(RATING_QUESTION)
        question.setFont(t.sans(14, "semibold"))
        question.setStyleSheet(f"color: {t.P.ink};")
        self.body.addWidget(question)

        row = QHBoxLayout()
        row.setSpacing(12)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setObjectName("ratingSlider")
        self.slider.setRange(0, RATING_STEPS)  # half-stars
        self.slider.setSingleStep(1)
        self.slider.setPageStep(2)
        self.slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.slider.setTickInterval(2)
        self.slider.setAccessibleName(RATING_QUESTION)
        row.addWidget(self.slider, 1)
        self.value_label = QLabel()
        self.value_label.setObjectName("ratingValue")
        self.value_label.setFont(t.sans(14, "semibold"))
        self.value_label.setMinimumWidth(150)
        self.value_label.setStyleSheet(f"color: {t.P.ink};")
        row.addWidget(self.value_label)
        self.body.addLayout(row)

        comment_q = QLabel(f"{COMMENT_QUESTION} (optional)")
        comment_q.setFont(t.sans(13, "medium"))
        comment_q.setStyleSheet(f"color: {t.P.ink};")
        self.body.addSpacing(4)
        self.body.addWidget(comment_q)
        self.comment = QPlainTextEdit()
        self.comment.setObjectName("ratingComment")
        self.comment.setPlaceholderText("Optional")
        self.comment.setMinimumHeight(90)
        self.body.addWidget(self.comment)
        self.add_stretch()

        self.add_cancel()
        self.send_button = self.add_ok("Send rating")
        self.slider.valueChanged.connect(self._show_value)
        self.set_value(value)

    def set_value(self, value: float) -> None:
        self.slider.setValue(int(round(clamp_rating(value) * 2)))
        self._show_value()

    def value(self) -> float:
        return clamp_rating(self.slider.value() / 2)

    def comment_text(self) -> str:
        return self.comment.toPlainText().strip()

    def _show_value(self, *_args) -> None:
        v = self.value()
        self.value_label.setText(f"{rating_label(v)} / 5   {rating_stars(v)}")


def ask_rating(parent=None) -> tuple[float, str] | None:
    """Shows the form; (rating, comment) when sent, None when cancelled."""
    dlg = RatingDialog(parent)
    if dlg.exec() != AppDialog.DialogCode.Accepted:
        return None
    return dlg.value(), dlg.comment_text()
