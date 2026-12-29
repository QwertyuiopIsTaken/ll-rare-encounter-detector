"""Local alarm playback with application-level gain and bounded streaming."""
from dataclasses import dataclass
import math
from pathlib import Path
import threading
import time

import numpy as np


@dataclass(frozen=True)
class AlarmSettings:
    alarm_seconds: float = 5
    close_seconds: float = 15
    volume_percent: float = 100
    audio_path: str = ""

    @classmethod
    def from_settings(cls, settings):
        return cls(float(settings.get("alarm_seconds", 5)), float(settings.get("close_delay", 15)),
                   float(settings.get("alarm_volume", 100)), str(settings.get("alarm_audio") or ""))

    def validate(self, check_file=True):
        if any(not math.isfinite(value) or value < 5 for value in (self.alarm_seconds, self.close_seconds)):
            raise ValueError("Alarm duration and total time before closing must each be at least 5 seconds.")
        if self.alarm_seconds > self.close_seconds:
            raise ValueError("Alarm duration cannot be longer than the total time before closing.")
        if not math.isfinite(self.volume_percent) or not 0 <= self.volume_percent <= 100:
            raise ValueError("Alarm volume must be between 0 and 100 percent.")
        if check_file and self.audio_path:
            import soundfile as sf
            if not Path(self.audio_path).is_file():
                raise ValueError("The selected alarm audio file is missing. Select it again or use the default beep.")
            try:
                info = sf.info(self.audio_path)
                if info.frames <= 0:
                    raise ValueError("The selected alarm audio file is empty.")
            except (OSError, RuntimeError) as exc:
                raise ValueError(f"Cannot read alarm audio: {exc}") from exc


def apply_volume(wave, percent):
    return np.clip(np.asarray(wave, dtype=np.float32) * (percent / 100), -1, 1).astype(np.float32)


def default_beep(start, frames, sample_rate):
    t = (start + np.arange(frames)) / sample_rate
    phase = np.remainder(t, .25)
    envelope = np.minimum(np.clip(phase / .005, 0, 1), np.clip((.15 - phase) / .005, 0, 1))
    return (0.35 * np.sin(2 * np.pi * 1000 * t) * envelope).astype(np.float32)


def audio_chunks(settings, source=None, sample_rate=44100):
    """Yield exactly the configured duration, looping short custom files."""
    total, position = round(settings.alarm_seconds * sample_rate), 0
    size = max(1, sample_rate // 10)
    while position < total:
        frames = min(size, total - position)
        if source is None:
            wave = default_beep(position, frames, sample_rate)
        else:
            pieces, remaining = [], frames
            while remaining:
                piece = source.read(remaining, dtype="float32", always_2d=True)
                if not len(piece):
                    source.seek(0)
                    piece = source.read(remaining, dtype="float32", always_2d=True)
                    if not len(piece):
                        raise ValueError("Alarm audio file is empty")
                pieces.append(piece.mean(axis=1))
                remaining -= len(piece)
            wave = np.concatenate(pieces)
            if not np.isfinite(wave).all():
                raise ValueError("Alarm audio contains non-finite samples")
        yield apply_volume(wave, settings.volume_percent)
        position += frames


def start_alarm(settings, stop=None, done=None):
    # Reopening a deleted/unreadable custom file is a playback failure, so the
    # countdown can cancel closing instead of crashing the notification path.
    settings.validate(check_file=False)
    failed = threading.Event()
    # SoundCard initializes COM on its first importing thread. Import on the
    # caller (normally the GUI/main thread) before initializing the worker:
    # its Windows backend incorrectly rejects S_FALSE from a second COM init.
    try:
        import soundcard as sc
    except Exception:
        failed.set()
        if done is not None:
            done.set()
        return failed

    def play():
        com = None
        source = None
        try:
            import os
            if os.name == "nt":
                import ctypes
                com = ctypes.WinDLL("ole32")
                com.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
                com.CoInitializeEx.restype = ctypes.c_long
                if com.CoInitializeEx(None, 0) < 0:
                    com = None
                    raise OSError("Could not initialize alarm audio thread")
            if settings.audio_path:
                import soundfile as sf
                source = sf.SoundFile(settings.audio_path)
            rate = source.samplerate if source is not None else 44100
            speaker = sc.default_speaker()
            if speaker is None:
                raise RuntimeError("No playback device found")
            # Pace small blocks instead of queuing the whole alarm in the driver.
            started, submitted = time.monotonic(), 0
            with speaker.player(samplerate=rate, blocksize=max(1, rate // 10)) as player:
                for block in audio_chunks(settings, source, rate):
                    if stop is not None and stop.is_set():
                        break
                    player.play(block)
                    submitted += len(block)
                    delay = max(0, started + submitted / rate - time.monotonic())
                    if stop is not None:
                        if stop.wait(delay):
                            break
                    else:
                        time.sleep(delay)
        except Exception:
            failed.set()
        finally:
            try:
                if source is not None:
                    source.close()
                if com is not None:
                    com.CoUninitialize()
            finally:
                if done is not None:
                    done.set()

    threading.Thread(target=play, daemon=True).start()
    return failed
