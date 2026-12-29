import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from encounter_detector.name_vision import read_name, save_unknown_crop
from encounter_detector.ocr_preprocess import crop_diagnosis

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class OCRPreprocessTests(unittest.TestCase):
    def test_real_failed_igneol_and_animation_crops_have_no_name_lettering(self):
        for filename in ("igneol-missing-header.png", "ability-transition-no-name.png"):
            with Image.open(FIXTURES / filename) as source:
                image = np.asarray(source.convert("RGB"))[:, :, ::-1].copy()
            diagnosis = crop_diagnosis(image)
            self.assertEqual(diagnosis["ocr_issue"], "no_bright_name_text")
            self.assertEqual(diagnosis["bright_text_fraction"], 0)

    def test_unknown_metadata_explains_missing_name_instead_of_generic_failure(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            image = np.zeros((41, 146, 3), dtype=np.uint8)
            paths = save_unknown_crop(image, directory, 11, 0, {}, "", 0)
            data = json.loads(Path(paths["diagnostic_path"]).read_text())
            self.assertEqual(data["ocr_issue"], "no_bright_name_text")
            self.assertIn("not be visible", data["reason"])

    def test_confident_read_does_not_repeat_ocr(self):
        engine = Mock(return_value=([["Igneol", .99]], [0.01]))
        self.assertEqual(read_name(engine, np.zeros((41, 146, 3), dtype=np.uint8)), ("Igneol", .99))
        self.assertEqual(engine.call_count, 1)

    def test_empty_scenery_does_not_get_enlarged_or_guessed(self):
        engine = Mock(return_value=([["", 0]], [0.01]))
        self.assertEqual(read_name(engine, np.zeros((41, 146, 3), dtype=np.uint8)), ("", 0))
        self.assertEqual(engine.call_count, 1)

    def test_uncertain_lettering_uses_only_one_original_ocr_pass(self):
        engine = Mock(return_value=([["Igneol", .6]], [0.01]))
        image = np.full((41, 146, 3), 200, dtype=np.uint8)
        self.assertEqual(read_name(engine, image), ("Igneol", .6))
        self.assertEqual(engine.call_count, 1)

    @unittest.skipUnless(importlib.util.find_spec("rapidocr_onnxruntime"), "Optional OCR dependencies")
    def test_real_header_examples_and_empty_scenery_stay_correct(self):
        from encounter_detector.name_vision import make_engine
        engine = make_engine()
        for filename, expected in (("corrupted-header.png", "Kabunga"),
                                   ("ordinary-header.png", "Mochibi"),
                                   ("igneol-missing-header.png", ""),
                                   ("ability-transition-no-name.png", "")):
            with Image.open(FIXTURES / filename) as source:
                image = np.asarray(source.convert("RGB"))[:, :, ::-1].copy()
            self.assertEqual(read_name(engine, image)[0], expected)
