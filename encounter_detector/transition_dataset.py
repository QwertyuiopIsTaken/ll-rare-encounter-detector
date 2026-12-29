"""Replacement for the previous music-transition dataset: labeled shimmer mixes."""
import json
from pathlib import Path

import torch
from torch.utils.data import Dataset

from .audio_utils import fixed_window, load_audio
from .features import LogMel


def read_manifest(path):
    path = Path(path).resolve()
    manifest = json.loads(path.read_text(encoding="utf-8"))
    seen = {}
    for row in manifest["samples"]:
        audio_path = (path.parent / row["path"]).resolve()
        if not audio_path.is_relative_to(path.parent):
            raise ValueError("Manifest audio must stay inside its dataset directory")
        if row["label"] not in (0, 1) or row["split"] not in ("train", "validation", "test"):
            raise ValueError("Invalid class or split in manifest")
        digest = row["source_sha256"]
        if digest in seen and seen[digest] != row["split"]:
            raise ValueError("Source leakage: an encounter appears in multiple splits")
        seen[digest] = row["split"]
    for split in ("train", "validation", "test"):
        if {r["label"] for r in manifest["samples"] if r["split"] == split} != {0, 1}:
            raise ValueError(f"{split} must contain both classes")
    return manifest


class ShimmerDataset(Dataset):
    def __init__(self, manifest_path, manifest, split, config):
        root = Path(manifest_path).resolve().parent
        self.rows = [r for r in manifest["samples"] if r["split"] == split]
        self.features = []
        transform = LogMel(config)
        with torch.inference_mode():
            for row in self.rows:
                wave = load_audio(root / row["path"], config.sample_rate)
                if abs(len(wave) - config.samples) > config.sample_rate * 0.05:
                    raise ValueError(f"Unexpected duration: {row['path']}")
                # clone outside inference_mode below so training can save activations.
                self.features.append(transform(fixed_window(wave, 0, config.samples))[0])
        self.features = torch.stack(self.features).clone()
        self.labels = torch.tensor([r["label"] for r in self.rows], dtype=torch.float32)

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        return self.features[index], self.labels[index]
