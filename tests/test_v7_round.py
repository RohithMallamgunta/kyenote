"""v7 (sister's first-user bugs): snippet Edit/Delete after a save, official trigger
words all expand snippets, emoji name/glyph sync, and feedback/rating delivery UX."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QPushButton

from kyenote.credentials import MemoryCredentialStore
from kyenote.settings import Settings, clean_snippets, save_settings


def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    app = qapp()
    from kyenote.app import Controller
    from kyenote.ui import theme as theme_mod

    theme_mod.apply_theme(app)
    ctl = Controller(app, credentials=MemoryCredentialStore(), show_window=False)
    ctl._key = "sk_test_dummy"
    ctl.settings.first_name = "Ada"
    ctl.settings.onboarding_complete = True
    yield ctl
    try:
        ctl.quit()
    except Exception:
        pass


@pytest.fixture
def m(c):
    c.show_main()
    return c.main


def _click(tip_or_text, parent):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    for b in parent.findChildren(QPushButton):
        if b.toolTip() == tip_or_text or b.text() == tip_or_text:
            if b.isVisible() and b.isEnabled():
                QTest.mouseClick(b, Qt.MouseButton.LeftButton)
                return b
    raise AssertionError(f"no visible button {tip_or_text!r}")


# ------------------------------------------------------------------ 1: snippet edit/delete after a save
def test_clean_snippets_keeps_the_same_dict_and_created():
    original = {"trigger": "my email", "expansion": "ada@example.com", "created": 123.0}
    out = clean_snippets([original])
    assert out[0] is original and out[0]["created"] == 123.0


def test_snippet_edit_and_delete_still_work_after_a_save(c, m, tmp_path, monkeypatch):
    """The sister's bug: after settings were saved, Edit and Delete did nothing.

    save_settings() calls normalised() -> clean_snippets(), which used to replace
    every snippet with a new dict. The buttons still held the old object.
    """
    item = {"trigger": "my email", "expansion": "ada@example.com", "created": 1.0}
    c.settings.snippets = [item]
    m._rebuild_snippets()
    # A real save, the way the app does it a moment after Add.
    save_settings(tmp_path / "settings.json", c.settings)
    # The old clean_snippets replaced the dict; we must still find the live one.
    live = m._live_snippet(item)
    assert live is not None and live["trigger"] == "my email"
    live["expansion"] = "new@example.com"
    # If this were a detached copy, settings would still have the old expansion.
    assert c.settings.snippets[0]["expansion"] == "new@example.com"

    # Click the real Edit button; the dialog must open (then we cancel).
    opened = []

    def fake_exec(self):
        opened.append(self.windowTitle())
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(QDialog, "exec", fake_exec)
    m.show_section("transformers")
    qapp().processEvents()
    # After the save, rebuild so the buttons exist, then save again to detach old objects
    # if a regression reappears, and click.
    m._rebuild_snippets()
    save_settings(tmp_path / "settings.json", c.settings)
    qapp().processEvents()
    _click("Edit snippet", m)
    assert opened == ["Edit snippet"]

    opened.clear()
    monkeypatch.setattr("kyenote.ui.main_window.confirm_delete", lambda *a, **k: True)
    _click("Delete snippet", m)
    assert c.settings.snippets == []


def test_delete_snippet_by_stale_object(c, m, monkeypatch):
    c.settings.snippets = [{"trigger": "my email", "expansion": "a@b.com"}]
    stale = {"trigger": "my email", "expansion": "a@b.com"}  # equal, not the same object
    monkeypatch.setattr("kyenote.ui.main_window.confirm_delete", lambda *a, **k: True)
    m._delete_snip(stale)
    assert c.settings.snippets == []


# ------------------------------------------------------------------ 3: any official trigger word expands
def test_any_official_trigger_expands_the_snippet():
    # v5: Whisper is the only official trigger word (Rohith's sister's "whisper my email" case).
    from kyenote.transformers import TRIGGER_WORDS, transform
    snips = [{"trigger": "my email", "expansion": "ada@example.com"}]
    for chosen in (*TRIGGER_WORDS, "Murmur", "Trigger", "Kyenote"):  # also an old saved word
        for spoken in ("Whisper my email", "whisper, my email.", "WHISPER my email", "Wisper my email"):
            assert transform(spoken, snippets=snips, trigger_word=chosen) == "ada@example.com", (chosen, spoken)
    # The removed trigger words do not expand.
    for spoken in ("Kyenote my email", "Murmur my email", "Trigger my email", "MURMUR my email"):
        assert transform(spoken, snippets=snips, trigger_word="Whisper") == spoken
    # Ordinary speech without the keyword is untouched.
    assert transform("I whisper a secret", snippets=snips, trigger_word="Whisper") == "I whisper a secret"
    assert transform("Please whisper my email thanks", snippets=snips, trigger_word="Whisper") == "Please ada@example.com thanks"


# ------------------------------------------------------------------ 2: emoji names match glyphs
def test_every_emoji_name_maps_to_its_catalog_glyph():
    from kyenote.emoji import EMOJI_CATALOG, apply_spoken_emojis, character_for, search_entries
    assert character_for("book") == "📖" and character_for("books") == "📚"
    assert character_for("dragon") == "🐉" and character_for("dragon face") == "🐲"
    seen = {}
    for name, char, group in EMOJI_CATALOG:
        assert character_for(name) == char, (name, character_for(name), char)
        spoken = apply_spoken_emojis(f"say {name} emoji now")
        assert char in spoken, (name, char, spoken)
        # The guide lists every spoken name (aliases used to be hidden, so search missed them).
        rows = search_entries(name)
        assert any(r[0].casefold() == name.casefold() and r[1] == char for r in rows), (name, char, rows[:3])
        seen[name.casefold()] = char
    assert "pray" in seen and "tears of joy" in seen and "tada" in seen


# ------------------------------------------------------------------ 4 & 5: feedback and mail delivery
def test_feedback_form_url_still_prefills():
    from kyenote.feedback import ENTRY_AREA, ENTRY_CATEGORY, ENTRY_INFO, FEEDBACK_FORM_URL, form_url
    url = form_url("broken", "Dictation", include_info=True)
    assert url.startswith(FEEDBACK_FORM_URL)
    assert ENTRY_CATEGORY.split(".")[-1] in url or ENTRY_CATEGORY in url
    assert ENTRY_AREA in url
    assert ENTRY_INFO in url


def test_gmail_compose_url():
    from kyenote.feedback import gmail_compose_url, parse_mailto, rating_mailto
    url = gmail_compose_url("jpr7547@gmail.com", "Kyenote rating: 4.5/5", "Hello")
    assert url.startswith("https://mail.google.com/mail/?")
    q = parse_qs(urlsplit(url).query)
    assert q["view"] == ["cm"] and q["to"] == ["jpr7547@gmail.com"]
    assert q["su"] == ["Kyenote rating: 4.5/5"] and q["body"] == ["Hello"]
    addr, subject, body = parse_mailto(rating_mailto(4.5, "Love it", include_info=False))
    assert addr == "jpr7547@gmail.com" and subject == "Kyenote rating: 4.5/5" and "Love it" in body


def test_send_mail_dialog_offers_gmail_and_copy(c):
    from kyenote.feedback import rating_mailto
    from kyenote.ui.send_mail import SendMailDialog
    dlg = SendMailDialog(None, title="Send your rating", mailto_url=rating_mailto(5, "great", include_info=False))
    assert dlg.address == "jpr7547@gmail.com"
    assert "mail.google.com/mail/" in dlg.gmail_url()
    assert dlg.findChild(QPushButton, "openGmailBtn") is not None
    assert dlg.findChild(QPushButton, "copyAddressBtn") is not None
    dlg._copy_address()
    from PySide6.QtGui import QGuiApplication
    assert QGuiApplication.clipboard().text() == "jpr7547@gmail.com"
    dlg.deleteLater()


def test_send_feedback_explains_submit_then_toasts(c, m, monkeypatch):
    from kyenote.ui import dialogs as dmod
    monkeypatch.setattr(dmod, "confirm", lambda *a, **k: True)
    opened, notes = [], []
    monkeypatch.setattr(c, "_open_browser", lambda url, opened=opened: opened.append(url) or True)
    monkeypatch.setattr(c, "_toast", lambda text, kind="ok", notes=notes: notes.append(text))
    c._send_feedback("broken", "Dictation", True)
    assert opened and "docs.google.com/forms" in opened[0]
    assert any("Submit" in n for n in notes)


def test_send_rating_opens_the_form_like_report(c, m, monkeypatch):
    from kyenote.ui import dialogs as dmod
    from kyenote import feedback
    monkeypatch.setattr(dmod, "confirm", lambda *a, **k: True)
    opened, notes = [], []
    monkeypatch.setattr(c, "_open_browser", lambda url, opened=opened: opened.append(url) or True)
    monkeypatch.setattr(c, "_toast", lambda text, kind="ok", notes=notes: notes.append(text))
    c._send_rating(4.5, "nice")
    assert opened and opened[0] == feedback.rating_url(4.5, "nice")
    assert "entry.1133297301=9" in opened[0]
    assert any("Submit" in n for n in notes)
