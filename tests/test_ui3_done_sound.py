"""UI3: one quiet 'done' sound after a dictation (Dictate, Voice Edit, Smart Write) is written."""

from __future__ import annotations

import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication, QTextEdit

from kyenote import sounds
from kyenote.credentials import MemoryCredentialStore
from kyenote.dictation import DictationOutcome
from kyenote.fields import OwnField
from kyenote.paste import PasteResult
from kyenote.settings import Settings, load_settings, save_settings

ROOT = Path(__file__).resolve().parents[1]
WAV = ROOT / "assets" / "sounds" / "done.wav"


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
    ctl.settings.auto_learn = False
    yield ctl
    try:
        ctl.quit()
    except Exception:
        pass


@pytest.fixture
def played(monkeypatch):
    calls = []
    monkeypatch.setattr(sounds, "play_done_sound", lambda: calls.append(1) or True)
    return calls


def fake_paste(c, ok: bool):
    def insert(text, target, done, check_field=False):
        done(PasteResult(ok, "pasted" if ok else "send_failed", "ctrl_v" if ok else "clipboard"))
    c.paste.insert = insert


def out(text="hello there"):
    return DictationOutcome(text=text, raw=text, route="clip", seconds=2.0)


# ---------------------------------------------------------------- setting

def test_setting_default_on_and_persisted(tmp_path):
    assert Settings().done_sound is True
    path = tmp_path / "s.json"
    save_settings(path, Settings(done_sound=False))
    assert load_settings(path).done_sound is False
    save_settings(path, Settings(done_sound=True))
    assert load_settings(path).done_sound is True


def test_old_settings_file_without_the_key_gets_sound_on(tmp_path):
    path = tmp_path / "s.json"
    path.write_text('{"first_name": "Ada"}', encoding="utf-8")
    assert load_settings(path).done_sound is True


def test_settings_switch_lives_on_the_dictation_tab_and_saves(c):
    c.settings.onboarding_complete = True
    c.show_main()
    m = c.main
    assert m.done_sound_box.isChecked() is True
    assert m.settings_pane_of(m.done_sound_box) is m.settings_pane_of(m.cleanup_box)
    m.done_sound_box.setChecked(False)
    assert c.settings.done_sound is False
    m.done_sound_box.setChecked(True)
    assert c.settings.done_sound is True


# ---------------------------------------------------------------- Dictate

def test_dictate_plays_once_on_success(c, played):
    fake_paste(c, True)
    c._dictation_done(out(), None)
    assert played == [1]


def test_dictate_repeat_delivery_plays_once(c, played):
    fake_paste(c, True)
    o = out()
    c._dictation_done(o, None)
    c._dictation_done(o, None)
    assert played == [1]


def test_dictate_no_sound_when_only_copied(c, played):
    fake_paste(c, False)
    c._dictation_done(out(), None)
    assert played == []


def test_dictate_no_sound_on_error_or_empty(c, played):
    from kyenote.sarvam.errors import SarvamError
    fake_paste(c, True)
    c._dictation_done(DictationOutcome(error=SarvamError("server", "down")), None)
    c._dictation_done(DictationOutcome(empty=True), None)
    c._dictation_done(RuntimeError("boom"), None)
    assert played == []


def test_dictate_no_sound_when_setting_off(c, played):
    c.settings.done_sound = False
    fake_paste(c, True)
    c._dictation_done(out(), None)
    assert played == []


def test_dictate_into_own_box_plays(c, played):
    fake_paste(c, True)
    box = QTextEdit()
    c._dictation_done(out(), OwnField(box))
    assert played == [1]


# ---------------------------------------------------------------- Smart Write

def test_smart_write_plays_once_on_success(c, played):
    fake_paste(c, True)
    c._smart_done(out("write x"), "write x", "print('x')", None)
    assert played == [1]


def test_smart_write_no_sound_when_only_copied_or_failed(c, played):
    from kyenote.sarvam.errors import SarvamError
    fake_paste(c, False)
    c._smart_done(out("write x"), "write x", "print('x')", None)
    fake_paste(c, True)
    c._smart_done(out("write y"), "write y", SarvamError("server", "down"), None)
    c._smart_done(out("write z"), "write z", "   ", None)
    assert played == []


def test_smart_write_no_sound_when_setting_off(c, played):
    c.settings.done_sound = False
    fake_paste(c, True)
    c._smart_done(out("write x"), "write x", "print('x')", None)
    assert played == []


# ---------------------------------------------------------------- Voice Edit

def _edit_ctx(field):
    return SimpleNamespace(field=SimpleNamespace(field_id="f1"), fg=SimpleNamespace(process="notepad.exe"),
                           outcome=out("make it formal"), ctx_field=field)


def _edit_applied(c, ok):
    ctx = _edit_ctx(None)
    c._edit_applied(ctx, SimpleNamespace(text="old text"), "make it formal", "new text", ok)


def test_voice_edit_applied_plays_on_ok_only(c, played):
    _edit_applied(c, False)
    assert played == []
    _edit_applied(c, True)
    assert played == [1]


def test_voice_edit_no_sound_when_setting_off(c, played):
    c.settings.done_sound = False
    _edit_applied(c, True)
    assert played == []


