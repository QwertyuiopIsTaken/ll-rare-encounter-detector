"""Monitor Windows speaker loopback and emit a latched, cooperative stop signal."""
import argparse
from collections import deque
import ctypes
import json
import os
from pathlib import Path
import queue
import threading
import time

import numpy as np

from audio_utils import resample_audio, save_audio
from features import rms
from inference import ShimmerDetector
from run_automation import FixedClickPolicy, select_click_position, validate_interval


class DetectionLatch:
    def __init__(self, threshold, hits=2, min_rms=1e-5):
        if hits < 1 or min_rms < 0:
            raise ValueError("hits must be positive and min-rms nonnegative")
        self.threshold, self.hits, self.min_rms = threshold, hits, min_rms
        self.consecutive = 0
        self.triggered = False

    def update(self, score, level):
        self.consecutive = self.consecutive + 1 if score >= self.threshold and level >= self.min_rms else 0
        self.triggered = self.triggered or self.consecutive >= self.hits
        return self.triggered


def capture_loop(device_id, sample_rate, frames, output, stopped, errors):
    # Construct recorder in its own thread (WASAPI/COM is thread-affine).
    com_library = None
    try:
        if os.name == "nt":
            # SoundCard initializes COM only on its importing thread.
            library = ctypes.WinDLL("ole32")
            library.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            library.CoInitializeEx.restype = ctypes.c_long
            result = library.CoInitializeEx(None, 0)
            if result < 0:
                raise OSError(f"Could not initialize capture thread COM: {result:#x}")
            com_library = library
        import soundcard as sc
        microphone = sc.get_microphone(device_id, include_loopback=True)
        # Record all native channels, then downmix. Single-channel WASAPI is unreliable.
        with microphone.recorder(samplerate=sample_rate) as recorder:
            while not stopped.is_set():
                data = recorder.record(numframes=frames)
                if not np.isfinite(data).all():
                    raise RuntimeError("Loopback returned non-finite audio")
                output.put_nowait(data.mean(axis=1).astype(np.float32))
    except Exception as exc:
        errors.put(exc)
        stopped.set()
    finally:
        if com_library is not None:
            com_library.CoUninitialize()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=Path("saved_models/shimmer.pt"))
    parser.add_argument("--list-devices", action="store_true")
    parser.add_argument("--speaker", help="Exact output device id from --list-devices")
    parser.add_argument("--capture-rate", type=int, default=48000)
    parser.add_argument("--hop", type=float, default=0.2)
    parser.add_argument("--hits", type=int, default=2, help="Consecutive positive windows before stop")
    parser.add_argument("--threshold", type=float)
    parser.add_argument("--min-rms", type=float, default=1e-5)
    parser.add_argument("--stop-file", type=Path, default=Path("runtime/STOP.json"))
    parser.add_argument("--event-audio", type=Path, default=Path("runtime/detected.wav"))
    parser.add_argument("--auto-run", action="store_true", help="Click a user-selected position while shimmer is absent")
    parser.add_argument("--click-position", nargs=2, type=int, metavar=("X", "Y"), help="Use coordinates instead of the click-to-select overlay")
    parser.add_argument("--run-delay", type=float, default=2.5, help="Seconds between clicks, and listening delay after a suspicion")
    args = parser.parse_args()
    try:
        validate_interval(args.run_delay)
    except ValueError as exc:
        parser.error(str(exc))
    import soundcard as sc
    speakers = sc.all_speakers()
    if args.list_devices:
        for speaker in speakers:
            print(json.dumps({"name": speaker.name, "id": speaker.id}))
        return
    if args.stop_file.exists():
        parser.error(f"A stop flag already exists: {args.stop_file}. Review/remove it before rearming.")
    if args.capture_rate <= 0 or args.hop <= 0 or args.hits < 1 or args.min_rms < 0:
        parser.error("capture-rate, hop and hits must be positive; min-rms nonnegative")
    detector = ShimmerDetector(args.model, threshold=args.threshold)
    if args.hop > detector.config.seconds:
        parser.error("hop cannot exceed the model window")
    # Integer resampling ratios keep capture/inference windows aligned with no drift.
    frames = round(args.capture_rate * args.hop)
    model_frames = round(detector.config.sample_rate * args.hop)
    if frames < 1 or model_frames < 1 or frames * detector.config.sample_rate != model_frames * args.capture_rate:
        parser.error("hop must represent an exact number of samples at both sample rates")
    speaker = next((s for s in speakers if s.id == args.speaker), None) if args.speaker else sc.default_speaker()
    if speaker is None:
        parser.error("Output device not found; run --list-devices")
    latch = DetectionLatch(detector.threshold, args.hits, args.min_rms)
    policy = None
    if args.auto_run:
        import pyautogui as ag
        ag.FAILSAFE = True
        position = args.click_position or select_click_position()
        if position is None:
            print("Position selection cancelled; automation not started.", flush=True)
            return
        if not ag.onScreen(*position):
            parser.error("Choose a click position on the primary display")
        policy = FixedClickPolicy(position, args.run_delay)
        print(json.dumps({"event": "click_position_selected", "position": policy.position}), flush=True)
    chunks, errors, stopped = queue.Queue(maxsize=25), queue.Queue(), threading.Event()
    worker = threading.Thread(target=capture_loop,
                              args=(speaker.id, args.capture_rate, frames, chunks, stopped, errors),
                              daemon=True)
    # Keep capture samples together before resampling to avoid per-chunk filter edges.
    blocks = deque()
    buffered = 0
    needed = round(detector.config.seconds * args.capture_rate)
    captured = 0
    print(f"Monitoring {speaker.name}; window={detector.config.seconds}s, "
          f"hop={args.hop}s, threshold={detector.threshold:.6f}, hits={args.hits}", flush=True)
    worker.start()
    if args.auto_run:
        print("Auto Run enabled. Ctrl+C or move mouse to a screen corner to stop.", flush=True)
    try:
        while True:
            if not errors.empty():
                raise RuntimeError("Capture failed; monitoring and automation stopped") from errors.get()
            try:
                block = chunks.get(timeout=1)
            except queue.Empty:
                if stopped.is_set():
                    raise RuntimeError("Capture stopped unexpectedly")
                continue
            blocks.append(block)
            buffered += len(block)
            captured += len(block)
            while buffered > needed and blocks:
                excess = buffered - needed
                first = blocks.popleft()
                if len(first) > excess:
                    blocks.appendleft(first[excess:])
                    buffered -= excess
                else:
                    buffered -= len(first)
            raw = np.zeros(needed, dtype=np.float32)
            # Left-pad at startup to allow detection before a full window elapses.
            raw[-buffered:] = np.concatenate(blocks)
            wave = resample_audio(raw, args.capture_rate, detector.config.sample_rate)
            score, level = detector.probability(wave), rms(wave)
            print(json.dumps({"audio_seconds": captured / args.capture_rate,
                              "score": score, "rms": level}), flush=True)
            if latch.update(score, level):
                event = {"event": "shimmer", "time_unix": time.time(), "score": score,
                         "threshold": detector.threshold, "audio_seconds": captured / args.capture_rate,
                         "speaker": speaker.name}
                args.stop_file.parent.mkdir(parents=True, exist_ok=True)
                # Publish the stop flag before saving optional diagnostic audio.
                with args.stop_file.open("x", encoding="utf-8") as flag:
                    json.dump(event, flag, indent=2)
                print(json.dumps(event), flush=True)
                save_audio(args.event_audio, wave, detector.config.sample_rate)
                return
            if args.auto_run:
                safe = (captured >= needed and score < detector.threshold
                        and latch.consecutive == 0 and chunks.empty()
                        and errors.empty() and not stopped.is_set()
                        and not args.stop_file.exists())
                if policy.ready(time.monotonic(), safe):
                    # This thread owns both inference and clicking: no click thread
                    # can race a positive decision or continue after a detection.
                    ag.click(*policy.position)
                    policy.mark_clicked(time.monotonic())
                    print(json.dumps({"event": "run_clicked", "position": policy.position}), flush=True)
    except KeyboardInterrupt:
        print("Monitoring stopped by user.", flush=True)
    finally:
        stopped.set()
        worker.join(timeout=3)


if __name__ == "__main__":
    main()
