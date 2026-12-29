"""Shared audio decoding, mixing, and windowing (mono float32, samples first)."""
from pathlib import Path
from math import gcd

import numpy as np
from scipy.signal import resample_poly
import soundfile as sf

AUDIO_EXTENSIONS = {".mp3", ".wav", ".ogg", ".flac", ".aif", ".aiff"}


def load_audio(path, sample_rate=16000):
    wave, source_rate = sf.read(str(path), dtype="float32", always_2d=True)
    if not len(wave) or not np.isfinite(wave).all():
        raise ValueError(f"Empty or non-finite audio: {path}")
    wave = wave.mean(axis=1)
    return resample_audio(wave, source_rate, sample_rate)


def resample_audio(wave, source_rate, target_rate):
    wave = np.asarray(wave, dtype=np.float32)
    if source_rate != target_rate:
        factor = gcd(int(source_rate), int(target_rate))
        wave = resample_poly(wave, target_rate // factor, source_rate // factor)
    return np.ascontiguousarray(wave, dtype=np.float32)


def add_at(destination, source, start):
    """Add at a sample offset, cropping safely at either boundary."""
    left, right = max(0, start), min(len(destination), start + len(source))
    if left < right:
        destination[left:right] += source[left - start:right - start]


def peak_limit(wave, peak=0.95):
    return wave * min(1.0, peak / max(float(np.abs(wave).max()), 1e-8))


def save_audio(path, wave, sample_rate):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() == ".mp3":
        sf.write(str(path), wave, sample_rate, format="MP3",
                 subtype="MPEG_LAYER_III", bitrate_mode="CONSTANT",
                 compression_level=0.5)
    elif path.suffix.lower() == ".wav":
        sf.write(str(path), wave, sample_rate, subtype="PCM_16")
    else:
        raise ValueError("Output must end in .mp3 or .wav")


def window_starts(length, window, hop):
    """Include short clips and a final, end-aligned window without duplicates."""
    if length <= 0 or window <= 0 or hop <= 0 or hop > window:
        raise ValueError("Need positive lengths and 0 < hop <= window")
    last = max(0, length - window)
    starts = list(range(0, last + 1, hop))
    if starts[-1] != last:
        starts.append(last)
    return starts


def fixed_window(wave, start, length):
    result = np.zeros(length, dtype=np.float32)
    chunk = wave[start:start + length]
    result[:len(chunk)] = chunk
    return result