def test_voice_edit_own_field_branch_plays_once(c, played):
    box = QTextEdit()
    box.setPlainText("old text")
    field = OwnField(box)
    c._current_field = lambda ctx_field: field
    results = []
    c._replace(field, "old text", "new text", "field", lambda ok: (results.append(ok), _edit_applied(c, ok)))
    assert results == [True] and played == [1]


def _foreign_field(contains=True):
    return SimpleNamespace(fg=SimpleNamespace(process="notepad.exe"), contains=lambda text: contains,
                           select=lambda text: True, select_all=lambda: True, field_id="f1")


def _run_replace(c, field, ok_paste):
    fake_paste(c, ok_paste)
    c._current_field = lambda ctx_field: field
    results = []
    c._replace(field, "old", "new", "selection", lambda ok: (results.append(ok), _edit_applied(c, ok)))
    import time
    end = time.time() + 1.0
    while not results and time.time() < end:
        QCoreApplication.processEvents()
    return results


def test_voice_edit_foreign_field_success_plays_once(c, played):
    assert _run_replace(c, _foreign_field(True), True) == [True]
    assert played == [1]


def test_voice_edit_foreign_field_paste_failed_is_silent(c, played):
    assert _run_replace(c, _foreign_field(True), False) == [False]
    assert played == []


def test_voice_edit_not_landed_is_silent(c, played):
    c._edit_copy_fallback = lambda new, reason: False
    assert _run_replace(c, _foreign_field(False), True) == [False]
    assert played == []


# ---------------------------------------------------------------- never for Read Aloud

def test_read_aloud_code_does_not_reference_the_sound():
    import inspect
    from kyenote import app
    src = inspect.getsource(app)
    assert src.count("self._play_done_sound()") == 3


# ---------------------------------------------------------------- playback helper

class FakeWinsound:
    SND_FILENAME, SND_ASYNC, SND_NODEFAULT = 0x20000, 1, 2

    def __init__(self, boom=False):
        self.calls, self.boom = [], boom

    def PlaySound(self, path, flags):  # noqa: N802
        if self.boom:
            raise RuntimeError("no audio device")
        self.calls.append((path, flags))


def test_playback_uses_async_winsound(monkeypatch):
    fake = FakeWinsound()
    monkeypatch.setattr(sounds, "_winsound", lambda: fake)
    assert sounds.play_done_sound() is True
    path, flags = fake.calls[0]
    assert Path(path) == WAV
    assert flags == fake.SND_FILENAME | fake.SND_ASYNC | fake.SND_NODEFAULT


def test_playback_is_a_safe_no_op_off_windows(monkeypatch):
    monkeypatch.setattr(sounds.sys, "platform", "linux")
    assert sounds.play_done_sound() is False


def test_playback_never_raises(monkeypatch):
    monkeypatch.setattr(sounds, "_winsound", lambda: FakeWinsound(boom=True))
    assert sounds.play_done_sound() is False


def test_playback_missing_file_is_silent(monkeypatch, tmp_path):
    fake = FakeWinsound()
    monkeypatch.setattr(sounds, "_winsound", lambda: fake)
    monkeypatch.setattr(sounds, "done_sound_path", lambda: tmp_path / "nope.wav")
    assert sounds.play_done_sound() is False and fake.calls == []


def test_controller_never_raises_when_the_sound_blows_up(c, monkeypatch):
    def boom():
        raise RuntimeError("x")
    monkeypatch.setattr(sounds, "play_done_sound", boom)
    fake_paste(c, True)
    c._dictation_done(out(), None)  # must not raise, result is still recorded
    assert c.last_paste is not None


def test_frozen_path_uses_the_bundle(monkeypatch, tmp_path):
    monkeypatch.setattr("sys.frozen", True, raising=False)
    monkeypatch.setattr("sys._MEIPASS", str(tmp_path), raising=False)
    assert sounds.done_sound_path() == tmp_path / "assets" / "sounds" / "done.wav"


# ---------------------------------------------------------------- the asset

def _read(path):
    with wave.open(str(path)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float) / 32768
        return x, w.getframerate(), w.getnchannels(), w.getsampwidth()


def test_asset_exists_and_is_quiet_and_click_free():
    assert WAV.is_file()
    x, rate, ch, width = _read(WAV)
    assert (rate, ch, width) == (48000, 1, 2)
    peak = 20 * np.log10(np.abs(x).max())
    assert -22.0 <= peak <= -18.0
    assert len(x) / rate < 1.0
    assert abs(x[0]) < 0.001 and abs(x[-1]) < 0.0005  # starts and ends at silence: no click
    tail = x[-int(0.02 * rate):]
    assert np.abs(tail).max() == 0


def test_asset_is_bundled_by_the_spec():
    spec = (ROOT / "packaging").glob("*.spec")
    text = "".join(p.read_text(encoding="utf-8") for p in spec)
    assert 'datas = [(str(assets), "assets")]' in text


def test_asset_is_not_ignored_by_git():
    assert "!assets/sounds/*.wav" in (ROOT / ".gitignore").read_text(encoding="utf-8")
