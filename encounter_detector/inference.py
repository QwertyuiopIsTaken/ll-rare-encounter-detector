"""Shared predictor and file timeline, including short clips and the final tail."""
import argparse
import json
from pathlib import Path

import numpy as np
import torch

from .audio_utils import fixed_window, load_audio, window_starts
from .cnn import CNNNetwork
from .features import AudioConfig, LogMel


class ShimmerDetector:
    def __init__(self, model_path, device="cpu", threshold=None, threads=4):
        torch.set_num_threads(threads)
        checkpoint = torch.load(model_path, map_location="cpu", weights_only=True)
        if checkpoint.get("format_version") != 1:
            raise ValueError("Use a new shimmer checkpoint, not the previous drum model")
        self.config = AudioConfig(**checkpoint["audio_config"])
        self.threshold = checkpoint["threshold"] if threshold is None else threshold
        if not np.isfinite(self.threshold) or self.threshold < 0:
            raise ValueError("Threshold must be finite and nonnegative")
        self.device = device
        self.model = CNNNetwork().to(device)
        self.model.load_state_dict(checkpoint["model_state"])
        self.model.eval()
        self.transform = LogMel(self.config).to(device).eval()

    def probability(self, wave):
        wave = np.asarray(wave, dtype=np.float32)
        if wave.shape != (self.config.samples,) or not np.isfinite(wave).all():
            raise ValueError("Expected finite mono audio matching the model window length")
        with torch.inference_mode():
            features = self.transform(torch.from_numpy(wave).to(self.device))
            return float(self.model(features).sigmoid().item())

    def predict_file(self, path, hop_seconds=0.2):
        wave = load_audio(path, self.config.sample_rate)
        hop = round(hop_seconds * self.config.sample_rate)
        for start in window_starts(len(wave), self.config.samples, hop):
            probability = self.probability(fixed_window(wave, start, self.config.samples))
            yield {"start_seconds": start / self.config.sample_rate,
                   "end_seconds": min(len(wave), start + self.config.samples) / self.config.sample_rate,
                   "score": probability, "shimmer": probability >= self.threshold}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("--model", type=Path, default=Path("saved_models/shimmer.pt"))
    parser.add_argument("--hop", type=float, default=0.2)
    parser.add_argument("--threshold", type=float)
    args = parser.parse_args()
    detector = ShimmerDetector(args.model, threshold=args.threshold)
    print(json.dumps({"threshold": detector.threshold, "window_seconds": detector.config.seconds}))
    for result in detector.predict_file(args.audio, args.hop):
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
