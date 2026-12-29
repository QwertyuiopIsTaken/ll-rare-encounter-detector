import json
from pathlib import Path
import queue
import tempfile
import threading
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import numpy as np
from encounters import EncounterOnset, EncounterPolicy, EncounterJournal, classify_name, parse_names, scan_delay
from name_vision import read_name, vision_loop, vision_worker


class EncounterTests(unittest.TestCase):
    def test_ability_sound_during_post_click_cooldown_preserves_backup(self):
        policy = EncounterPolicy(4, backup_delay=8)
        policy.begin(10)
        self.assertEqual(policy.decide(14, True), "click")
        policy.clicked(14.1)
        # Reproduce the reported cancellation 0.18 seconds after clicking.
        self.assertIsNone(policy.begin(14.28))
        self.assertEqual(policy.last_rejection, "Post-click cooldown")
        self.assertAlmostEqual(policy.backup_due, 22.1)
        self.assertEqual(policy.decide(22.1, True), "backup_click")

    def test_pending_encounter_rejection_does_not_restart_timer(self):
        policy = EncounterPolicy(4)
        first = policy.begin(10)
        self.assertIsNone(policy.begin(12))
        self.assertEqual(policy.last_rejection, "Encounter already pending")
        self.assertEqual(policy.pending["id"], first)
        self.assertEqual(policy.next_due, 14)

    def test_accepted_sound_replaces_backup_with_pending_click(self):
        policy = EncounterPolicy(4, backup_delay=12)
        policy.begin(10)
        policy.decide(14, True)
        policy.clicked(14.1)
        self.assertEqual(policy.begin(16), 2)
        self.assertIsNone(policy.backup_due)
        self.assertEqual(policy.next_due, 20)
        self.assertEqual(policy.decide(20, True), "click")

    def test_default_backup_preserves_existing_eight_second_setting(self):
        policy = EncounterPolicy(4)
        policy.clicked(10)
        self.assertEqual(policy.next_due, 18)

    def test_backup_is_five_seconds_after_actual_first_click_and_does_not_chain(self):
        policy = EncounterPolicy(4, backup_delay=5)
        policy.begin(10)
        self.assertEqual(policy.decide(14, True), "click")
        policy.clicked(14.1)
        self.assertAlmostEqual(policy.next_due, 19.1)
        self.assertEqual(policy.decide(19, True), "wait")
        self.assertEqual(policy.decide(19.1, True), "backup_click")
        policy.clicked(19.1, backup=True)
        self.assertEqual(policy.decide(30, True), "wait")

    def test_new_encounter_at_backup_deadline_cancels_backup(self):
        policy = EncounterPolicy(4, backup_delay=5)
        policy.begin(10)
        policy.decide(14, True)
        policy.clicked(14)
        self.assertEqual(policy.begin(19), 2)
        self.assertEqual(policy.decide(19, True), "wait")
        self.assertEqual(policy.next_due, 23)

    def test_suspected_shimmer_or_stale_audio_cannot_dispatch_backup(self):
        policy = EncounterPolicy(4, backup_delay=5)
        policy.clicked(10)
        self.assertEqual(policy.decide(14, False, suspicious=True), "wait")
        self.assertIsNone(policy.backup_due)
        policy.clicked(10)
        self.assertEqual(policy.decide(15, False), "pause")
        policy.clicked(10)
        self.assertEqual(policy.decide(15.5, True), "pause")

    def test_cursor_must_be_ready_before_either_click(self):
        policy = EncounterPolicy(4, backup_delay=5)
        policy.begin(10)
        self.assertEqual(policy.decide(14, True, cursor_ready=False), "wait")
        self.assertEqual(policy.decide(14.2, True), "click")
        policy.clicked(14.2)
        self.assertEqual(policy.decide(19.2, True, cursor_ready=False), "wait")
        self.assertEqual(policy.decide(19.3, True), "backup_click")

    def test_delay_and_automatic_scan_time(self):
        self.assertEqual(scan_delay(4), 3)
        self.assertEqual(scan_delay(20), 19)
        for value in (3.9, 20.1, float("nan")):
            with self.assertRaises(ValueError): scan_delay(value)

    def test_no_click_without_onset_and_one_click_at_requested_time(self):
        policy = EncounterPolicy(20)
        self.assertEqual(policy.decide(100, True), "wait")
        self.assertEqual(policy.begin(100), 1)
        self.assertIsNone(policy.begin(101))
        self.assertEqual(policy.decide(119.9, True), "wait")
        self.assertEqual(policy.decide(120, True), "click")
        self.assertEqual(policy.decide(140, True), "wait")

    def test_unlisted_unreadable_and_missing_ocr_do_not_block_click(self):
        for outcome in ("not_listed", "unreadable", None):
            policy = EncounterPolicy(4, backup_delay=5)
            event = policy.begin(10)
            if outcome: policy.verify(event, outcome, 12.9)
            self.assertEqual(policy.decide(14, True), "click")

    def test_shimmer_and_late_or_backlogged_audio_still_block(self):
        for now, safe, suspicious in ((14, True, True), (14.5, True, False), (14, False, False)):
            policy = EncounterPolicy(4, backup_delay=5)
            policy.begin(10)
            self.assertEqual(policy.decide(now, safe, suspicious), "pause")
        policy = EncounterPolicy(4, backup_delay=5)
        event = policy.begin(10)
        policy.verify(event, "legendary")
        self.assertEqual(policy.decide(14, True), "pause")

    def test_stale_legendary_result_does_not_affect_next_encounter(self):
        policy = EncounterPolicy(4, backup_delay=5)
        policy.begin(10)
        policy.decide(14, True)
        event = policy.begin(15)
        policy.verify(event - 1, "legendary")
        self.assertEqual(policy.decide(19, True), "click")

    def test_noise_requires_quiet_and_does_not_repeat_during_call(self):
        gate = EncounterOnset()
        self.assertFalse(gate.update(.1, 0))
        gate.update(0, 1); gate.update(0, 1.7)
        self.assertTrue(gate.update(.1, 2))
        self.assertFalse(gate.update(.1, 2.2))

    def test_only_exact_normalized_stop_list_matches_stop(self):
        protected = parse_names("Pyramind, Duskit")
        self.assertEqual(classify_name("PYRAMIND", .99, protected), ("legendary", "Pyramind"))
        self.assertEqual(classify_name("Pyrarnind", .99, protected)[0], "not_listed")
        self.assertEqual(classify_name("UnknownAnimal", .3, protected), ("not_listed", "UnknownAnimal"))
        self.assertEqual(classify_name("", 0, protected), ("unreadable", ""))
        self.assertEqual(classify_name("Geklow", .99, {})[0], "not_listed")

    def test_ocr_wrapper_bypasses_full_image_detection(self):
        def engine(image, **kwargs):
            self.assertFalse(kwargs["use_det"])
            return [["Geklow", .99]], [.04]
        self.assertEqual(read_name(engine, np.zeros((20, 100, 3))), ("Geklow", .99))

    def test_vision_starts_exactly_one_second_before_click_and_logs_each_read(self):
        clock, captures = [100.0], []
        requests, results, stopped = queue.Queue(), queue.Queue(), threading.Event()
        requests.put((7, 100, 120))
        reads = iter([("NewAnimal", .99), ("", 0), ("Duskit", .99)])
        def wait(seconds):
            clock[0] += max(0, seconds)
            return stopped.is_set()
        class Screen:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def grab(self, region):
                captures.append(clock[0])
                return np.zeros((20, 100, 4), dtype=np.uint8)
        class Results:
            def put(self, row):
                results.put(row)
                if row[1] == "legendary": stopped.set()
        with patch.object(stopped, "wait", side_effect=wait), patch("name_vision.time.monotonic", side_effect=lambda: clock[0]), patch.dict("sys.modules", {"mss": SimpleNamespace(mss=Screen)}), patch("name_vision.read_name", side_effect=lambda *a: next(reads)):
            vision_loop({}, parse_names("Duskit"), requests, Results(), stopped, None)
        self.assertAlmostEqual(captures[0], 119)
        self.assertTrue(all(119 <= value < 120 for value in captures))
        self.assertEqual([results.get_nowait()[1] for _ in range(3)], ["not_listed", "unreadable", "legendary"])

    def test_journal_links_name_and_click_to_encounter_and_preserves_unknown(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            journal = EncounterJournal(Path(folder) / "encounters.jsonl")
            journal.begin(1)
            journal.name_read("not_listed", "NewAnimal")
            journal.name_read("unreadable", "")
            click = journal.record("run_clicked")
            self.assertEqual((click["id"], click["name"]), (1, "NewAnimal"))
            journal.begin(2)
            self.assertEqual(journal.record("shimmer")["name"], "unknown")
            rows = [json.loads(line) for line in journal.path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows[3]["name"], "NewAnimal")
            self.assertEqual(rows[-1]["id"], 2)

    def test_ocr_error_is_reported(self):
        results = queue.Queue()
        with patch("name_vision.vision_loop", side_effect=RuntimeError("capture failure")):
            vision_worker({}, {}, queue.Queue(), results, threading.Event(), None)
        self.assertEqual(results.get_nowait()[1], "error")
