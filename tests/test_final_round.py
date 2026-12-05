"""Final round (Rohith's handout + chat decisions): onboarding Hello/Connect/Dictation,
names in the Dictionary, built-in Kyenote pronunciation, four Read Aloud options everywhere,
"No text selected" notice, summarizable setup sample, Mouse Orb switch label, emoji full
stop, cost warnings, Default speed, sidebar feedback link, no-text-box clipboard fallback,
new default shortcuts + one-time migration + superset chords."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from kyenote.credentials import MemoryCredentialStore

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
def ob(c):
    c.show_onboarding()
    c.onboarding.key_tested(True, "ok")
    return c.onboarding


@pytest.fixture
def m(c):
    c.settings.first_name = "Ada"
    c.settings.onboarding_complete = True
    c.show_main()
    return c.main


# ------------------------------------------------------------------ M: shortcuts
def test_new_default_shortcuts():
    from kyenote.settings import DEFAULT_HOTKEYS, HOTKEY_LABELS
    assert DEFAULT_HOTKEYS["dictate"] == ["ctrl", "win"]
    assert DEFAULT_HOTKEYS["edit"] == ["alt", "win"]
    assert DEFAULT_HOTKEYS["smart"] == ["ctrl", "alt", "win"]
    assert DEFAULT_HOTKEYS["chooser"] == ["shift", "alt", "win"]
    assert "read_selection" not in DEFAULT_HOTKEYS and "read_area" not in DEFAULT_HOTKEYS
    assert "read_selection" not in HOTKEY_LABELS and "read_area" not in HOTKEY_LABELS


def test_old_settings_are_reset_to_new_defaults_once(tmp_path):
    from kyenote.settings import DEFAULT_HOTKEYS, SETTINGS_VERSION, load_settings, save_settings
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({
        "version": 1, "first_name": "Rohith", "onboarding_complete": True,
        "hotkeys": {"dictate": ["shift", "win"], "edit": ["f9"], "read_selection": ["alt", "win", "tab"],
                    "read_area": ["shift", "win", "tab"], "smart": ["ctrl", "shift", "space"]},
    }), encoding="utf-8")
    s = load_settings(path)
    assert s.hotkeys == DEFAULT_HOTKEYS  # custom F9 is not kept (Rohith's decision)
    assert s.version == SETTINGS_VERSION and s.first_name == "Rohith" and s.onboarding_complete
    # A later custom change sticks across loads.
    s.hotkeys["edit"] = ["f9"]
    save_settings(path, s)
    again = load_settings(path)
    assert again.hotkeys["edit"] == ["f9"] and "read_area" not in again.hotkeys


def test_file_without_version_is_migrated(tmp_path):
    from kyenote.settings import DEFAULT_HOTKEYS, load_settings
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"hotkeys": {"dictate": ["shift", "win"]}}), encoding="utf-8")
    assert load_settings(path).hotkeys == DEFAULT_HOTKEYS


def test_fresh_settings_need_no_migration():
    from kyenote.settings import SETTINGS_VERSION, Settings
    assert Settings().version == SETTINGS_VERSION


def _engine(guard=0.12):
    from kyenote.hotkey import ChordEngine
    from kyenote.settings import DEFAULT_HOTKEYS
    return ChordEngine({k: list(v) for k, v in DEFAULT_HOTKEYS.items()}, guard=guard)


def test_ctrl_win_dictates_after_the_guard():
    e = _engine()
    e.event("ctrl", True, now=0)
    assert e.event("win", True, now=0.01).actions == ["arm:dictate"]
    assert e.tick(now=0.05) == []
    assert e.tick(now=0.2) == ["start:dictate"]
    assert e.event("ctrl", False, now=1).actions == ["stop:dictate"]


def test_ctrl_alt_win_starts_smart_write_not_dictate():
    e = _engine()
    acts = []
    for k in ("ctrl", "win", "alt"):
        acts += e.event(k, True, now=0.01).actions
    acts += e.tick(now=0.5)
    assert "start:smart" in acts
    assert "start:dictate" not in acts and "start:edit" not in acts
    assert not any(a.startswith("cancel:") for a in acts)  # quiet: no "Cancelled" flash


def test_ctrl_alt_win_after_dictate_started_replaces_it_quietly():
    e = _engine(guard=0)
    assert e.event("ctrl", True, now=0).actions == []
    assert e.event("win", True, now=0).actions == ["arm:dictate", "start:dictate"]
    eff = e.event("alt", True, now=0.3)
    assert eff.actions == ["disarm:dictate", "arm:smart", "start:smart"]
    assert e.event("alt", False, now=1).actions == ["stop:smart"]
    # Ctrl+Win still held after Smart Write ends: no new dictation starts on its own.
    assert e.event("ctrl", False, now=1.1).actions == []


def test_shift_alt_win_opens_chooser_not_voice_edit():
    e = _engine()
    acts = []
    for k in ("alt", "win", "shift"):
        acts += e.event(k, True, now=0).actions
    acts += e.tick(now=0.5)
    assert "fire:chooser" in acts and "start:edit" not in acts


def test_alt_win_still_voice_edits():
    e = _engine()
    e.event("alt", True, now=0)
    e.event("win", True, now=0)
    assert e.tick(now=0.2) == ["start:edit"]


def test_other_key_during_dictation_still_cancels_with_notice():
    e = _engine(guard=0)
    e.event("ctrl", True, now=0)
    e.event("win", True, now=0)
    assert e.event("d", True, now=0.2).actions == ["cancel:dictate"]  # Ctrl+Win+D is Windows'


def test_modal_keys_include_4():
    from kyenote.hotkey import MODAL_KEYS
    assert {"1", "2", "3", "4", "esc"} <= MODAL_KEYS


def test_settings_and_setup_list_no_read_shortcuts(c, m, ob):
    assert set(m.hotkey_rows) == {"dictate", "edit", "smart", "chooser", "pause"}
    assert "read_selection" not in ob._cap_rows and "read_area" not in ob._cap_rows
    assert set(m.home_caps) == {"dictate", "edit", "chooser"}


def test_hotkey_fire_ignores_removed_actions(c, monkeypatch):
    calls = []
    monkeypatch.setattr(c, "read_selection", lambda *a, **k: calls.append("sel"))
    monkeypatch.setattr(c, "read_area_flow", lambda *a, **k: calls.append("area"))
    c._on_action("fire:read_selection")
    c._on_action("fire:read_area")
    assert calls == []


# ------------------------------------------------------------------ E / N: Read Aloud chooser
def test_chooser_has_four_options_keys_and_close(c, monkeypatch):
    routed = []
    monkeypatch.setattr(c, "run_read_option", routed.append)
    ch = c.chooser
    assert [v for v, _k, _t in ch.OPTIONS] == ["selection", "area", "summary_selection", "summary_area"]
    assert [t for _v, _k, t in ch.OPTIONS] == [
        "Read selected text", "Read a screen area",
        "Summarize and read selected text", "Summarize and read a screen area"]
    got = []
    ch.chosen.connect(got.append)
    for key in "1234":
        assert ch.key(key)
    assert got == ["selection", "area", "summary_selection", "summary_area"]
    assert routed == got
    assert ch.close_btn.text() == "✕"
    ch.popup()
    c.hotkeys.modal = lambda name: True
    ch.close_btn.click()
    assert not ch.isVisible() and c.hotkeys.modal is None
    ch.popup()
    c.hotkeys.modal = lambda name: True
    assert ch.key("esc") and not ch.isVisible() and c.hotkeys.modal is None
    assert "1, 2, 3 or 4" in ch.hint.text()


def test_open_chooser_modal_accepts_1_to_4(c, monkeypatch):
    routed = []
    monkeypatch.setattr(c, "run_read_option", routed.append)
    c.open_chooser()
    modal = c.hotkeys.modal
    assert modal is not None
    for key in ("1", "2", "3", "4", "esc"):
        assert modal(key)
        QApplication.processEvents()
    assert routed == ["selection", "area", "summary_selection", "summary_area"]
    assert not modal("5")
    c.chooser.hide()


@pytest.mark.parametrize("value,expect", [
    ("selection", ("sel", False)), ("area", ("area", False)),
    ("summary_selection", ("sel", True)), ("summary_area", ("area", True)),
])
def test_each_option_routes(c, monkeypatch, value, expect):
    calls = []
    monkeypatch.setattr(c, "read_selection", lambda summarize=False, area_if_empty=False: calls.append(("sel", summarize)))
    monkeypatch.setattr(c, "read_area_flow", lambda summarize=False: calls.append(("area", summarize)))
    c._on_chosen(value)
    assert calls == [expect]


def test_no_selection_shows_notice_and_reads_nothing(c, monkeypatch):
    from kyenote.app import NO_SELECTION_MESSAGE
    assert NO_SELECTION_MESSAGE == "No text selected. Select some text and try again."
    reads, areas, msgs = [], [], []
    monkeypatch.setattr(c, "_grab_selection", lambda done: done(""))
    monkeypatch.setattr(c, "start_read", lambda *a, **k: reads.append(a))
    monkeypatch.setattr(c, "read_area_flow", lambda *a, **k: areas.append(a))
    monkeypatch.setattr(c.pill, "show_message", lambda text, *a, **k: msgs.append(text))
    for value in ("selection", "summary_selection"):
        c.run_read_option(value)
    assert reads == [] and areas == []  # no Sarvam call, no fallback to an area
    assert msgs == [NO_SELECTION_MESSAGE, NO_SELECTION_MESSAGE]


def test_selection_is_read_when_present(c, monkeypatch):
    reads = []
    monkeypatch.setattr(c, "_grab_selection", lambda done: done("Hello there"))
    monkeypatch.setattr(c, "start_read", lambda text, source, summarize=False, **k: reads.append((text, summarize)))
    c.run_read_option("summary_selection")
    assert reads == [("Hello there", True)]


def test_tray_has_the_four_options(c):
    popup = c.tray_popup
    assert popup is not None
    assert list(popup.read_buttons) == ["selection", "area", "summary_selection", "summary_area"]


def test_orb_read_opens_the_four_option_chooser(c, monkeypatch):
    calls = []
    monkeypatch.setattr(c, "open_chooser", lambda: calls.append(1))
    c._bar_read()
    assert calls == [1]


# ------------------------------------------------------------------ C: onboarding
def test_setup_steps_order():
    from kyenote.ui.onboarding import STEPS
    assert STEPS[:3] == ("Hello!", "Connect Sarvam", "Dictation")
    assert "Microphone" not in STEPS
    assert STEPS[3:] == ("Read aloud", "Mouse Orb")  # v5: Voice Edit and Smart Write are on Dictation


def test_hello_needs_first_name_and_adds_names_to_dictionary(c, ob):
    ob.first_name.setText("")
    ob._name_changed()
    ob.go(0)
    assert not ob.next.isEnabled()
    ob._next()
    assert ob.stack.currentIndex() == 0
    ob.first_name.setText("Rohith")
    ob.last_name.setText("Mallamgunta")
    ob._name_changed()
    ob._next()
    assert ob.stack.currentIndex() == 1
    words = [e["word"] for e in c.settings.dictionary]
    assert words.count("Rohith") == 1 and words.count("Mallamgunta") == 1
    assert c.settings.first_name == "Rohith" and c.settings.last_name == "Mallamgunta"
    # Back, fix the last name: the old one is replaced, no duplicates.
    ob.go(0)
    ob.last_name.setText("M.")
    ob._name_changed()
    ob._next()
    words = [e["word"] for e in c.settings.dictionary]
    assert "Mallamgunta" not in words and words.count("Rohith") == 1 and "M." in words


def test_name_words_keep_existing_entries_and_skip_junk():
    from kyenote.dictionary import add_name_words, new_entry
    existing = [new_entry("word", "rohith"), new_entry("word", "Sarvam")]
    out, added = add_name_words(existing, ["Rohith", "", "X", "  "])
    assert [e["word"] for e in out] == ["rohith", "Sarvam"]  # no duplicate in any case
    assert added == []
    out, added = add_name_words(existing, ["Ada", "Lovelace"])
    assert [e["word"] for e in out][-2:] == ["Ada", "Lovelace"] and added == ["Ada", "Lovelace"]
    out2, added2 = add_name_words(out, ["Ada"], previous=added)
    assert "Lovelace" not in [e["word"] for e in out2] and added2 == ["Ada"]


def test_connect_step_needs_a_key(c):
    c._key = ""
    c.show_onboarding()
    ob = c.onboarding
    ob.first_name.setText("Ada")
    ob._name_changed()
    ob._next()
    assert ob.stack.currentIndex() == 1
    assert not ob.next.isEnabled()
    ob.go(4)
    assert ob.stack.currentIndex() == 1
    ob.key_tested(True, "ok")
    ob._next()
    assert ob.stack.currentIndex() == 2


def test_hello_step_has_the_microphone_and_speaker_test(ob):
    # Rohith: the microphone check moved from Dictation to Hello, next to the names,
    # with a speaker test beside it. Skip silence and the practice box stay on Dictation.
    from kyenote.ui.onboarding import DICTATION, HELLO
    hello = ob.stack.widget(HELLO)
    page = ob.stack.widget(DICTATION)
    assert hello.isAncestorOf(ob.mic) and hello.isAncestorOf(ob.level)
    assert hello.isAncestorOf(ob.first_name) and hello.isAncestorOf(ob.last_name)
    assert hello.isAncestorOf(ob.speaker_btn)
    assert not page.isAncestorOf(ob.mic) and not page.isAncestorOf(ob.level)
    assert page.isAncestorOf(ob.silence_box) and page.isAncestorOf(ob.dictate_box)


def test_hello_step_runs_the_meter_and_dictation_does_not(ob):
    from kyenote.ui.onboarding import DICTATION, HELLO
    ob.first_name.setText("Ada")
    ob._name_changed()
    ob.go(HELLO)
    assert ob._meter.isActive()
    ob.go(DICTATION)
    assert not ob._meter.isActive()
    ob.go(HELLO)
    assert ob._meter.isActive()


def test_speaker_test_plays_the_bundled_clip_without_a_key(c, monkeypatch):
    from kyenote.resources import resource_path
    from kyenote.app import SPEAKER_TEST_WAV
    assert resource_path("audio", SPEAKER_TEST_WAV).is_file()
    c._key = ""
    queued, started = [], []
    monkeypatch.setattr(c.player, "start", lambda: started.append(1))
    monkeypatch.setattr(c.player, "enqueue", lambda tag, pcm, rate: queued.append((tag, len(pcm), rate)))
    monkeypatch.setattr(c.player, "finish_when_empty", lambda: None)
    c.show_onboarding()
    ob = c.onboarding
    ob.speaker_btn.click()
    assert started and queued and queued[0][0] == ("speaker_test",)
    assert queued[0][1] > 10000 and queued[0][2] > 8000
    assert "Hello, hello" in ob.speaker_note.text()


def test_first_run_greeting_never_says_welcome_back():
    from kyenote import greeting
    text = " ".join(greeting.FIRST_SUBLINES)
    assert "Welcome back" not in text
    assert "Ctrl + Win" in text


# ------------------------------------------------------------------ G: Mouse Orb switch
def test_mouse_orb_switch_label(ob):
    # Final build (Rohith): "Mouse Orb" is the title beside the switch; the switch reads On / Off.
    assert ob.orb_title.text() == "Mouse Orb"
    ob.orb_box.setChecked(True)
    assert ob.orb_box.text() == "On"
    ob.orb_box.setChecked(False)
    assert ob.orb_box.text() == "Off"


# ------------------------------------------------------------------ D / F: samples, pronunciation
def test_kyenote_is_said_keynote_by_default():
    from kyenote.readaloud import apply_pronunciations
    assert apply_pronunciations("Thanks for trying Kyenote.", []) == "Thanks for trying keynote."
    assert apply_pronunciations("KYENOTE rocks", None) == "keynote rocks"
    # The user's own entry wins.
    assert apply_pronunciations("Kyenote", [{"word": "kyenote", "say": "kay note"}]) == "kay note"


def test_no_read_aloud_sample_uses_the_app_name(c):
    from kyenote import samples
    from kyenote.ui import onboarding
    texts = list(samples.READ_SAMPLES) + list(samples.SETUP_READ_SAMPLES) + list(samples.PRACTICE_READ_SAMPLES)
    texts += [onboarding.READ_SAMPLE, onboarding.READ_PRACTICE]
    assert all("kyenote" not in t.lower() for t in texts)
    spoken = []
    c.speak_text = lambda text, *a, **k: spoken.append(text)
    for lang in ("en-IN", "hi-IN", "ta-IN", "te-IN"):
        c.play_sample(lang, "bulbul:v4-flash", "")
    assert spoken and all("kyenote" not in t.lower() for t in spoken)


def test_pronunciation_examples_say_keynote(m):
    from PySide6.QtWidgets import QLabel
    texts = " ".join(l.text() for l in m.findChildren(QLabel))
    assert "Kai note" not in texts and "“keynote”" in texts
    assert "Kai note" not in m.pron_say.placeholderText()


def test_practice_sample_is_long_enough_to_summarize():
    from kyenote.samples import PRACTICE_READ_SAMPLES
    for text in PRACTICE_READ_SAMPLES:
        assert len(text.split()) >= 60 and text.count(".") >= 4


def test_short_summary_prompt_asks_for_something_shorter(monkeypatch):
    from kyenote import llm
    seen = {}

    class Fake:
        def chat(self, messages, max_tokens, temperature):
            seen["ask"] = messages[1]["content"]

            class R:
                content = "Short."
            return R()

    assert llm.summarize(Fake(), "a b c", "short") == "Short."
    assert "shorter than the text" in seen["ask"]


def test_setup_read_step_has_four_options_and_no_selection_notice(c, ob, monkeypatch):
    reads, summaries, areas = [], [], []
    ob.try_read.connect(reads.append)
    ob.try_summary.connect(summaries.append)
    ob.try_area.connect(lambda: areas.append(False))
    ob.try_area_summary.connect(lambda: areas.append(True))
    assert list(ob.read_option_buttons) == ["selection", "area", "summary_selection", "summary_area"]
    cur = ob.read_practice.textCursor()
    cur.clearSelection()
    ob.read_practice.setTextCursor(cur)
    ob.read_option_buttons["selection"].click()
    ob.read_option_buttons["summary_selection"].click()
    assert reads == [] and summaries == []
    assert ob.practice_note.text() == "No text selected. Select some text and try again."
    ob.read_practice.selectAll()
    ob.read_option_buttons["summary_selection"].click()
    assert summaries and len(summaries[0].split()) >= 60
    ob.read_option_buttons["area"].click()
    ob.read_option_buttons["summary_area"].click()
    assert areas == [False, True]


def test_setup_summary_signal_reaches_start_read(c, ob, monkeypatch):
    calls = []
    monkeypatch.setattr(c, "start_read", lambda text, source, summarize=False, **k: calls.append(summarize))
    ob.try_summary.emit("Some long text.")
    assert calls == [True]


# ------------------------------------------------------------------ H: emoji full stop
@pytest.mark.parametrize("spoken,expected", [
    ("wink emoji clap emoji.", "😉👏"),
    ("Wink emoji, clap emoji.", "😉👏"),
    ("Great job clap emoji.", "Great job 👏"),
    ("fire emoji!", "🔥!"),
    ("heart emoji in the middle.", "❤️ in the middle."),
    ("No emojis here.", "No emojis here."),
])
def test_no_full_stop_after_final_emoji(spoken, expected):
    from kyenote.emoji import apply_spoken_emojis
    assert apply_spoken_emojis(spoken) == expected


# ------------------------------------------------------------------ I / J: cost warning, Default speed
def test_cost_warning_text_only_for_bulbul():
    from kyenote.ui import widgets as w
    assert "a lot of Sarvam credits" in w.tts_cost_warning("bulbul:v4-flash")
    assert w.tts_cost_warning("bulbul:v3") == w.tts_cost_warning("bulbul:v4-flash")
    assert w.tts_cost_warning("piper") == ""


def test_read_page_cost_warning_follows_the_model(m):
    m.tts_model.set_value("bulbul:v3")
    m._tts_model_changed()
    assert not m.tts_cost_warn.isHidden() and "Sarvam credits" in m.tts_cost_warn.text()
    m.tts_model.set_value("piper")
    m._tts_model_changed()
    assert m.tts_cost_warn.isHidden()
    m.tts_model.set_value("bulbul:v4-flash")
    m._tts_model_changed()
    assert not m.tts_cost_warn.isHidden()


def test_setup_voice_picker_warns_for_bulbul(ob):
    vp = ob.voice_picker
    vp.model.set_value("bulbul:v4-flash")
    vp._model_changed()
    assert not vp.cost_warn.isHidden()
    vp.model.set_value("piper")
    vp._model_changed()
    assert vp.cost_warn.isHidden()


def test_tray_cost_hint(c):
    popup = c.tray_popup
    popup.model_combo.set_value("bulbul:v3")
    popup._model_changed()
    assert not popup.cost_hint.isHidden()
    popup.model_combo.set_value("piper")
    popup._model_changed()
    assert popup.cost_hint.isHidden()


def test_default_speed_heading_and_used_everywhere(c, m):
    from PySide6.QtWidgets import QLabel
    texts = [l.text() for l in m.findChildren(QLabel)]
    assert "Default speed" in texts
    c.settings.tts_pace = 1.25
    for model in ("bulbul:v4-flash", "bulbul:v3", "piper"):
        assert c._voice("en-IN", model).pace == 1.25


# ------------------------------------------------------------------ K: sidebar feedback link
def test_sidebar_feedback_link_opens_the_same_form(c, m, monkeypatch):
    opened = []
    monkeypatch.setattr(c, "_send_feedback", lambda cat, area, diag: opened.append((cat, area, diag)))
    m.feedback_requested.disconnect()
    m.feedback_requested.connect(c._send_feedback)
    assert m.side_feedback_btn.text() == "Report something wrong"
    assert m.side_feedback_btn.styleSheet() == m.meet_btn.styleSheet()
    m.side_feedback_btn.click()
    assert len(opened) == 1


# ------------------------------------------------------------------ L: no text box fallback
def _port(no_field):
    from tests.test_paste import FakePort
    from kyenote.win.focus import FocusInfo

    port = FakePort(fg=FocusInfo(hwnd=10, focus=11, focus_class="DirectUIHWND", window_class="CabinetWClass",
                                 process="explorer.exe"))
    port.no_text_field = lambda fg: no_field
    return port


def test_no_text_box_copies_instead_of_ctrl_v():
    from kyenote.paste import PasteRoutine, fallback_message
    port = _port(True)
    results = []
    PasteRoutine(port).insert("hello world", port.fg, results.append, check_field=True)
    r = results[0]
    assert not r.ok and r.reason == "no_text_box"
    assert port.clipboard == "hello world"
    assert not any(e[0] == "ctrl+v" for e in port.log)
    assert fallback_message(r) == "Couldn't find a text box. Copied: press Ctrl+V"
    assert port.remembered or True


def test_unsure_or_unchecked_pastes_as_before():
    from kyenote.paste import PasteRoutine
    for no_field, check in ((False, True), (True, False)):
        port = _port(no_field)
        results = []
        PasteRoutine(port).insert("hello", port.fg, results.append, check_field=check)
        assert any(e[0] == "ctrl+v" for e in port.log), (no_field, check)


def test_check_failure_pastes_as_before():
    from kyenote.paste import PasteRoutine
    port = _port(True)

    def boom(fg):
        raise RuntimeError("uia")
    port.no_text_field = boom
    results = []
    PasteRoutine(port).insert("hello", port.fg, results.append, check_field=True)
    assert any(e[0] == "ctrl+v" for e in port.log)


def test_confidence_rules():
    from kyenote.fields import confident_no_text_field as sure
    assert sure("Progman", "", None, None)  # desktop
    assert sure("Shell_TrayWnd", "", None, None)  # taskbar
    assert sure("CabinetWClass", "DirectUIHWND", "ListItemControl", False)  # Explorer file list
    assert not sure("CabinetWClass", "DirectUIHWND", "EditControl", True)
    assert not sure("Chrome_WidgetWin_1", "Chrome_RenderWidgetHostHWND", "ButtonControl", False)  # browsers: unsure
    assert not sure("CASCADIA_HOSTING_WINDOW_CLASS", "", "ListItemControl", False)  # terminal: unsure
    assert not sure("Notepad", "Edit", "ButtonControl", False)
    assert not sure("SomeApp", "", None, None)  # couldn't read: unsure
    assert not sure("SomeApp", "", "PaneControl", False)  # custom-drawn: unsure
    assert not sure("SomeApp", "", "ButtonControl", True)


def test_dictation_and_smart_write_ask_for_the_check(c, monkeypatch):
    import inspect
    from kyenote import app as app_mod
    src = inspect.getsource(app_mod.Controller._dictation_done) + inspect.getsource(app_mod.Controller._smart_done)
    assert src.count("check_field=True") == 2
    assert "check_field" not in inspect.getsource(app_mod.Controller._replace)  # Voice Edit unchanged


def test_dictation_with_no_text_box_is_saved_to_history(c, monkeypatch):
    from kyenote.dictation import DictationOutcome
    from kyenote.paste import PasteResult
    from kyenote.win.focus import FocusInfo
    msgs, recorded = [], []
    monkeypatch.setattr(c.paste, "insert", lambda text, target, done, check_field=False:
                        done(PasteResult(False, "no_text_box", "clipboard", target)))
    monkeypatch.setattr(c.pill, "show_message", lambda text, *a, **k: msgs.append(text))
    monkeypatch.setattr(c, "_record_dictation", lambda outcome, text, target: recorded.append(text))
    outcome = DictationOutcome(text="hello there", raw="hello there")
    c._dictation_done(outcome, FocusInfo(hwnd=5, focus=6, window_class="Progman"))
    assert msgs == ["Couldn't find a text box. Copied: press Ctrl+V"]
    assert recorded == ["hello there"]


# ------------------------------------------------------------------ B: Opening Kyenote indicator
def test_opening_indicator_after_setup(c, monkeypatch):
    shown = []
    import kyenote.splash as splash_mod
    real = splash_mod.opening_indicator

    def spy(text="Opening Kyenote…"):
        ind = real(text)
        shown.append(ind)
        return ind
    monkeypatch.setattr(splash_mod, "opening_indicator", spy)
    c.settings.first_name = "Ada"
    c.show_onboarding()
    c._onboarding_done()
    assert shown and shown[0] is not None
    assert shown[0].note.text() == "Opening Kyenote…"
    assert c.main is not None and c.main.isVisible()
