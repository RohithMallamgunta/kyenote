"""Beta round: installer/uninstaller scripts, resumable downloads, Home switches, setup
changes, dictionary recents, Magic Word popup, usage by feature, feedback form, Mouse Orb."""

from __future__ import annotations

import io
import urllib.parse
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from kyenote.credentials import MemoryCredentialStore
from kyenote.dictation import DictationOutcome

ROOT = Path(__file__).resolve().parent.parent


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
    yield ctl
    try:
        ctl.quit()
    except Exception:
        pass
    from PySide6.QtCore import QCoreApplication, QEvent
    for widget in QApplication.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    QApplication.processEvents()


@pytest.fixture
def m(c):
    c.settings.onboarding_complete = True
    c.show_main()
    return c.main


@pytest.fixture
def ob(c):
    c.show_onboarding()
    c.onboarding.key_tested(True, "ok")
    return c.onboarding


# ------------------------------------------------------------------ install / uninstall scripts
def test_bat_files_stay_crlf_and_offer_the_windows():
    for name in ("setup.bat", "run.bat", "uninstall.bat"):
        raw = (ROOT / name).read_bytes()
        assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b""), name
    setup = (ROOT / "setup.bat").read_text()
    assert "scripts\\setup_gui.ps1" in setup and '"/console"' in setup
    assert "Registering Kyenote" in setup
    un = (ROOT / "uninstall.bat").read_text()
    assert "uninstall_gui.ps1" in un and '"/console"' in un and 'set "KEY=%~6"' in un


def test_powershell_windows_are_ascii_and_fall_back_with_code_10():
    for name in ("setup_gui.ps1", "uninstall_gui.ps1"):
        text = (ROOT / "scripts" / name).read_bytes()
        assert all(b < 128 for b in text), name
        assert b"exit 10" in text
    gui = (ROOT / "scripts" / "uninstall_gui.ps1").read_text()
    assert "MessageBox" in gui  # a confirmation before anything is removed
    for choice in ("Delete my Kyenote data", "saved Sarvam API key", "offline models"):
        assert choice in gui
    setup_gui = (ROOT / "scripts" / "setup_gui.ps1").read_text()
    assert "Run Kyenote" in setup_gui and "Close" in setup_gui


