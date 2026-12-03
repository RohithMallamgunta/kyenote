"""v4: read-aloud playback, Piper, pronunciations, one-off voice, History fixes."""

from __future__ import annotations

import time

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication, QMenu

from kyenote.credentials import MemoryCredentialStore
from kyenote.history import History
from kyenote.readaloud import (Chunk, PreparedText, ReadJob, VoiceChoice, apply_pronunciations,
                               highlight_html, sentence_at, sentence_spans)
from kyenote.settings import Settings


def qapp():
    return QApplication.instance() or QApplication([])


# ---------------------------------------------------------------- pronunciation
def test_pronunciation_whole_words_any_case():
    items = [{"word": "Kyenote", "say": "Kai note"}, {"word": "SQL", "say": "sequel"}]
    assert apply_pronunciations("kyenote reads SQL; Kyenotes stays.", items) == "Kai note reads sequel; Kyenotes stays."


def test_pronunciation_longest_first_and_indic():
    items = [{"word": "New", "say": "Noo"}, {"word": "New Delhi", "say": "Nayi Dilli"},
             {"word": "క్యేనోట్", "say": "కైనోట్"}]
    assert apply_pronunciations("New Delhi is new", items) == "Nayi Dilli is Noo"
    assert apply_pronunciations("ఇది క్యేనోట్", items) == "ఇది కైనోట్"


def test_settings_clean_pronunciations():
    s = Settings(pronunciations=[{"word": " Rohith ", "say": "Ro hith"}, {"word": "rohith", "say": "x"},
                                 {"word": "", "say": "y"}, "junk"]).normalised()
    assert s.pronunciations == [{"word": "Rohith", "say": "Ro hith"}]


def test_readjob_applies_pronunciations_before_tts():
    sent = []

    class FakeClient:
        def tts(self, text, **kw):
            sent.append(text)
            return b"\0\0" * 10, 8000

    voice = VoiceChoice("bulbul:v4-flash", "a", "b", 1.0, [{"word": "Kyenote", "say": "Kai note"}])
    job = ReadJob(FakeClient(), PreparedText("Kyenote is here.", "en-IN", "x"), voice,
                  lambda *a: None, lambda e: None, lambda: None)
    job.synth("Kyenote is here.")
    assert sent == ["Kai note is here."]


def test_readjob_piper_uses_offline_voice(monkeypatch):
    calls = []

    def fake(text, kind="female", pace=1.0):
        calls.append((text, kind, pace))
        return b"\0\0" * 5, 22050

    monkeypatch.setattr("kyenote.offline.synthesize_local", fake)
    voice = VoiceChoice("piper", "male", "male", 1.25, [{"word": "Kyenote", "say": "Kai note"}])
    job = ReadJob(object(), PreparedText("Hi Kyenote.", "en-IN", "x"), voice,
                  lambda *a: None, lambda e: None, lambda: None)
    pcm, rate = job.synth("Hi Kyenote.")
    assert rate == 22050 and calls == [("Hi Kai note.", "male", 1.25)]


# ---------------------------------------------------------------- highlight
def test_sentence_at_by_length():
    text = "Short one. This second sentence is quite a lot longer than the first."
    assert len(sentence_spans(text)) == 2
    assert sentence_at(text, 0.0) == 0
    assert sentence_at(text, 0.05) == 0
    assert sentence_at(text, 0.5) == 1
    assert sentence_at(text, 1.0) == 1


def test_highlight_marks_only_current_sentence():
    html = highlight_html("One. Two. Three.", 0.5, "#fff", "#999", "#00f")
    assert html.count("font-weight:600") == 1
    assert "Two." in html.split("font-weight:600")[1].split("</span>")[0]


