"""Show an email (rating, feedback fallback) without relying on a mail app.

mailto: often opens a browser tab, or nothing, when Windows has no mail client.
This dialog shows the address, a Copy button, and a 'Open in Gmail' action that
uses Gmail's web compose URL.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit

from kyenote.feedback import gmail_compose_url, parse_mailto
from kyenote.ui import theme as t
from kyenote.ui import widgets as w
from kyenote.ui.dialogs import AppDialog


NOTE = ("This doesn't send by itself. Copy the message, or open it in Gmail in your "
        "browser, then press Send there.")


class SendMailDialog(AppDialog):
    """Result: 'gmail' | 'mailto' | 'copy' | None (cancel)."""

    def __init__(self, parent=None, *, title: str, mailto_url: str, intro: str = "") -> None:
        super().__init__(parent, title, min_width=500, min_height=420, width=560, height=500)
        self.mailto_url = mailto_url
        self.address, self.subject, self.message = parse_mailto(mailto_url)
        self.choice = None
        if intro:
            self.set_subtitle(intro)
        self.body.addWidget(w.Banner(NOTE, "info"))

        self.body.addWidget(w.label("To", 13, t.P.muted, "medium"))
        row = QHBoxLayout()
        addr = QLabel(self.address or "(no address)")
        addr.setObjectName("mailAddress")
        addr.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        addr.setFont(t.sans(14, "semibold"))
        addr.setStyleSheet(f"color: {t.P.ink};")
        row.addWidget(addr, 1)
        copy = w.outline("Copy address")
        copy.setObjectName("copyAddressBtn")
        copy.clicked.connect(self._copy_address)
        row.addWidget(copy)
        self.body.addLayout(row)

        if self.subject:
            self.body.addWidget(w.label("Subject", 13, t.P.muted, "medium"))
            sub = QLabel(self.subject)
            sub.setWordWrap(True)
            sub.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            sub.setFont(t.sans(14))
            self.body.addWidget(sub)

        msg_row = QHBoxLayout()
        msg_row.addWidget(w.label("Message", 13, t.P.muted, "medium"))
        msg_row.addStretch(1)
        copy_msg = w.outline("Copy message")
        copy_msg.setObjectName("copyMessageBtn")
        copy_msg.clicked.connect(self._copy_all)
        msg_row.addWidget(copy_msg)
        self.body.addLayout(msg_row)
        preview = QPlainTextEdit()
        preview.setReadOnly(True)
        preview.setPlainText(self.message or "")
        preview.setMinimumHeight(110)
        self.body.addWidget(preview, 1)
        self.copy_note = w.Banner("", "ok")
        self.body.addWidget(self.copy_note)

        self.add_cancel("Cancel")
        email_app = w.outline("Open email app")
        email_app.setObjectName("openMailtoBtn")
        email_app.setToolTip("Uses the mailto: link. If no mail app is installed, Windows may open a browser instead.")
        email_app.clicked.connect(lambda: self._pick("mailto"))
        self.add_button(email_app)
        gmail = w.primary("Open in Gmail")
        gmail.setObjectName("openGmailBtn")
        gmail.clicked.connect(lambda: self._pick("gmail"))
        self.add_button(gmail, default=True)

    def gmail_url(self) -> str:
        return gmail_compose_url(self.address, self.subject, self.message)

    def _copy_address(self) -> None:
        QGuiApplication.clipboard().setText(self.address)
        self.copy_note.show_text("Address copied.", "ok")
        self.choice = "copy"

    def _copy_all(self) -> None:
        text = f"To: {self.address}\nSubject: {self.subject}\n\n{self.message}"
        QGuiApplication.clipboard().setText(text)
        self.copy_note.show_text("Message copied.", "ok")
        self.choice = "copy"

    def _pick(self, choice: str) -> None:
        self.choice = choice
        self.accept()


def ask_send_mail(parent=None, *, title: str, mailto_url: str, intro: str = "") -> SendMailDialog | None:
    """Shows the dialog. Returns the accepted dialog (with .choice, .gmail_url, .mailto_url), or None."""
    dlg = SendMailDialog(parent, title=title, mailto_url=mailto_url, intro=intro)
    if dlg.exec() != AppDialog.DialogCode.Accepted:
        return None
    return dlg