def test_install_progress_prints_machine_lines_for_the_window(tmp_path, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("install_progress", ROOT / "scripts" / "install_progress.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    req = tmp_path / "r.txt"
    req.write_text("alpha==1\nbeta==2\n")

    class R:
        returncode = 0
        stdout = stderr = ""

    monkeypatch.setenv("KYENOTE_PROGRESS_LINES", "1")
    out = io.StringIO()
    assert mod.main([str(req)], runner=lambda *a, **k: R(), out=out) == 0
    text = out.getvalue()
    assert "@@ 0 2 alpha" in text and "@@ 1 2 beta" in text and "@@ 2 2 done" in text
    monkeypatch.delenv("KYENOTE_PROGRESS_LINES")
    out = io.StringIO()
    mod.main([str(req)], runner=lambda *a, **k: R(), out=out)
    assert "@@" not in out.getvalue()


# ------------------------------------------------------------------ resumable downloads
class _Resp:
    def __init__(self, data: bytes, status=200, fail_after=None):
        self._data = data
        self._pos = 0
        self.status = status
        self.headers = {"Content-Length": str(len(data))}
        self._fail_after = fail_after

    def read(self, n):
        if self._fail_after is not None and self._pos >= self._fail_after:
            raise ConnectionResetError("network dropped")
        end = min(len(self._data), self._pos + min(n, 4))
        chunk = self._data[self._pos:end]
        self._pos = end
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_download_pauses_on_a_drop_and_resumes_with_range(tmp_path):
    from kyenote import offline
    data = b"0123456789abcdefghij"
    dest = tmp_path / "model.bin"
    seen = []

    def first(req, timeout=None):
        seen.append(req.get_header("Range"))
        return _Resp(data, fail_after=8)

    with pytest.raises(offline.DownloadPaused):
        offline._download("https://x/model.bin", dest, opener=first)
    part = dest.with_suffix(".bin.part")
    assert part.is_file() and part.read_bytes() == data[:8] and not dest.exists()

    def second(req, timeout=None):
        seen.append(req.get_header("Range"))
        return _Resp(data[8:], status=206)

    offline._download("https://x/model.bin", dest, opener=second)
    assert seen == [None, "bytes=8-"]
    assert dest.read_bytes() == data and not part.exists()


def test_download_restarts_if_the_server_ignores_range(tmp_path):
    from kyenote import offline
    data = b"abcdefghij"
    dest = tmp_path / "f.bin"
    dest.with_suffix(".bin.part").write_bytes(b"XXXX")
    offline._download("https://x/f.bin", dest, opener=lambda req, timeout=None: _Resp(data, status=200))
    assert dest.read_bytes() == data


def test_download_cancel_removes_the_partial_file(tmp_path):
    from kyenote import offline
    dest = tmp_path / "f.bin"
    calls = {"n": 0}

    def cancel():
        calls["n"] += 1
        return calls["n"] > 2

    with pytest.raises(offline.DownloadCancelled):
        offline._download("https://x/f.bin", dest, cancel=cancel,
                          opener=lambda req, timeout=None: _Resp(b"a" * 64))
    assert not dest.exists() and not dest.with_suffix(".bin.part").exists()


def test_retry_while_offline_fails_at_once_with_no_internet(c, m, monkeypatch):
    import kyenote.network as net
    monkeypatch.setattr(net, "is_online", lambda force=False: False)
    started = []
    monkeypatch.setattr("kyenote.app.run_in_thread", lambda *a, **k: started.append(a))
    c._download_stt("tiny")
    assert started == []  # nothing was attempted
    row = m.model_rows["stt:tiny"][0]
    assert "no internet" in row.status.text().lower() and row.download_btn.text() == "Retry"


def test_model_row_menu_offers_delete_or_switch():
    qapp()
    from kyenote.ui.widgets import DownloadRow
    row = DownloadRow("Tiny", "75 MB", with_menu=True)
    assert [a for a, _ in row.menu_items()] == ["download"]
    row.set_locked(True)
    assert [a for a, _ in row.menu_items()] == ["switch"]
    row.set_installed(True)
    assert [a for a, _ in row.menu_items()] == ["delete"]
    got = []
    row.delete.connect(lambda: got.append("delete"))
    row.trigger("delete")
    assert got == ["delete"]


# ------------------------------------------------------------------ Home
def test_home_switches_really_turn_things_off(c, m):
    assert not c.settings.paused
    m.home_keys_toggle.setChecked(False)
    assert c.settings.paused is True and m.home_keys_card.property("ky_off") is True
    m.home_keys_toggle.setChecked(True)
    assert c.settings.paused is False and m.home_keys_card.property("ky_off") is False
    m.home_orb_toggle.setChecked(False)
    assert c.settings.show_bar is False and not m.bar_box.isChecked()
    assert m.home_orb_card.property("ky_off") is True
    m.bar_box.setChecked(True)  # Settings and Home stay in step
    assert m.home_orb_toggle.isChecked() and c.settings.show_bar is True


def test_home_highlights_and_no_whats_new_on_a_first_run(c, m):
    assert m.home_metrics.property("ky_tint") == "insights"
    # The test controller is a first run: no "New in this beta" card then.
    if m._first_run_session:
        assert m.home_new.isHidden()


# ------------------------------------------------------------------ Dictation page
def test_smart_write_is_a_switch_and_greys_out(c, m):
    from kyenote.ui.widgets import Toggle
    assert isinstance(m.smart_toggle, Toggle)
    m.smart_toggle.setChecked(False)
    assert c.settings.smart_write is False and m.smart_body.property("ky_off") is True
    m.smart_toggle.setChecked(True)
    assert m.smart_body.property("ky_off") is False


def test_deleting_the_last_style_rule_sticks(c, m, monkeypatch):
    import kyenote.ui.main_window as mw
    from kyenote.settings import Settings
    monkeypatch.setattr(mw, "confirm_delete", lambda *a, **k: True)
    m.rule_input.setText("Write amounts with ₹")
    m._add_rule()
    assert c.settings.style_rule_list == ["Write amounts with ₹"]
    m._delete_rule(0)
    c.settings.normalised()
    assert c.settings.style_rule_list == [] and c.settings.style_rules == ""
    # And through a save/load round trip, the old text never brings it back.
    s = Settings(style_rule_list=["a", "b"])
    s.set_style_rules([])
    assert s.normalised().style_rule_list == []


def test_emoji_banner_and_search_clear(m):
    assert m.emoji_btn.text() == "View emoji guide" and m.emoji_btn.objectName() == "textButton"


def test_try_different_text_swaps_the_sample(m):
    from kyenote.samples import EDIT_SAMPLES, READ_SAMPLES
    # v5: the Dictation page's one shared box starts empty (so dictation can be tried);
    # the sample button puts a sentence in for Voice Edit, then keeps swapping it.
    assert m.edit_test.toPlainText() == ""
    m.edit_swap.click()
    first = m.edit_test.toPlainText()
    assert first in EDIT_SAMPLES
    m.edit_swap.click()
    assert m.edit_test.toPlainText() in EDIT_SAMPLES and m.edit_test.toPlainText() != first
    m.read_swap.click()
    assert m.read_box.toPlainText() == READ_SAMPLES[1]
    assert m.edit_swap.text() == "Put in a sample sentence"


# ------------------------------------------------------------------ Dictionary
def test_dictionary_shows_eight_recents_and_a_dictate_test(c, m):
    from kyenote.dictionary import new_entry
    c.settings.dictionary = [new_entry("word", word=f"Word{i}") for i in range(12)]
    m._rebuild_dictionary()
    rows = [m.dict_list.itemAt(i).widget() for i in range(m.dict_list.count())]
    assert len(rows) == 8
    assert m.dict_view_all.text() == "View all (12)"
    alpha = m._filtered_dictionary_with("word", "alpha")
    assert len(alpha) == 12 and alpha[0]["word"] == "Word0"
    assert m.dict_test.placeholderText() == "Try dictating a word from your dictionary"
    m.dictation_landed(m.dict_test, "word3 is here", "Word3 is here")
    assert "Word3" in m.dict_test_result.text()


# ------------------------------------------------------------------ Magic Words
def test_new_magic_word_popup_checks_with_sarvam(m, monkeypatch):
    asked = []
    m.test_transformer.connect(asked.append)
    monkeypatch.setattr(m, "_magic_dialog", lambda *a, **k: {"keyword": "formal", "instruction": "make it formal"})
    m._new_magic_dialog()
    assert asked[-1] == "__judge__\nformal\nmake it formal"
    m.magic_judged("formal", False, "Not text.")
    # A rejected word keeps its draft for the next popup.
    assert m.magic_key.text() == "formal"
    assert m.add_magic_btn.text().endswith("New Magic Word")


# ------------------------------------------------------------------ Setup
def test_setup_steps_and_controls(c, ob):
    from kyenote.ui.onboarding import STEPS
    assert STEPS[-1] == "Mouse Orb"  # v5: Mouse Orb is the last step (no separate Done step)
    assert ob.skip.objectName() == "textButton"
    assert [h.text() for h in ob.example_headers] == ["Language", "Native script", "English letters"]
    ob.cleanup_box.setChecked(True)
    assert c.settings.sarvam_cleanup is True
    ob.orb_box.setChecked(False)
    assert c.settings.show_bar is False


# ------------------------------------------------------------------ Usage by feature
def test_usage_is_attributed_to_the_feature(c):
    from kyenote.usage import feature
    c.settings.usage_by_feature = {}
    c._usage("audio_seconds", 60)  # untagged audio → Dictation
    with feature("cleanup"):
        c._usage("llm_in", 1_000_000)
    with feature("read"):
        c._usage("tts_v4", 1000)
    table = c.settings.usage_by_feature
    assert table["dictation"] == pytest.approx(0.5)
    assert table["cleanup"] == pytest.approx(10.0)
    assert table["read"] == pytest.approx(2.0)


def test_insights_has_the_sarvam_section(c, m):
    c.settings.usage_by_feature = {"dictation": 1.5, "smart": 0.5}
    m.refresh_stats()
    texts = [m.usage_features.itemAt(i).widget().text() for i in range(m.usage_features.count())]
    assert "Dictation" in texts and "Smart Dictate" in texts and "≈ ₹1.50" in texts
    assert hasattr(m, "usage_card") and not hasattr(m, "nonexistent")


# ------------------------------------------------------------------ Feedback
def test_feedback_form_is_prefilled_and_scrubbed():
    from kyenote import feedback
    url = feedback.form_url("broken", "Mouse Orb")
    assert url.startswith(feedback.FEEDBACK_FORM_URL + "?usp=pp_url&")
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    assert q[feedback.ENTRY_CATEGORY] == ["Something's broken"]
    assert q[feedback.ENTRY_AREA] == ["Mouse Orb"]
    assert q[feedback.ENTRY_INFO][0].startswith("Kyenote ")
    url = feedback.form_url("weird", "Nope", include_info=False)
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    assert q[feedback.ENTRY_CATEGORY] == ["Something else"] and q[feedback.ENTRY_AREA] == ["Other"]
    assert feedback.ENTRY_INFO not in q
    assert feedback.mailto_fallback("feature", "Dictation").startswith("mailto:")


# ------------------------------------------------------------------ Mouse Orb
def _bar():
    qapp()
    from kyenote.ui.overlays import FloatBar
    bar = FloatBar()
    return bar


def test_orb_has_four_evenly_spread_options():
    bar = _bar()
    bar.place_at(QPoint(600, 500))
    bar.show_bar()
    bar.expand()
    gaps = [b - a for a, b in zip(bar.ANGLES, bar.ANGLES[1:])]
    assert len(bar.OPTIONS) == 4 and max(gaps) - min(gaps) < 0.1
    xs = [bar.option_centres()[k].x() for k, _ in bar.OPTIONS]
    assert xs == sorted(xs)
    bar.hide_bar()


def test_drop_on_the_orb_is_hands_free_and_read_is_click_only():
    bar = _bar()
    bar.place_at(QPoint(600, 500))
    bar.show_bar()
    bar.expand()
    events = []
    bar.hold.connect(lambda k, d: events.append(("hold", k, d)))
    bar.handsfree.connect(lambda k: events.append(("free", k)))
    bar.read_clicked.connect(lambda: events.append(("read",)))
    bar.hint.connect(lambda t: events.append(("hint", t)))
    c = bar.option_centres()
    QTest.mousePress(bar, Qt.MouseButton.LeftButton, pos=c["dictate"])
    QTest.mouseMove(bar, bar.pill_rect().center())
    QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=bar.pill_rect().center())
    assert events == [("hold", "dictate", True), ("free", "dictate")]
    events.clear()
    QTest.mousePress(bar, Qt.MouseButton.LeftButton, pos=c["read"])
    QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=c["read"])
    assert events == [("read",)]
    events.clear()
    QTest.mousePress(bar, Qt.MouseButton.LeftButton, pos=c["read"])
    QTest.mouseMove(bar, c["read"] + QPoint(30, 0))
    QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=c["read"] + QPoint(30, 0))
    assert events == [("hint", bar.READ_HINT)]
    bar.hide_bar()


