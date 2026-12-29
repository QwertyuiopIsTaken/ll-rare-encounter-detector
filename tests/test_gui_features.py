import contextlib
import io
import json
from pathlib import Path
import queue
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from encounter_detector.detection_options import DetectionOptions
from encounter_detector.encounter_history import EncounterHistory
from encounter_detector.global_hotkeys import GlobalHotkeys, parse_hotkey
from encounter_detector.gui import AutomationGUI


class DetectionOptionTests(unittest.TestCase):
    def test_disabled_matching_and_color_still_read_name_for_logging(self):
        from encounter_detector import name_vision
        requests, results, stopped = queue.Queue(), queue.Queue(), __import__("threading").Event()
        requests.put((1, 0, 4, 1))
        class Screen:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def grab(self, region): return np.zeros((30, 100, 4), dtype=np.uint8)
        class Results:
            def put(self, row):
                results.put(row)
                stopped.set()
        with patch.object(stopped, "wait", return_value=False), patch("encounter_detector.name_vision.time.monotonic", return_value=3.5), patch.dict(sys.modules, {"mss": SimpleNamespace(mss=Screen)}), patch("encounter_detector.name_vision.read_name", return_value=("Duskit", .99)) as ocr, patch("encounter_detector.name_vision.classify_name") as match, patch("encounter_detector.name_vision.purple_header_stats") as color:
            name_vision.vision_loop({}, {"duskit": "Duskit"}, requests, Results(), stopped, None,
                                   detect_corrupted=False, read_names=True, match_names=False)
            ocr.assert_called_once()
            match.assert_not_called()
            color.assert_not_called()
        self.assertEqual(results.get_nowait()[1:3], ("not_listed", "Duskit"))

    def test_at_least_one_target(self):
        with self.assertRaises(ValueError): DetectionOptions(False, False, False).validate()
        for choices in ((True, False, False), (False, True, False), (False, False, True)):
            DetectionOptions(*choices).validate()

    def test_disabled_shimmer_does_not_load_model(self):
        with patch("encounter_detector.inference.ShimmerDetector") as model:
            self.assertIsNone(DetectionOptions(False, False, True).load_detector("missing.pt"))
            model.assert_not_called()

    def test_legacy_settings_migrate(self):
        options = DetectionOptions.from_settings({"verify_names": False, "detect_corrupted": True})
        self.assertEqual(options, DetectionOptions(False, True, True))

    def test_empty_name_list_rejected_only_when_name_target_on(self):
        with self.assertRaises(ValueError): DetectionOptions(True, False, False).validate({})
        DetectionOptions(False, True, False).validate({})

    def test_live_runner_keeps_ocr_but_skips_ai_and_ignores_old_flag(self):
        from encounter_detector import live_detect
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            folder = Path(directory)
            settings = folder / "automation.json"
            settings.write_text(json.dumps({"target_names": False, "detect_shimmer": False,
                "detect_corrupted": True, "stop_names": "1234", "name_region": {"left": 0, "top": 0, "width": 100, "height": 30}}))
            (folder / "STOP.json").write_text("old flag must not block start")
            class Chunks:
                count = 0
                def get(self, **kwargs):
                    self.count += 1
                    if self.count > 1: raise RuntimeError("test finished")
                    return time.monotonic(), np.zeros(9600, dtype=np.float32)
                def empty(self): return True
            queues = [queue.Queue(), queue.Queue(), Chunks(), queue.Queue()]
            speaker = SimpleNamespace(id="speaker", name="Fake speakers")
            soundcard = SimpleNamespace(all_speakers=lambda: [speaker], default_speaker=lambda: speaker)
            mouse = SimpleNamespace(FAILSAFE=True, onScreen=lambda *a: True, click=Mock())
            output = io.StringIO()
            args = ["live_detect.py", "--auto-run", "--click-position", "50", "50", "--settings", str(settings), "--event-dir", str(folder)]
            with patch.object(sys, "argv", args), patch.dict(sys.modules, {"soundcard": soundcard, "pyautogui": mouse}), patch("encounter_detector.live_detect.queue.Queue", side_effect=queues), patch("encounter_detector.live_detect.threading.Thread"), patch("encounter_detector.live_detect.make_engine") as ocr, patch("encounter_detector.inference.ShimmerDetector") as model, contextlib.redirect_stdout(output):
                with self.assertRaisesRegex(RuntimeError, "test finished"):
                    live_detect.main()
                model.assert_not_called()
                ocr.assert_called_once()
            self.assertIn('"score": null', output.getvalue())
            mouse.click.assert_not_called()
            self.assertTrue((folder / "STOP.json").exists())


