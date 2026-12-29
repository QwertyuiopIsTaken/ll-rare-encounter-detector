import json
from pathlib import Path
import queue
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from encounter_detector.name_vision import save_unknown_crop, vision_loop


class OCRDiagnosticTests(unittest.TestCase):
    def test_crop_is_exact_selected_image_and_metadata_has_encounter(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            image = np.full((12, 50, 3), (11, 30, 210), dtype=np.uint8)
            paths = save_unknown_crop(image, directory, 15, 0,
                                      {"left": 20, "top": 30, "width": 50, "height": 12}, "", 0)
            with Image.open(paths["crop_path"]) as saved:
                self.assertEqual(saved.size, (50, 12))
                self.assertEqual(saved.getpixel((0, 0)), (210, 30, 11))
            metadata = json.loads(Path(paths["diagnostic_path"]).read_text())
            self.assertEqual(metadata["id"], 15)
            self.assertEqual(metadata["ocr_text"], "")
            self.assertEqual(metadata["attempt"], 1)

    def test_unreadable_worker_result_contains_saved_crop_path(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            stopped = threading.Event()
            requests, results = queue.Queue(), queue.Queue()
            requests.put((15, 100, 104))
            class Screen:
                def __enter__(self): return self
                def __exit__(self, *args): return False
                def grab(self, region): return np.zeros((12, 50, 4), dtype=np.uint8)
            class Results:
                def put(self, row):
                    results.put(row)
                    stopped.set()
            with patch.object(stopped, "wait", return_value=False), patch("encounter_detector.name_vision.time.monotonic", return_value=103), patch.dict("sys.modules", {"mss": SimpleNamespace(mss=Screen)}), patch("encounter_detector.name_vision.read_name", return_value=("", 0)):
                vision_loop({}, {}, requests, Results(), stopped, None, False, True, directory)
            row = results.get_nowait()
            self.assertEqual(row[1], "unreadable")
            self.assertTrue(Path(row[4]["crop_path"]).exists())