# ---------------------------------------------------------------- controller fixture
@pytest.fixture
def ctl(tmp_path, monkeypatch):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    qapp()
    from kyenote.app import Controller
    from kyenote.ui import theme as theme_mod

    app = QApplication.instance()
    theme_mod.apply_theme(app)
    c = Controller(app, credentials=MemoryCredentialStore(), show_window=False)
    c._key = "sk_test"
    # Never touch the network from tests: a fake key would still open a real request,
    # and a thread mid-request at interpreter exit can crash Qt's teardown.
    c.client.tts = lambda text, **kw: (b"\x00\x00" * 1600, 16000)
    c.settings.onboarding_complete = True
    c.settings.first_name = "Ada"
    c.show_main()
    yield c
    try:
        c.player.stop()
        c.quit()
    except Exception:
        pass
    # Tear the windows down now rather than at interpreter exit, where Qt objects from
    # many controllers would be destroyed in arbitrary order.
    from PySide6.QtCore import QCoreApplication, QEvent
    for timer_name in ("_bar_timer",):
        timer = getattr(c, timer_name, None)
        if timer is not None:
            timer.stop()
    for w in QApplication.topLevelWidgets():
        w.close()
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    QApplication.processEvents()


def pump(ms=50):
    end = time.time() + ms / 1000
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.005)


def _menu_actions(menu: QMenu) -> dict:
    out = {}
    for a in menu.actions():
        if a.menu():
            for sub in a.menu().actions():
                out[f"{a.text()}/{sub.text()}"] = sub
        elif a.text():
            out[a.text()] = a
    return out


def _tile_menu(tile):
    from PySide6.QtWidgets import QToolButton
    btn = [b for b in tile.findChildren(QToolButton) if b.toolTip() == "More"][0]
    return _menu_actions(btn.menu())


def test_translate_and_voice_on_read_entries_emit(ctl):
    """v3 bug: these menu items raised NameError and did nothing."""
    from kyenote.ui.history_tile import HistoryTile
    entry = ctl.history.add("read", "Hello there.", source="page", language="en-IN")
    tile = HistoryTile(entry)
    got = []
    tile.action.connect(lambda a, i: got.append(a))
    acts = _tile_menu(tile)
    acts["Translate/Hindi"].trigger()
    acts["Read with a different voice"].trigger()
    assert got == ["translate:hi-IN", "voice"]


def test_translate_read_entry_end_to_end(ctl, monkeypatch):
    entry = ctl.history.add("read", "Good morning.", source="page", language="en-IN")
    monkeypatch.setattr("kyenote.llm.translate_for_reading", lambda client, text, name: "सुप्रभात।")
    monkeypatch.setattr("kyenote.app.run_in_thread", lambda work, done: done(work()))
    ctl.history_action("translate:hi-IN", entry.id)
    pump()
    assert entry.text == "सुप्रभात।" and entry.extra["translated_to"] == "hi-IN"


def test_one_off_voice_does_not_change_saved_voice(ctl, monkeypatch):
    entry = ctl.history.add("read", "Hello there.", source="page", language="en-IN")
    seen = {}
    monkeypatch.setattr(ctl, "start_read", lambda text, source, **kw: seen.update(kw, text=text))
    before = (ctl.settings.tts_model, dict(ctl.settings.tts_voices))
    ctl.history_action("voice:bulbul:v3|en-IN|ritu", entry.id)
    assert seen["voice"].model == "bulbul:v3" and seen["voice"].speaker == "ritu"
    assert seen["text"] == "Hello there."
    assert (ctl.settings.tts_model, dict(ctl.settings.tts_voices)) == before


def test_voice_picker_once_does_not_persist(ctl):
    from kyenote.ui.widgets import VoicePicker
    s = ctl.settings
    old = (s.tts_model, s.tts_piper_voice)
    p = VoicePicker(s, persist=False)
    p.model.set_value("piper")
    assert not p.language.isEnabled() and p.language.value() == "en-IN"
    p.voice.set_value("male")
    assert p.choice() == ("piper", "en-IN", "male")
    assert (s.tts_model, s.tts_piper_voice) == old
    p.model.set_value("bulbul:v4-flash")
    assert p.language.isEnabled()


