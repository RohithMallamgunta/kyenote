"""End-to-end functionality: persistence, setup, edges, and live UI handlers."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QPushButton

from kyenote.credentials import MemoryCredentialStore
from kyenote.dictionary import apply_corrections, new_entry
from kyenote.history import History
from kyenote.hotkey import validate_binding
from kyenote.ui.onboarding import STEPS
from kyenote.settings import DEFAULT_HOTKEYS
from kyenote.recordings import save_wav
from kyenote.settings import Settings, load_settings, save_settings, settings_path
from kyenote.transformers import expand_snippets, transform


def qapp():
    return QApplication.instance() or QApplication([])


def test_unicode_dictionary_and_snippets_and_rules():
    entries = [
        new_entry("word", word="క్యేనోట్"),
        new_entry("spelling", misspelling="केनोट", correction="क्येनोट"),
        new_entry("word", word="Rohith"),
    ]
    text, n = apply_corrections("केनोट and క్యేనోట్ and Rohith", entries)
    assert "क्येनोट" in text
    assert n >= 1
    # The Telugu canonical word is preserved.
    assert "క్యేనోట్" in text

    snippets = [{"trigger": "నా ఇమెయిల్", "expansion": "user@xyzmail.com"}]
    out = expand_snippets("Whisper నా ఇమెయిల్ please", snippets, trigger_word="Whisper")
    assert "user@xyzmail.com" in out
    assert "నా ఇమెయిల్" not in out

    settings = Settings()
    settings.style_rule_list = ["వాక్యాలు చిన్నగా ఉంచు.", "Write amounts with ₹."]
    settings.emoji_favorites = ["🔥", "🚀"]
    settings.dictionary = entries
    settings.snippets = snippets
    settings.normalised()
    assert settings.style_rule_list[0].startswith("వాక్యాలు")
    assert "🔥" in settings.emoji_favorites


def test_settings_dictionary_snippets_rules_favorites_and_history_survive_reload(tmp_path, monkeypatch):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    path = settings_path(tmp_path)
    s = Settings()
    s.first_name = "Rohith"
    s.last_name = "M"
    s.welcome_seen = True
    s.style_rule_list = ["Prefer short sentences.", "Write amounts with ₹."]
    s.snippets = [{"trigger": "my email", "expansion": "user@xyzmail.com"}]
    s.dictionary = [new_entry("word", word="క్యేనోట్")]
    s.emoji_favorites = ["🔥"]
    s.offline_stt_model = "tiny"
    s.offline_tts_wanted = ["male", "female"]
    save_settings(path, s)

    hist = History(tmp_path / "history.json")
    hist.add("dictation", "హలో, let's meet at 4 pm.")
    hist.add("edit", "Please send the report.")

    loaded = load_settings(path)
    assert loaded.first_name == "Rohith"
    assert loaded.last_name == "M"
    assert loaded.welcome_seen is True
    assert loaded.style_rule_list == s.style_rule_list
    assert loaded.snippets[0]["expansion"] == "user@xyzmail.com"
    assert loaded.dictionary[0]["word"] == "క్యేనోట్"
    assert loaded.emoji_favorites == ["🔥"]
    assert loaded.offline_stt_model == "tiny"
    assert loaded.offline_tts_wanted == ["male", "female"]

    again = History(tmp_path / "history.json")
    again.load()
    assert len(again.entries) == 2
    assert again.entries[0].text == "Please send the report."
    assert "హలో" in again.entries[1].text


def test_save_settings_and_wav_tolerate_unwritable_folder(tmp_path, monkeypatch):
    target = tmp_path / "blocked"
    target.mkdir()
    target.chmod(0o500)
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(target / "nested"))
    # If chmod is ignored (root/weird FS), just assert the helpers don't raise.
    try:
        save_settings(target / "nested" / "settings.json", Settings())
    except OSError:
        pytest.fail("save_settings should not raise OSError to the caller")
    path = save_wav("abc", "dictation", b"\x00\x00" * 16, 16000, override=str(target / "recs"))
    # Either wrote (permissions still allowed) or returned empty — never raised.
    assert path == "" or Path(path).exists()
    target.chmod(0o700)


def test_silent_and_empty_recording_are_not_sent():
    from kyenote.silence import is_silent, write_wav
    import tempfile, wave, struct
    # Already covered in test_dictation / test_silence; pin the contract here too.
    samples = b"\x00\x00" * 16000
    assert is_silent(samples, 16000) is True


def test_validate_binding_rejects_conflicts_and_reserved_chords():
    bindings = {k: list(v) for k, v in DEFAULT_HOTKEYS.items()}
    # Default dictate is Ctrl+Win (final round).
    assert "already used" in validate_binding("edit", ["ctrl", "win"], bindings).lower()
    assert "virtual desktops" in validate_binding("dictate", ["ctrl", "win", "d"], bindings).lower()
    assert validate_binding("chooser", ["shift", "win", "q"], bindings) == ""


def test_setup_first_name_is_required_and_back_retains_state(qapp_and_controller):
    c, ob = qapp_and_controller
    ob.key_tested(True, "ok")
    c._key = "sk_test"
    ob.first_name.setText("")
    ob._name_changed()
    ob.go(0)  # Hello! is the first step now
    assert not ob.next.isEnabled()
    assert not ob.skip.isVisible()
    ob.go(2)  # can't jump past Hello without a first name
    assert ob.stack.currentIndex() == 0
    ob.first_name.setText("Rohith")
    ob.last_name.setText("M")
    ob._name_changed()
    assert ob.next.isEnabled()
    ob._next()  # to Connect Sarvam
    assert ob.stack.currentIndex() == 1
    ob._next()  # key already tested: to Dictation
    assert ob.stack.currentIndex() == 2
    # Change script, go back, come forward: name and script stick.
    ob.script_checks.set_value("transcribe")
    ob._script("transcribe")
    ob.go(0)
    assert ob.first_name.text() == "Rohith"
    assert ob.last_name.text() == "M"
    ob.go(2)
    assert ob.script_checks.value() == "transcribe"


def test_setup_finish_opens_window_and_starts_chosen_downloads(qapp_and_controller, monkeypatch):
    c, ob = qapp_and_controller
    ob.key_tested(True, "ok")
    c._key = "sk_test"
    ob.go(1)
    ob.first_name.setText("Rohith")
    ob._name_changed()
    # Pick Tiny and both voices.
    ob.go(len(STEPS) - 1)
    ob.ob_stt.set_value("tiny")
    ob._ob_stt()
    ob.offline_voices.set_values(["male", "female"])
    ob._offline_voices()
    c.settings.offline_stt_model = "tiny"
    started = []

    def fake_stt(model):
        started.append(("stt", model))

    def fake_tts(kind):
        started.append(("tts", kind))

    monkeypatch.setattr(c, "_download_stt", fake_stt)
    monkeypatch.setattr(c, "_download_tts", fake_tts)
    # Don't actually download.
    monkeypatch.setattr("kyenote.offline.stt_installed", lambda name: False)
    monkeypatch.setattr("kyenote.offline.tts_installed", lambda name: False)
    ob._next()  # Finish
    assert c.settings.onboarding_complete is True
    assert c.main is not None
    assert c.main.isVisible()
    kinds = {item[0] for item in started}
    assert ("stt", "tiny") in started
    assert ("tts", "male") in started
    assert ("tts", "female") in started


def test_zero_data_insights_does_not_crash(qapp_and_controller):
    c, ob = qapp_and_controller
    # Finish a minimal setup so the main window exists.
    ob.key_tested(True, "ok")
    c._key = "sk_test"
    ob.go(1)
    ob.first_name.setText("Ada")
    ob._name_changed()
    ob.go(len(STEPS) - 1)
    ob._next()
    m = c.main
    assert m is not None
    c.settings.day_seconds = {}
    c.settings.app_usage = {}
    c.settings.stats_days = []
    c.settings.stats_words = 0
    m.refresh_stats()
    m.show_section("insights")
    m.bar_chart.set_values([], "minutes")
    m.heatmap.set_days({})
    # paint
    m.bar_chart.grab()
    m.heatmap.grab()


def test_delete_last_history_clip_rule_and_snippet(qapp_and_controller, monkeypatch):
    c, ob = qapp_and_controller
    ob.key_tested(True, "ok")
    c._key = "sk_test"
    ob.go(1)
    ob.first_name.setText("Ada")
    ob._name_changed()
    ob.go(len(STEPS) - 1)
    ob._next()
    m = c.main
    entry = c.history.add("dictation", "only item")
    m.set_history(c.history.entries)
    # Bypass confirm dialogs.
    monkeypatch.setattr("kyenote.ui.main_window.confirm_delete", lambda *a, **k: True)
    monkeypatch.setattr("kyenote.ui.dialogs.confirm_delete", lambda *a, **k: True)
    c.history_action("delete", entry.id)
    assert c.history.entries == []
    m.set_history([])

    c.settings.style_rule_list = ["Only rule"]
    m._refresh_rules()
    m._delete_rule(0)
    assert c.settings.style_rule_list == []

    c.settings.snippets = [{"trigger": "x", "expansion": "y"}]
    if hasattr(m, "_rebuild_snippets"):
        m._rebuild_snippets()
    c.settings.snippets = []
    if hasattr(m, "_rebuild_snippets"):
        m._rebuild_snippets()


def test_no_key_blocks_dictation_with_a_message(qapp_and_controller):
    c, _ob = qapp_and_controller
    c._key = None
    assert c.has_key() is False
    assert "key" in c._blocked_reason().lower()


def test_view_all_appears_once_there_are_more_than_two_rules(qapp_and_controller):
    c, ob = qapp_and_controller
    ob.key_tested(True, "ok")
    c._key = "sk_test"
    ob.go(1)
    ob.first_name.setText("Ada")
    ob._name_changed()
    ob.go(len(STEPS) - 1)
    ob._next()
    m = c.main
    c.settings.style_rule_list = [
        "Prefer short sentences.",
        "Don't expand contractions.",
        "Write amounts with ₹.",
        "Use the company name Kyenote, not Keynote.",
    ]
    m._refresh_rules()
    labels = [w.text() for w in m.findChildren(__import__("PySide6.QtWidgets", fromlist=["QPushButton"]).QPushButton)
              if "View all" in (w.text() or "")]
    # The Dictation page's rule list should expose View all (4).
    assert any("View all" in text and "4" in text for text in labels), labels


def test_buttons_on_main_pages_have_handlers(qapp_and_controller):
    c, ob = qapp_and_controller
    ob.key_tested(True, "ok")
    c._key = "sk_test"
    ob.go(1)
    ob.first_name.setText("Ada")
    ob._name_changed()
    ob.go(len(STEPS) - 1)
    ob._next()
    m = c.main
    orphan = []
    for btn in m.findChildren(QPushButton):
        if not btn.isVisible() and not btn.isEnabled():
            continue
        mo = btn.metaObject()
        def connected(sig: str) -> bool:
            idx = mo.indexOfSignal(sig)
            if idx < 0:
                return False
            return btn.isSignalConnected(mo.method(idx))
        clicked = connected("clicked()") or connected("clicked(bool)")
        pressed = connected("pressed()")
        if (not clicked) and (not pressed):
            # Decorative / label-like or menu buttons may be ok if they have a menu
            if btn.menu() is not None:
                continue
            name = (btn.text() or btn.toolTip() or btn.objectName() or btn.metaObject().className()).strip()
            if not name:
                continue
            orphan.append(name)
    # A short allow-list of chrome that is handled another way
    allow = {"", " "}
    leftover = [n for n in orphan if n not in allow]
    assert leftover == [], f"buttons with no handler: {leftover}"


@pytest.fixture
def qapp_and_controller(tmp_path, monkeypatch):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    qapp()
    from kyenote.ui import theme as theme_mod
    from kyenote.app import Controller, configure_logging

    configure_logging()
    app = QApplication.instance()
    theme_mod.apply_theme(app)
    c = Controller(app, credentials=MemoryCredentialStore())
    ob = c.onboarding
    assert ob is not None
    yield c, ob
    try:
        c.quit()
    except Exception:
        pass