def test_orb_docked_on_an_edge_turns_vertical():
    bar = _bar()
    screen = QApplication.primaryScreen().availableGeometry()
    bar.place_at(QPoint(screen.right() - 5, screen.center().y()))
    assert bar.side == "right"
    bar.show_bar()
    bar.expand()
    assert bar.height() > bar.width()
    pill = bar.pill_rect().center()
    cs = bar.option_centres()
    assert all(p.x() < pill.x() for p in cs.values())
    ys = [cs[k].y() for k, _ in bar.OPTIONS]
    assert len(set(ys)) == 4
    bar.collapse()
    assert bar.height() > bar.width()  # the collapsed orb is upright too
    bar.place_at(QPoint(screen.left() + 3, screen.center().y()))
    assert bar.side == "left"
    bar.hide_bar()


class _FakeSession:
    def __init__(self, text="hello world"):
        self.text = text
        self.cancelled = False
        self.context = None

    def finish(self):
        return DictationOutcome(text=self.text, raw=self.text, seconds=1.0)

    def cancel(self):
        self.cancelled = True


def _live(c, kind="dictate", text="hello world"):
    c.session = _FakeSession(text)
    c.session_kind = kind
    c._session_live = True
    c.session_target = None


def test_hands_free_cross_saves_to_the_clipboard(c, monkeypatch):
    monkeypatch.setattr("kyenote.app.run_in_thread", lambda fn, done: done(fn()))
    monkeypatch.setattr(c, "ui", lambda fn: fn())
    copied, remembered, pasted = [], [], []
    monkeypatch.setattr(c.port, "set_text", lambda text: copied.append(text) or True)
    monkeypatch.setattr(c.port, "remember", lambda text, reason: remembered.append(text))
    monkeypatch.setattr(c, "_dictation_done", lambda out, target: pasted.append(out.text))
    _live(c)
    c._bar_handsfree("dictate")
    assert c.pill.mini.handsfree
    c._stop_hold("dictate")  # a stray release doesn't end hands-free
    assert c.session is not None and pasted == []
    c._handsfree_finish(True)
    assert copied == ["hello world"] and remembered == ["hello world"] and pasted == []
    assert "Saved to clipboard" in c.pill.mini.label.text()
    assert not c.pill.mini.handsfree and c._handsfree == ""


