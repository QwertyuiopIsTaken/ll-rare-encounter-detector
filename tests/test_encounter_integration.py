"""Optional local smoke checks using the supplied audio/model and synthetic text."""
import importlib.util
from pathlib import Path
import unittest

import numpy as np

from encounter_detector.audio_utils import load_audio
from encounter_detector.encounters import EncounterOnset, EncounterPolicy, classify_name, parse_names
from encounter_detector.features import rms
from encounter_detector.inference import ShimmerDetector
from encounter_detector.live_detect import DetectionLatch
from encounter_detector.mix_audio import overlay

ROOT = Path(__file__).resolve().parents[1]


class EncounterIntegrationTests(unittest.TestCase):
    @unittest.skipUnless((ROOT / "saved_models/shimmer.pt").exists(), "Local trained model is not installed")
    def test_normal_call_clicks_once_and_shimmer_cancels_click(self):
        detector = ShimmerDetector(ROOT / "saved_models/shimmer.pt", threads=2)
        sr = detector.config.sample_rate
        normal = load_audio(ROOT / "encounter-sounds/Geklow-call.ogg", sr)
        rare = overlay(normal, load_audio(ROOT / "shimmer.mp3", sr), sr)
        for label, audio in (("normal", normal), ("rare", rare)):
            with self.subTest(label=label):
                stream = np.concatenate([np.zeros(sr * 2, dtype=np.float32), audio,
                                         np.zeros(sr * 6, dtype=np.float32)])
                gate, policy = EncounterOnset(), EncounterPolicy(4, False)
                latch, clicks, ended = DetectionLatch(detector.threshold), [], None
                for end in range(sr // 5, len(stream) + 1, sr // 5):
                    now = end / sr
                    block = stream[end - sr // 5:end]
                    wave = np.zeros(detector.config.samples, dtype=np.float32)
                    chunk = stream[max(0, end - len(wave)):end]
                    wave[-len(chunk):] = chunk
                    score = detector.probability(wave)
                    if latch.update(score, rms(wave)):
                        ended = "shimmer"
                        break
                    if gate.update(rms(block), now - 0.2):
                        policy.begin(now - 0.2)
                    action = policy.decide(now, score < detector.threshold, score >= detector.threshold)
                    if action == "click":
                        clicks.append(now)
                    if action == "pause":
                        ended = "paused"
                        break
                if label == "normal":
                    self.assertEqual(len(clicks), 1)
                    self.assertAlmostEqual(clicks[0], 6.0, places=1)
                else:
                    self.assertEqual(clicks, [])
                    self.assertEqual(ended, "shimmer")

    @unittest.skipUnless(importlib.util.find_spec("rapidocr_onnxruntime"), "OCR dependencies are not installed")
    def test_actual_ocr_reads_generated_names(self):
        from PIL import Image, ImageDraw, ImageFont
        from encounter_detector.name_vision import make_engine, read_name
        font_path = Path("C:/Windows/Fonts/arial.ttf")
        if not font_path.exists():
            self.skipTest("Synthetic OCR fixture uses a Windows font")
        engine = make_engine()
        for name in ("Geklow", "Duskit", "Pyramind", "Twilat"):
            with self.subTest(name=name):
                image = Image.new("RGB", (350, 80), "white")
                ImageDraw.Draw(image).text((10, 10), name, fill="black",
                                          font=ImageFont.truetype(str(font_path), 44))
                text, confidence = read_name(engine, np.asarray(image))
                outcome, _ = classify_name(text, confidence, parse_names("Duskit,Pyramind"))
                self.assertEqual(outcome, "legendary" if name in ("Duskit", "Pyramind") else "not_listed")