class HistoryTests(unittest.TestCase):
    def test_rare_detected_before_an_onset_still_appears_in_history(self):
        history = EncounterHistory("unused")
        key = history.ingest({"event": "shimmer", "session_id": "a", "id": None, "time_unix": 25})
        self.assertEqual(history.rows[key]["status"], "Shimmer")
    def test_names_update_one_row_and_sessions_do_not_collide(self):
        history = EncounterHistory("unused")
        history.ingest({"event": "encounter", "session_id": "a", "id": 1, "time_unix": 10})
        history.ingest({"event": "name_checked", "session_id": "a", "id": 1, "name": "Igneol"})
        history.ingest({"event": "name_checked", "session_id": "a", "id": 1, "name": "unknown"})
        history.ingest({"event": "encounter", "session_id": "b", "id": 1, "time_unix": 20})
        self.assertEqual(len(history.rows), 2)
        self.assertEqual(history.rows["a:1"]["name"], "Igneol")
        self.assertEqual(history.rows["a:1"]["time"], 10)

    def test_clear_persists_without_deleting_journal(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            folder = Path(directory)
            journal = folder / "encounter_detector.encounters.jsonl"
            journal.write_text(json.dumps({"event": "encounter", "id": 1, "time_unix": 10}) + "\n")
            history = EncounterHistory(folder / "history.json")
            history.load(journal)
            self.assertEqual(len(history.rows), 1)
            history.clear()
            again = EncounterHistory(history.path)
            again.load(journal)
            self.assertEqual(again.rows, {})
            self.assertTrue(journal.exists())


class KeybindTests(unittest.TestCase):
    def test_parsing_and_duplicate_rejection(self):
        self.assertEqual(parse_hotkey("F6"), (0, 0x75))
        self.assertEqual(parse_hotkey("Ctrl+Alt+S"), (3, ord("S")))
        with self.assertRaises(ValueError): parse_hotkey("not a key")
        with self.assertRaises(ValueError): GlobalHotkeys(Mock()).apply("F6", "f6")

    def test_failed_rebind_restores_previous_keys(self):
        api = Mock()
        api.RegisterHotKey.return_value = True
        hotkeys = GlobalHotkeys(api)
        hotkeys.apply("F6", "F7")
        old = hotkeys.bindings.copy()
        api.RegisterHotKey.side_effect = [True, False, True, True]
        with self.assertRaises(ValueError): hotkeys.apply("F8", "F9")
        self.assertEqual(hotkeys.bindings, old)


class GUIEventTests(unittest.TestCase):
    def make_gui(self):
        gui = AutomationGUI.__new__(AutomationGUI)
        gui.history = EncounterHistory("unused")
        gui.status, gui.score, gui.countdown = Mock(), Mock(), Mock()
        gui.detected = gui.stopping = False
        gui.activity = "Waiting"
        return gui

    def test_fifteen_second_countdown_uses_backend_deadline(self):
        gui = self.make_gui()
        gui.handle_event({"event": "rare_alert", "close_at_unix": 1234, "auto_close_enabled": True})
        self.assertEqual(gui.exit_deadline, 1234)
        gui.countdown.set.assert_called_with("15 seconds")
        gui.handle_event({"event": "auto_exit_cancelled", "reason": "Mouse moved"})
        self.assertIsNone(gui.exit_deadline)

    def test_model_off_status_and_last_target_cannot_be_unchecked(self):
        gui = self.make_gui()
        gui.handle_event({"score": None, "noise_db": -40})
        self.assertIn("off", gui.score.set.call_args.args[0])
        gui.verify_names, gui.detect_shimmer, gui.detect_corrupted = Mock(), Mock(), Mock()
        for value in (gui.verify_names, gui.detect_shimmer, gui.detect_corrupted): value.get.return_value = False
        gui.target_status = Mock()
        gui.target_changed(gui.detect_shimmer)
        gui.detect_shimmer.set.assert_called_once_with(True)