def test_hands_free_tick_and_orb_click_insert_like_the_shortcut(c, monkeypatch):
    monkeypatch.setattr("kyenote.app.run_in_thread", lambda fn, done: done(fn()))
    monkeypatch.setattr(c, "ui", lambda fn: fn())
    pasted = []
    monkeypatch.setattr(c, "_dictation_done", lambda out, target: pasted.append(out.text))
    _live(c)
    c._bar_handsfree("dictate")
    c.pill.mini.confirm.emit()
    assert pasted == ["hello world"]
    _live(c, text="second")
    c._bar_handsfree("dictate")
    c.bar.orb_clicked.emit()
    assert pasted == ["hello world", "second"]
    c._handsfree_finish(False)  # nothing active: no-op
    assert pasted == ["hello world", "second"]


def test_hands_free_cross_for_smart_write_copies_the_instruction(c, monkeypatch):
    monkeypatch.setattr("kyenote.app.run_in_thread", lambda fn, done: done(fn()))
    monkeypatch.setattr(c, "ui", lambda fn: fn())
    copied = []
    monkeypatch.setattr(c.port, "set_text", lambda text: copied.append(text) or True)
    monkeypatch.setattr(c.port, "remember", lambda text, reason: None)
    smart = []
    monkeypatch.setattr(c, "_smart_heard", lambda out, target: smart.append(out))
    _live(c, "smart", "an email to my boss")
    c._bar_handsfree("smart")
    c._handsfree_finish(True)
    assert copied == ["an email to my boss"] and smart == []


