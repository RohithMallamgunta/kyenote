"""Kyenote tray app: hotkeys → dictation / voice edit / read aloud.

Threading: the keyboard hook runs on its own thread and posts actions through a
Qt signal. Sarvam calls run on worker threads and post results back with
`self.ui(callable)`. Everything that touches widgets, the clipboard or focus
runs on the Qt main thread.
"""

from __future__ import annotations

from pathlib import Path

import logging
import os
import sys
import threading
import time
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, QPoint, QRect, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QCursor, QDesktopServices, QGuiApplication, QImage
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from kyenote import __version__, llm
from kyenote.audio import LevelMeter, Player, list_input_devices
from kyenote.clipboard_store import add_entry, clipboard_path, load_entries, save_entries
from kyenote.credentials import KeyringCredentialStore, mask
from kyenote.dictation import DictationOutcome, DictationSession, run_in_thread
from kyenote.fields import EditTarget, ForeignField, LastPaste, OwnField, choose_target, refusal
from kyenote.history import History
from kyenote.hotkey import HotkeyService, describe, validate_binding
from kyenote.ocr import read_area
from kyenote.paste import PasteResult, PasteRoutine, fallback_message
from kyenote.paths import data_dir, log_path
from kyenote.readaloud import Chunk, PreparedText, ReadJob, VoiceChoice, prepare_blocks, prepare_text
from kyenote.sarvam.client import SarvamClient
from kyenote.sarvam.errors import TOPUP_URL, SarvamError
from kyenote.settings import DEFAULT_HOTKEYS, PACES, Settings, load_settings, save_settings, settings_path
from kyenote.startup import FAILED, install_excepthooks, optional
from kyenote.stats import record_speech, word_count
from kyenote.uninstall import FROZEN_UNINSTALL_HINT
from kyenote.system_port import SystemPastePort
from kyenote.voice_edit import FAIL_MESSAGE, EditHistory, VoiceEditor, is_undo_command
from kyenote.win.focus import same_field
from kyenote.winstart import apply_start_with_windows

log = logging.getLogger("kyenote")
SPEAKER_TEST_WAV = "speaker-test.wav"


