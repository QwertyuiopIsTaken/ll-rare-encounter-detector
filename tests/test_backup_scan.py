from pathlib import Path
import queue
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from encounter_detector.encounters import ClickScanGate, EncounterPolicy, parse_names
from encounter_detector.name_vision import vision_loop


class BackupScanTests(unittest.TestCase):
    def test_first_click_completion_cannot_approve_backup(self):
        gate = ClickScanGate()
        gate.target(11, 1, 104)
        self.assertFalse(gate.should_request(103.49))
        self.assertTrue(gate.should_request(103.5))
        self.assertFalse(gate.should_request(103.7))
        gate.complete(11, 1)
        self.assertTrue(gate.done)
        gate.target(11, 2, 112)
        self.assertFalse(gate.done)
        gate.complete(11, 1)
        self.assertFalse(gate.done)
        gate.complete(10, 2)
        self.assertFalse(gate.done)
        gate.complete(11, 2)
        self.assertTrue(gate.done)

    def test_both_clicks_wait_for_scan_but_unreadable_completion_allows_click(self):
        policy = EncounterPolicy(4, backup_delay=8)
        policy.begin(100)
        self.assertEqual(policy.decide(104, True, scan_ready=False), "wait")
        self.assertEqual(policy.decide(104.1, True, scan_ready=True), "click")
        policy.clicked(104.1)
        self.assertEqual(policy.decide(112.1, True, scan_ready=False), "wait")
        self.assertEqual(policy.decide(112.2, True, scan_ready=True), "backup_click")

    def test_stalled_check_never_clicks(self):
        policy = EncounterPolicy(4)
        policy.begin(100)
        self.assertEqual(policy.decide(104.4, True, scan_ready=False), "pause")
        policy.clicked(105)
        self.assertEqual(policy.decide(113.4, True, scan_ready=False), "pause")

    def run_backup_scan(self, text, corrupted=False, filename=None):
        if corrupted:
            # Load native OpenCV outside the temporary sys.modules sandbox.
            import cv2
        clock, captures = [110.0], []
        requests, results, stopped = queue.Queue(), queue.Queue(), threading.Event()
        requests.put((11, 100, 112, 2))
        image = np.zeros((30, 150, 4), dtype=np.uint8)
        if filename:
            with Image.open(Path(__file__).parent / "fixtures" / filename) as source:
                rgb = np.asarray(source.convert("RGB"))
                image = np.dstack([rgb[:, :, ::-1], np.full(rgb.shape[:2], 255, dtype=np.uint8)])
        class Screen:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def grab(self, region):
                captures.append(clock[0])
                return image
        class Results:
            def put(self, row):
                results.put(row)
                if row[1] in ("legendary", "corrupted", "scan_complete"):
                    stopped.set()
        def wait(seconds):
            clock[0] += max(0, seconds)
            return stopped.is_set()
        with patch.object(stopped, "wait", side_effect=wait), patch("encounter_detector.name_vision.time.monotonic", side_effect=lambda: clock[0]), patch.dict("sys.modules", {"mss": SimpleNamespace(mss=Screen)}), patch("encounter_detector.name_vision.read_name", return_value=(text, .99)):
            vision_loop({}, parse_names("Duskit"), requests, Results(), stopped, None, corrupted)
        self.assertEqual(captures[0], 111.5)
        rows = []
        while not results.empty(): rows.append(results.get_nowait())
        self.assertTrue(all(row[4]["click_number"] == 2 for row in rows))
        return rows

    def test_backup_finds_protected_name_not_seen_before_first_click(self):
        rows = self.run_backup_scan("Duskit")
        self.assertEqual(rows[-1][1], "legendary")

    def test_backup_finds_purple_header(self):
        rows = self.run_backup_scan("", True, "corrupted-header.png")
        self.assertEqual(rows[-1][1], "corrupted")

    def test_unreadable_backup_scan_still_completes(self):
        rows = self.run_backup_scan("")
        self.assertEqual([row[1] for row in rows], ["unreadable", "unreadable", "scan_complete"])