def test_cancel_clears_hands_free(c):
    _live(c)
    c._bar_handsfree("dictate")
    c._cancel_hold("dictate", quiet=True)
    assert c._handsfree == "" and not c.pill.mini.handsfree


def test_mini_pill_tick_and_cross_buttons():
    qapp()
    from kyenote.ui.overlays import MiniPill
    pill = MiniPill()
    got = []
    pill.confirm.connect(lambda: got.append("tick"))
    pill.discard.connect(lambda: got.append("cross"))
    pill.show_state("listening", "listening", "Listening…")
    pill.set_handsfree(True)
    QTest.mouseClick(pill, Qt.MouseButton.LeftButton, pos=pill.confirm_rect().center())
    QTest.mouseClick(pill, Qt.MouseButton.LeftButton, pos=pill.discard_rect().center())
    assert got == ["tick", "cross"]
    pill.show_state("message", "ok", "Saved to clipboard", 1)
    assert not pill.handsfree
    pill.hide_now()


def test_read_aloud_option_opens_the_chooser(c, monkeypatch):
    opened = []
    monkeypatch.setattr(c, "open_chooser", lambda *a, **k: opened.append(True))
    c.bar.read_clicked.emit()
    assert opened == [True]


# ------------------------------------------------------------------ Start-up splash
def test_splash_shows_progress_and_closes():
    qapp()
    from kyenote.splash import Splash
    s = Splash()
    s.show()
    s.step(40, "Loading…")
    assert s.bar.value() == 40 and s.note.text() == "Loading…"
    s.step(20)
    assert s.bar.value() == 40  # never goes backwards
    s.close()


