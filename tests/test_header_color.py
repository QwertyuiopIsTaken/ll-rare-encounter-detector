import importlib.util
from pathlib import Path
import queue
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from encounter_detector.header_color import purple_header_stats
from encounter_detector.name_vision import vision_loop

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@unittest.skipUnless(importlib.util.find_spec("cv2"), "Optional vision dependencies are not installed")
class HeaderColorTests(unittest.TestCase):
    def image(self, filename):
        import cv2
        return cv2.imread(str(FIXTURES / filename))

    def test_supplied_purple_and_blue_examples(self):
        self.assertTrue(purple_header_stats(self.image("corrupted-header.png"))["detected"])
        self.assertFalse(purple_header_stats(self.image("ordinary-header.png"))["detected"])

    def test_examples_with_dimmer_and_brighter_lighting(self):
        for factor in (0.5, 0.8, 1.2):
            for filename, expected in (("corrupted-header.png", True), ("ordinary-header.png", False)):
                with self.subTest(factor=factor, filename=filename):
                    image = np.clip(self.image(filename).astype(float) * factor, 0, 255).astype(np.uint8)
                    self.assertEqual(purple_header_stats(image)["detected"], expected)

    def test_white_text_dark_scenery_and_small_purple_decoration_are_not_enough(self):
        for image in (np.zeros((40, 200, 3), dtype=np.uint8), np.full((40, 200, 3), 255, dtype=np.uint8)):
            self.assertFalse(purple_header_stats(image)["detected"])
        blue = np.full((40, 200, 3), (200, 160, 40), dtype=np.uint8)
        blue[:, :20] = (200, 70, 150)
        self.assertFalse(purple_header_stats(blue)["detected"])

    def worker_result(self, image, enabled, read_names):
        requests, results, stopped = queue.Queue(), queue.Queue(), threading.Event()
        requests.put((1, 10, 14))
        class Screen:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def grab(self, region):
                return np.dstack([image, np.full(image.shape[:2], 255, dtype=np.uint8)])
        class Results:
            def put(self, row):
                results.put(row)
                stopped.set()
        with patch.object(stopped, "wait", return_value=False), patch("encounter_detector.name_vision.time.monotonic", return_value=13), patch.dict("sys.modules", {"mss": SimpleNamespace(mss=Screen)}), patch("encounter_detector.name_vision.read_name", return_value=("Kabunga", .99)) as read:
            vision_loop({}, {}, requests, Results(), stopped, None, enabled, read_names)
        return results.get_nowait(), read.call_count

    def test_purple_stops_without_ocr_or_a_stop_list(self):
        result, reads = self.worker_result(self.image("corrupted-header.png"), True, False)
        self.assertEqual(result[1], "corrupted")
        self.assertEqual(reads, 0)

    def test_disabled_toggle_does_not_stop_on_purple(self):
        result, reads = self.worker_result(self.image("corrupted-header.png"), False, True)
        self.assertEqual(result[1], "not_listed")
        self.assertEqual(reads, 1)

    def test_enabled_toggle_does_not_stop_on_blue(self):
        result, _ = self.worker_result(self.image("ordinary-header.png"), True, True)
        self.assertEqual(result[1], "not_listed")
