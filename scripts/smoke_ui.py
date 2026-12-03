"""Walks every screen offscreen and saves screenshots. Catches crashes in the UI code.

    QT_QPA_PLATFORM=offscreen python scripts/smoke_ui.py [--live] [--out DIR]

--live also runs Test key, a sample voice and a summarise-and-read through the real
Sarvam API, using SARVAM_API_KEY from the environment (never printed).
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["KYENOTE_DATA_DIR"] = tempfile.mkdtemp(prefix="kyenote-smoke-")


PAGES = (
    "home", "dictation", "edit", "read", "history", "dictionary",
    "transformers", "clipboard", "insights", "settings",
)

ONBOARDING_NAMES = (
    "connect", "microphone", "dictation", "voice-edit", "smart-write", "read-aloud", "mouse-orb", "done",
)


def _safe(name: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in name.lower()).strip("-")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--out", default=str(ROOT / "smoke-shots"))
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication

    from kyenote.app import Controller, configure_logging
    from kyenote.credentials import MemoryCredentialStore
    from kyenote.ui.dialogs import AppDialog, confirm, confirm_delete
    from kyenote.ui.theme import apply_theme

    configure_logging()
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    from PySide6.QtGui import QFontDatabase
    for font_path in Path("/home/box/.local/share/fonts").glob("NotoSans*.ttf"):
        QFontDatabase.addApplicationFont(str(font_path))
    apply_theme(app)
    failures: list[str] = []

    def pump(seconds: float = 0.15) -> None:
        loop = QEventLoop()
        QTimer.singleShot(int(seconds * 1000), loop.quit)
        loop.exec()

    def wait_for(predicate, timeout: float = 20.0) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            pump(0.1)
            if predicate():
                return True
        return False

    def shot(widget, name: str) -> None:
        pump()
        path = out / f"{name}.png"
        widget.grab().save(str(path))
        print(f"  screenshot {name}.png")

    creds = MemoryCredentialStore()
    c = Controller(app, credentials=creds)
    ob = c.onboarding
    assert ob is not None, "onboarding should open on first run"
    print("onboarding: Connect Sarvam")
    shot(ob, "01-connect")
    if ob.next.isEnabled():
        failures.append("Next must be disabled before the key passes")
    ob.go(2)
    if ob.stack.currentIndex() != 0:
        failures.append("steps after Connect must stay locked without a key")

    if args.live:
        ob.key_field.edit.setText("sk_bad_key_for_test")
        ob._test()
        wait_for(lambda: ob.test_btn.isEnabled(), 20)
        print("  bad key ->", ob.key_result.text())
        if ob.key_ok:
            failures.append("bad key was accepted")
        key = os.environ.get("SARVAM_API_KEY", "")
        ob.key_field.edit.setText(key)
        ob._test()
        wait_for(lambda: ob.test_btn.isEnabled(), 20)
        print("  real key ->", ob.key_result.text())
        if not ob.key_ok:
            failures.append("real key failed Test key")
    else:
        ob.key_tested(True, "✓ Key works (offline smoke test).")
        c._key = "sk_offline_smoke"
    shot(ob, "02-connect-ok")

    # First name is required on the microphone step; Skip/Next stay blocked until it is filled.
    ob.go(1)
    if ob.next.isEnabled() or ob.skip.isEnabled():
        failures.append("Next/Skip must stay off until the first name is filled")
    ob.first_name.setText("Rohith")
    ob.last_name.setText("")
    pump(0.1)
    if not ob.next.isEnabled():
        failures.append("Next should enable once the first name is filled")

    # Onboarding steps at default and a small (non-maximized) size, in both themes.
    for theme in ("light", "dark"):
        apply_theme(app, theme)
        c.settings.theme = theme
        if hasattr(ob, "apply_theme_now"):
            try:
                ob.apply_theme_now(theme)
            except Exception:
                pass
        for size_name, (ww, hh) in (("default", (940, 640)), ("small", (720, 520))):
            ob.setMinimumSize(720, 520)
            ob.resize(ww, hh)
            for i, name in enumerate(ONBOARDING_NAMES):
                ob.go(i)
                print(f"onboarding {theme} {size_name}: {name}")
                shot(ob, f"setup-{theme}-{size_name}-{i:02d}-{name}")
                # Steps with overflow: also shoot the scrolled view (examples, Try it, STT ticks).
                if name in ("microphone", "dictation", "voice-edit", "smart-write", "read-aloud", "done"):
                    from PySide6.QtWidgets import QScrollArea
                    page = ob.stack.currentWidget()
                    for area in (page.findChildren(QScrollArea) if page is not None else []):
                        if area.objectName() == "setupScroll":
                            bar = area.verticalScrollBar()
                            bar.setValue(bar.maximum())
                    shot(ob, f"setup-{theme}-{size_name}-{i:02d}-{name}-scrolled")

    # Setup read-aloud step with Piper picked (download + try buttons).
    for theme in ("light", "dark"):
        apply_theme(app, theme)
        if hasattr(ob, "apply_theme_now"):
            try:
                ob.apply_theme_now(theme)
            except Exception:
                pass
        ob.resize(940, 640)
        ob.go(ONBOARDING_NAMES.index("read-aloud"))
        ob.voice_picker.model.set_value("piper")
        pump(0.1)
        from PySide6.QtWidgets import QScrollArea
        page = ob.stack.currentWidget()
        for area in page.findChildren(QScrollArea):
            if area.objectName() == "setupScroll":
                area.ensureWidgetVisible(ob.piper_try, 8, 60)
        shot(ob, f"setup-{theme}-read-aloud-piper")
        for area in page.findChildren(QScrollArea):
            if area.objectName() == "setupScroll":
                area.ensureWidgetVisible(ob.read_practice, 8, 120)
        shot(ob, f"setup-{theme}-read-aloud-practice")
        ob.voice_picker.model.set_value("bulbul:v4-flash")
        ob.go(1)
        shot(ob, f"setup-{theme}-microphone-silence-wrap")
    c.settings.tts_model = "bulbul:v4-flash"

    # Voice-edit practice with a fake instruction (no audio needed): exercise the edit pipeline end to end.
    apply_theme(app, "light")
    ob.go(3)
    ob.show()
    ob.activateWindow()
    ob._select_sample()
    if args.live:
        from kyenote.app import EditContext
        from kyenote.dictation import DictationOutcome
        from kyenote.fields import OwnField

        pump(0.3)
        field = OwnField(ob.edit_box)
        ctx = EditContext(session=None, field=field, fg=None, selection=field.selection(), selection_ready=True)
        orig_current = c._current_field
        c._current_field = lambda f: f
        c._edit_heard(ctx, DictationOutcome(text="make it more formal", seconds=1.5))
        wait_for(lambda: c.pill.state == "edited" or c.pill.state == "message", 30)
        print("  voice edit ->", c.pill.state, "|", ob.edit_box.toPlainText()[:120])
        if c.pill.state != "edited":
            failures.append(f"voice edit practice did not apply: {c.pill.text.text()}")
        shot(c.pill, "08-pill-edited")
        record = c.edit_history.last()
        if record is not None:
            c._replace(field, record.after, record.before, "last_paste", lambda ok: None)
            print("  undo ->", ob.edit_box.toPlainText()[:80])
            if ob.edit_box.toPlainText() != record.before:
                failures.append("undo did not restore the original text")
        c._current_field = orig_current
    ob._next()
    ob.go(len(ONBOARDING_NAMES) - 1)
    ob._next()  # Finish
    pump(0.3)
    if not c.settings.onboarding_complete:
        failures.append("Finish did not complete onboarding")
    if not (c.settings.first_name or "").strip():
        failures.append("First name was not saved at the end of setup")

    c.settings.theme = "light"
    # Copy proven E2E models so Settings / Read Aloud show Downloaded.
    e2e_src = Path("/workspace/kyenote-e2e-models")
    data_dir = Path(os.environ["KYENOTE_DATA_DIR"])
    if e2e_src.exists():
        import shutil
        for item in e2e_src.iterdir():
            dest = data_dir / item.name
            if item.is_dir():
                if dest.exists():
                    shutil.rmtree(dest)
                shutil.copytree(item, dest)
            else:
                shutil.copy2(item, dest)
        print("  installed e2e models into smoke data dir")
    else:
        print("  no e2e models to copy")
    c.show_main()
    m = c.main
    assert m is not None
    if hasattr(m, "_refresh_model_rows"):
        m._refresh_model_rows()

    # First-run greeting, before any seed data or welcome_seen flip.
    from kyenote.greeting import greeting_text
    c.settings.first_name = "Rohith"
    c.settings.welcome_seen = False
    m.resize(1180, 760)
    m.show_section("home")
    title, meta, sub = greeting_text("Rohith", first_run=True)
    m.greeting.setText(title)
    if hasattr(m, "hero_meta"):
        m.hero_meta.setText(meta)
    m.subline.setText(sub)
    shot(m, "light-default-home-first-run")
    c.settings.welcome_seen = True

    # Seed realistic data so pages and charts aren't empty.
    m.dict_word.setText("Kyenote")
    m.dict_sounds.setText("key note, kai note")
    m._add_word()
    c.settings.dictionary = list(c.settings.dictionary or []) + [{
        "kind": "spelling", "word": "Kyenote", "misspelling": "Keynote",
        "correction": "Kyenote", "sounds_like": ["Keynote"],
    }]
    m._rebuild_dictionary()
    c.settings.snippets = list(c.settings.snippets or []) + [
        {"trigger": "my email", "expansion": "user@xyzmail.com", "created": 1.0},
        {"trigger": "my address", "expansion": "12 Example Street\nBengaluru 560001", "created": 2.0},
    ]
    c.settings.magic_words = list(c.settings.magic_words or []) + [
        {"kind": "magic", "keyword": "formal", "instruction": "Rewrite the sentence before this in a formal tone.",
         "feasible": True, "created": 3.0},
    ]
    m._rebuild_snippets()
    m._rebuild_magic()
    c.settings.style_rule_list = list(c.settings.style_rule_list or []) + [
        "Prefer short sentences.",
        "Don't expand contractions.",
        "Write amounts with ₹.",
        "Use the company name Kyenote, not Keynote.",
    ]
    m._refresh_rules()
    today = date.today()
    seconds = {}
    # A mix of zero, short and longer days so the activity chart and heatmap have shape.
    minutes = [0, 12, 0, 45, 8, 0, 25, 5, 0, 90, 14, 0, 22, 3,
               40, 0, 18, 6, 0, 55, 10, 0, 0, 33, 7, 16, 0, 28, 4, 70]
    for i, mins in enumerate(reversed(minutes)):
        seconds[(today - timedelta(days=i)).isoformat()] = mins * 60
    c.settings.day_seconds = seconds
    edit_minutes = [0, 3, 0, 6, 2, 0, 4, 1, 0, 9, 2, 0, 5, 0, 7, 0, 3, 1, 0, 8, 2, 0, 0, 4, 1, 3, 0, 5, 1, 6]
    read_minutes = [4, 0, 6, 10, 0, 2, 0, 8, 3, 0, 12, 5, 0, 0, 9, 4, 0, 2, 7, 0, 0, 6, 3, 0, 11, 0, 5, 2, 0, 8]
    c.settings.day_edit_seconds = {(today - timedelta(days=i)).isoformat(): mins * 60
                                   for i, mins in enumerate(reversed(edit_minutes))}
    c.settings.day_read_seconds = {(today - timedelta(days=i)).isoformat(): mins * 60
                                   for i, mins in enumerate(reversed(read_minutes))}
    c.settings.pronunciations = [{"word": "Kyenote", "say": "Kai note"}, {"word": "Rohith", "say": "Ro hith"}]
    c.settings.stats_days = list(seconds.keys())
    c.settings.stats_words = 4280
    c.settings.stats_dictation_seconds = 2100
    c.settings.app_usage = {
        "pythonw.exe": 40,
        "chrome.exe": 25,
        "notepad.exe": 20,
        "excel.exe": 10,
        "code.exe": 3,
        "oddapp.exe": 1,
        "helper.exe": 1,
    }
    c.settings.usage_audio_seconds = 2100
    c.settings.usage_tts_chars_v4 = 2400
    c.settings.words_corrected = 18
    c.settings.dictionary_fixes = 6
    if not c.settings.dictionary or not c.settings.snippets:
        failures.append("dictionary/snippet add failed")
    c._remember_clip("This text could not be pasted.", "focus_changed")
    c._remember_clip("A second clipboard item, kept for 24 hours.", "focus_changed")
    c._remember_clip("A third item so Home can show exactly three.", "focus_changed")
    c._remember_clip("A fourth item, only on the Clipboard page.", "focus_changed")
    c.history.add("dictation", "Let's meet tomorrow at 4 pm.", app="notepad.exe", language="en-IN")
    c.history.add("summary", "The report is due Monday.", source="selection")
    c.history.add("dictation_edit", "Please send the report by Monday. Thank you.",
                  before_text="hey can u send me the report by tmrw, its kinda urgent. thanks")
    c.history.add("dictation", "A fourth history entry should stay off the Home preview.", app="chrome.exe")
    read_entry = c.history.add("read", "Kyenote reads text aloud. It highlights each sentence as it goes.",
                               source="selection", language="en-IN")
    summ = c.history.add("read", "Quarterly numbers grew 12 percent.", source="selection", language="en-IN")
    summ.extra.update({"showing_summary": True, "original": "A long report…", "display_text": "A long report…"})
    smart_e = c.history.add("smart", "Hi team, the review moves to Friday at 3 pm. Thanks, Rohith",
                            app="outlook.exe", language="en-IN")
    smart_e.extra["instruction"] = "write a short note that the review moves to Friday 3 pm"
    m.set_history(c.history.entries)
    m.set_clips(c.clips)
    m.refresh_stats()

    # Live theme switch — the window must not be recreated.
    default_size = (1180, 760)
    small_size = (1000, 660)

    def set_size(size_name: str) -> None:
        ww, hh = default_size if size_name == "default" else small_size
        m.setMinimumSize(*small_size)
        m.resize(ww, hh)

    def scroll_to(target) -> None:
        from PySide6.QtWidgets import QScrollArea
        if target is None:
            return
        for area in m.findChildren(QScrollArea):
            host = area.widget()
            if host is not None and (target is host or host.isAncestorOf(target)):
                area.ensureWidgetVisible(target, 8, 24)
                bar = area.verticalScrollBar()
                # Keep a little context above the target.
                bar.setValue(max(0, bar.value() - 40))
                pump(0.05)
                return

    def check_stale_theme(theme: str) -> None:
        from PySide6.QtWidgets import QWidget
        light_tokens = ("#eef0f8", "#12142b", "#f6f7fc", "#e3e5f0")
        dark_tokens = ("#0b0d1c", "#1a1f3a", "#22284a", "#f4f5fc", "#3a4270")
        forbidden = dark_tokens if theme == "light" else light_tokens
        hits = []
        for widget in m.findChildren(QWidget):
            if not widget.isVisible():
                continue
            # Hidden leftover dialogs from the previous theme are not user-facing.
            win = widget.window()
            if win is not None and win is not m:
                continue
            sheet = (widget.styleSheet() or "").lower()
            if not sheet:
                continue
            for token in forbidden:
                if token in sheet:
                    hits.append(f"{widget.metaObject().className()}#{widget.objectName()} has {token}")
                    break
        if hits:
            preview = "; ".join(hits[:6])
            failures.append(f"stale colours after {theme} theme: {preview}")
            print("  stale colours:", preview)

    def shot_pages(theme: str, size_name: str) -> None:
        for key in PAGES:
            m.show_section(key)
            print("main window:", theme, size_name, key)
            shot(m, f"{theme}-{size_name}-{key}")

    def shot_dialogs(theme: str) -> None:
        set_size("default")
        real_exec = AppDialog.exec

        def auto_exec(self, *a, **k):
            self.show()
            self.raise_()
            pump(0.25)
            shot(self, f"{theme}-dialog-{_safe(self.windowTitle())}")
            self.hide()
            self.close()
            self.deleteLater()
            return 0  # rejected, so nothing is deleted or saved

        AppDialog.exec = auto_exec  # type: ignore[method-assign]
        try:
            m.show_section("dictionary")
            m._add_word_dialog()
            m._add_spelling_dialog()
            m.show_section("dictation")
            m._emoji_guide()
            m._view_all_rules()
            m.show_section("insights")
            m._cleanup_dialog()
            if c.history.entries:
                m._show_full_text(c.history.entries[0])
            # v4 dialogs: Change shortcut (with keys captured), snippet, one-off voice, pronunciation edit.
            from kyenote.ui.shortcut_dialog import ShortcutDialog

            real_sd_exec = ShortcutDialog.exec

            def sd_exec(self, *a, **k):
                self.show()
                pump(0.2)
                shot(self, f"{theme}-dialog-change-shortcut-empty")
                self._on_progress(["ctrl", "alt"])
                pump(0.1)
                shot(self, f"{theme}-dialog-change-shortcut-live")
                self._on_done(["ctrl", "alt", "k"])
                pump(0.1)
                shot(self, f"{theme}-dialog-change-shortcut-ok")
                self._on_done(["shift", "win"])
                pump(0.1)
                shot(self, f"{theme}-dialog-change-shortcut-clash")
                self.hide()
                return 0

            ShortcutDialog.exec = sd_exec  # type: ignore[method-assign]
            try:
                c.capture_hotkey("edit", m)
            finally:
                ShortcutDialog.exec = real_sd_exec  # type: ignore[method-assign]
            m.show_section("transformers")
            m._snippet_dialog("Add new snippet")
            m.show_section("history")
            m._pick_voice_once(read_entry)
            m.show_section("read")
            m._edit_pronunciation("Kyenote")
            confirm_delete(m, "Delete dictionary entry", "Delete “Kyenote” from the dictionary?")
            confirm(m, "Clear history", "Clear all history? This cannot be undone.",
                    confirm_label="Clear history", danger=True)
            m._confirm_uninstall()
        finally:
            AppDialog.exec = real_exec  # type: ignore[method-assign]

    for theme in ("light", "dark"):
        print("theme:", theme)
        window_id = id(m)
        c.settings.theme = theme
        apply_theme(app, theme)
        m.apply_theme_now(theme)
        pump(0.2)
        if id(m) != window_id:
            failures.append("Theme switch recreated the main window")
        for size_name in ("default", "small"):
            set_size(size_name)
            shot_pages(theme, size_name)
        # Extra populated / paused shots at default size
        set_size("default")
        m.show_section("clipboard")
        shot(m, f"{theme}-default-clipboard-with-item")
        m.show_section("history")
        shot(m, f"{theme}-default-history-with-items")
        m.show_section("home")
        shot(m, f"{theme}-default-home-with-items")
        # Dictation: style rules + test field (scroll if needed)
        m.show_section("dictation")
        from PySide6.QtWidgets import QScrollArea
        for area in m.findChildren(QScrollArea):
            if area.widget() is not None and getattr(m, "dictate_test", None) is not None and area.widget().isAncestorOf(m.dictate_test):
                area.verticalScrollBar().setValue(area.verticalScrollBar().maximum())
        pump(0.05)
        shot(m, f"{theme}-default-dictation-test-field")
        # Voice Edit test field
        m.show_section("edit")
        scroll_to(getattr(m, "edit_test", None))
        shot(m, f"{theme}-default-edit-test-field")
        # Settings / Read Aloud after real downloads
        m.show_section("settings")
        target = getattr(m, "stt_tiny_row", None) or getattr(m, "settings_tts_male", None)
        if target is not None:
            from PySide6.QtCore import QPoint
            from PySide6.QtWidgets import QScrollArea
            for area in m.findChildren(QScrollArea):
                host = area.widget()
                if host is not None and host.isAncestorOf(target):
                    # Put the offline section near the top so Tiny, Base and both voices are visible.
                    pos = target.mapTo(host, QPoint(0, -48))
                    area.verticalScrollBar().setValue(max(0, pos.y()))
                    pump(0.05)
                    break
        shot(m, f"{theme}-default-settings-offline")
        m.show_section("read")
        scroll_to(getattr(m, "tts_male_row", None))
        shot(m, f"{theme}-default-read-offline")
        # v4 extras: pronunciations, dictionary test, uninstall at the bottom of Settings, Transformers.
        m.show_section("read")
        scroll_to(getattr(m, "pron_word", None))
        shot(m, f"{theme}-default-read-pronunciations")
        m.tts_model.set_value("piper")
        pump(0.05)
        scroll_to(m.tts_model)
        shot(m, f"{theme}-default-read-piper")
        m.tts_model.set_value("bulbul:v4-flash")
        m.show_section("dictionary")
        m.dict_test.setText("I met keynote at the office")
        m._test_dictionary()
        scroll_to(m.dict_test)
        shot(m, f"{theme}-default-dictionary-test")
        m.show_section("settings")
        for area in m.findChildren(QScrollArea):
            host = area.widget()
            if host is not None and m.stack.currentWidget().isAncestorOf(area):
                area.verticalScrollBar().setValue(area.verticalScrollBar().maximum())
        pump(0.05)
        shot(m, f"{theme}-default-settings-uninstall")
        m.show_section("history")
        shot(m, f"{theme}-default-history-v4-tags")
        m.show_section("insights")
        scroll_to(m.act_dict["card"])
        shot(m, f"{theme}-default-insights-activity")
        scroll_to(m.day_dict["card"])
        shot(m, f"{theme}-default-insights-daily")
        for info in (m.act_dict, m.act_read, m.day_dict, m.day_read):
            info["range"].set_value("30")
        scroll_to(m.act_dict["card"])
        shot(m, f"{theme}-default-insights-activity-30d")
        scroll_to(m.day_dict["card"])
        shot(m, f"{theme}-default-insights-daily-30d")
        for info in (m.act_dict, m.act_read, m.day_dict, m.day_read):
            info["range"].set_value("7")
        # Playback bar with a highlighted sentence
        c.playbar.open("Reading", c._bar_html("Kyenote reads text aloud. It highlights each sentence as it goes. "
                                              "Use the buttons to go back or forward ten seconds.", 0.45), 1.25)
        c.playbar.set_time(12, 41, True)
        shot(c.playbar, f"{theme}-27-playbar")
        c.playbar.set_paused(True)
        shot(c.playbar, f"{theme}-27-playbar-paused")
        c.playbar.close_bar()
        # 30-day activity chart (value labels should not collide)
        m.show_section("insights")
        if hasattr(m, "chart_range"):
            m.chart_range.set_value("30")
            m._refresh_chart()
            pump(0.1)
            shot(m, f"{theme}-default-insights-30d")
            m.chart_range.set_value("7")
            m._refresh_chart()
        check_stale_theme(theme)
        c.set_paused(True)
        pump(0.15)
        m.show_section("home")
        shot(m, f"{theme}-default-home-paused")
        c.set_paused(False)
        pump(0.15)
        shot(m, f"{theme}-default-home-unpaused")
        shot_dialogs(theme)

    # Overlays
    c.pill.show_listening("dictate", "Release Shift + Win to type")
    c.pill.update_listening(0.08, "naalaikku meeting irukku, call pannunga")
    shot(c.pill, "20-pill-listening")
    c.pill.show_working("Writing…")
    shot(c.pill, "21-pill-working")
    c.pill.show_message("Your Sarvam credit has run out. Top up at indus.sarvam.ai/billing.", "error", 0,
                        link=("Top up", "https://indus.sarvam.ai/billing"))
    shot(c.pill, "22-pill-error")
    c.pill.hide_pill()
    c.pill.show_choice("Bulbul can't speak Urdu yet", "Read it in another language?",
                       [("Read in English", "English"), ("Read in Hindi", "Hindi")])
    shot(c.pill, "24-pill-choice")
    c.pill.hide_pill()
    c.chooser.popup()
    shot(c.chooser, "25-chooser")
    c.chooser.hide()
    from kyenote.ui.overlays import AreaPicker

    picker = AreaPicker("Read an area", lambda img, rect: None, lambda: None)
    if picker.screens:
        shot(picker.screens[0], "26-area-screen")
    picker.cancel()
    c._hotkey_captured("dictate", ["ctrl", "win"])
    print("  ctrl+win binding ->", m.hotkey_note.text())
    if c.settings.hotkeys["dictate"] != ["shift", "win"]:
        failures.append("Ctrl+Win binding should be refused")
    c._hotkey_captured("read_area", ["shift", "win", "q"])
    c.reset_hotkeys()

    if args.live:
        print("live: read aloud (summarise) from the Read Aloud page")
        c.start_read("Kyenote is a Windows tray app. Hold Shift and Win to dictate in any app. Hold Alt and Win to edit "
                     "what you just wrote by voice. It can also read selected text or any screen area aloud, and "
                     "summarise long text before reading it.", "page", summarize=True)
        wait_for(lambda: c.playbar.isVisible() or (c.pill.state == "message"), 40)
        print("  playbar ->", c.playbar.isVisible(), "|", c.playbar.title.text(), "|", c.pill.text.text()[:100])
        if not c.playbar.isVisible():
            failures.append("summarise-and-read did not start reading")
        wait_for(lambda: c.read is None, 40)
        c.stop_reading()

    print()
    if failures:
        print("FAILURES:")
        for f in failures:
            print("  -", f)
        code = 1
    else:
        print("UI smoke test passed.")
        code = 0
    try:
        c.quit()
    except Exception:
        pass
    sys.stdout.flush(); sys.stderr.flush(); os._exit(code)


if __name__ == "__main__":
    raise SystemExit(main())