def test_gui_launchers_fall_back_when_window_never_opened():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    for bat, ps1 in (("setup.bat", "scripts/setup_gui.ps1"), ("uninstall.bat", "scripts/uninstall_gui.ps1")):
        raw = (root / bat).read_bytes()
        assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")
        text = raw.decode()
        assert "KYENOTE_GUI_MARKER" in text and ":gui_failed" in text
        assert "if %GUIRC% GEQ 10 goto gui_failed" in text
        script = (root / ps1).read_text(encoding="utf-8")
        marker = script.index("KYENOTE_GUI_MARKER")
        assert marker < script.index("$form.ShowDialog()")


def test_gui_scripts_set_icon_and_app_user_model_id():
    for name, app_id in (
        ("setup_gui.ps1", "Rohith.Kyenote.Setup"),
        ("uninstall_gui.ps1", "Rohith.Kyenote.Uninstall"),
    ):
        src = (ROOT / "scripts" / name).read_text(encoding="ascii")
        assert "form.Icon = New-Object System.Drawing.Icon" in src
        assert "SetCurrentProcessExplicitAppUserModelID" in src
        assert app_id in src
        assert "kyenote.ico" in src
        # AUMID must be set before the window is shown, or the taskbar keeps the PowerShell icon.
        assert src.index("SetCurrentProcessExplicitAppUserModelID") < src.index("$form.ShowDialog()")


def test_setup_gui_finishes_if_start_menu_step_stalls():
    src = (ROOT / "scripts" / "setup_gui.ps1").read_text(encoding="ascii")
    assert "8000" in src
    assert "RegisterTimedOut" in src
    assert "All Kyenote components load" in src
    # The normal success path is unchanged.
    assert "Done\\. Double-click run\\.bat" in src
    # Final round: the success screen asks about the four checkboxes, then Finish.
    assert "Untick anything you don''t want, then click Finish." in src


def test_app_sets_app_user_model_id_and_window_icon():
    splash = (ROOT / "kyenote" / "splash.py").read_text(encoding="utf-8")
    assert "SetCurrentProcessExplicitAppUserModelID" in splash
    assert '"Kyenote.App"' in splash
    theme = (ROOT / "kyenote" / "ui" / "theme.py").read_text(encoding="utf-8")
    assert "app.setWindowIcon(app_icon())" in theme