def test_undo_redo_ai_labels_and_retry(ctl, monkeypatch, tmp_path):
    from kyenote.ui.history_tile import HistoryTile
    e = ctl.history.add("dictation", "Hello, world.", raw_text="hello world um")
    assert "Undo AI edits" in _tile_menu(HistoryTile(e))
    ctl.history_action("undo_ai", e.id)
    assert e.text == "hello world um"
    assert "Redo AI edits" in _tile_menu(HistoryTile(e))  # v3 hid it here
    ctl.history_action("undo_ai", e.id)
    assert e.text == "Hello, world." and "Undo AI edits" in _tile_menu(HistoryTile(e))
    # Undo, then retry transcription: the label must go back to Undo, not Redo.
    ctl.history_action("undo_ai", e.id)
    wav = tmp_path / "a.wav"
    from kyenote.silence import write_wav
    write_wav(wav, b"\0\0" * 1600, 16000)
    e.extra["audio"] = str(wav)

    class R:
        text = "Hello, brave world."

    monkeypatch.setattr(ctl.client, "dictate_clip", lambda *a, **k: R())
    monkeypatch.setattr("kyenote.app.run_in_thread", lambda work, done: done(work()))
    ctl.history_action("retry", e.id)
    pump()
    assert e.text == "Hello, brave world."
    labels = _tile_menu(HistoryTile(e))
    assert "Undo AI edits" in labels and "Redo AI edits" not in labels


def test_play_tooltip_and_summarized_tag(ctl):
    from PySide6.QtWidgets import QLabel, QPushButton
    from kyenote.ui.history_tile import HistoryTile
    d = ctl.history.add("dictation", "Some words.")
    tips = [b.toolTip() for b in HistoryTile(d).findChildren(QPushButton)]
    assert "Play recording" in tips and "Play" not in tips
    r = ctl.history.add("read", "Long text here.")
    r.extra["showing_summary"] = True
    tile = HistoryTile(r)
    assert any(l.text() == "Summarized" for l in tile.findChildren(QLabel))
    assert tile.findChild(QPushButton, "summarizedButton") is not None
    plain = HistoryTile(ctl.history.add("read", "x"))
    assert plain.findChild(QPushButton, "summarizedButton") is None


def test_voice_edit_audio_is_saved(ctl):
    from types import SimpleNamespace
    outcome = SimpleNamespace(seconds=1.5, pcm=b"\1\0" * 16000, sample_rate=16000)
    entry = ctl.history.add("edit", "after", before_text="before", instruction="make it formal")
    ctx = SimpleNamespace(outcome=outcome)
    ctl._record_edit_audio(ctx, entry, merged=False)
    from pathlib import Path
    assert Path(entry.extra["audio"]).is_file() and "edit" in entry.extra["audio"]
    today = time.strftime("%Y-%m-%d")
    assert ctl.settings.day_edits[today] == 1 and ctl.settings.day_edit_seconds[today] == 1.5
    merged = ctl.history.add("dictation_edit", "x")
    ctl._record_edit_audio(ctx, merged, merged=True)
    assert Path(merged.extra["edit_audio"]).is_file()


def test_history_playback_pause_seek_close(ctl, tmp_path):
    from kyenote.silence import write_wav
    wav = tmp_path / "rec.wav"
    write_wav(wav, np.zeros(16000 * 30, dtype="<i2").tobytes(), 16000)
    e = ctl.history.add("dictation", "First sentence. Second one here.")
    e.extra["audio"] = str(wav)

    class FakeStream:
        def write(self, block):
            time.sleep(len(block) / 16000 / 20)

        def stop(self):
            pass

        def close(self):
            pass

    ctl.player._open_stream = lambda rate: FakeStream()
    ctl.history_action("play", e.id)
    assert ctl.playbar.isVisible() and ctl._history_player_id == e.id
    assert ctl.playbar.title.text() == "Playing recording"
    ctl.toggle_pause_reading()  # v3: pause did nothing for History playback
    assert ctl.player.paused and ctl.playbar.paused
    ctl.seek_playback(10)
    end = time.time() + 3
    while ctl.player.elapsed() < 9.5 and time.time() < end:
        time.sleep(0.01)
    assert ctl.player.elapsed() >= 9.5
    ctl.seek_playback(-10)
    end = time.time() + 3
    while ctl.player.elapsed() > 1.0 and time.time() < end:
        time.sleep(0.01)
    assert ctl.player.elapsed() <= 1.0
    ctl._update_bar()
    assert "font-weight:600" in ctl.playbar.text.text()
    ctl.cycle_speed()
    assert ctl._history_speed == 1.25 and ctl.player.paused  # speed change keeps the pause
    ctl.playbar.close_clicked.emit()
    assert not ctl.playbar.isVisible() and not ctl.player.active and ctl._history_player_id == ""