def configure_logging() -> None:
    handlers: list[logging.Handler] = []
    try:
        handlers.append(logging.FileHandler(log_path(), encoding="utf-8"))
    except OSError:
        pass  # a read-only or missing data folder must not stop the app
    if sys.stderr is not None:  # pythonw has no console
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s", handlers=handlers)
    for noisy in ("httpx", "httpcore", "websockets", "comtypes"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    log.info("Kyenote %s starting", __version__)


NO_SELECTION_MESSAGE = "No text selected. Select some text and try again."


@dataclass
class EditContext:
    session: DictationSession
    field: object  # OwnField | ForeignField | None
    fg: object
    selection: str | None
    outcome: DictationOutcome | None = None
    selection_ready: bool = False
    done: bool = False


@dataclass
class ReadState:
    job_id: int
    job: ReadJob | None = None
    prepared: PreparedText | None = None
    blocks_rect: QRect | None = None
    blocks: list = field(default_factory=list)
    title: str = "Reading"
    scale: float = 1.0
    voice: object = None  # a one-off VoiceChoice ("Read with a different voice")
    entry_id: str = ""
    pcm_parts: list | None = None


class Controller(QObject):
    _action = Signal(str)
    _run = Signal(object)

    def __init__(self, app: QApplication, credentials=None, show_window: bool = True) -> None:
        super().__init__()
        from kyenote.ui.overlays import Chooser, Outline, PlaybackBar, Pill
        from kyenote.ui.theme import app_icon

        self.app = app
        self.directory = data_dir()
        self.path = settings_path(self.directory)
        self.settings: Settings = load_settings(self.path)
        self.credentials = credentials or KeyringCredentialStore()
        self._key: str | None = self.credentials.get()
        self._lock = threading.Lock()
        self.client = SarvamClient(lambda: self._key, usage_hook=self._usage)
        self.history = History(self.directory / "history.json")
        self.history.prune(self.settings.dictation_retention, self.settings.read_retention)
        self.clips = load_entries(clipboard_path(self.directory))
        save_entries(clipboard_path(self.directory), self.clips)

        self._action.connect(self._on_action, Qt.ConnectionType.QueuedConnection)
        self._run.connect(self._on_run, Qt.ConnectionType.QueuedConnection)

        self.pill = Pill()
        self.pill.undo_clicked.connect(self.undo_last_edit)
        self.pill.pause_clicked.connect(self.toggle_pause_reading)
        self.pill.stop_clicked.connect(self.stop_reading)
        self.pill.speed_clicked.connect(self.cycle_speed)
        self.pill.link_clicked.connect(lambda url: QDesktopServices.openUrl(QUrl(url)))
        self.bar = optional("Mouse Orb", self._make_bar, None) or _NoBar()
        self.playbar = PlaybackBar()
        self.playbar.toggle_clicked.connect(self.toggle_pause_reading)
        self.playbar.back_clicked.connect(lambda: self.seek_playback(-10))
        self.playbar.forward_clicked.connect(lambda: self.seek_playback(10))
        self.playbar.speed_clicked.connect(self.cycle_speed)
        self.playbar.close_clicked.connect(self.stop_reading)
        self._bar_timer = QTimer(self)
        self._bar_timer.setInterval(150)
        self._bar_timer.timeout.connect(self._update_bar)
        self._history_text = ""
        self.pill.choice_clicked.connect(self._on_pill_choice)
        self.chooser = Chooser()
        self.chooser.chosen.connect(self._on_chosen)
        self.chooser.closed.connect(self._chooser_closed)
        self.outline = Outline()
        self.port = SystemPastePort(self._remember_clip)
        self.paste = PasteRoutine(self.port)
        self.paste.private = self.incognito  # Incognito: insert, but never leave it on the clipboard
        self.edit_history = EditHistory()
        self.last_paste: LastPaste | None = None
        self.session: DictationSession | None = None
        self.session_kind = ""
        self.session_target = None
        self.edit_ctx: EditContext | None = None
        self.player = Player()
        self.player.on_chunk_start = lambda tag: self.ui(lambda: self._chunk_started(tag))
        self.player.on_chunk_end = lambda tag: self._chunk_ended(tag)
        self.player.on_idle = lambda: self.ui(self._read_finished)
        self.read: ReadState | None = None
        self._read_counter = 0
        self._pending_unsupported: tuple | None = None
        self.area_picker = None
        self.meter = LevelMeter()
        self.main = None
        self.onboarding = None
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(800)
        self._save_timer.timeout.connect(self._save_now)
        self._level_timer = QTimer(self)
        self._level_timer.setInterval(60)
        self._level_timer.timeout.connect(self._tick_level)
        self._partial = ""

        self.hotkeys = HotkeyService(self._action.emit, self._engine_bindings())
        self.hotkeys.set_paused(self.settings.paused)
        self.hotkeys.on_refresh = lambda reason: self.ui(lambda: self._shortcuts_refreshed(reason))
        self._hook_watch = QTimer(self)
        self._hook_watch.setInterval(30000)
        self._hook_watch.timeout.connect(self._watch_shortcuts)
        optional("shortcut watchdog", self._hook_watch.start)
        self._session_live = False
        self._armed_at = 0.0
        from kyenote.ui.theme import apply_theme, app_icon as _app_icon, resolve_theme
        apply_theme(app, resolve_theme(self.settings.theme))
        self.icon = _app_icon()
        self._dl_cancel: dict[str, threading.Event] = {}  # "stt:tiny" -> cancel flag
        self._dl_running: set[str] = set()
        self._dl_replace: dict[str, str] = {}  # new model -> old model to delete when it's ready
        self._history_player_id = ""
        self._history_pcm: bytes = b""
        self._history_rate = 16000
        self._history_speed = 1.0
        self._history_title = "Playing recording"
        self._net_timer = QTimer(self)
        self._net_timer.setInterval(15000)
        self._net_timer.timeout.connect(self._refresh_network)
        self._net_timer.start()
        self._refresh_network()
        try:
            self._prune_recordings()
        except Exception:
            log.exception("recordings prune failed")
        optional("tray icon", self._build_tray)
        # setup.bat's "Start Kyenote when I sign in" writes the same Run key; if Kyenote was
        # running then, its saved switch may be stale. The registry is the truth.
        optional("startup check", self._sync_start_with_windows)
        if show_window:
            self.open_first_window()
        self.refresh_bar()
        optional("keyboard shortcuts", self.hotkeys.start)
        if self.settings.start_with_windows:
            # keep the command current if the folder moved
            optional("start with Windows", lambda: apply_start_with_windows(True))
        if FAILED:
            log.warning("started without: %s", ", ".join(FAILED))

    # ================================================================ plumbing
    def ui(self, fn) -> None:
        """Runs fn on the Qt main thread."""
        self._run.emit(fn)

    @Slot(object)
    def _on_run(self, fn) -> None:
        try:
            fn()
        except Exception:
            log.exception("UI task failed")

    def _usage(self, kind: str, amount: float) -> None:
        s = self.settings
        with self._lock:
            if kind == "audio_seconds":
                s.usage_audio_seconds += float(amount)
            elif kind == "llm_in":
                s.usage_llm_in += int(amount)
            elif kind == "llm_out":
                s.usage_llm_out += int(amount)
            elif kind == "tts_v4":
                s.usage_tts_chars_v4 += int(amount)
            elif kind == "tts_v3":
                s.usage_tts_chars_v3 += int(amount)
            elif kind == "translit":
                s.usage_translit_chars += int(amount)
            elif kind == "lid":
                s.usage_lid_chars += int(amount)
            elif kind == "vision_pages":
                s.usage_vision_pages += int(amount)
            try:
                from kyenote import usage as usage_mod
                if not isinstance(s.usage_by_feature, dict):
                    s.usage_by_feature = {}
                usage_mod.record(s.usage_by_feature, kind, amount)
            except Exception:
                log.exception("usage by feature")
        self.ui(self.schedule_save)

    def schedule_save(self) -> None:
        self._save_timer.start()

    def _save_now(self) -> None:
        try:
            with self._lock:
                save_settings(self.path, self.settings)
        except OSError as exc:
            log.warning("could not save settings: %s", exc)
            if self.main is not None and hasattr(self.main, "set_disk_low"):
                self.main.set_disk_low(True, "Kyenote couldn't save your settings. Check that the data folder is writable.")

    def _remember_clip(self, text: str, reason: str) -> None:
        if self.incognito():
            return  # Incognito: nothing goes on Kyenote's Clipboard page
        self.clips = add_entry(self.clips, text, reason, time.time())
        save_entries(clipboard_path(self.directory), self.clips)
        if self.main is not None:
            self.main.set_clips(self.clips)

    def has_key(self) -> bool:
        return bool(self._key)

    # ================================================================ tray and windows
    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(self.icon)
        self.tray.setToolTip("Kyenote")
        menu = QMenu()
        open_action = QAction("Open Kyenote", menu)
        open_action.triggered.connect(self.show_main)
        self.pause_action = QAction("Resume shortcuts" if self.settings.paused else "Pause shortcuts", menu)
        self.pause_action.triggered.connect(lambda: self.set_paused(not self.settings.paused))
        quit_action = QAction("Quit Kyenote", menu)
        quit_action.triggered.connect(self.quit)
        menu.addAction(open_action)
        menu.addAction(self.pause_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        self.tray_menu = menu
        # The custom popup (left- and right-click). If it can't be built, the plain menu
        # above stays the right-click menu and a left-click opens the window, as before.
        self.tray_popup = None
        try:
            self.tray_popup = self._build_tray_popup()
        except Exception:
            log.exception("tray popup unavailable; using the plain tray menu")
            self.tray_popup = None
        if self.tray_popup is None:
            self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        self._setup_system_theme_watch()

    def _build_tray_popup(self):
        from kyenote.ui.tray_popup import TrayPopup

        popup = TrayPopup(self.settings)
        popup.open_main.connect(self.show_main)
        popup.copy_text.connect(self._tray_copy)
        popup.view_history.connect(self._tray_history)
        popup.read_aloud.connect(self.open_chooser)
        if hasattr(popup, "read_option"):
            popup.read_option.connect(self.run_read_option)
        popup.voice_changed.connect(self._tray_voice_changed)
        popup.pause_toggled.connect(self.set_paused)
        popup.orb_toggled.connect(self.set_show_orb)
        if hasattr(popup, "incognito_toggled"):
            popup.incognito_toggled.connect(self.set_incognito)
        popup.quit_requested.connect(self.quit)
        return popup

    def _tray_activated(self, reason) -> None:
        R = QSystemTrayIcon.ActivationReason
        if reason == R.DoubleClick:
            if self.tray_popup is not None:
                self.tray_popup.hide()
            self.show_main()
            return
        if reason not in (R.Trigger, R.Context):
            return
        if self.tray_popup is None:
            if reason == R.Trigger:
                self.show_main()
            return  # Context: Qt shows the plain menu itself
        try:
            self.show_tray_popup()
        except Exception:
            log.exception("tray popup failed; showing the plain menu")
            try:
                self.tray_popup.hide()
            except Exception:
                pass
            self.tray_menu.popup(QCursor.pos())

    def set_show_orb(self, on: bool) -> None:
        """Mouse Orb on/off from the tray: the same setting as Home and Settings."""
        self.settings.show_bar = bool(on)
        self.settings_changed()
        if self.main is not None:
            try:
                self.main.sync_from_settings()  # Settings switch and Home tile, no re-emit
            except Exception:
                log.exception("could not sync the main window")
        self.refresh_bar()

    def _sync_tray_toggles(self) -> None:
        popup = getattr(self, "tray_popup", None)
        if popup is None:
            return
        try:
            popup.set_toggles(not bool(self.settings.paused), bool(getattr(self.settings, "show_bar", True)))
            if hasattr(popup, "set_incognito"):
                popup.set_incognito(self.incognito())
        except Exception:
            log.exception("could not sync the tray toggles")

    def tray_recent(self):
        from kyenote.tray import recent_item

        return recent_item(self.history.entries, self.clips)

    def show_tray_popup(self) -> None:
        popup = self.tray_popup
        if popup.isVisible():
            popup.hide()
            return
        popup.refresh(self.tray_recent(), bool(self.settings.paused))
        self._refresh_tray_status(popup)
        popup.show_near(self.tray.geometry())

    def _refresh_tray_status(self, popup) -> None:
        """Tray popup warnings: internet off, and which local models aren't downloaded.
        Shows the last known network state at once, then re-checks off the UI thread."""
        if not hasattr(popup, "set_status"):
            return
        from kyenote import network
        from kyenote import offline as offline_mod
        try:
            stt_missing = not offline_mod.any_stt_installed()
            tts_missing = not offline_mod.any_tts_installed()
        except Exception:
            log.exception("could not read the offline model state")
            stt_missing = tts_missing = False
        cached = getattr(network, "_cached", None)
        online = bool(cached[1]) if cached else True
        try:
            popup.set_status(not online, stt_missing, tts_missing)
        except Exception:
            log.exception("could not show the tray status")
            return

        def done(result) -> None:
            if isinstance(result, Exception):
                return
            try:
                popup.set_status(not bool(result), stt_missing, tts_missing)
            except Exception:
                log.exception("could not update the tray status")

        run_in_thread(lambda: network.is_online(force=True), lambda r: self.ui(lambda: done(r)))

    def _tray_copy(self, text: str, tries: int = 0) -> None:
        """Recent → Copy: a normal user copy (plain clipboard text, so Windows may keep it
        in Win+V history). It waits for a running paste to finish so it never swaps the
        clipboard under it, and tells the paste routine the text is the user's now, so a
        later dictation restores it instead of treating it as Kyenote's leftover."""
        if not text:
            return
        paste = getattr(self, "paste", None)
        if paste is not None and getattr(paste, "busy", False) and tries < 20:
            QTimer.singleShot(150, lambda: self._tray_copy(text, tries + 1))
            return
        QGuiApplication.clipboard().setText(text)
        if paste is not None and hasattr(paste, "user_copied"):
            paste.user_copied(text)
        self.pill.show_message("Copied", "ok", 1.2)

    def _tray_history(self) -> None:
        self.show_main()
        if self.main is not None and self.settings.onboarding_complete and self.has_key():
            self.main.show_section("history")

    def _tray_voice_changed(self) -> None:
        """Model or voice picked in the tray: save, and keep the Read Aloud page in step."""
        self.settings_changed()
        if self.main is not None:
            try:
                self.main.sync_read_voice()
            except Exception:
                log.exception("could not sync the Read Aloud page")

    def open_first_window(self) -> None:
        if not self.settings.onboarding_complete or not self.has_key():
            self.show_onboarding()
        else:
            self.show_main()
            if self.hotkeys.error:
                self.pill.show_message(f"Shortcuts couldn't start: {self.hotkeys.error}", "error", 8)

    def show_onboarding(self) -> None:
        from kyenote.ui.onboarding import OnboardingWindow

        if self.onboarding is None:
            ob = OnboardingWindow(self.settings, list_input_devices(), self.meter.level, key_already_saved=self.has_key())
            ob.test_key.connect(lambda key: self.test_key(key, ob.key_tested))
            ob.mic_changed.connect(lambda _d: self._mic_check(True, ob))
            ob.mic_check.connect(lambda on: self._mic_check(on, ob))
            ob.hold_dictate.connect(lambda down: self._screen_hold("dictate", down))
            ob.hold_edit.connect(lambda down: self._screen_hold("edit", down))
            ob.hold_smart.connect(lambda down: self._screen_hold("smart", down))
            ob.sample.connect(self.play_sample)
            if hasattr(ob, "speaker_test"):
                ob.speaker_test.connect(lambda win=ob: self.play_speaker_test(win.speaker_test_result))
            ob.settings_changed.connect(self._onboarding_settings_changed)
            ob.finished.connect(self._onboarding_done)
            ob.capture_hotkey.connect(lambda a, win=ob: self.capture_hotkey(a, win))
            ob.try_read.connect(lambda text: self.start_read(text, "page", summarize=False))
            ob.try_chooser.connect(self.open_chooser)
            ob.try_area.connect(lambda: self.read_area_flow(summarize=False))
            ob.try_summary.connect(lambda text: self.start_read(text, "page", summarize=True))
            ob.try_area_summary.connect(lambda: self.read_area_flow(summarize=True))
            ob.download_tts.connect(self._download_tts)
            self.onboarding = ob
        self.onboarding.show()
        self.onboarding.raise_()
        self.onboarding.activateWindow()

    def _onboarding_done(self) -> None:
        self.settings.onboarding_complete = True
        self.settings_changed()
        # Building the main window takes a second or two: say so, so it never looks crashed.
        indicator = None
        if self.main is None:
            try:
                from kyenote.splash import opening_indicator
                indicator = opening_indicator()
            except Exception:
                indicator = None
        self.opening_indicator = indicator
        if self.onboarding is not None:
            self.onboarding.close()
            self.onboarding.deleteLater()
            self.onboarding = None
        self.meter.stop()
        try:
            self.show_main()
            self.refresh_bar()
        finally:
            if indicator is not None:
                QTimer.singleShot(300, indicator.close)
        self._start_chosen_downloads()
        if self.tray.isVisible():
            self.tray.showMessage(
                "Kyenote is ready",
                f"Hold {describe(self.settings.hotkeys['dictate'])} to dictate.",
                self.icon,
                4000,
            )

    def show_main(self) -> None:
        from kyenote.ui.main_window import MainWindow

        if not self.settings.onboarding_complete or not self.has_key():
            self.show_onboarding()
            return
        if self.main is None:
            m = MainWindow(self.settings, list_input_devices(), self.meter.level)
            m.changed.connect(self.settings_changed)
            m.test_key.connect(lambda key: self.test_key(key, m.key_tested))
            m.remove_key.connect(self.remove_key)
            m.capture_hotkey.connect(lambda a, win=m: self.capture_hotkey(a, win))
            m.smart_write_toggled.connect(self.set_smart_write)
            m.bar_toggled.connect(lambda _on: self.refresh_bar())
            m.reset_hotkeys.connect(self.reset_hotkeys)
            m.hold_dictate.connect(lambda down: self._screen_hold("dictate", down))
            m.hold_edit.connect(lambda down: self._screen_hold("edit", down))
            if hasattr(m, "hold_smart"):
                m.hold_smart.connect(lambda down: self._screen_hold("smart", down))
            m.sample.connect(self.play_sample)
            m.hear_pronunciation.connect(self.say_pronunciation)
            m.history_action.connect(self.history_action)
            m.clear_history.connect(self.clear_history)
            m.clip_action.connect(self.clip_action)
            m.mic_check.connect(lambda on: self._mic_check(on, m))
            m.open_path.connect(self.open_path)
            m.pause_toggled.connect(self.set_paused)
            m.start_with_windows.connect(self.set_start_with_windows)
            m.read_text.connect(lambda text, summ: self.start_read(text, "page", summarize=summ))
            m.theme_changed.connect(self._on_theme)
            m.recordings_changed.connect(self._on_recordings_dir)
            m.cleanup_requested.connect(self._cleanup_recordings)
            m.feedback_requested.connect(self._send_feedback)
            if hasattr(m, "rating_requested"):
                m.rating_requested.connect(self._send_rating)
            if hasattr(m, "meet_requested"):
                m.meet_requested.connect(self.open_meet_developer)
            m.download_stt.connect(self._download_stt)
            m.delete_stt.connect(self._delete_stt)
            m.download_tts.connect(self._download_tts)
            m.delete_tts.connect(self._delete_tts)
            m.test_transformer.connect(self._test_transformer)
            m.uninstall_requested.connect(self.start_uninstall)
            m.cancel_download.connect(self._cancel_download)
            m.switch_stt.connect(self._switch_stt)
            m.shortcuts_toggled.connect(lambda on: self.set_paused(not on))
            if hasattr(m, "incognito_toggled"):
                m.incognito_toggled.connect(self.set_incognito)
            m.open_uninstaller.connect(self.open_uninstaller)
            self.main = m
        self.main.set_key_status(mask(self._key) if self._key else "")
        self.main.set_history(self.history.entries)
        self.main.set_clips(self.clips)
        self.main.set_paused(self.settings.paused)
        self._refresh_network()
        self._refresh_disk()
        if self.hotkeys.error:
            self.main.set_banner(f"Shortcuts couldn't start ({self.hotkeys.error}). Use the on-screen buttons, or restart Kyenote.", "error")
        elif not self.hotkeys.available:
            self.main.set_banner("Global shortcuts need Windows. The on-screen Hold buttons still work.", "warn")
        else:
            self.main.set_banner("", "info")
        self.main.refresh_stats()
        self.main.show()
        self.main.raise_()
        self.main.activateWindow()

    def _start_chosen_downloads(self) -> None:
        """If setup asked for a local model or offline voices, start those downloads now."""
        from kyenote import offline as offline_mod

        model = (self.settings.offline_stt_model or "").strip()
        if model and not offline_mod.stt_installed(model):
            self._download_stt(model)
        for voice in list(self.settings.offline_tts_wanted or []):
            if voice and not offline_mod.tts_installed(voice):
                self._download_tts(voice)

    def settings_changed(self) -> None:
        self.settings.normalised()
        self.schedule_save()

    def _onboarding_settings_changed(self) -> None:
        """Setup changed a setting: save it, and keep an open main window's switches in step."""
        self.settings_changed()
        if self.main is not None:
            try:
                self.main.sync_from_settings()
            except Exception:
                log.exception("could not sync the main window")
            self.refresh_bar()

    def set_paused(self, paused: bool) -> None:
        self.settings.paused = bool(paused)
        self.hotkeys.set_paused(self.settings.paused)
        if hasattr(self, "pause_action") and self.pause_action is not None:
            self.pause_action.setText("Resume shortcuts" if self.settings.paused else "Pause shortcuts")
        if self.main is not None:
            self.main.set_paused(self.settings.paused)
        self.tray.setToolTip("Kyenote (paused)" if paused else "Kyenote")
        self._sync_tray_toggles()
        self.schedule_save()

    # ================================================================ Incognito Mode
    def incognito(self) -> bool:
        """Incognito Mode: dictations, voice edits, Smart Write and Read Aloud are still done,
        but nothing is kept: no History entry, no recording, nothing left on the clipboard and
        nothing on Kyenote's Clipboard page. (Usage counts in Insights still go up.)"""
        return bool(getattr(self.settings, "incognito", False))

    def set_incognito(self, on: bool) -> None:
        on = bool(on)
        changed = on != self.incognito()
        self.settings.incognito = on
        if self.main is not None and hasattr(self.main, "set_incognito"):
            try:
                self.main.set_incognito(on)
            except Exception:
                log.exception("could not sync Incognito Mode on Home")
        self._sync_tray_toggles()
        if changed:
            log.info("Incognito Mode %s", "on" if on else "off")
            try:
                self.pill.show_message(
                    "Incognito Mode on: nothing is saved to History or left on the clipboard." if on
                    else "Incognito Mode off.", "info", 2.5, title="Incognito")
            except Exception:
                log.debug("incognito notice failed", exc_info=True)
        self.schedule_save()

    def _sync_start_with_windows(self) -> None:
        from kyenote.winstart import start_with_windows_registered
        if not self.settings.start_with_windows and start_with_windows_registered():
            self.settings.start_with_windows = True
            self.schedule_save()

    def set_start_with_windows(self, enabled: bool) -> None:
        self.settings.start_with_windows = bool(enabled)
        try:
            note = apply_start_with_windows(enabled)
        except OSError as exc:
            note = f"Couldn't change the startup setting ({exc})."
        if self.main is not None:
            self.main.set_windows_note(note)
        self.schedule_save()

    # ================================================================ shortcut watchdog
    def _watch_shortcuts(self) -> None:
        """Every 30 s: the hook thread must be alive, and the bar must still be on top."""
        try:
            if self.hotkeys.ensure_alive():
                log.warning("shortcuts: hook thread restarted by the watchdog")
        except Exception:
            log.exception("shortcut watchdog failed")
        try:
            if self.bar.isVisible():
                self.bar.keep_on_top()
        except Exception:
            log.exception("Mouse Orb keep-on-top failed")

    def _shortcuts_refreshed(self, reason: str) -> None:
        """The hook was re-installed after sleep/unlock: clear anything half-held."""
        if reason in ("resume", "unlock"):
            if self.session is not None and not self._session_live:
                try:
                    self.session.cancel()
                except Exception:
                    pass
                self.session = None
                self.edit_ctx = None
            if self.pill.state == "listening" and self.session is None:
                self.pill.hide_pill()
            self.refresh_bar()

    # ================================================================ Mouse Orb
    def _make_bar(self):
        from kyenote.ui.overlays import FloatBar

        bar = FloatBar()
        bar.hold.connect(self._bar_hold)
        bar.moved.connect(self._bar_moved)
        # Beta: Read Aloud option, hands-free (drop an option on the orb), orb click = ✓.
        if hasattr(bar, "handsfree"):
            bar.handsfree.connect(self._bar_handsfree)
            bar.orb_clicked.connect(lambda: self._handsfree_finish(False))
            bar.read_clicked.connect(self._bar_read)
            bar.hint.connect(lambda text: self.pill.show_message(text, "info", 3))
        bar.state_source = self._orb_state
        self.pill.set_anchor(bar.anchor_rect)
        mini = getattr(self.pill, "mini", None)
        if mini is not None and hasattr(mini, "confirm"):
            mini.anchor_side = lambda: getattr(bar, "side", "")
            if not getattr(self, "_mini_wired", False):
                mini.confirm.connect(lambda: self._handsfree_finish(False))
                mini.discard.connect(lambda: self._handsfree_finish(True))
                self._mini_wired = True
        return bar

    def _orb_state(self) -> tuple[bool, float]:
        """(listening, level) for the Mouse Orb. Listening only while a take is really live,
        and the level comes straight from the live recorder, so a pill state or level left
        over from a cancelled, failed or finished take can't freeze the orb's bars."""
        session = self.session
        if session is None or not getattr(self, "_session_live", False) or self.pill.state != "listening":
            return False, 0.0
        try:
            return True, float(session.level or 0.0)
        except Exception:
            return True, 0.0

    def refresh_bar(self) -> None:
        """Shows the Mouse Orb when it is on in Settings (after setup), else hides it.
        The bar is optional: if it fails, it is logged and dictation carries on."""
        try:
            s = self.settings
            want = bool(getattr(s, "show_bar", True)) and s.onboarding_complete and self.has_key()
            if want:
                if not self.bar.isVisible():
                    pos = list(getattr(s, "bar_pos", []) or [])
                    self.bar.place_at(QPoint(pos[0], pos[1]) if len(pos) == 2 else None)
                self.bar.show_bar()
            else:
                self.bar.hide_bar()
        except Exception:
            log.exception("Mouse Orb failed; Kyenote continues without it")
        self._sync_tray_toggles()

    def _bar_hold(self, kind: str, down: bool) -> None:
        """Click-and-hold on a bar option = holding that shortcut."""
        log.info("bar hold %s %s", kind, "down" if down else "up")
        self._screen_hold(kind, down)

    # ================================================================ Mouse Orb hands-free
    def _bar_read(self) -> None:
        """Mouse Orb → Read Aloud (click): the usual read-aloud chooser."""
        log.info("orb read aloud")
        self.open_chooser()

    def _bar_handsfree(self, kind: str) -> None:
        """An option was dropped on the orb: the take that started on press keeps going until
        ✓ (insert), ✕ (copy to the clipboard) or a click on the orb (insert)."""
        if self.session is None or self.session_kind != kind or not self._session_live:
            # Nothing is listening (e.g. offline, no key): end it the normal way.
            self._screen_hold(kind, False)
            return
        log.info("orb hands-free %s", kind)
        self._handsfree = kind
        self._handsfree_session = self.session
        try:
            self.bar.set_handsfree(kind)
        except Exception:
            pass
        mini = getattr(self.pill, "mini", None)
        if mini is not None and hasattr(mini, "set_handsfree"):
            mini.set_handsfree(True)

    def _clear_handsfree(self) -> None:
        self._handsfree = ""
        self._handsfree_session = None
        try:
            self.bar.set_handsfree("")
        except Exception:
            pass
        mini = getattr(self.pill, "mini", None)
        if mini is not None and hasattr(mini, "set_handsfree"):
            mini.set_handsfree(False)

    def _handsfree_active(self, kind: str) -> bool:
        return (bool(kind) and getattr(self, "_handsfree", "") == kind
                and getattr(self, "_handsfree_session", None) is not None
                and self._handsfree_session is self.session)

    def _handsfree_finish(self, to_clipboard: bool) -> None:
        kind = getattr(self, "_handsfree", "")
        if not kind:
            return
        live = self._handsfree_active(kind)
        self._clear_handsfree()
        if not live:
            return
        log.info("orb hands-free %s finished (%s)", kind, "clipboard" if to_clipboard else "insert")
        self._stop_hold(kind, to_clipboard=to_clipboard)

    def _clipboard_done(self, kind: str, outcome) -> None:
        """Hands-free ✕: what was heard goes to the clipboard (and Kyenote's Clipboard page)."""
        if isinstance(outcome, Exception):
            self.pill.show_message("Couldn't transcribe that. Details are in the log.", "error", 5)
            return
        if outcome.error is not None:
            if outcome.error.code == "cancelled":
                self.pill.hide_pill()
            else:
                self._error_message(outcome.error)
            return
        if getattr(outcome, "silent", False) or outcome.empty or not (outcome.text or "").strip():
            self.pill.show_message("Didn't catch anything, so nothing was copied.", "info", 2.5)
            return
        text = outcome.text.strip()
        if kind == "dictate":
            from kyenote.emoji import apply_spoken_emojis
            text = apply_spoken_emojis(text)
        ok = False
        try:
            ok = bool(self.port.set_text(text))
        except Exception:
            log.exception("clipboard write failed")
        try:
            self.port.remember(text, "handsfree")
        except Exception:
            log.exception("could not add to Kyenote's clipboard list")
        if ok and self.incognito():
            # Hands-free's whole job is "copy this": the copy is what you asked for, so it is
            # made, but Incognito keeps it out of History and Kyenote's Clipboard page.
            self.pill.show_message("Copied. Incognito: not kept in Kyenote", "ok", 2.5)
        elif ok:
            self.pill.show_message("Saved to clipboard", "ok", 2.5)
        else:
            self.pill.show_message("Couldn't reach the clipboard. It's on Kyenote's Clipboard page.", "warn", 4)

    def _bar_moved(self, x: int, y: int) -> None:
        self.settings.bar_pos = [int(x), int(y)]
        self.settings_changed()

    def open_path(self, which: str) -> None:
        path = log_path().parent if which == "logs" else self.directory
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def quit(self) -> None:
        self.stop_reading()
        if self.session is not None:
            self.session.cancel()
        self.meter.stop()
        self.hotkeys.stop()
        self.bar.hide_bar()
        if not getattr(self, "_uninstalling", False):
            self._save_now()  # not while the uninstaller is deleting the data folder
        self.edit_history.clear()
        if getattr(self, "tray_popup", None) is not None:
            self.tray_popup.hide()
        self.tray.hide()
        self.app.quit()

    def start_uninstall(self, delete_models: bool = True) -> None:
        from kyenote.uninstall import launch_uninstaller, uninstall_bat

        if launch_uninstaller(delete_models=bool(delete_models)):
            self._uninstalling = True
            self._save_timer.stop()
            self.quit()
            return
        if self.main is not None:
            from kyenote.ui.dialogs import AppDialog
            dlg = AppDialog(self.main, "Uninstall Kyenote", min_width=480, min_height=260, width=520, height=280)
            from kyenote.ui import widgets as w
            dlg.body.addWidget(w.label(
                FROZEN_UNINSTALL_HINT if getattr(sys, "frozen", False) is True else
                "Couldn't find uninstall.bat next to the app. "
                "You can delete the Kyenote folder yourself, or run setup.bat in that folder to register it.",
                14,
            ))
            dlg.add_ok("OK")
            dlg.exec()

    def open_uninstaller(self) -> None:
        """Settings → Uninstall: the uninstall window (with its own choices and confirmation)."""
        from kyenote.uninstall import launch_uninstaller_window

        if launch_uninstaller_window():
            if self.main is not None:
                self.main.set_banner("The uninstall window is open. Kyenote closes when you confirm there.", "info")
            return
        if self.main is not None:
            from kyenote.ui.dialogs import AppDialog
            from kyenote.ui import widgets as w
            dlg = AppDialog(self.main, "Uninstall Kyenote", min_width=480, min_height=260, width=520, height=280)
            dlg.body.addWidget(w.label(
                FROZEN_UNINSTALL_HINT if getattr(sys, "frozen", False) is True else
                "Couldn't open the uninstaller. On Windows, double-click uninstall.bat in the Kyenote folder, "
                "or delete the folder yourself.",
                14,
            ))
            dlg.add_ok("OK")
            dlg.exec()

    # ================================================================ key handling
    def test_key(self, key: str, reply) -> None:
        candidate = key.strip()

        def work():
            probe = SarvamClient(candidate)
            try:
                seconds = probe.test_key()
                return True, f"✓ Key works ({seconds:.1f} s)."
            except SarvamError as err:
                return False, err.message
            finally:
                probe.close()

        def done(result):
            if isinstance(result, Exception):
                ok, message = False, "Couldn't test the key."
            else:
                ok, message = result
            if ok:
                try:
                    self.credentials.set(candidate)
                    if isinstance(self.credentials, KeyringCredentialStore) and self.credentials.backend == "memory":
                        message += " (Saved for this session only: Windows Credential Manager wasn't available.)"
                except Exception as exc:  # keyring backend problems
                    log.warning("could not store key: %s", type(exc).__name__)
                    message += " (Saved for this session only: Windows Credential Manager wasn't available.)"
                self._key = candidate
                if self.main is not None:
                    self.main.set_key_status(mask(candidate))
            reply(ok, message)

        run_in_thread(work, lambda result: self.ui(lambda: done(result)))

    def remove_key(self) -> None:
        try:
            self.credentials.delete()
        except Exception:
            pass
        self._key = None
        if self.main is not None:
            self.main.set_key_status("")
            self.main.key_tested(True, "Key removed from this PC.")

    def _engine_bindings(self) -> dict[str, list[str]]:
        """Bindings the hook should act on (Smart Write only when turned on)."""
        bindings = {k: list(v) for k, v in self.settings.hotkeys.items()}
        if not getattr(self.settings, "smart_write", True):
            bindings.pop("smart", None)
        return bindings

    def capture_hotkey(self, action: str, parent=None) -> None:
        """Open the Change shortcut dialog; save only when the user presses Save."""
        from kyenote.settings import HOTKEY_LABELS
        from kyenote.ui.shortcut_dialog import ShortcutDialog

        if parent is None:
            if self.onboarding is not None and self.onboarding.isVisible():
                parent = self.onboarding
            else:
                parent = self.main
        hook_ok = bool(self.hotkeys.available and not self.hotkeys.error and self.hotkeys._thread is not None)

        def start(progress, done) -> bool:
            if not hook_ok:
                return False
            self.hotkeys.capture(done, progress)
            return True

        def stop() -> None:
            if hook_ok:
                self.hotkeys.capture(None)

        dlg = ShortcutDialog(parent, action, HOTKEY_LABELS.get(action, action),
                             self.settings.hotkeys.get(action, []), self.settings.hotkeys, start, stop)
        self._shortcut_dialog = dlg
        keys = dlg.exec_for_keys()
        self._shortcut_dialog = None
        if keys:
            self._hotkey_captured(action, keys)

    def _hotkey_captured(self, action: str, keys: list[str]) -> None:
        error = validate_binding(action, keys, self.settings.hotkeys)
        if not error:
            self.settings.hotkeys[action] = list(keys)
            self.hotkeys.set_bindings(self._engine_bindings())
            self.schedule_save()
        if self.main is not None:
            self.main.hotkey_result(action, error)
        if self.onboarding is not None and hasattr(self.onboarding, "hotkey_result"):
            self.onboarding.hotkey_result(action, error)

    def reset_hotkeys(self) -> None:
        self.settings.hotkeys = {k: list(v) for k, v in DEFAULT_HOTKEYS.items()}
        self.hotkeys.set_bindings(self._engine_bindings())
        self.schedule_save()
        if self.main is not None:
            self.main.hotkey_result("dictate", "")
            self.main.hotkey_note.show_text("Shortcuts reset to the defaults.", "ok")

    def _mic_check(self, on: bool, window) -> None:
        if on and self.session is None:
            error = self.meter.start(self.settings.microphone)
            window.set_mic_error(f"Microphone problem: {error}" if error else "")
        else:
            self.meter.stop()

    # ================================================================ hotkey actions
    @Slot(str)
    def _on_action(self, action: str) -> None:
        verb, _, name = action.partition(":")
        log.info("action %s", action)
        if action == "escape":
            if self.chooser.isVisible():
                self.chooser.hide()
                self.hotkeys.modal = None
            if self.area_picker is not None:
                self.area_picker.cancel()
            self.stop_reading()
            return
        if verb in ("arm", "start", "stop", "cancel", "disarm") and name in ("dictate", "edit", "smart"):
            if name == "smart" and not getattr(self.settings, "smart_write", True):
                return
            getattr(self, f"_{verb}_hold")(name)
        elif verb == "fire":
            if name == "chooser":
                self.open_chooser()
            elif name == "pause":
                self.set_paused(not self.settings.paused)

    def _screen_hold(self, kind: str, down: bool) -> None:
        """The on-screen Hold buttons behave like the shortcut."""
        if kind == "smart" and not getattr(self.settings, "smart_write", True):
            if down:
                self.pill.show_message("Smart Dictate is off. Turn it on on the Dictation page.", "info", 3)
            return
        if down:
            self._arm_hold(kind)
            self._start_hold(kind)
        else:
            self._stop_hold(kind)

    def _blocked_reason(self) -> str:
        if not self.has_key():
            return "Add your Sarvam key first (Kyenote → Settings → Account)."
        return ""

    def _new_session(self, kind: str) -> DictationSession:
        s = self.settings
        return DictationSession(
            self.client,
            language=s.language,
            mode=s.script_mode,
            style=s.style() if kind == "dictate" else {"preset": "clean"},  # smart/edit: plain instruction
            vocabulary=s.vocabulary(),
            snippets=s.snippets,
            model=s.dictate_model,
            device=s.microphone,
            dictionary_words=[e.get("word") or e.get("correction") or "" for e in s.dictionary],
            expand=kind == "dictate",
            silence_skip=s.silence_skip,
            dictionary=s.dictionary,
            trigger_word=s.trigger_word,
            magic_words=s.magic_words,
            transform_llm=llm.transformer_fallback(self.client) if kind == "dictate" else None,
            magic_run=llm.magic_runner(self.client) if kind == "dictate" else None,
            offline_stt_model=s.offline_stt_model if kind == "dictate" else "",
            sarvam_cleanup=bool(getattr(s, "sarvam_cleanup", False)) and kind == "dictate",
        )

    def _arm_hold(self, kind: str) -> None:
        if self.session is not None:
            # A session that was armed but never went live means its key-up/disarm was
            # missed (lock, sleep, an admin window). Don't let it block every later hold.
            stale = (not self._session_live) or (time.monotonic() - self._armed_at > 600)
            if not stale:
                return
            log.info("dropping a stale %s session (live=%s)", self.session_kind, self._session_live)
            if getattr(self, "_handsfree", ""):
                self._clear_handsfree()
            try:
                self.session.cancel()
            except Exception:
                log.exception("stale session cancel failed")
            self.session = None
            self.edit_ctx = None
            self._session_live = False
        from kyenote.network import is_online
        from kyenote import offline as offline_mod
        if kind == "dictate" and not is_online():
            model = self.settings.offline_stt_model
            if not (model and offline_mod.stt_installed(model)):
                return
        elif self._blocked_reason():
            return
        self.meter.stop()  # free the mic if a settings level check is running
        own = OwnField.focused()
        self.session_target = own if own is not None else self.port.foreground()
        self.session = self._new_session(kind)
        self.session_kind = kind
        self._armed_at = time.monotonic()
        self._session_live = False
        if kind == "edit":
            field = own if own is not None else ForeignField(self.session_target)
            self.edit_ctx = EditContext(self.session, field, self.session_target, None)
        self.session.open_mic()

    def _start_hold(self, kind: str) -> None:
        from kyenote.network import is_online
        from kyenote import offline as offline_mod
        online = is_online()
        if kind in ("edit", "smart") and not online:
            name = "Voice Edit" if kind == "edit" else "Smart Dictate"
            self.pill.show_message(f"No internet. {name} needs a connection.", "warn", 4)
            return
        if kind == "dictate" and not online:
            model = self.settings.offline_stt_model
            if not (model and offline_mod.stt_installed(model)):
                self.pill.show_message("You're offline and no local model is installed. Download one in Settings.", "warn", 5)
                if self.main is not None:
                    self.main.show_section("settings")
                return
        else:
            reason = self._blocked_reason()
            if reason:
                self.pill.show_message(reason, "warn", 5)
                return
        if self.session is None or self.session_kind != kind:
            self._arm_hold(kind)
            if self.session is None:
                return
        if self.read is not None:
            self.stop_reading()
        if not self.session.go_live():
            error = self.session.mic_error
            self.session = None
            self._session_live = False
            self.pill.show_message(f"Microphone problem: {error}. Check Settings → Microphone.", "error", 6)
            return
        if kind == "edit" and self.edit_ctx is not None:
            # Read the selection now (UIA / Edit messages, no keystrokes) while the user speaks.
            try:
                field = self.edit_ctx.field
                problem = refusal(field)
                self.edit_ctx.selection = None if problem else field.selection()
            except Exception:
                log.exception("selection read failed")
        self._partial = ""
        self._session_live = True
        verb = {"dictate": "type", "smart": "write"}.get(kind, "apply")
        hint = f"Release {describe(self.settings.hotkeys[kind])} to {verb}"
        if kind == "smart":
            hint = "Say what to write, e.g. “an email to my boss: I'm on leave today”. " + hint
        self.pill.show_listening("dictate" if kind == "smart" else kind, hint)
        self._level_timer.start()

    def _tick_level(self) -> None:
        if self.session is None:
            self._level_timer.stop()
            return
        self.pill.update_listening(self.session.level)  # level only: no words while speaking

    def _on_partial(self, text: str) -> None:
        self._partial = text

    def _cancel_hold(self, kind: str, quiet: bool = False) -> None:
        if getattr(self, "_handsfree", "") == kind:
            self._clear_handsfree()
        bar = getattr(self, "bar", None)
        if bar is not None and getattr(bar, "holding", "") == kind and hasattr(bar, "cancel_drag"):
            try:
                bar.cancel_drag()  # Esc while dragging an orb option: it flies back
            except Exception:
                log.exception("Mouse Orb drag cancel failed")
        if self.session is not None and self.session_kind == kind:
            self.session.cancel()
            self.session = None
            self._session_live = False
            self.edit_ctx = None
            self._level_timer.stop()
            if self.pill.state == "listening":
                if quiet:
                    self.pill.hide_pill()
                else:
                    self.pill.show_message("Cancelled", "info", 1.2)

    def _disarm_hold(self, kind: str) -> None:
        self._cancel_hold(kind, quiet=True)

    def _stop_hold(self, kind: str, to_clipboard: bool = False) -> None:
        if self.session is None or self.session_kind != kind:
            return
        if self._handsfree_active(kind):
            # A shortcut release (or the in-app Hold button) during hands-free does not end it;
            # ✓ / ✕ / an orb click does (they clear _handsfree first).
            return
        session = self.session
        self.session = None
        self._session_live = False
        self._level_timer.stop()
        if to_clipboard:
            # Hands-free ✕: transcribe only; for Smart Write / Voice Edit that's the spoken
            # instruction (no rewrite runs, so no extra credit is spent).
            self.edit_ctx = None
            self.pill.show_working("Copying…")
            from kyenote.usage import tagged
            feature = {"smart": "smart", "edit": "edit"}.get(kind, "dictation")
            run_in_thread(tagged(feature, session.finish), lambda out: self.ui(lambda: self._clipboard_done(kind, out)))
            return
        if kind == "dictate":
            self.pill.show_working("Writing…")
            target = self.session_target
            run_in_thread(session.finish, lambda out: self.ui(lambda: self._dictation_done(out, target)))
            return
        if kind == "smart":
            self.pill.show_working("Listening done. Smart Dictate…")
            target = self.session_target
            from kyenote.usage import tagged
            run_in_thread(tagged("smart", session.finish), lambda out: self.ui(lambda: self._smart_heard(out, target)))
            return
        ctx = self.edit_ctx
        self.edit_ctx = None
        if ctx is None:
            return
        self.pill.show_working("Editing…")
        # The instruction clip carries the likely target text as context, so names in it are spelled right.
        hint = ctx.selection or (self.last_paste.text if self.last_paste and ctx.field and
                                 self.last_paste.field_id == ctx.field.field_id else "")
        if hint:
            session.context = {"reference": hint[:50000]}
        from kyenote.usage import tagged
        run_in_thread(tagged("edit", session.finish), lambda out: self.ui(lambda: self._edit_heard(ctx, out)))
        if ctx.selection is None and isinstance(ctx.field, ForeignField) and not refusal(ctx.field):
            self.port.copy_selection(lambda text: self._edit_selection(ctx, text))
        else:
            ctx.selection_ready = True

    # ================================================================ dictation
    def _error_message(self, err: SarvamError) -> None:
        link = ("Top up", TOPUP_URL) if err.kind == "credit" else None
        self.pill.show_message(err.message, "error", 7 if link else 5, link=link)

    def _dictation_done(self, outcome, target) -> None:
        if isinstance(outcome, Exception):
            self.pill.show_message("Dictation failed. Details are in the log.", "error", 5)
            return
        if outcome.error is not None:
            if outcome.error.code == "cancelled":
                self.pill.hide_pill()
            else:
                self._error_message(outcome.error)
            return
        if getattr(outcome, "silent", False):
            self.pill.show_message("That take was silent, so it wasn't sent.", "info", 2.5)
            return
        if outcome.empty:
            self.pill.show_message("Didn't catch anything. Hold the keys and speak.", "info", 2.5)
            return
        if getattr(outcome, "inserted", False):
            # One result is inserted once. Never again, whatever delivers it a second time.
            log.warning("dictation result was already inserted; ignoring the repeat")
            return
        outcome.inserted = True
        log.info("dictation result: %d chars via %s", len(outcome.text or ""), outcome.route or "?")
        from kyenote.emoji import apply_spoken_emojis
        text = apply_spoken_emojis(outcome.text)
        # A space between consecutive dictations into the same field.
        field_id = target.field_id if target is not None else ""
        if self.last_paste and self.last_paste.field_id == field_id and time.time() - self.last_paste.at < 120:
            if text and not text[0].isspace() and not text[0] in ",.;:!?" and not self._own_box_needs_no_space(target):
                text = " " + text

        def pasted(result: PasteResult) -> None:
            note = ""
            if outcome.degraded and not outcome.cleaned_by_llm:
                note = "Raw text (Sarvam's clean-up didn't run)"
            if result.ok:
                self._play_done_sound()
                self.last_paste = LastPaste(field_id, text.strip(), time.time())
                if note:
                    self.pill.show_message(note, "warn", 2.5)
                else:
                    self.pill.hide_pill()
                self._schedule_autolearn(target, text.strip())
                if isinstance(target, OwnField) and self.main is not None:
                    try:
                        self.main.dictation_landed(target.widget, outcome.raw, text.strip())
                    except Exception:
                        log.exception("could not show the practice-box result")
            else:
                self.pill.show_message(fallback_message(result), "warn", 5,
                                       title="Incognito" if result.reason == "incognito" else "Copied")
            self._record_dictation(outcome, text.strip(), target)

        self.paste.insert(text, target if not isinstance(target, OwnField) else None, pasted, check_field=True)

    def _play_done_sound(self) -> None:
        """The quiet cue after a dictation (Dictate, Voice Edit, Smart Write) was written. Never raises."""
        try:
            if getattr(self.settings, "done_sound", True):
                from kyenote import sounds
                sounds.play_done_sound()
        except Exception:
            log.exception("done sound failed")

    @staticmethod
    def _own_box_needs_no_space(target) -> bool:
        """Kyenote's own box is empty (e.g. after Clear) or the caret follows a space/newline."""
        if not isinstance(target, OwnField):
            return False
        try:
            widget = target.widget
            if hasattr(widget, "textCursor"):
                cursor = widget.textCursor()
                before = widget.toPlainText()[:cursor.selectionStart()]
            else:
                before = widget.text()[:widget.cursorPosition()]
            return not before or before[-1].isspace()
        except Exception:
            return False

    # ================================================================ Smart Write
    def _smart_heard(self, outcome, target) -> None:
        """The spoken instruction is in; ask sarvam-105b to write the finished text."""
        if isinstance(outcome, Exception):
            self.pill.show_message("Smart Dictate failed. Details are in the log.", "error", 5)
            return
        if outcome.error is not None:
            if outcome.error.code == "cancelled":
                self.pill.hide_pill()
            else:
                self._error_message(outcome.error)
            return
        if getattr(outcome, "silent", False) or outcome.empty or not (outcome.text or "").strip():
            self.pill.show_message("Didn't catch that. Hold the keys and say what to write.", "info", 3)
            return
        instruction = outcome.text.strip()
        self.pill.show_working("Smart Dictate…", f"“{instruction[:120]}”")
        client = self.client
        name = (self.settings.first_name or "").strip()

        def work():
            return llm.smart_write(client, instruction, name)

        from kyenote.usage import tagged
        run_in_thread(tagged("smart", work), lambda result: self.ui(lambda: self._smart_done(outcome, instruction, result, target)))

    def _smart_done(self, outcome, instruction: str, result, target) -> None:
        if isinstance(result, SarvamError):
            self._error_message(result)
            return
        if isinstance(result, Exception) or not str(result or "").strip():
            self.pill.show_message("Smart Dictate couldn't write that. Try saying it another way.", "error", 4)
            return
        text = str(result).strip()
        if getattr(outcome, "smart_inserted", False):
            log.warning("Smart Write result was already inserted; ignoring the repeat")
            return
        outcome.smart_inserted = True
        log.info("smart write result: %d chars", len(text))
        field_id = target.field_id if target is not None else ""

        def pasted(paste_result: PasteResult) -> None:
            if paste_result.ok:
                self._play_done_sound()
                self.last_paste = LastPaste(field_id, text, time.time())
                self.pill.hide_pill()
            else:
                self.pill.show_message(fallback_message(paste_result), "warn", 5,
                                       title="Incognito" if paste_result.reason == "incognito" else "Copied")
            self._record_smart(outcome, instruction, text, target)

        self.paste.insert(text, target if not isinstance(target, OwnField) else None, pasted, check_field=True)

    def _record_smart(self, outcome, instruction: str, text: str, target) -> None:
        s = self.settings
        count = word_count(text)
        s.stats_words += count
        s.stats_dictation_seconds += float(getattr(outcome, "seconds", 0) or 0)
        record_speech(s, outcome)
        today = time.strftime("%Y-%m-%d")
        if today not in s.stats_days:
            s.stats_days.append(today)
        s.day_words[today] = s.day_words.get(today, 0) + count
        s.day_seconds[today] = s.day_seconds.get(today, 0.0) + float(getattr(outcome, "seconds", 0) or 0)
        app = getattr(target, "process", "") if target is not None and not isinstance(target, OwnField) else "Kyenote"
        s.app_usage[app] = s.app_usage.get(app, 0) + count
        if self.incognito():
            self.schedule_save()  # Incognito: counted in Insights, but no History entry or recording
            return
        entry = self.history.add("smart", text, app=app, language=outcome.language or "",
                                 route="smart", seconds=round(float(getattr(outcome, "seconds", 0) or 0), 1))
        entry.extra["instruction"] = instruction
        pcm = getattr(outcome, "pcm", b"") or b""
        if pcm:
            try:
                from kyenote.recordings import save_wav
                entry.extra["audio"] = save_wav(entry.id, "dictation", pcm,
                                                getattr(outcome, "sample_rate", 16000) or 16000, s.recordings_dir)
            except Exception:
                log.exception("could not save Smart Write audio")
        self.history.save()
        self.schedule_save()
        if self.main is not None:
            self.main.set_history(self.history.entries)

    def set_smart_write(self, enabled: bool) -> None:
        self.settings.smart_write = bool(enabled)
        self.hotkeys.set_bindings(self._engine_bindings())
        self.schedule_save()

    def _record_dictation(self, outcome, text: str, target) -> None:
        s = self.settings
        count = word_count(text)
        s.stats_words += count
        s.stats_dictation_seconds += outcome.seconds
        record_speech(s, outcome)
        today = time.strftime("%Y-%m-%d")
        if today not in s.stats_days:
            s.stats_days.append(today)
        s.day_words[today] = s.day_words.get(today, 0) + count
        s.day_seconds[today] = s.day_seconds.get(today, 0.0) + float(getattr(outcome, "seconds", 0) or 0)
        if getattr(outcome, "corrections", 0):
            s.dictionary_fixes += int(outcome.corrections)
        app = getattr(target, "process", "") if target is not None and not isinstance(target, OwnField) else "Kyenote"
        s.app_usage[app] = s.app_usage.get(app, 0) + count
        if self.incognito():
            self.schedule_save()  # Incognito: counted in Insights, but no History entry or recording
            return
        entry = self.history.add(
            "dictation", text, app=app, language=outcome.language or "", route=outcome.route,
            seconds=round(outcome.seconds, 1), raw_text=getattr(outcome, "raw", "") or "",
        )
        if getattr(outcome, "cleaned_by_sarvam", False):
            entry.extra["cleaned"] = True
            self.history.save()
        pcm = getattr(outcome, "pcm", b"") or b""
        if pcm:
            try:
                from kyenote.recordings import save_wav
                path = save_wav(entry.id, "dictation", pcm, getattr(outcome, "sample_rate", 16000) or 16000,
                                s.recordings_dir)
                entry.extra["audio"] = path
                self.history.save()
            except Exception:
                log.exception("could not save dictation audio")
        if s.always_save:
            entry.saved = True
            self.history.save()
        self.schedule_save()
        if self.main is not None:
            self.main.set_history(self.history.entries)

    # ================================================================ voice edit
    def _edit_selection(self, ctx: EditContext, text: str | None) -> None:
        ctx.selection = text if text is not None else ""
        ctx.selection_ready = True
        self._edit_step(ctx)

    def _edit_heard(self, ctx: EditContext, outcome) -> None:
        ctx.outcome = outcome if not isinstance(outcome, Exception) else DictationOutcome(
            error=SarvamError("protocol", "Couldn't understand the instruction."))
        self._edit_step(ctx)

    def _edit_step(self, ctx: EditContext) -> None:
        if ctx.done or ctx.outcome is None or not ctx.selection_ready:
            return
        ctx.done = True
        outcome = ctx.outcome
        if outcome.error is not None:
            if outcome.error.code == "cancelled":
                self.pill.hide_pill()
            else:
                self._error_message(outcome.error)
            return
        if outcome.empty or not outcome.text.strip():
            self.pill.show_message("Didn't catch the instruction. Hold the keys and say what to change.", "info", 3)
            return
        instruction = outcome.text.strip()
        if is_undo_command(instruction):
            self.undo_last_edit()
            return
        problem = refusal(ctx.field)
        if problem:
            self.pill.show_message(problem, "warn", 4)
            return
        target = choose_target(ctx.field, ctx.selection, self.last_paste)
        if target is None:
            self.pill.show_message("Select the text you want to change.", "info", 4)
            return
        self.pill.show_working("Editing…", f"“{instruction}”")
        editor = VoiceEditor(self.client)

        def work():
            return editor.edit(target.text, instruction)

        from kyenote.usage import tagged
        run_in_thread(tagged("edit", work), lambda result: self.ui(lambda: self._apply_edit(ctx, target, instruction, result)))

    def _current_field(self, ctx_field):
        if isinstance(ctx_field, OwnField):
            own = OwnField.focused()
            return own if own is not None and own.widget is ctx_field.widget else None
        fg = self.port.foreground()
        return ForeignField(fg) if same_field(ctx_field.fg, fg) else None

    def _apply_edit(self, ctx: EditContext, target: EditTarget, instruction: str, result) -> None:
        if isinstance(result, SarvamError):
            self._error_message(result)
            return
        if isinstance(result, Exception):
            self.pill.show_message(FAIL_MESSAGE, "error", 4)
            return
        if not result.ok:
            text = {"no_change": "That instruction didn't change anything.",
                    "find_missing": FAIL_MESSAGE}.get(result.reason, FAIL_MESSAGE)
            self.pill.show_message(text, "warn", 4)
            return
        self._replace(ctx.field, target.text, result.after, target.mode, lambda ok: self._edit_applied(
            ctx, target, instruction, result.after, ok))

    def _replace(self, ctx_field, old: str, new: str, mode: str, done) -> None:
        """Selects `old` in the field (unless it is the live selection) and puts `new` over it."""
        field = self._current_field(ctx_field)
        if field is None:
            if self._edit_copy_fallback(new, "focus_changed"):
                self.pill.show_message("The window changed. Copied: press Ctrl+V", "warn", 5, title="Copied")
            done(False)
            return
        if mode != "selection":
            selected = field.select_all() if mode == "field" else field.select(old)
            if not selected:
                if self._edit_copy_fallback(new, "select_failed"):
                    self.pill.show_message("Couldn't select the text to replace. Copied: press Ctrl+V", "warn", 5,
                                           title="Copied")
                done(False)
                return
        if isinstance(field, OwnField):
            field.insert(new)
            done(True)
            return

        def pasted(result: PasteResult) -> None:
            if not result.ok:
                self.pill.show_message(fallback_message(result), "warn", 5, title="Copied")
                done(False)
                return

            def verify() -> None:
                check = self._current_field(ctx_field)
                present = check.contains(new.strip()) if check is not None and new.strip() else None
                if present is False:
                    if self._edit_copy_fallback(new, "verify_failed"):
                        self.pill.show_message("The edit didn't land. Copied: press Ctrl+V", "warn", 5, title="Copied")
                    done(False)
                else:
                    done(True)

            QTimer.singleShot(250, verify)

        self.paste.insert(new, ctx_field.fg, pasted)

    def _edit_copy_fallback(self, new: str, reason: str) -> bool:
        """Voice Edit couldn't put its result in the field: copy it for Ctrl+V. In Incognito
        Mode nothing is copied (the field still has its old text); returns False then, after
        saying so on the pill."""
        if self.incognito():
            self.pill.show_message("Couldn't apply the edit here. Incognito Mode is on, so it wasn't copied either.",
                                   "warn", 5, title="Incognito")
            return False
        self.port.set_text(new)
        self._remember_clip(new, reason)
        return True

    def _edit_applied(self, ctx: EditContext, target: EditTarget, instruction: str, after: str, ok: bool) -> None:
        if not ok:
            return
        self._play_done_sound()
        field_id = ctx.field.field_id
        self.edit_history.push(field_id, target.text, after)
        self.last_paste = LastPaste(field_id, after.strip(), time.time())
        self.settings.edits_applied += 1
        kind = "edit"
        before = (target.text or "")[:20000]
        if self.incognito():
            # Incognito: the edit is applied (and can be undone), but not kept in History.
            self._record_edit_audio(ctx, None, merged=False)  # Insights counts only
            self.schedule_save()
            preview = after.strip().replace("\n", " ")
            self.pill.show_edited(self.settings.undo_seconds, preview[:120] + ("…" if len(preview) > 120 else ""))
            return
        if self.history.entries:
            last = self.history.entries[0]
            if last.kind == "dictation" and time.time() - last.created < 180:
                last.kind = "dictation_edit"
                last.before_text = last.text
                last.text = after
                last.extra["instruction"] = instruction
                self.history.save()
                kind = None
        target_entry = None if kind else self.history.entries[0]
        if kind:
            target_entry = self.history.add(
                "edit", after, before_text=before, instruction=instruction,
                app=getattr(ctx.fg, "process", "") or "Kyenote",
            )
            if self.settings.always_save:
                target_entry.saved = True
        self._record_edit_audio(ctx, target_entry, merged=not kind)
        self.history.save()
        self.schedule_save()
        if self.main is not None:
            self.main.set_history(self.history.entries)
        preview = after.strip().replace("\n", " ")
        self.pill.show_edited(self.settings.undo_seconds, preview[:120] + ("…" if len(preview) > 120 else ""))

    def _record_edit_audio(self, ctx, entry, merged: bool) -> None:
        """Keeps the spoken edit instruction (v3 dropped it) and counts the edit for Insights."""
        outcome = getattr(ctx, "outcome", None)
        seconds = float(getattr(outcome, "seconds", 0) or 0)
        s = self.settings
        today = time.strftime("%Y-%m-%d")
        if today not in s.stats_days:
            s.stats_days.append(today)
        s.day_edit_seconds[today] = s.day_edit_seconds.get(today, 0.0) + seconds
        s.day_edits[today] = s.day_edits.get(today, 0) + 1
        pcm = getattr(outcome, "pcm", b"") or b""
        if entry is None or not pcm:
            return
        try:
            from kyenote.recordings import save_wav
            path = save_wav(entry.id, "edit", pcm, getattr(outcome, "sample_rate", 16000) or 16000, s.recordings_dir)
            if path:
                entry.extra["edit_audio" if merged else "audio"] = path
        except Exception:
            log.exception("could not save voice-edit audio")

    def undo_last_edit(self) -> None:
        record = self.edit_history.last()
        if record is None:
            self.pill.show_message("Nothing to undo.", "info", 2)
            return
        own = OwnField.focused()
        if own is not None:
            ctx_field = own
        else:
            fg = self.port.foreground()
            ctx_field = ForeignField(fg)
        if ctx_field.field_id != record.field_id:
            self.pill.show_message("Go back to the field you edited to undo.", "info", 3)
            return
        self.pill.show_working("Undoing…")

        def done(ok: bool) -> None:
            if not ok:
                return
            self.edit_history.pop()
            self.last_paste = LastPaste(record.field_id, record.before.strip(), time.time())
            self.settings.edits_undone += 1
            self.schedule_save()
            self.pill.show_message("Undone", "ok", 1.5)

        self._replace(ctx_field, record.after, record.before, "last_paste", done)

    # ================================================================ read aloud
    def open_chooser(self) -> None:
        if self._blocked_reason():
            self.pill.show_message(self._blocked_reason(), "warn", 5)
            return
        self.chooser.popup()

        def modal(name: str) -> bool:
            if name in ("1", "2", "3", "4", "esc"):
                self.ui(lambda: self.chooser.key(name))
                if name == "esc":
                    self.hotkeys.modal = None
                return True
            return False

        self.hotkeys.modal = modal

    def _chooser_closed(self) -> None:
        """✕, Esc or the timeout closed the chooser: stop catching 1-4 / Esc."""
        self.hotkeys.modal = None

    def _on_chosen(self, value: str) -> None:
        self.chooser.hide()
        self.hotkeys.modal = None
        self.run_read_option(value)

    # The four Read Aloud options, shared by the chooser, the Mouse Orb, the tray and setup.
    READ_OPTIONS = ("selection", "area", "summary_selection", "summary_area")

    def run_read_option(self, value: str) -> None:
        if value == "selection":
            self.read_selection()
        elif value == "area":
            self.read_area_flow(summarize=False)
        elif value in ("summary_selection", "summary"):
            # "summary" is the old third option; it now means the selected text too.
            self.read_selection(summarize=True)
        elif value == "summary_area":
            self.read_area_flow(summarize=True)

    def _grab_selection(self, done) -> None:
        own = OwnField.focused()
        if own is not None:
            text = own.selection() or ""
            done(text)
            return
        fg = self.port.foreground()
        field = ForeignField(fg)
        if field.password:
            done("")
            return
        try:
            text = field.selection()
        except Exception:
            text = None
        if text:
            done(text)
            return
        self.port.copy_selection(lambda copied: done(copied or ""))

    def read_selection(self, summarize: bool = False, area_if_empty: bool = False) -> None:
        if self._blocked_reason() and (summarize or self.settings.tts_model != "piper"):
            self.pill.show_message(self._blocked_reason(), "warn", 5)
            return

        def got(text: str) -> None:
            if text.strip():
                self.start_read(text, "selection", summarize=summarize)
            elif area_if_empty:
                self.read_area_flow(summarize=summarize)
            else:
                # Nothing selected: never read stale clipboard text, never call Sarvam.
                self.pill.show_message(NO_SELECTION_MESSAGE, "info", 3)

        self._grab_selection(got)

    def read_area_flow(self, summarize: bool = False) -> None:
        from kyenote.ui.overlays import AreaPicker

        if self._blocked_reason() and self.settings.ocr_engine == "vision":
            self.pill.show_message(self._blocked_reason(), "warn", 5)
            return
        if self.area_picker is not None:
            return
        self.stop_reading()
        title = "Summarize an area" if summarize else "Read an area"

        def picked(image: QImage, rect: QRect) -> None:
            self.area_picker = None
            self._area_picked(image, rect, summarize)

        def cancelled() -> None:
            self.area_picker = None

        self.area_picker = AreaPicker(title, picked, cancelled)

    def _area_picked(self, image: QImage, rect: QRect, summarize: bool) -> None:
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice

        self.pill.show_working("Reading the screen…")
        image = image.convertToFormat(QImage.Format.Format_ARGB32)
        width, height = image.width(), image.height()
        bgra = bytes(image.constBits())[: width * height * 4] if image.bytesPerLine() == width * 4 else b"".join(
            bytes(image.constScanLine(y))[: width * 4] for y in range(height))
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        png = bytes(data)
        engine = self.settings.ocr_engine
        language = self.settings.tts_language if self.settings.tts_language != "auto" else self.settings.language
        if language == "auto":
            language = "en-IN"
        client = self.client if self.has_key() else None

        def work():
            return read_area(bgra, width, height, png, engine, client, language)

        def done(result) -> None:
            if isinstance(result, SarvamError):
                self._error_message(result)
                return
            if isinstance(result, Exception):
                self.pill.show_message("Couldn't read that area.", "error", 4)
                return
            if not result.text.strip():
                self.pill.show_message("No text found in that area.", "info", 3)
                return
            if summarize:
                self.start_read(result.text, "area", summarize=True)
            else:
                self.start_read(result.text, "area", blocks=result.blocks, rect=rect, scale=width / max(1, rect.width()))

        run_in_thread(work, lambda r: self.ui(lambda: done(r)))

    def _voice(self, language: str, model: str = "", speaker: str = "") -> VoiceChoice:
        from kyenote.languages import default_voice_for
        s = self.settings
        model = model or s.tts_model
        prons = list(s.pronunciations)
        if model == "piper":
            kind = speaker or s.tts_piper_voice
            return VoiceChoice("piper", kind, kind, s.tts_pace, prons)
        if model == "bulbul:v3":
            speaker = speaker or s.tts_voices_v3.get(language) or default_voice_for(language, "bulbul:v3")
            return VoiceChoice("bulbul:v3", speaker, speaker, s.tts_pace, prons)
        speaker = speaker or s.tts_voices.get(language) or default_voice_for(language, "bulbul:v4-flash")
        v3 = s.tts_voices_v3.get(language) or default_voice_for(language, "bulbul:v3")
        return VoiceChoice("bulbul:v4-flash", speaker, v3, s.tts_pace, prons)

    def _piper_kind(self, wanted: str) -> str:
        """The Piper voice to use: the wanted one if downloaded, else the other one, else ""."""
        from kyenote import offline
        for kind in (wanted, "female", "male"):
            if kind and offline.tts_installed(kind):
                return kind
        return ""

    def start_read(self, text: str, source: str, summarize: bool = False, blocks=None, rect=None,
                   scale: float = 1.0, language_override: str | None = None, translate_to: str | None = None,
                   voice: VoiceChoice | None = None) -> None:
        text = (text or "").strip()
        if not text:
            return
        model = voice.model if voice is not None else self.settings.tts_model
        note_extra = ""
        if model != "piper" and self._piper_kind(self.settings.tts_piper_voice):
            from kyenote.network import is_online
            if not is_online():
                model = "piper"
                voice = None
                note_extra = "Offline, so the Piper voice is reading (English only)"
        if model == "piper":
            wanted = voice.speaker if voice is not None else self.settings.tts_piper_voice
            kind = self._piper_kind(wanted)
            if not kind:
                self.pill.show_message(
                    f"The {wanted} Piper voice isn't downloaded yet. Get it in Settings, Offline models, "
                    "or switch Read Aloud back to Bulbul.", "warn", 6)
                return
            voice = self._voice("en-IN", "piper", kind)
            if (summarize or translate_to) and not self.has_key():
                self.pill.show_message(self._blocked_reason(), "warn", 5)
                return
        elif not self.has_key():
            self.pill.show_message(self._blocked_reason(), "warn", 5)
            return
        use_piper = model == "piper"
        self.stop_reading()
        self._read_counter += 1
        job_id = self._read_counter
        self.read = ReadState(job_id, title="Summary" if summarize else "Reading", voice=voice)
        self.pill.show_working("Summarising…" if summarize else ("Translating…" if translate_to else "Getting the voice ready…"))
        preferred = "en-IN" if use_piper else (language_override or self.settings.tts_language)
        client = self.client
        length = self.settings.summary_length

        def work():
            source_text = text
            if translate_to:
                source_text = llm.translate_for_reading(client, source_text, translate_to)
            summary = ""
            if summarize:
                summary = llm.summarize(client, source_text, length)
                source_text = summary
            lid_client = None if use_piper else client
            if blocks and not summarize and not translate_to:
                prepared, chunks = prepare_blocks([b["text"] for b in blocks], lid_client, preferred)
            else:
                prepared, chunks = prepare_text(source_text, lid_client, preferred), None
            if note_extra:
                prepared.note = note_extra
            return prepared, chunks, summary

        def done(result) -> None:
            if self.read is None or self.read.job_id != job_id:
                return
            if isinstance(result, SarvamError):
                self.read = None
                self._error_message(result)
                return
            if isinstance(result, Exception):
                self.read = None
                self.pill.show_message("Read aloud failed. Details are in the log.", "error", 4)
                return
            prepared, chunks, summary = result
            if use_piper and prepared.language != "en-IN":
                self.read = None
                self.pill.show_message("The Piper voice reads English only. Switch Read Aloud to Bulbul to hear "
                                       "this in its own language.", "warn", 6)
                return
            if prepared.unsupported:
                self.read = None
                self._pending_unsupported = (text, source, summarize)
                self.pill.show_choice(f"Bulbul can't speak {prepared.unsupported} yet",
                                      "Read it in another language?",
                                      [("Read in English", "English"), ("Read in Hindi", "Hindi")])
                return
            if not prepared.text.strip():
                self.read = None
                self.pill.show_message("Nothing to read.", "info", 2)
                return
            kind = "summary" if summarize else "read"
            extra = {"source": source, "language": prepared.language}
            if summarize:
                extra["original"] = text[:20000]
            if self.incognito():
                entry = None  # Incognito: read aloud, but no History entry and no saved audio
            else:
                entry = self.history.add(kind, summary or text, **extra)
                if self.settings.always_save:
                    entry.saved = True
                    self.history.save()
            if self.read is not None:
                self.read.entry_id = entry.id if entry is not None else ""
                self.read.pcm_parts = []
            self.settings.reads += 1
            today = time.strftime("%Y-%m-%d")
            if today not in self.settings.stats_days:
                self.settings.stats_days.append(today)
            self.settings.day_reads[today] = self.settings.day_reads.get(today, 0) + 1
            self.schedule_save()
            if self.main is not None:
                self.main.set_history(self.history.entries)
            if blocks and rect is not None:
                self.read.blocks = blocks
                self.read.blocks_rect = rect
                self.read.scale = scale
            self._play(job_id, prepared, chunks, note=prepared.note)

        run_in_thread(work, lambda r: self.ui(lambda: done(r)))

    def _on_pill_choice(self, value: str) -> None:
        pending = self._pending_unsupported
        self._pending_unsupported = None
        if not pending:
            return
        text, source, summarize = pending
        code = "en-IN" if value == "English" else "hi-IN"
        self.start_read(text, source, summarize=summarize, language_override=code, translate_to=value)

    def _play(self, job_id: int, prepared: PreparedText, chunks, note: str = "") -> None:
        state = self.read
        if state is None or state.job_id != job_id:
            return
        state.prepared = prepared
        self.player.start()

        def on_chunk(chunk: Chunk, pcm: bytes, rate: int) -> None:
            self.player.enqueue((job_id, chunk), pcm, rate)
            if state is not None:
                parts = getattr(state, "pcm_parts", None)
                if parts is not None:
                    parts.append((pcm, rate))

        def on_error(err: SarvamError) -> None:
            self.ui(lambda: self._read_error(job_id, err))

        voice = state.voice if state.voice is not None else self._voice(prepared.language)
        job = ReadJob(self.client, prepared, voice, on_chunk, on_error,
                      on_done=self.player.finish_when_empty, chunks=chunks)
        state.job = job
        title = state.title + (f" · {note}" if note else "")
        self._open_bar(title, job.chunks[0].text if job.chunks else "", voice.pace)
        job.start()

    def _read_error(self, job_id: int, err: SarvamError) -> None:
        if self.read is None or self.read.job_id != job_id:
            return
        self.stop_reading()
        self._error_message(err)

    def _chunk_started(self, tag) -> None:
        if not isinstance(tag, tuple) or self.read is None or tag[0] != self.read.job_id:
            return
        chunk: Chunk = tag[1]
        if self.read.blocks_rect is not None and 0 <= chunk.block < len(self.read.blocks):
            x, y, w, h = self.read.blocks[chunk.block]["box"]
            scale = self.read.scale or 1.0
            r = self.read.blocks_rect
            self.outline.show_rect(QRect(r.x() + int(x / scale), r.y() + int(y / scale),
                                         max(8, int(w / scale)), max(8, int(h / scale))))

    def _chunk_ended(self, tag) -> None:
        state = self.read
        if isinstance(tag, tuple) and state is not None and tag[0] == state.job_id and state.job is not None:
            state.job.chunk_played()

    def _read_finished(self) -> None:
        state = self.read
        if state is not None:
            self._store_read_audio(state)
        self.read = None
        self.outline.hide()
        self._close_bar()
        if self.pill.state == "reading":
            self.pill.hide_pill()
        if self.main is not None and self._history_player_id:
            self._history_player_id = ""
            self.main.set_playing("")

    def stop_reading(self) -> None:
        """Stops read aloud and recording playback (the playback bar's Close)."""
        state = self.read
        self.read = None
        if state is not None and state.job is not None:
            state.job.stop()
        if state is not None:
            self._store_read_audio(state)  # keep what was heard so far
        self.player.stop()
        self.outline.hide()
        self._close_bar()
        if self.pill.state in ("reading",) or (state is not None and self.pill.state == "working"):
            self.pill.hide_pill()
        if self._history_player_id:
            self._history_player_id = ""
            if self.main is not None:
                self.main.set_playing("")

    # ------------------------------------------------------------ playback bar
    def _playback_active(self) -> bool:
        return self.read is not None or bool(self._history_player_id)

    def _open_bar(self, title: str, text: str, pace: float) -> None:
        if self.pill.state in ("working", "reading"):
            self.pill.hide_pill()
        self.playbar.open(title, self._bar_html(text, 0.0), pace)
        self._bar_timer.start()

    def _close_bar(self) -> None:
        self._bar_timer.stop()
        self.playbar.close_bar()

    def _bar_html(self, text: str, fraction: float) -> str:
        from kyenote.readaloud import highlight_html
        from kyenote.ui import theme as th
        mark = "rgba(43, 179, 177, 0.35)" if th.P.name == "dark" else "rgba(117, 103, 255, 0.45)"
        return highlight_html(text.replace("\n", " "), fraction, "#FFFFFF", "#9095B8", mark)

    def _update_bar(self) -> None:
        if not self.playbar.isVisible():
            self._bar_timer.stop()
            return
        tag, fraction = self.player.current()
        text = ""
        if isinstance(tag, tuple) and len(tag) == 2:
            if tag[0] == "history":
                text = self._history_text
            elif isinstance(tag[1], Chunk):
                text = tag[1].text
        if text:
            self.playbar.set_text(self._bar_html(text, fraction))
        self.playbar.set_time(self.player.elapsed(), self.player.buffered(), self.player.complete)
        self.playbar.set_paused(self.player.paused)

    def seek_playback(self, seconds: float) -> None:
        if not self._playback_active():
            return
        self.player.seek(seconds)
        QTimer.singleShot(60, self._update_bar)

    def toggle_pause_reading(self) -> None:
        if not self._playback_active():
            return
        if self.player.paused:
            self.player.resume()
        else:
            self.player.pause()
        self.playbar.set_paused(self.player.paused)
        if self.main is not None and self._history_player_id:
            self.main.set_playing(self._history_player_id, self.player.paused)

    def cycle_speed(self) -> None:
        if self._history_player_id and self._history_pcm:
            paces = [0.75, 1.0, 1.25, 1.5, 1.75, 2.0]
            current = getattr(self, "_history_speed", 1.0)
            nxt = paces[(paces.index(current) + 1) % len(paces)] if current in paces else 1.0
            self._set_history_speed(nxt)
            return
        paces = list(PACES)
        current = self.settings.tts_pace
        nxt = paces[(paces.index(current) + 1) % len(paces)] if current in paces else 1.0
        self.settings.tts_pace = nxt
        if self.read is not None and self.read.job is not None:
            self.read.job.set_pace(nxt)  # applies from the next sentence group Bulbul sends
        self.playbar.set_speed(nxt)
        self.schedule_save()

    def _set_history_speed(self, speed: float) -> None:
        old = getattr(self, "_history_speed", 1.0) or 1.0
        self._history_speed = speed
        if not (self._history_player_id and self._history_pcm):
            return
        # Keep the listener at the same point in the recording.
        at_source = self.player.elapsed() * old
        paused = self.player.paused
        self._play_pcm(self._history_pcm, self._history_rate, self._history_player_id, speed,
                       start_at=at_source / speed, paused=paused)

    def play_sample(self, language: str, model: str, voice: str) -> None:
        samples = {
            "en-IN": "Hi, I'm your reading voice. I can read anything you select.",
            "hi-IN": "नमस्ते, मैं आपकी आवाज़ हूँ। आप जो भी चुनें, मैं पढ़ सकती हूँ।",
            "ta-IN": "வணக்கம், நான் உங்கள் குரல். நீங்கள் தேர்ந்தெடுப்பதை நான் படிப்பேன்.",
            "te-IN": "నమస్కారం, నేను మీ గొంతు.",
            "kn-IN": "ನಮಸ್ಕಾರ, ನಾನು ನಿಮ್ಮ ಧ್ವನಿ.",
            "ml-IN": "നമസ്കാരം, ഞാൻ നിങ്ങളുടെ ശബ്ദമാണ്.",
            "mr-IN": "नमस्कार, मी तुमचा आवाज आहे.",
            "bn-IN": "নমস্কার, আমি আপনার কণ্ঠ।",
            "gu-IN": "નમસ્તે, હું તમારો અવાજ છું.",
            "pa-IN": "ਸਤ ਸ੍ਰੀ ਅਕਾਲ, ਮੈਂ ਤੁਹਾਡੀ ਆਵਾਜ਼ ਹਾਂ।",
            "od-IN": "ନମସ୍କାର, ମୁଁ ଆପଣଙ୍କ ସ୍ୱର।",
        }
        if model == "piper":
            language = "en-IN"
        text = samples.get(language, samples["en-IN"])
        if model == "piper":
            choice = self._voice("en-IN", "piper", voice or self.settings.tts_piper_voice)
        else:
            v3 = voice if model == "bulbul:v3" else self.settings.tts_voices_v3.get(language, "shubh")
            choice = VoiceChoice(model, voice, v3, self.settings.tts_pace, list(self.settings.pronunciations))
        self.speak_text(text, language, choice, "Sample")

    def play_speaker_test(self, reply=None) -> None:
        """Setup's speaker test: plays the bundled "Hello, hello" clip on the default output.
        Needs no key and no internet (assets/audio/speaker-test.wav)."""
        from kyenote.resources import resource_path
        from kyenote.sarvam.client import wav_to_pcm16

        message = ""
        try:
            data = resource_path("audio", SPEAKER_TEST_WAV).read_bytes()
            pcm, rate, channels = wav_to_pcm16(data)
            if channels != 1:
                import numpy as np
                pcm = np.frombuffer(pcm, dtype="<i2").reshape(-1, channels).mean(axis=1).astype("<i2").tobytes()
            self.stop_reading()
            self.player.error = ""
            self.player.start()
            self.player.enqueue(("speaker_test",), pcm, rate)
            self.player.finish_when_empty()
            if reply is not None:
                # Audio output errors surface on the player thread; report them shortly after.
                QTimer.singleShot(900, lambda: self.player.error and reply(
                    "Couldn't play the test sound: no working speaker or headphones were found."))
        except Exception as exc:
            log.warning("speaker test failed: %s", exc)
            message = "Couldn't play the test sound. Check your speakers or headphones in Windows Sound settings."
        if reply is not None:
            reply(message)

    def speak_text(self, text: str, language: str, choice: VoiceChoice | None = None, title: str = "Sample") -> None:
        """Speaks a short text (voice samples, a pronunciation's Hear it). Not saved to History."""
        choice = choice or self._voice(language)
        if choice.model == "piper":
            kind = self._piper_kind(choice.speaker)
            if not kind:
                self.pill.show_message(f"Download the {choice.speaker} Piper voice in Settings first.", "warn", 4)
                return
            choice.speaker = kind
            choice.fallback_speaker = kind
        elif not self.has_key():
            self.pill.show_message(self._blocked_reason(), "warn", 5)
            return
        self.stop_reading()
        self._read_counter += 1
        job_id = self._read_counter
        self.read = ReadState(job_id, title=title)
        prepared = PreparedText(text, language, text)
        self.player.start()
        job = ReadJob(self.client, prepared, choice,
                      lambda chunk, pcm, rate: self.player.enqueue((job_id, chunk), pcm, rate),
                      lambda err: self.ui(lambda: self._read_error(job_id, err)),
                      self.player.finish_when_empty)
        self.read.job = job
        self._open_bar(title, text, choice.pace)
        job.start()

    def say_pronunciation(self, word: str, say: str) -> None:
        """Hear it: speaks the typed sound-alike the way Read Aloud will."""
        from kyenote.languages import dominant_script, SCRIPT_TO_TTS
        lang = self.settings.tts_language
        if lang == "auto" or self.settings.tts_model == "piper":
            script = dominant_script(say)
            lang = SCRIPT_TO_TTS.get(script, "en-IN") if script not in ("Latn", "Other", "") else "en-IN"
        self.speak_text(say, lang, self._voice(lang), f"How Kyenote will say “{word}”")

    # ================================================================ history and clipboard pages
    def history_action(self, action: str, entry_id: str) -> None:
        entry = next((e for e in self.history.entries if e.id == entry_id), None)
        if entry is None:
            return
        verb, _, arg = action.partition(":")
        if verb == "copy":
            QGuiApplication.clipboard().setText(entry.text)
            self.pill.show_message("Copied", "ok", 1.2)
        elif verb == "insert":
            QGuiApplication.clipboard().setText(entry.text)
            self.pill.show_message("Copied: click where it should go and press Ctrl+V", "info", 3)
        elif verb == "save":
            if entry.saved and time.time() - entry.created > 24 * 3600:
                self.history.delete(entry_id)
                self._refresh_history()
                return
            self.history.toggle_saved(entry_id)
        elif verb == "delete":
            from kyenote.recordings import delete_for
            delete_for(entry_id, self.settings.recordings_dir)
            self.history.delete(entry_id)
        elif verb == "play":
            self._play_history(entry)
        elif verb == "pause":
            self.toggle_pause_reading()
            return
        elif verb == "play_edit":
            self._play_history(entry, str(entry.extra.get("edit_audio") or ""), "Playing your voice edit")
            return
        elif verb == "retry":
            self._retry_transcription(entry)
            return
        elif verb == "undo_ai":
            showing = bool(entry.extra.get("showing_raw"))
            if showing:
                entry.text = entry.extra.get("display_text") or entry.text
                entry.extra["showing_raw"] = False
            elif entry.raw_text:
                entry.extra["display_text"] = entry.text
                entry.text = entry.raw_text
                entry.extra["showing_raw"] = True
            self.history.save()
        elif verb == "undo_edit":
            showing = bool(entry.extra.get("showing_before"))
            if showing:
                entry.text = entry.extra.get("display_text") or entry.text
                entry.extra["showing_before"] = False
            elif entry.before_text:
                entry.extra["display_text"] = entry.text
                entry.text = entry.before_text
                entry.extra["showing_before"] = True
            self.history.save()
        elif verb == "summarize":
            self._summarize_entry(entry)
            return
        elif verb == "translate":
            self._translate_entry(entry, arg)
            return
        elif verb == "read":
            self.start_read(entry.text, "history")
        elif verb == "voice":
            # "Read with a different voice": arg is model|language|speaker, for this one read only.
            model, _, rest = (arg or "").partition("|")
            language, _, speaker = rest.partition("|")
            if model:
                lang = language if language and language != "auto" else ""
                choice = self._voice(lang or "en-IN", model, speaker)
                self.start_read(entry.text, "history", language_override=lang or None, voice=choice)
            return
        elif verb == "delete_audio":
            from kyenote.recordings import delete_for
            delete_for(entry_id, self.settings.recordings_dir)
            entry.extra.pop("audio", None)
            self.history.save()
            self.pill.show_message("Voice note deleted.", "ok", 2)
        elif verb == "speed":
            try:
                speed = float(arg or 1.0)
            except ValueError:
                speed = 1.0
            self._set_history_speed(speed)
        self._refresh_history()

    def _refresh_history(self) -> None:
        if self.main is not None:
            self.main.set_history(self.history.entries)
        self.schedule_save()

    def clear_history(self) -> None:
        self.history.clear(unsaved_only=True)
        self._refresh_history()

    def clip_action(self, action: str, entry_id: str) -> None:
        entry = next((e for e in self.clips if e.id == entry_id), None)
        if entry is None:
            return
        if action == "copy":
            QGuiApplication.clipboard().setText(entry.text)
            self.pill.show_message("Copied", "ok", 1.2)
        else:
            self.clips = [e for e in self.clips if e.id != entry_id]
            save_entries(clipboard_path(self.directory), self.clips)
        if self.main is not None:
            self.main.set_clips(self.clips)


    # ================================================================ extras (theme, offline, history play)

    def _on_theme(self, name: str) -> None:
        if name not in ("light", "dark", "system"):
            name = "system"
        self.settings.theme = name
        self.schedule_save()
        self._apply_resolved_theme()
        self._sync_system_theme_watch()

    def _apply_resolved_theme(self) -> None:
        """Paint the resolved light/dark palette. settings.theme may be 'system'."""
        from kyenote.ui.theme import apply_theme, app_icon, resolve_theme

        resolved = resolve_theme(self.settings.theme)
        apply_theme(self.app, resolved)
        self.icon = app_icon()
        if self.tray is not None:
            self.tray.setIcon(self.icon)
        if self.main is not None:
            self.main.apply_theme_now(resolved)
        if self.onboarding is not None:
            self.onboarding.apply_theme_now(resolved)
        self._restyle_live_widgets()

    def _restyle_live_widgets(self) -> None:
        """Restyle widgets that outlive a theme switch (tray popup, orb, pills, bars)."""
        popup = getattr(self, "tray_popup", None)
        if popup is not None:
            try:
                popup.apply_theme()
            except Exception:
                log.exception("could not restyle the tray popup")
        menu = getattr(self, "tray_menu", None)
        if menu is not None:
            try:
                from kyenote.ui import theme as theme_mod
                theme_mod.restyle_widget(menu)
                menu.update()
            except Exception:
                log.exception("could not restyle the tray menu")
        for widget in (
            getattr(self, "pill", None),
            getattr(getattr(self, "pill", None), "mini", None),
            getattr(self, "bar", None),
            getattr(self, "playbar", None),
            getattr(self, "chooser", None),
            getattr(self, "outline", None),
        ):
            if widget is None:
                continue
            try:
                if hasattr(widget, "restyle"):
                    widget.restyle()
                elif hasattr(widget, "_apply_colors"):
                    widget._apply_colors()
                    widget.update()
                elif hasattr(widget, "update"):
                    widget.update()
            except Exception:
                log.exception("could not restyle a live overlay")

    def _setup_system_theme_watch(self) -> None:
        """When the preference is System default, follow Windows/Qt dark mode live."""
        self._system_theme_timer = QTimer(self)
        self._system_theme_timer.setInterval(3000)
        self._system_theme_timer.timeout.connect(self._poll_system_theme)
        try:
            hints = self.app.styleHints()
            if hints is not None and hasattr(hints, "colorSchemeChanged"):
                hints.colorSchemeChanged.connect(self._on_system_color_scheme)
        except Exception:
            log.exception("could not watch Qt colorSchemeChanged")
        self._sync_system_theme_watch()

    def _sync_system_theme_watch(self) -> None:
        timer = getattr(self, "_system_theme_timer", None)
        if timer is None:
            return
        if self.settings.theme == "system":
            timer.start()
        else:
            timer.stop()

    def _on_system_color_scheme(self, *args) -> None:
        self._apply_system_theme_if_needed()

    def _poll_system_theme(self) -> None:
        self._apply_system_theme_if_needed()

    def _apply_system_theme_if_needed(self) -> None:
        if self.settings.theme != "system":
            return
        from kyenote.ui import theme as theme_mod
        from kyenote.ui.theme import resolve_theme

        resolved = resolve_theme("system")
        if theme_mod.P.name == resolved:
            return
        self._apply_resolved_theme()

    def _on_recordings_dir(self, path: str) -> None:
        self.settings.recordings_dir = path
        self.schedule_save()
        self._refresh_disk()

    def _cleanup_recordings(self, sections: list) -> None:
        from kyenote.recordings import cleanup
        keep = {e.id for e in self.history.entries if e.saved or self.settings.always_save}
        removed = cleanup(keep, self.settings.recordings_dir, sections=list(sections or []))
        self.pill.show_message(f"Removed {removed} file(s)." if isinstance(removed, int) else "Cleanup finished.", "ok", 3)
        self._refresh_disk()
        if self.main is not None:
            self.main.refresh_stats()

    def _prune_recordings(self) -> None:
        from kyenote.recordings import cleanup
        s = self.settings
        keep = set()
        now = time.time()
        for e in self.history.entries:
            if e.saved or s.always_save or now - e.created < 24 * 3600:
                keep.add(e.id)
        cleanup(keep, s.recordings_dir)

    def _refresh_disk(self) -> None:
        try:
            from kyenote.recordings import disk_status
            status = disk_status(self.settings.recordings_dir)
        except Exception:
            return
        if self.main is not None:
            free = int(status.get("free") or 0)
            total = int(status.get("total") or 0)
            low = bool(status.get("low")) and total > 0
            full = total > 0 and free < 50 * 1024 * 1024
            if full:
                msg = "This disk is almost full. Clean up recordings from Insights, or change the recordings folder in Settings."
            elif low:
                msg = "This disk is running low. Clean up recordings from Insights when you can."
            else:
                msg = ""
            self.main.set_disk_low(low or full, msg)

    def _refresh_network(self) -> None:
        from kyenote.network import is_online
        from kyenote import offline as offline_mod
        online = is_online()
        has_model = bool(self.settings.offline_stt_model and offline_mod.stt_installed(self.settings.offline_stt_model))
        if self.main is not None:
            self.main.set_offline(not online, has_model)

    def _toast(self, text: str, kind: str = "ok") -> None:
        """A short confirmation on the pill and, if the main window is open, its status line."""
        try:
            self.pill.show_message(text, kind, 5)
        except Exception:
            pass
        if self.main is not None and hasattr(self.main, "show_notice"):
            try:
                self.main.show_notice(text, kind)
            except Exception:
                pass

    def _open_browser(self, url: str) -> bool:
        try:
            return bool(QDesktopServices.openUrl(QUrl(url)))
        except Exception:
            log.exception("could not open %s", url)
            return False

    def _send_mail_with_dialog(self, mailto_url: str, title: str, intro: str = "") -> None:
        """Show the address + Copy + Open in Gmail, instead of firing mailto: blindly."""
        from kyenote.ui.send_mail import ask_send_mail
        parent = self.main
        dlg = ask_send_mail(parent, title=title, mailto_url=mailto_url, intro=intro)
        if dlg is None:
            return
        if dlg.choice == "gmail":
            if self._open_browser(dlg.gmail_url()):
                self._toast("Gmail is open in your browser. Press Send there to deliver it.")
            else:
                self._toast("Couldn't open the browser. The address is in the form if you want to copy it.", "warn")
        elif dlg.choice == "mailto":
            if self._open_browser(dlg.mailto_url):
                self._toast("Your email app should be open. Press Send there to deliver it.")
            else:
                self._toast("No email app opened. Use Open in Gmail or copy the address.", "warn")

    def _send_feedback(self, category: str, area: str, diagnostics: bool) -> None:
        """Settings → Report something wrong: explain that the form opens in the browser
        and they still have to press Submit there. Mailto only if the browser won't open."""
        from kyenote.feedback import form_url, mailto_fallback, rating_form_ready
        from kyenote.ui.dialogs import confirm
        url = form_url(category, area or "Other", include_info=diagnostics, settings=self.settings)
        parent = self.main
        if url.startswith("mailto:"):
            self._send_mail_with_dialog(
                url, "Report something wrong",
                "There's no web form set, so this is ready to email to the developer.",
            )
            return
        ok = confirm(
            parent,
            "Report something wrong",
            "A short form will open in your browser, with the topic already filled in. "
            "Add any extra details, then press Submit on that page — Kyenote can't send it for you.",
            confirm_label="Open form",
            danger=False,
            extra_note=None,
        )
        if not ok:
            return
        if self._open_browser(url):
            self._toast("The form is open in your browser. Press Submit there to send it.")
        else:
            fallback = mailto_fallback(category, area or "Other", include_info=diagnostics)
            self._send_mail_with_dialog(
                fallback, "Report something wrong",
                "The browser couldn't be opened, so you can email the developer instead.",
            )

    def _send_rating(self, value: float, comment: str) -> None:
        """Rate Kyenote: if a Google Form is configured, open it like feedback;
        otherwise show the email (Copy / Open in Gmail) instead of a raw mailto:."""
        from kyenote.feedback import rating_form_ready, rating_mailto, rating_url
        from kyenote.ui.dialogs import confirm
        url = rating_url(value, comment)
        if url.startswith("mailto:") or not rating_form_ready():
            self._send_mail_with_dialog(
                rating_mailto(value, comment),
                "Send your rating",
                "Your rating is ready to email to the developer.",
            )
            return
        ok = confirm(
            self.main,
            "Rate Kyenote",
            "A short form will open in your browser, with your rating filled in. "
            "Press Submit on that page — Kyenote can't send it for you.",
            confirm_label="Open form",
            danger=False,
            extra_note=None,
        )
        if not ok:
            return
        if self._open_browser(url):
            self._toast("The form is open in your browser. Press Submit there to send it.")
        else:
            self._send_mail_with_dialog(
                rating_mailto(value, comment), "Send your rating",
                "The browser couldn't be opened, so you can email the developer instead.",
            )

    def open_meet_developer(self) -> None:
        """Say hi to developer: confirm the browser will open, and offer email as well."""
        from kyenote.feedback import DEFAULT_MAILTO, mailto_address
        from kyenote.ui.dialogs import AppDialog
        from kyenote.ui import widgets as w
        from kyenote.ui.main_window import DEVELOPER_URL, MEET_TEXT
        parent = self.main
        dlg = AppDialog(parent, MEET_TEXT, min_width=460, min_height=260, width=520, height=300)
        dlg.set_subtitle("Your browser will open a page to get in touch.")
        dlg.body.addWidget(w.muted(
            "If you'd rather email, you can send a message to "
            f"{mailto_address(DEFAULT_MAILTO)} instead.", 14))
        dlg.add_cancel()
        email_btn = w.outline("Email the developer")
        email_btn.clicked.connect(lambda: (dlg.done(2)))
        dlg.add_button(email_btn)
        open_btn = dlg.add_ok("Open page")
        result = dlg.exec()
        if result == 2:
            from kyenote.feedback import compose
            url = compose("other", "I'd like to get in touch.", attach_diagnostics=False, settings=self.settings)
            self._send_mail_with_dialog(url, "Email the developer",
                                        "A message to the developer, ready to send.")
            return
        if result != AppDialog.DialogCode.Accepted:
            return
        if self._open_browser(DEVELOPER_URL):
            self._toast("The page is open in your browser.")
        else:
            self._toast("Couldn't open the browser.", "warn")

    def _download_stt(self, model: str, replace: str = "") -> None:
        """Download one offline dictation model. Cancel stops it; a dropped connection pauses it
        (Retry resumes from where it stopped). `replace` is deleted once the new one is ready."""
        from kyenote import offline as offline_mod
        from kyenote.network import is_online

        key = f"stt:{model}"
        if replace:
            self._dl_replace[model] = replace
        replace = self._dl_replace.get(model, "")
        if key in self._dl_cancel and not self._dl_cancel[key].is_set() and key in self._dl_running:
            return  # already downloading
        if not is_online(force=True):
            # Retry while still offline fails at once, with the same paused state.
            self._dl_paused(key, "Still no internet. Connect, then press Retry.")
            return
        cancel = threading.Event()
        self._dl_cancel[key] = cancel
        self._dl_running.add(key)

        def work():
            def prog(fraction: float, k=key):
                self.ui(lambda f=fraction, kk=k: self._dl_progress(kk, f))

            return offline_mod.download_stt(model, progress=prog, cancel=cancel.is_set)

        def done(result):
            self._dl_running.discard(key)
            if isinstance(result, offline_mod.DownloadCancelled) or cancel.is_set():
                self._dl_replace.pop(model, None)
                self._dl_cancel.pop(key, None)
                if not offline_mod.stt_installed(model):
                    offline_mod.delete_stt(model)  # remove any partial files
                self._dl_set_row(key, installed=offline_mod.stt_installed(model), message="Download cancelled")
                return
            if isinstance(result, offline_mod.DownloadPaused):
                self._dl_paused(key, "No internet. Download paused.")
                return
            if isinstance(result, Exception):
                msg = str(result) or "Could not download the local model."
                self._dl_progress(key, -1.0, message=msg)
                self.pill.show_message(msg, "error", 5)
                return
            self._dl_cancel.pop(key, None)
            self.settings.offline_stt_model = model
            self._dl_progress(key, 1.0, message=str(result))
            old = self._dl_replace.pop(model, "")
            if old and old != model and offline_mod.stt_installed(old):
                # The user confirmed the switch up front; the old model goes only now that the new one works.
                offline_mod.delete_stt(old)
                self._dl_set_row(f"stt:{old}", installed=False)
            self.schedule_save()
            self._refresh_network()

        self._dl_progress(key, 0.0, message="Starting download…")
        run_in_thread(work, lambda r: self.ui(lambda: done(r)))

    def _switch_stt(self, model: str, old: str = "") -> None:
        self._download_stt(model, replace=old)

    def _cancel_download(self, key: str) -> None:
        event = self._dl_cancel.get(key)
        if event is not None:
            event.set()
        if key not in self._dl_running:
            # Paused (no thread running): clean up the partial files right away.
            from kyenote import offline as offline_mod
            kind, name = key.split(":", 1)
            self._dl_cancel.pop(key, None)
            if kind == "stt":
                self._dl_replace.pop(name, None)
                if not offline_mod.stt_installed(name):
                    offline_mod.delete_stt(name)
                self._dl_set_row(key, installed=offline_mod.stt_installed(name), message="Download cancelled")
            else:
                if not offline_mod.tts_installed(name):
                    offline_mod.delete_tts(name)
                self._dl_set_row(key, installed=offline_mod.tts_installed(name), message="Download cancelled")

    def _dl_paused(self, key: str, message: str) -> None:
        if self.main is not None and hasattr(self.main, "set_download_paused"):
            self.main.set_download_paused(key, message)

    def _dl_set_row(self, key: str, installed: bool, message: str = "") -> None:
        if self.main is not None and hasattr(self.main, "set_model_row"):
            self.main.set_model_row(key, installed=installed, message=message)

    def _delete_stt(self, model: str = "") -> None:
        from kyenote import offline as offline_mod
        target = model or self.settings.offline_stt_model or ""
        offline_mod.delete_stt(target)
        if self.settings.offline_stt_model == target:
            self.settings.offline_stt_model = ""
        if self.main is not None:
            self.main.set_model_row("stt:" + (target or ""), installed=False)
        self.schedule_save()
        self._refresh_network()

    def _download_tts(self, kind: str) -> None:
        from kyenote import offline as offline_mod
        from kyenote.network import is_online

        key = f"tts:{kind}"
        if key in self._dl_running:
            return
        if self._dl_cancel.get(key) is not None and not is_online(force=True):
            self._dl_paused(key, "Still no internet. Connect, then press Retry.")
            return
        cancel = threading.Event()
        self._dl_cancel[key] = cancel
        self._dl_running.add(key)

        def work():
            def prog(fraction: float, k=key):
                self.ui(lambda f=fraction, kk=k: self._dl_progress(kk, f))

            return offline_mod.download_tts(kind, progress=prog, cancel=cancel.is_set)

        def done(result):
            self._dl_running.discard(key)
            if isinstance(result, offline_mod.DownloadCancelled) or cancel.is_set():
                self._dl_cancel.pop(key, None)
                if not offline_mod.tts_installed(kind):
                    offline_mod.delete_tts(kind)
                self._dl_set_row(key, installed=offline_mod.tts_installed(kind), message="Download cancelled")
                if self.onboarding is not None and hasattr(self.onboarding, "tts_download_finished"):
                    self.onboarding.tts_download_finished(kind, False, "Download cancelled.")
                return
            if isinstance(result, offline_mod.DownloadPaused):
                self._dl_paused(key, "No internet. Download paused.")
                if self.onboarding is not None and hasattr(self.onboarding, "tts_download_finished"):
                    self.onboarding.tts_download_finished(kind, False, "No internet. Try again when you're online.")
                return
            self._dl_cancel.pop(key, None)
            if isinstance(result, Exception):
                msg = str(result) or "Could not download the offline voice."
                self._dl_progress(key, -1.0, message=msg)
                self.pill.show_message(msg, "error", 5)
                if self.onboarding is not None and hasattr(self.onboarding, "tts_download_finished"):
                    self.onboarding.tts_download_finished(kind, False, msg)
                return
            self.settings.offline_tts_voice = kind
            wanted = list(self.settings.offline_tts_wanted or [])
            if kind not in wanted:
                wanted.append(kind)
                self.settings.offline_tts_wanted = wanted
            self._dl_progress(key, 1.0, message=str(result))
            self.schedule_save()
            if self.onboarding is not None and hasattr(self.onboarding, "tts_download_finished"):
                self.onboarding.tts_download_finished(kind, True)
            if self.main is not None and hasattr(self.main, "_refresh_piper_note"):
                self.main._refresh_piper_note()

        self._dl_progress(key, 0.0, message="Starting download…")
        run_in_thread(work, lambda r: self.ui(lambda: done(r)))

    def _delete_tts(self, kind: str = "") -> None:
        from kyenote import offline as offline_mod
        target = kind or self.settings.offline_tts_voice or ""
        offline_mod.delete_tts(target)
        if self.settings.offline_tts_voice == target:
            self.settings.offline_tts_voice = ""
        wanted = [v for v in (self.settings.offline_tts_wanted or []) if v != target]
        self.settings.offline_tts_wanted = wanted
        if self.main is not None:
            self.main.set_model_row("tts:" + (target or ""), installed=False)
        self.schedule_save()

    def _dl_progress(self, key: str, fraction: float, message: str = "") -> None:
        if self.main is not None and hasattr(self.main, "set_download_progress"):
            self.main.set_download_progress(key, fraction, message)

    def _test_transformer(self, text: str) -> None:
        if text.startswith("__judge__"):
            parts = text.split("\n", 2)
            keyword = parts[1] if len(parts) > 1 else ""
            instruction = parts[2] if len(parts) > 2 else ""
            self._judge_magic(keyword, instruction)
            return
        session = self._new_session("dictate")

        def work():
            # Exactly the dictation pipeline after speech-to-text: Transformers
            # (built-ins, snippets, Magic Words), then dictionary fixes.
            out, _ = session.finish_text(text, text, online=True)
            return out

        def done(result):
            if self.main is None:
                return
            if isinstance(result, Exception):
                self.main.set_transformer_result(f"Could not run that: {result}", False)
            else:
                self.main.set_transformer_result(result or "(no change)")

        run_in_thread(work, lambda r: self.ui(lambda: done(r)))

    def _judge_magic(self, keyword: str, instruction: str) -> None:
        """Ask Sarvam whether a Magic Word is text-in/text-out. The window saves it only if accepted."""
        client = self.client

        def work():
            return llm.judge_magic_word(client, keyword, instruction)

        def done(result):
            if self.main is None:
                return
            if isinstance(result, Exception):
                msg = getattr(result, "message", "") or str(result) or "Sarvam didn't answer."
                self.main.magic_judged(keyword, False, f"Couldn't check it right now ({msg}). Your text is kept; try again.")
                return
            ok, reason = result
            self.main.magic_judged(keyword, bool(ok), reason)

        run_in_thread(work, lambda r: self.ui(lambda: done(r)))

    def _schedule_autolearn(self, target, inserted: str) -> None:
        """Best-effort: re-read the same field shortly after paste and learn a typo fix.

        Never for Kyenote's own boxes, never when the field holds other text, and
        only single-word, typo-like replacements (see dictionary.safe_autolearn_pairs).
        v3 learned garbage here ('my' -> an email plus 'HEY'), which then leaked
        into every later dictation.
        """
        if self.incognito():
            return  # Incognito: don't read the field back or learn words from what was typed
        if target is None or isinstance(target, OwnField):
            return
        if not getattr(self.settings, "auto_learn", True):
            return
        if not hasattr(target, "text"):
            try:
                target = ForeignField(target)
            except Exception:
                return
        field_id = getattr(target, "field_id", "")

        def check() -> None:
            try:
                from kyenote.dictionary import new_entry, safe_autolearn_pairs
                if field_id and self.port.foreground().field_id != field_id:
                    return
                after = target.text() or ""
                pairs = safe_autolearn_pairs(inserted, after)
                if not pairs:
                    return
                existing = {(e.get("misspelling") or "").casefold() for e in self.settings.dictionary}
                added = 0
                for src, dst in pairs:
                    if src.casefold() in existing:
                        continue
                    entry = new_entry("spelling", misspelling=src, correction=dst)
                    entry["auto"] = True
                    self.settings.dictionary = list(self.settings.dictionary) + [entry]
                    existing.add(src.casefold())
                    added += 1
                    self.settings.words_corrected += 1
                if added:
                    self.schedule_save()
                    if self.main is not None:
                        self.main._rebuild_dictionary()
            except Exception:
                log.debug("auto-learn skipped", exc_info=True)

        QTimer.singleShot(4000, lambda: self.ui(check))

    def _store_read_audio(self, state) -> None:
        entry_id = getattr(state, "entry_id", "") or ""
        parts = getattr(state, "pcm_parts", None) or []
        if not entry_id or not parts:
            return
        try:
            from kyenote.recordings import save_wav
            rate = parts[0][1]
            pcm = b"".join(p for p, r in parts if r == rate)
            path = save_wav(entry_id, "read", pcm, rate, self.settings.recordings_dir)
            if not getattr(state, "counted", False):
                state.counted = True
                today = time.strftime("%Y-%m-%d")
                seconds = len(pcm) / 2.0 / max(1, rate)
                self.settings.day_read_seconds[today] = self.settings.day_read_seconds.get(today, 0.0) + seconds
            entry = next((e for e in self.history.entries if e.id == entry_id), None)
            if entry is not None:
                entry.extra["audio"] = path
                self.history.save()
        except Exception:
            log.exception("could not save read-aloud audio")

    def _play_history(self, entry, path: str = "", title: str = "") -> None:
        if self._history_player_id == entry.id and not path and self.player.active:
            self.toggle_pause_reading()  # Play on the entry already loaded resumes it
            return
        path = path or entry.audio_path()
        if path and Path(path).is_file():
            import wave
            with wave.open(path, "rb") as fh:
                rate = fh.getframerate()
                pcm = fh.readframes(fh.getnframes())
            self._history_pcm = pcm
            self._history_rate = rate
            if title:
                self._history_title = title
            else:
                self._history_title = "Playing the read-aloud audio" if entry.kind in ("read", "summary") \
                    else "Playing recording"
            self._history_text = entry.text if not path or path == entry.audio_path() else \
                str(entry.extra.get("instruction") or entry.text)
            self._play_pcm(pcm, rate, entry.id, getattr(self, "_history_speed", 1.0))
            return
        if entry.kind in ("read", "summary"):
            self.pill.show_message("No saved audio for this entry, so it would need a new read-aloud call. The original audio was not kept.", "warn", 4)
            return
        self.pill.show_message("No recording is saved for this entry.", "info", 2)

    def _play_pcm(self, pcm: bytes, rate: int, entry_id: str, speed: float = 1.0,
                  start_at: float = 0.0, paused: bool = False) -> None:
        import numpy as np
        speed = speed or 1.0
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
        if speed != 1.0 and len(samples) > 1:
            new_len = max(1, int(len(samples) / max(0.25, min(speed, 2.0))))
            x = np.linspace(0, len(samples) - 1, new_len)
            samples = np.interp(x, np.arange(len(samples)), samples)
        out = samples.astype("<i2").tobytes()
        text = self._history_text
        title = getattr(self, "_history_title", "Playing recording")
        keep_pcm, keep_rate = self._history_pcm, self._history_rate
        self.stop_reading()
        self._history_pcm, self._history_rate, self._history_text = keep_pcm, keep_rate, text
        self.player.start()
        if paused:
            self.player.pause()
        self._history_player_id = entry_id
        self.player.enqueue(("history", entry_id), out, rate)
        self.player.finish_when_empty()
        if start_at > 0:
            self.player.seek(start_at)
        self._open_bar(title, text, speed)
        self.playbar.set_paused(paused)
        if self.main is not None:
            self.main.set_playing(entry_id, paused)

    def _retry_transcription(self, entry) -> None:
        if entry.kind == "smart":
            # The recording is the spoken instruction; transcribing it again would replace
            # the written text with the instruction.
            self.pill.show_message("Smart Dictate entries can't be retranscribed. Play the recording to hear what you asked.",
                                   "info", 3)
            return
        path = entry.audio_path()
        if not path or not Path(path).is_file():
            self.pill.show_message("No saved audio to retry.", "info", 2)
            return
        self.pill.show_working("Retrying transcription…")

        def work():
            data = Path(path).read_bytes()
            result = self.client.dictate_clip(data, language=self.settings.language, mode=self.settings.script_mode,
                                              style=self.settings.style(), vocabulary=self.settings.vocabulary())
            return result.text or ""

        def done(result):
            if isinstance(result, Exception):
                self._error_message(result) if isinstance(result, SarvamError) else self.pill.show_message("Retry failed.", "error", 3)
                return
            if entry.extra.get("showing_raw"):
                # The raw words were showing (after Undo AI edits); the new take replaces them.
                entry.extra["showing_raw"] = False
                entry.extra.pop("display_text", None)
            if not entry.raw_text:
                entry.raw_text = entry.text
            entry.text = result
            self.history.save()
            self._refresh_history()
            self.pill.show_message("Retranscribed. Use Undo AI edits in the menu to see the earlier words.", "ok", 3)

        run_in_thread(work, lambda r: self.ui(lambda: done(r)))

    def _summarize_entry(self, entry) -> None:
        if entry.kind == "summary" or entry.extra.get("showing_summary"):
            original = entry.extra.get("original") or entry.extra.get("display_text")
            if original:
                entry.text = original
                entry.extra["showing_summary"] = False
                if entry.kind == "summary":
                    # Keep kind; just show original text.
                    pass
                self.history.save()
                self._refresh_history()
            return
        self.pill.show_working("Summarising…")
        source = entry.text

        def work():
            return llm.summarize(self.client, source, self.settings.summary_length)

        def done(result):
            if isinstance(result, Exception):
                self.pill.show_message("Could not summarise.", "error", 3)
                return
            entry.extra["original"] = source
            entry.extra["display_text"] = source
            entry.extra["showing_summary"] = True
            entry.text = result
            self.history.save()
            self._refresh_history()
            self.pill.hide_pill()

        run_in_thread(work, lambda r: self.ui(lambda: done(r)))

    def _translate_entry(self, entry, code: str) -> None:
        from kyenote.languages import LANGUAGE_NAMES
        name = LANGUAGE_NAMES.get(code, code)
        self.pill.show_working(f"Translating into {name}…")
        source = entry.text

        def work():
            return llm.translate_for_reading(self.client, source, name)

        def done(result):
            if isinstance(result, Exception):
                self.pill.show_message("Could not translate.", "error", 3)
                return
            if "original" not in entry.extra:
                entry.extra["original"] = source
            entry.text = result
            entry.extra["translated_to"] = code
            self.history.save()
            self._refresh_history()
            self.pill.hide_pill()

        run_in_thread(work, lambda r: self.ui(lambda: done(r)))



# ==================================================================== single instance
class _NoBar:
    """Stands in for the Mouse Orb if it could not be created."""

    def isVisible(self) -> bool:
        return False

    def show_bar(self) -> None:
        pass

    def hide_bar(self) -> None:
        pass

    def keep_on_top(self) -> None:
        pass

    def place_at(self, _pos) -> None:
        pass


class SingleInstance:
    """QLockFile + a local socket so a second launch just opens the first one's window.
    On Windows a named mutex is also held (the installer checks it)."""

    def __init__(self, directory) -> None:
        from PySide6.QtCore import QLockFile

        self.lock = QLockFile(str(directory / "kyenote.lock"))
        self.lock.setStaleLockTime(0)
        self.server = None
        self.mutex = None
        self.name = f"Kyenote-{os.environ.get('USERNAME') or os.environ.get('USER') or 'user'}"

    def acquire(self) -> bool:
        self.signalled = False
        if not self.lock.tryLock(100):
            self.signalled = self._signal_existing()
            return False
        if sys.platform == "win32":
            import ctypes

            self.mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\Kyenote_SingleInstance")
        return True

    def listen(self, on_message) -> None:
        from PySide6.QtNetwork import QLocalServer

        QLocalServer.removeServer(self.name)
        self.server = QLocalServer()
        self.server.newConnection.connect(lambda: self._accept(on_message))
        self.server.listen(self.name)

    def _accept(self, on_message) -> None:
        conn = self.server.nextPendingConnection()
        if conn is not None:
            conn.readyRead.connect(lambda: (on_message(bytes(conn.readAll()).decode(errors="ignore")), conn.close()))

    def _signal_existing(self) -> bool:
        from PySide6.QtNetwork import QLocalSocket

        sock = QLocalSocket()
        sock.connectToServer(self.name)
        if sock.waitForConnected(1500):
            sock.write(b"show")
            sock.waitForBytesWritten(500)
            sock.disconnectFromServer()
            return True
        return False

    def owner_pid(self) -> int:
        try:
            ok, pid, _host, _app = self.lock.getLockInfo()
            return int(pid) if ok else 0
        except Exception:
            return 0


def main(splash=None) -> int:
    # With the start-up splash, `python -m kyenote` already made the QApplication.
    app = QApplication.instance() if splash is not None else None
    if app is None:
        from kyenote.splash import prepare_process
        prepare_process()
    configure_logging()
    install_excepthooks()
    if app is None:
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
        app = QApplication(sys.argv)
    step = (lambda v, txt="": splash.step(v, txt)) if splash is not None else (lambda v, txt="": None)
    step(45, "Getting ready…")
    app.setApplicationName("Kyenote")
    app.setQuitOnLastWindowClosed(False)
    from kyenote.ui.theme import apply_theme

    apply_theme(app)
    instance = SingleInstance(data_dir())
    if not instance.acquire():
        if splash is not None:
            splash.close()
        if instance.signalled:
            log.info("Kyenote is already running; asked it to show its window")
            return 0
        # Another Kyenote holds the lock but did not answer: say so instead of exiting silently.
        pid = instance.owner_pid()
        log.warning("Kyenote is already running (pid %s) but did not respond", pid or "?")
        from kyenote.startup import show_error

        show_error("Kyenote is already running",
                   "Another copy of Kyenote is already running"
                   + (f" (process {pid})" if pid else "") + " but did not respond.\n\n"
                   "Look for the Kyenote icon in the system tray (near the clock) and choose Open, "
                   "or end " + ("Kyenote.exe" if getattr(sys, "frozen", False) is True else "pythonw.exe")
                   + " in Task Manager and start Kyenote again.")
        return 0
    step(65, "Opening Kyenote…")
    controller = Controller(app)
    instance.listen(lambda _msg: controller.show_main())
    if splash is not None:
        step(100, "Ready")
        QTimer.singleShot(250, splash.close)
    code = app.exec()
    log.info("Kyenote exiting")
    return code
