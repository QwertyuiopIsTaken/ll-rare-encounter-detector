import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import queue
from types import SimpleNamespace

import numpy as np
import torch

from encounter_detector.audio_utils import add_at, fixed_window, load_audio, save_audio, window_starts
from encounter_detector.cnn import CNNNetwork
from encounter_detector.features import AudioConfig, LogMel
from encounter_detector.inference import ShimmerDetector
from encounter_detector.live_detect import DetectionLatch, capture_loop
from encounter_detector.mix_audio import overlay, split_sources
from encounter_detector.train import calibrate_threshold, metrics
from encounter_detector.transition_dataset import read_manifest


class PipelineTests(unittest.TestCase):
    def test_overlay_adds_instead_of_concatenating(self):
        encounter = np.array([0.1, 0.2, 0.3, 0.1], dtype=np.float32)
        shimmer = np.array([0.1, 0.2], dtype=np.float32)
        np.testing.assert_allclose(overlay(encounter, shimmer, 10, offset=0.1),
                                   [0.1, 0.3, 0.5, 0.1])
        with self.assertRaises(ValueError):
            overlay(encounter, shimmer, 10, duration=0.1)

    def test_overlay_keeps_the_longest_tail_and_prevents_clipping(self):
        result = overlay(np.ones(4, dtype=np.float32), np.ones(6, dtype=np.float32), 10, offset=0.2)
        self.assertEqual(len(result), 8)
        self.assertLessEqual(float(np.abs(result).max()), 0.950001)
        self.assertGreater(result[-1], 0)
        result = np.zeros(4, dtype=np.float32)
        add_at(result, np.arange(4, dtype=np.float32), -2)
        np.testing.assert_array_equal(result, [2, 3, 0, 0])

    def test_mp3_roundtrip_and_resampling(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            path = Path(directory) / "sample.mp3"
            wave = (0.2 * np.sin(2 * np.pi * 1000 * np.arange(16000) / 16000)).astype(np.float32)
            save_audio(path, wave, 16000)
            decoded = load_audio(path, 16000)
            self.assertLess(abs(len(decoded) - len(wave)), 100)
            self.assertGreater(np.corrcoef(wave[:len(decoded)], decoded[:len(wave)])[0, 1], 0.95)
            self.assertAlmostEqual(len(load_audio(path, 8000)) / 8000, 1, places=2)

    def test_split_keeps_duplicates_together(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            paths = []
            for i in range(10):
                path = Path(directory) / f"{i}.ogg"
                path.write_bytes(str(i).encode())
                paths.append(path)
            duplicate = Path(directory) / "duplicate.ogg"
            duplicate.write_bytes(paths[0].read_bytes())
            paths.append(duplicate)
            splits = split_sources(paths, 42)
            self.assertEqual(splits[paths[0]], splits[duplicate])
            self.assertEqual(splits, split_sources(paths, 42))
            self.assertEqual({s for s, _ in splits.values()}, {"train", "validation", "test"})

    def test_manifest_rejects_source_leakage(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            path = Path(directory) / "manifest.json"
            rows = [{"path": "a.mp3", "label": 0, "split": s, "source_sha256": "same"}
                    for s in ("train", "validation")]
            path.write_text(json.dumps({"samples": rows}))
            with self.assertRaisesRegex(ValueError, "leakage"):
                read_manifest(path)

    def test_short_files_and_final_tail_are_covered(self):
        self.assertEqual(window_starts(3, 10, 2), [0])
        self.assertEqual(window_starts(15, 10, 2), [0, 2, 4, 5])
        np.testing.assert_array_equal(fixed_window(np.arange(3), 0, 5), [0, 1, 2, 0, 0])

    def test_calibration_uses_false_positives_and_ties(self):
        labels = [0, 0, 1, 1]
        scores = [0.1, 0.3, 0.7, 0.9]
        chosen = calibrate_threshold(labels, scores, 0)
        self.assertEqual(chosen["recall"], 1)
        self.assertEqual(chosen["false_positive_rate"], 0)
        self.assertAlmostEqual(chosen["threshold"], 0.5)
        tied = calibrate_threshold(labels, [0.5] * 4, 0)
        self.assertEqual(tied["recall"], 0)
        self.assertEqual(tied["fp"], 0)
        saturated = calibrate_threshold(labels, [1] * 4, 0)
        self.assertGreater(saturated["threshold"], 1)

    def test_latch_requires_consecutive_hits_and_rejects_silence(self):
        latch = DetectionLatch(0.8, hits=2)
        self.assertFalse(latch.update(0.9, 0.1))
        self.assertFalse(latch.update(0.1, 0.1))
        self.assertFalse(latch.update(0.99, 0))
        self.assertFalse(latch.update(0.9, 0.1))
        self.assertTrue(latch.update(0.9, 0.1))
        self.assertTrue(latch.update(0.1, 0))

    def test_capture_thread_downmixes_and_reports_overflow_without_hardware(self):
        stopped, errors = threading.Event(), queue.Queue()
        output = queue.Queue(maxsize=1)

        class FakeRecorder:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def record(self, numframes):
                return np.tile([[0.2, 0.4]], (numframes, 1))

        fake = SimpleNamespace(get_microphone=lambda *a, **k: SimpleNamespace(
            recorder=lambda **kwargs: FakeRecorder()))
        with patch.dict("sys.modules", {"soundcard": fake}):
            worker = threading.Thread(target=capture_loop,
                                      args=("fake-id", 48000, 10, output, stopped, errors))
            worker.start()
            worker.join(timeout=5)
        self.assertFalse(worker.is_alive())
        self.assertTrue(stopped.is_set())
        self.assertIsInstance(errors.get_nowait(), queue.Full)
        np.testing.assert_allclose(output.get_nowait(), np.full(10, 0.3))

    def test_checkpoint_reuses_exact_training_features(self):
        torch.set_num_threads(2)
        torch.manual_seed(42)
        config = AudioConfig(seconds=1)
        wave = np.random.default_rng(42).normal(0, 0.1, config.samples).astype(np.float32)
        model = CNNNetwork().eval()
        transform = LogMel(config)
        with torch.inference_mode():
            expected = model(transform(wave)).sigmoid().item()
            self.assertTrue(torch.isfinite(transform(np.zeros(config.samples, dtype=np.float32))).all())
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            path = Path(directory) / "model.pt"
            torch.save({"format_version": 1, "audio_config": config.to_dict(),
                        "model_state": model.state_dict(), "threshold": 0.8}, path)
            detector = ShimmerDetector(path, threads=2)
            self.assertAlmostEqual(expected, detector.probability(wave), places=6)
            save_audio(Path(directory) / "short.wav", wave[:2000], config.sample_rate)
            self.assertEqual(len(list(detector.predict_file(Path(directory) / "short.wav"))), 1)


if __name__ == "__main__":
    unittest.main()