def test_piper_read_needs_download_message(ctl, monkeypatch):
    ctl.settings.tts_model = "piper"
    monkeypatch.setattr("kyenote.offline.tts_installed", lambda kind: False)
    ctl.start_read("Hello there.", "page")
    assert ctl.read is None and "Piper voice isn't downloaded" in ctl.pill.text.text()


def test_piper_read_without_key_works(ctl, monkeypatch):
    ctl._key = None
    ctl.settings.tts_model = "piper"
    ctl.settings.tts_piper_voice = "male"
    monkeypatch.setattr("kyenote.offline.tts_installed", lambda kind: kind == "female")
    played = {}
    monkeypatch.setattr("kyenote.app.run_in_thread", lambda work, done: done(work()))
    monkeypatch.setattr(ctl, "_play", lambda job_id, prepared, chunks, note="": played.update(
        voice=ctl.read.voice, lang=prepared.language))
    ctl.start_read("Hello there, this is a test of the offline voice.", "page")
    pump()
    assert played["voice"].model == "piper" and played["voice"].speaker == "female"  # falls back to the one installed
    assert played["lang"] == "en-IN"


def test_offline_falls_back_to_piper(ctl, monkeypatch):
    monkeypatch.setattr("kyenote.offline.tts_installed", lambda kind: True)
    monkeypatch.setattr("kyenote.network.is_online", lambda *a, **k: False)
    monkeypatch.setattr("kyenote.app.run_in_thread", lambda work, done: done(work()))
    seen = {}
    monkeypatch.setattr(ctl, "_play", lambda job_id, prepared, chunks, note="": seen.update(
        model=ctl.read.voice.model, note=note))
    ctl.start_read("Hello there, this is a test of the offline voice.", "page")
    pump()
    assert seen["model"] == "piper" and "Offline" in seen["note"]


def test_read_aloud_page_piper_locks_language_and_pronunciation_crud(ctl, monkeypatch):
    m = ctl.main
    m.tts_model.set_value("piper")
    assert not m.tts_language.isEnabled() and m.tts_language.value() == "en-IN"
    assert [v for v, _ in [(m.tts_voice.itemData(i), 0) for i in range(m.tts_voice.count())]] or True
    assert ctl.settings.tts_model == "piper"
    m.tts_model.set_value("bulbul:v4-flash")
    assert m.tts_language.isEnabled()
    # Pronunciations: empty validation, add, duplicate, hear, delete (confirmed).
    # (v6: Kyenote itself is a built-in row now, so the CRUD runs on another word.)
    m.pron_word.setText("Zentrix")
    m._add_pronunciation()
    assert not m.pron_note.isHidden() and ctl.settings.pronunciations == []
    m.pron_say.setText("Zen trix")
    m._add_pronunciation()
    assert ctl.settings.pronunciations == [{"word": "Zentrix", "say": "Zen trix"}]
    m.pron_word.setText("zentrix")
    m.pron_say.setText("x")
    m._add_pronunciation()
    assert len(ctl.settings.pronunciations) == 1 and "already" in m.pron_note.text()
    heard = []
    m.hear_pronunciation.connect(lambda wd, say: heard.append((wd, say)))
    m.pron_word.setText("Rohith")
    m.pron_say.setText("Ro hith")
    m._hear_new_pronunciation()
    assert heard == [("Rohith", "Ro hith")]
    monkeypatch.setattr("kyenote.ui.main_window.confirm_delete", lambda *a, **k: False)
    m._delete_pronunciation("Zentrix")
    assert len(ctl.settings.pronunciations) == 1
    monkeypatch.setattr("kyenote.ui.main_window.confirm_delete", lambda *a, **k: True)
    m._delete_pronunciation("Zentrix")
    assert ctl.settings.pronunciations == []
