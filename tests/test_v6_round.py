"""v6 round (Rohith, 1 Dec 2026, evening): protected name words and the built-in Kyenote
pronunciation, Kyenote no longer a trigger word, the quiet-room tip, Home switches that stay
visible when off, the Mouse Orb setup GIFs, Report something wrong + Rate Kyenote, and
Incognito Mode."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from PySide6.QtWidgets import QApplication

from kyenote.credentials import MemoryCredentialStore

ROOT = Path(__file__).resolve().parents[1]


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
    ctl.settings.last_name = "Lovelace"
    yield ctl
    try:
        ctl.quit()
    except Exception:
        pass


@pytest.fixture
def m(c):
    c.settings.onboarding_complete = True
    c.show_main()
    return c.main


# ------------------------------------------------------------------ 1: name words stay
def test_name_words_are_protected():
    from kyenote.dictionary import is_protected_entry, protected_name_words, remove_entry
    names = protected_name_words("Ada", "Lovelace")
    assert names == {"ada", "lovelace"}
    ada = {"word": "Ada", "kind": "word", "sounds_like": []}
    other = {"word": "Zentrix", "kind": "word", "sounds_like": []}
    assert is_protected_entry(ada, names) and not is_protected_entry(other, names)
    entries = [ada, other]
    assert remove_entry(entries, ada, names) == entries  # guarded in storage too
    assert remove_entry(entries, other, names) == [ada]
    # A renamed user's old name is an ordinary word again.
    assert not is_protected_entry(ada, protected_name_words("Grace", "Hopper"))


def test_main_window_never_deletes_a_name_word(c, m, monkeypatch):
    import kyenote.ui.main_window as mw
    ada = {"word": "Ada", "kind": "word", "sounds_like": []}
    c.settings.dictionary = [ada]
    monkeypatch.setattr(mw, "confirm_delete", lambda *a, **k: True)
    m._delete_dict(ada)
    assert c.settings.dictionary == [ada]


# ------------------------------------------------------------------ 2: Kyenote -> keynote
def test_builtin_kyenote_pronunciation_cannot_be_deleted(c, m, monkeypatch):
    import kyenote.ui.main_window as mw
    from kyenote.readaloud import apply_pronunciations, is_builtin_pronunciation_word
    assert is_builtin_pronunciation_word("kyenote")
    assert "keynote" in apply_pronunciations("I use Kyenote daily", [{"word": "Rohith", "say": "Ro hith"}])
    c.settings.pronunciations = [{"word": "Rohith", "say": "Ro hith"}]
    monkeypatch.setattr(mw, "confirm_delete", lambda *a, **k: True)
    m._delete_pronunciation("Kyenote")
    assert c.settings.pronunciations == [{"word": "Rohith", "say": "Ro hith"}]  # untouched on upgrade


# ------------------------------------------------------------------ 3: trigger words
def test_trigger_word_is_whisper_only():
    # v5 (Rohith): Whisper is the only trigger word (Murmur and Trigger removed).
    from kyenote.settings import Settings
    from kyenote.transformers import TRIGGER_ALIASES, TRIGGER_WORDS, transform
    assert TRIGGER_WORDS == ("Whisper",)
    assert list(TRIGGER_ALIASES) == ["Whisper"]
    assert Settings().normalised().trigger_word == "Whisper"
    assert Settings(trigger_word="kyenote").normalised().trigger_word == "Whisper"
    snips = [{"trigger": "my email", "expansion": "ada@example.com"}]
    assert transform("Whisper my email", snippets=snips, trigger_word="Whisper") == "ada@example.com"


def test_trigger_word_card_names_whisper_and_has_no_picker(c, m):
    assert not hasattr(m, "trigger_checks")
    text = m.trigger_note.text()
    assert "Whisper" in text and "Kyenote" not in text and "Murmur" not in text


# ------------------------------------------------------------------ 4: quiet tip
def test_hello_step_has_the_quiet_tip_under_the_mic(c):
    from kyenote.ui.onboarding import QUIET_TIP
    c.settings.onboarding_complete = False
    c.show_onboarding() if hasattr(c, "show_onboarding") else None
    ob = getattr(c, "onboarding", None)
    if ob is None:
        pytest.skip("no onboarding window in this build")
    assert ob.quiet_tip.text() == QUIET_TIP == "Tip: Kyenote works best in a quiet environment."


# ------------------------------------------------------------------ 5: Home switches
def test_home_switches_stay_visible_when_off(c, m):
    for card, toggle in ((m.home_keys_card, m.home_keys_toggle), (m.home_orb_card, m.home_orb_toggle)):
        toggle.setChecked(False)
        qapp().processEvents()
        assert card.property("ky_off") is True
        assert card.graphicsEffect() is None and toggle.graphicsEffect() is None
        assert card.note.graphicsEffect() is not None  # only the note fades
        toggle.setChecked(True)
        qapp().processEvents()
        assert card.property("ky_off") is False and card.note.graphicsEffect() is None


# ------------------------------------------------------------------ 6: GIFs
def test_mouse_orb_gifs_are_bundled_and_animate():
    from PySide6.QtGui import QMovie
    qapp()
    for name in ("options", "handsfree", "edge"):
        path = ROOT / "assets" / "setup" / f"mouse-orb-{name}.gif"
        assert path.is_file(), path
        movie = QMovie(str(path))
        assert movie.isValid() and movie.frameCount() > 10
    spec = (ROOT / "packaging" / "kyenote.spec").read_text(encoding="utf-8")
    assert "setup/mouse-orb-options.gif" in spec and "(str(assets), \"assets\")" in spec


# ------------------------------------------------------------------ 7: report + rating
def test_sidebar_order_and_names(c, m):
    from kyenote.ui.main_window import REPORT_TEXT
    assert REPORT_TEXT == "Report something wrong"
    assert m.side_feedback_btn.text() == REPORT_TEXT and m.feedback_send_btn.text() == REPORT_TEXT
    assert m.side_rate_btn.text() == "Rate Kyenote"
    lay = m.side_feedback_btn.parentWidget().layout()
    idx = [lay.indexOf(b) for b in (m.side_feedback_btn, m.side_rate_btn, m.meet_btn)]
    assert idx[0] < idx[1] < idx[2] and idx[2] - idx[1] == 2  # a small gap before Say hi to developer
    assert m.meet_btn.font().pixelSize() > m.side_rate_btn.font().pixelSize()


def test_rating_mailto():
    from kyenote import feedback
    url = feedback.rating_mailto(4.5, "Love the orb", include_info=False)
    parts = urlsplit(url)
    assert parts.scheme == "mailto" and parts.path == "jpr7547@gmail.com"
    q = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert q["subject"] == "Kyenote rating: 4.5/5"
    assert "Rating: 4.5/5" in q["body"] and "Love the orb" in q["body"]
    assert feedback.rating_mailto(3, "", include_info=False).startswith("mailto:jpr7547@gmail.com?")
    assert feedback.rating_label(4.0) == "4" and feedback.clamp_rating(4.3) == 4.5
    assert feedback.rating_stars(2.5) == "★★½☆☆" and feedback.clamp_rating(9) == 5.0


def test_rating_google_form_when_configured(monkeypatch):
    from kyenote import feedback
    monkeypatch.setattr(feedback, "RATING_FORM_URL", "https://docs.google.com/forms/d/e/X/viewform")
    monkeypatch.setattr(feedback, "RATING_ENTRY_SCORE", "entry.1")
    monkeypatch.setattr(feedback, "RATING_ENTRY_COMMENT", "entry.2")
    url = feedback.rating_url(3.5, "Too slow")
    assert url.startswith("https://docs.google.com/forms/d/e/X/viewform?usp=pp_url")
    assert "entry.1=7" in url and "Too slow" in unquote(url)


def test_rating_dialog_slider_steps(c):
    from kyenote.ui.rating import RatingDialog
    dlg = RatingDialog()
    assert dlg.slider.minimum() == 0 and dlg.slider.maximum() == 10
    dlg.slider.setValue(9)
    assert dlg.value() == 4.5 and dlg.value_label.text().startswith("4.5 / 5")
    dlg.comment.setPlainText("  nice  ")
    assert dlg.comment_text() == "nice"
    # The dialog stylesheet targets QDialog#appDialog: a renamed dialog had a light header and
    # footer in dark theme.
    assert dlg.objectName() == "appDialog"
    dlg.deleteLater()


def test_rating_sends_through_the_app(c, m, monkeypatch):
    # v5b: rating opens the Google Form in the browser, same confirm + Submit toast as Report.
    from kyenote.ui import dialogs as dmod
    from kyenote import feedback
    monkeypatch.setattr(dmod, "confirm", lambda *a, **k: True)
    opened, notes = [], []
    monkeypatch.setattr(c, "_open_browser", lambda url, opened=opened: opened.append(url) or True)
    monkeypatch.setattr(c, "_toast", lambda text, kind="ok", notes=notes: notes.append(text))
    m.rating_requested.emit(5.0, "great")
    assert opened and opened[0] == feedback.rating_url(5.0, "great")
    assert "entry.1133297301=10" in opened[0] and "great" in opened[0]
    assert any("Submit" in n for n in notes)


# ------------------------------------------------------------------ 8: Incognito Mode
def test_incognito_off_by_default_and_persisted(tmp_path):
    from kyenote.settings import Settings, load_settings, save_settings
    assert Settings().incognito is False
    path = tmp_path / "settings.json"
    save_settings(path, Settings(incognito=True))
    assert load_settings(path).incognito is True


def test_incognito_paste_restores_the_users_clipboard():
    from kyenote.paste import PasteRoutine
    from tests.test_paste import FakePort
    port = FakePort()
    routine = PasteRoutine(port)
    routine.private = lambda: True
    results = []
    routine.insert("secret dictation", None, results.append)
    assert results and results[0].ok
    assert ("ctrl+v", "secret dictation") in port.log  # still inserted
    assert port.clipboard == "USER CLIPBOARD" and port.remembered == []


def test_incognito_failed_paste_leaves_nothing_behind():
    from kyenote.paste import PasteRoutine, fallback_message
    from tests.test_paste import FakePort
    port = FakePort(send_ok=False)
    routine = PasteRoutine(port)
    routine.private = lambda: True
    results = []
    routine.insert("secret dictation", None, results.append)
    assert results and not results[0].ok and results[0].reason == "incognito"
    assert port.clipboard == "USER CLIPBOARD" and port.remembered == []
    assert "Incognito" in fallback_message(results[0])
    # No window at all: nothing is put on the clipboard in the first place.
    from kyenote.win.focus import FocusInfo
    port = FakePort(fg=FocusInfo(hwnd=0))
    routine = PasteRoutine(port)
    routine.private = lambda: True
    results = []
    routine.insert("secret", None, results.append)
    assert results[0].reason == "incognito" and port.clipboard == "USER CLIPBOARD" and port.remembered == []


def test_incognito_clears_a_leftover_kyenote_text():
    from kyenote.paste import PasteRoutine
    from tests.test_paste import FakePort
    port = FakePort()
    routine = PasteRoutine(port)
    routine.private = lambda: True
    routine._own("older dictation")
    port.clipboard = "older dictation"
    routine.insert("new dictation", None, lambda r: None)
    assert port.clipboard in (None, "")  # cleared, not left holding either result


def test_normal_mode_paste_is_unchanged():
    from kyenote.paste import PasteRoutine
    from tests.test_paste import FakePort
    port = FakePort(send_ok=False)
    routine = PasteRoutine(port)
    routine.private = lambda: False
    results = []
    routine.insert("text", None, results.append)
    assert results[0].reason == "send_failed" and port.clipboard == "text" and port.remembered


def _outcome():
    return SimpleNamespace(seconds=1.5, language="en-IN", route="stt", raw="hello", corrections=0,
                           pcm=b"\0\0" * 1600, sample_rate=16000, cleaned_by_sarvam=False)


def test_incognito_writes_no_history_or_recordings(c, monkeypatch):
    import kyenote.recordings as rec
    saved = []
    monkeypatch.setattr(rec, "save_wav", lambda *a, **k: saved.append(a) or "x.wav")
    c.set_incognito(True)
    before_words = c.settings.stats_words
    c._record_dictation(_outcome(), "secret one", None)
    c._record_smart(_outcome(), "write it", "secret two", None)
    assert c.history.entries == [] and saved == []
    assert c.settings.stats_words > before_words  # Insights still counts
    c._remember_clip("secret three", "not_landed")
    assert all(e.text != "secret three" for e in c.clips)
    c.set_incognito(False)
    c._record_dictation(_outcome(), "normal one", None)
    assert c.history.entries and c.history.entries[0].text == "normal one"


def test_incognito_voice_edit_not_in_history(c):
    c.set_incognito(True)
    field = SimpleNamespace(field_id="f1")
    ctx = SimpleNamespace(field=field, fg=SimpleNamespace(process="notepad.exe"), outcome=_outcome())
    target = SimpleNamespace(text="old text")
    c._edit_applied(ctx, target, "make it formal", "new text", True)
    assert c.history.entries == []
    assert c.edit_history.last() is not None  # undo still works


def test_incognito_switches_stay_in_sync(c, m):
    c._sync_tray_toggles()
    m.home_incognito_toggle.setChecked(True)
    assert c.settings.incognito is True
    popup = getattr(c, "tray_popup", None)
    if popup is not None:
        assert popup.incognito_toggle.isChecked()
        popup.incognito_toggle.setChecked(False)
        assert c.settings.incognito is False and not m.home_incognito_toggle.isChecked()
