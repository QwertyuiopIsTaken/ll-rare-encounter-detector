"""Identical log-mel preprocessing for training, file prediction, and loopback."""
from dataclasses import asdict, dataclass

import numpy as np
import torch
import torchaudio
from torch import nn


@dataclass(frozen=True)
class AudioConfig:
    sample_rate: int = 16000
    seconds: float = 4.0
    n_fft: int = 512
    hop_length: int = 256
    n_mels: int = 64

    @property
    def samples(self):
        return round(self.sample_rate * self.seconds)

    def to_dict(self):
        return asdict(self)


class LogMel(nn.Module):
    def __init__(self, config):
        super().__init__()
        self.config = config
        self.mel = torchaudio.transforms.MelSpectrogram(
            sample_rate=config.sample_rate, n_fft=config.n_fft,
            hop_length=config.hop_length, n_mels=config.n_mels,
            f_min=80, f_max=config.sample_rate / 2, power=2)

    def forward(self, wave):
        wave = torch.as_tensor(wave, dtype=torch.float32)
        if wave.ndim == 1:
            wave = wave.unsqueeze(0)
        if wave.ndim != 2 or wave.shape[-1] != self.config.samples:
            raise ValueError("Expected [batch, fixed-window samples]")
        # Bounded relative dB; do not peak-normalize quiet/silent windows.
        mel = 10 * torch.log10(self.mel(wave).clamp_min(1e-10))
        reference = mel.amax(dim=(-2, -1), keepdim=True).clamp_min(-30)
        return ((mel - reference).clamp(-80, 0) / 40 + 1).unsqueeze(1)


def rms(wave):
    return float(np.sqrt(np.mean(np.square(wave, dtype=np.float64))))
