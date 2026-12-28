import queue
import threading
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import numpy as np

from encounters import EncounterOnset, EncounterPolicy, classify_name, parse_names, validate_scan_delay
from name_vision import read_name, vision_loop, vision_worker


class EncounterTests(unittest.TestCase):
    def test_scan_delay_leaves_time_to_verify_before_click(self):
        self.assertEqual(validate_scan_delay("1.2", 2.5), 1.2)
        self.assertEqual(validate_scan_delay(4, 5), 4)
        for value, click in ((2, 2.5), (0, 2.5), (4.1, 5), (float("nan"), 5)):
            with self.assertRaises(ValueError):
                validate_scan_delay(value, click)

    def test_scanning_never_starts_before_configured_transition_wait(self):
        clock, captures = [100.0], []
        stopped = threading.Event()
        requests, results = queue.Queue(), queue.Queue()
        requests.put((1, 100, 104))

        def wait(seconds):
            clock[0] += max(0, seconds)
            return stopped.is_set()

        class FakeScreen:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def grab(self, region):
                captures.append(clock[0])
                return np.zeros((20, 100, 4), dtype=np.uint8)

        class Results:
            def put(self, result):
                results.put(result)
                stopped.set()

        with patch.object(stopped, "wait", side_effect=wait), patch("name_vision.time.monotonic", side_effect=lambda: clock[0]), patch.dict("sys.modules", {"mss": SimpleNamespace(mss=FakeScreen)}), patch("name_vision.read_name", return_value=("Geklow", .99)):
            vision_loop({}, {}, parse_names("Geklow"), requests, Results(), stopped, None, 1.5)
        self.assertEqual(len(captures), 4)
        self.assertAlmostEqual(captures[0], 101.5)
        self.assertTrue(all(101.5 <= t < 104 for t in captures))
        self.assertEqual(results.get_nowait()[1], "ordinary")

    def test_no_click_without_an_encounter_and_exact_delay(self):
        policy = EncounterPolicy(5, False)
        self.assertEqual(policy.decide(100, True), "wait")
        policy.begin(100)
        self.assertEqual(policy.decide(104.8, True), "wait")
        self.assertEqual(policy.decide(105, True), "click")
        self.assertEqual(policy.decide(200, True), "wait")

    def test_single_click_and_pending_encounter_cannot_be_replaced(self):
        policy = EncounterPolicy(2.5, False)
        self.assertEqual(policy.begin(10), 1)
        self.assertIsNone(policy.begin(11))
        self.assertEqual(policy.decide(12.5, True), "click")
        self.assertIsNone(policy.begin(12.6))
        self.assertEqual(policy.begin(14), 2)

    def test_name_required_and_stale_approval_is_ignored(self):
        policy = EncounterPolicy(2.5)
        event = policy.begin(10)
        policy.verify(event - 1, "ordinary")
        self.assertEqual(policy.decide(12.5, True), "pause")
        policy.verify(event, "ordinary")
        self.assertEqual(policy.decide(12.5, True), "click")

    def test_name_verification_finishing_after_deadline_cannot_approve(self):
        policy = EncounterPolicy(2.5)
        event = policy.begin(10)
        policy.verify(event, "ordinary", 12.6)
        self.assertEqual(policy.decide(12.7, True), "pause")

    def test_suspected_shimmer_blocks_even_if_later_score_is_negative(self):
        policy = EncounterPolicy(2.5, False)
        policy.begin(10)
        self.assertEqual(policy.decide(11, False, suspicious=True), "wait")
        self.assertEqual(policy.decide(12.5, True), "pause")

    def test_late_or_backlogged_encounter_never_clicks(self):
        for now, fresh in ((13, True), (12.5, False)):
            policy = EncounterPolicy(2.5, False)
            policy.begin(10)
            self.assertEqual(policy.decide(now, fresh), "pause")

    def test_noise_needs_quiet_rearming_and_does_not_repeat_during_call(self):
        gate = EncounterOnset(-38)
        self.assertFalse(gate.update(0.1, 0))
        gate.update(0, 1)
        gate.update(0, 1.7)
        self.assertTrue(gate.update(0.1, 1.9))
        self.assertFalse(gate.update(0.1, 2.1))
        self.assertFalse(gate.update(0.1, 3))
        gate.update(0, 4)
        gate.update(0, 4.7)
        self.assertTrue(gate.update(0.1, 5))

    def test_names_are_normalized_and_unknown_is_not_ordinary(self):
        protected = parse_names("Pyramind, Duskit\nIKAZUNE")
        known = parse_names("Geklow\nPyramind")
        self.assertEqual(classify_name("PYRAMIND", .99, protected, known)[0], "legendary")
        self.assertEqual(classify_name("Pyrarnind", .7, protected, known)[0], "legendary")
        self.assertEqual(classify_name("Geklow", .99, protected, known)[0], "ordinary")
        for name, confidence in (("Geklow", .4), ("Gekl0w", .99), ("Unknown", .99), ("", 1)):
            self.assertEqual(classify_name(name, confidence, protected, known)[0], "unreadable")

    def test_ocr_wrapper_uses_single_line_recognition(self):
        def engine(image, **kwargs):
            self.assertFalse(kwargs["use_det"])
            self.assertFalse(kwargs["use_cls"])
            return [["Geklow", .99]], [0.04]
        self.assertEqual(read_name(engine, np.zeros((20, 100, 3))), ("Geklow", .99))

    def test_vision_requires_two_agreeing_reads_and_legendary_wins(self):
        def run(names):
            requests, results, stopped = queue.Queue(), queue.Queue(), threading.Event()
            requests.put((1, time.monotonic() - 1, time.monotonic() + 5))
            reads = iter(names)
            class FakeScreen:
                def __enter__(self): return self
                def __exit__(self, *args): return False
                def grab(self, region): return np.zeros((20, 100, 4), dtype=np.uint8)
            class Results:
                def put(self, result):
                    results.put(result)
                    stopped.set()
            def fake_read(*args): return next(reads), .99
            # Test result decisions without real scheduling waits.
            with patch.object(stopped, "wait", return_value=False), patch.dict("sys.modules", {"mss": SimpleNamespace(mss=FakeScreen)}), patch("name_vision.read_name", side_effect=fake_read):
                vision_loop({}, parse_names("Duskit"), parse_names("Geklow"), requests, Results(), stopped, None)
            return results.get_nowait()
        self.assertEqual(run(["Geklow"] * 4)[1:3], ("ordinary", "Geklow"))
        self.assertEqual(run(["Geklow", "Geklow", "Duskit"])[1], "legendary")
        self.assertEqual(run(["Geklow", "garbage", "Geklow", "garbage"])[1], "unreadable")

    def test_ocr_failure_becomes_error_result(self):
        results = queue.Queue()
        with patch("name_vision.vision_loop", side_effect=RuntimeError("bad capture")):
            vision_worker({}, {}, {}, queue.Queue(), results, threading.Event(), None)
        self.assertEqual(results.get_nowait()[1], "error")
