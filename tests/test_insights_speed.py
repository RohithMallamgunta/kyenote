"""Speaking speed must measure the voice input, independently of generated output."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from kyenote.dictation import DictationOutcome
from kyenote.history import History
from kyenote.settings import Settings, load_settings, save_settings
from kyenote.stats import record_speech, speaking_wpm
from tests.helpers import client_with
from tests.test_dictation import FakeRecorder, clip_handler, session


class SpeakingSpeedTests(unittest.TestCase):
    def test_speed_uses_untrimmed_capture_with_silence_skip_on_or_off(self):
        for skip in (True, False):
            with self.subTest(silence_skip=skip):
                recorder = FakeRecorder(seconds=2)
                recorder.pcm = b"\0\0" * 48000 + recorder.pcm + b"\0\0" * 48000
                take = session(client_with(clip_handler([])), recorder, silence_skip=skip)
                self.assertTrue(take.begin())
                outcome = take.finish()
                self.assertEqual(outcome.recording_seconds, 8)
                if skip:
                    self.assertLess(outcome.seconds, outcome.recording_seconds)
                else:
                    self.assertEqual(outcome.seconds, outcome.recording_seconds)
                settings = Settings()
                record_speech(settings, outcome)
                self.assertEqual(speaking_wpm(settings.stats_spoken_words, settings.stats_spoken_seconds), 15)

    def test_offline_capture_preserves_full_duration(self):
        recorder = FakeRecorder(seconds=2)
        recorder.pcm = b"\0\0" * 16000 + recorder.pcm
        take = session(client_with(clip_handler([])), recorder)
        with patch.object(take, "_use_offline", return_value=True), \
                patch("kyenote.offline.transcribe_pcm", return_value="hello friend"):
            self.assertTrue(take.begin())
            outcome = take.finish()
        self.assertEqual(outcome.route, "offline")
        self.assertEqual(outcome.recording_seconds, 3)
        settings = Settings()
        record_speech(settings, outcome)
        self.assertEqual(speaking_wpm(settings.stats_spoken_words, settings.stats_spoken_seconds), 40)

    def test_expanded_output_does_not_inflate_controller_speed(self):
        from kyenote.app import Controller

        # Four spoken words over two seconds can produce an arbitrarily long draft/snippet.
        outcome = DictationOutcome(raw="please write my introduction", seconds=0.5, recording_seconds=2)
        output = "generated " * 200
        for kind in ("dictation", "smart"):
            for private in (False, True):
                with self.subTest(kind=kind, incognito=private), tempfile.TemporaryDirectory() as directory:
                    controller = SimpleNamespace(
                        settings=Settings(), incognito=lambda: private, schedule_save=Mock(), main=None,
                        history=History(Path(directory) / "history.json"),
                    )
                    if kind == "dictation":
                        Controller._record_dictation(controller, outcome, output, None)
                    else:
                        Controller._record_smart(controller, outcome, outcome.raw, output, None)
                    settings = controller.settings
                    self.assertEqual(settings.stats_words, 200)
                    self.assertEqual(settings.stats_spoken_words, 4)
                    self.assertEqual(settings.stats_spoken_seconds, 2)
                    self.assertEqual(speaking_wpm(settings.stats_spoken_words, settings.stats_spoken_seconds), 120)
                    self.assertEqual(len(controller.history.entries), 0 if private else 1)

    def test_average_is_weighted_by_recording_duration(self):
        settings = Settings()
        record_speech(settings, DictationOutcome(raw="word " * 10, recording_seconds=5))
        record_speech(settings, DictationOutcome(raw="word " * 30, recording_seconds=30))
        self.assertAlmostEqual(speaking_wpm(settings.stats_spoken_words, settings.stats_spoken_seconds), 40 * 60 / 35)

    def test_missing_or_invalid_measurements_contribute_neither_counter(self):
        settings = Settings()
        for seconds in (0, -1, float("nan"), float("inf"), None):
            with self.subTest(seconds=seconds):
                record_speech(settings, SimpleNamespace(raw="hello world", recording_seconds=seconds))
        record_speech(settings, SimpleNamespace(raw="hello world", seconds=5))
        record_speech(settings, DictationOutcome(raw="", recording_seconds=5))
        self.assertEqual(settings.stats_spoken_words, 0)
        self.assertEqual(settings.stats_spoken_seconds, 0)
        self.assertEqual(speaking_wpm(0, 0), 0)

    def test_subsecond_take_is_measured_without_a_minute_rounding_error(self):
        self.assertEqual(speaking_wpm(1, 0.5), 120)

    def test_legacy_speed_is_replaced_and_new_counters_survive_reload(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            # The old formula displays 466 wpm for these existing counters.
            path.write_text(json.dumps({"stats_words": 2330, "stats_dictation_seconds": 300}), encoding="utf-8")
            settings = load_settings(path)
            self.assertEqual(speaking_wpm(settings.stats_spoken_words, settings.stats_spoken_seconds), 0)
            self.assertEqual(settings.stats_words, 2330)
            record_speech(settings, DictationOutcome(raw="word " * 20, recording_seconds=10))
            save_settings(path, settings)
            restored = load_settings(path)
            self.assertEqual(restored.stats_words, 2330)
            self.assertEqual(restored.stats_dictation_seconds, 300)
            self.assertEqual(restored.stats_spoken_words, 20)
            self.assertEqual(restored.stats_spoken_seconds, 10)
            self.assertEqual(speaking_wpm(restored.stats_spoken_words, restored.stats_spoken_seconds), 120)

    def test_home_and_insights_display_measured_speed_instead_of_output_ratio(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from kyenote.ui.main_window import MainWindow

        app = QApplication.instance() or QApplication([])
        settings = Settings(stats_words=2330, stats_dictation_seconds=300)
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"KYENOTE_DATA_DIR": directory}):
            window = MainWindow(settings, [], lambda: 0)
            try:
                self.assertEqual(window.ins_wpm.value.text(), "0")
                self.assertEqual(window.metric_wpm.value.text(), "0 wpm")
                record_speech(settings, DictationOutcome(raw="word " * 20, recording_seconds=10))
                window.refresh_stats()
                self.assertEqual(window.ins_wpm.value.text(), "120")
                self.assertEqual(window.metric_wpm.value.text(), "120 wpm")
                self.assertEqual(window.ins_words.value.text(), "2,330")
            finally:
                window.close()
                window.deleteLater()
                app.processEvents()
