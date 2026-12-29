"""Monitor Windows speaker loopback and run encounter automation for selected targets."""
import argparse
from collections import deque
import ctypes
import json
import math
import os
from pathlib import Path
import queue
import threading
import time

import numpy as np

from .audio_utils import resample_audio, save_audio
from .features import rms, AudioConfig
from .detection_options import DetectionOptions
from .run_automation import select_click_position, validate_interval, validate_backup_delay
from .encounters import EncounterOnset, EncounterPolicy, parse_names, EncounterJournal, ClickScanGate
from .name_vision import make_engine, vision_worker
from .rare_alert import notify_rare
from .alarm_audio import AlarmSettings
from .paths import data_root, model_path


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


def capture_loop(device_id, sample_rate, frames, output, stopped, errors, timestamped=False):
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
                block = data.mean(axis=1).astype(np.float32)
                output.put_nowait((time.monotonic(), block) if timestamped else block)
    except Exception as exc:
        errors.put(exc)
        stopped.set()
    finally:
        if com_library is not None:
            com_library.CoUninitialize()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=model_path())
    parser.add_argument("--list-devices", action="store_true")
    parser.add_argument("--speaker", help="Exact output device id from --list-devices")
    parser.add_argument("--capture-rate", type=int, default=48000)
    parser.add_argument("--hop", type=float, default=0.2)
    parser.add_argument("--hits", type=int, default=2, help="Consecutive positive windows before stop")
    parser.add_argument("--threshold", type=float)
    parser.add_argument("--min-rms", type=float, default=1e-5)
    parser.add_argument("--event-dir", type=Path, default=data_root() / "runtime")
    parser.add_argument("--event-audio", type=Path, default=data_root() / "runtime/detected.wav")
    parser.add_argument("--auto-run", action="store_true", help="Click a user-selected position while shimmer is absent")
    parser.add_argument("--click-position", nargs=2, type=int, metavar=("X", "Y"), help="Use coordinates instead of the click-to-select overlay")
    parser.add_argument("--run-delay", type=float, default=4.0, help="Seconds from encounter sound onset to its first click (4 to 20)")
    parser.add_argument("--backup-delay", type=float, help="Seconds after the first click for one backup (1 to 60; default 8 or saved setting)")
    parser.add_argument("--settings", type=Path, help="GUI automation settings JSON")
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
    if args.capture_rate <= 0 or args.hop <= 0 or args.hits < 1 or args.min_rms < 0:
        parser.error("capture-rate, hop and hits must be positive; min-rms nonnegative")
    settings = json.loads(args.settings.read_text(encoding="utf-8")) if args.settings else {}
    try:
        alarm_settings = AlarmSettings.from_settings(settings)
        alarm_settings.validate()
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    options = DetectionOptions.from_settings(settings)
    protected = parse_names(settings.get("stop_names", "")) if options.names else {}
    if args.auto_run:
        try:
            options.validate(protected)
        except ValueError as exc:
            parser.error(str(exc))
    detector = options.load_detector(args.model, args.threshold)
    audio_config = detector.config if detector is not None else AudioConfig()
    shimmer_threshold = detector.threshold if detector is not None else 0.5
    if args.hop > audio_config.seconds:
        parser.error("hop cannot exceed the model window")
    # Integer resampling ratios keep capture/inference windows aligned with no drift.
    frames = round(args.capture_rate * args.hop)
    model_frames = round(audio_config.sample_rate * args.hop)
    if frames < 1 or model_frames < 1 or frames * audio_config.sample_rate != model_frames * args.capture_rate:
        parser.error("hop must represent an exact number of samples at both sample rates")
    speaker = next((s for s in speakers if s.id == args.speaker), None) if args.speaker else sc.default_speaker()
    if speaker is None:
        parser.error("Output device not found; run --list-devices")
    latch = DetectionLatch(shimmer_threshold, args.hits, args.min_rms)
    journal = EncounterJournal(args.event_dir / "encounters.jsonl")
    policy = None
    scan_gate = ClickScanGate()
    try:
        backup_delay = validate_backup_delay(args.backup_delay if args.backup_delay is not None else settings.get("backup_delay", 8.0))
    except ValueError as exc:
        parser.error(str(exc))
    verify_names = options.names
    detect_corrupted = options.corrupted
    screen_checks = args.auto_run
    requests, vision_results = queue.Queue(maxsize=1), queue.Queue()
    vision_thread = None
    engine = None
    onset_gate = EncounterOnset(float(settings.get("noise_db", -38)))
    if screen_checks:
        if not settings.get("name_region"):
            parser.error("Name/color checks require a selected name-header region")
    if screen_checks:
        engine = make_engine()  # Fail before recording or clicking if OCR is unavailable.
    if args.auto_run:
        import pyautogui as ag
        ag.FAILSAFE = True
        position = args.click_position or select_click_position()
        if position is None:
            print("Position selection cancelled; automation not started.", flush=True)
            return
        if not ag.onScreen(*position):
            parser.error("Choose a click position on the primary display")
        policy = EncounterPolicy(args.run_delay, verify_names, backup_delay=backup_delay)
        click_position = tuple(int(x) for x in position)
        print(json.dumps({"event": "click_position_selected", "position": click_position}), flush=True)
    chunks, errors, stopped = queue.Queue(maxsize=25), queue.Queue(), threading.Event()
    worker = threading.Thread(target=capture_loop,
                              args=(speaker.id, args.capture_rate, frames, chunks, stopped, errors, True),
                              daemon=True)
    # Keep capture samples together before resampling to avoid per-chunk filter edges.
    blocks = deque()
    buffered = 0
    needed = round(audio_config.seconds * args.capture_rate)
    captured = 0
    print(f"Monitoring {speaker.name}; window={audio_config.seconds}s, "
          f"hop={args.hop}s, threshold={shimmer_threshold:.6f}, hits={args.hits}", flush=True)
    worker.start()
    if args.auto_run and screen_checks:
        vision_thread = threading.Thread(target=vision_worker,
            args=(settings["name_region"], protected, requests, vision_results, stopped, engine,
                  detect_corrupted, True, args.event_dir / "ocr_unknown", options.names), daemon=True)
        vision_thread.start()

    def stop_event(kind, reason, name=""):
        if name and journal.current:
            journal.name_read(kind, name)
        event = journal.record(kind, reason=reason, score=score)
        args.event_dir.mkdir(parents=True, exist_ok=True)
        print(json.dumps(event), flush=True)
        save_audio(args.event_audio, wave, audio_config.sample_rate)
        if kind in ("legendary", "corrupted"):
            stopped.set()
            notify_rare(lambda event, **fields: print(json.dumps(journal.record(event, **fields)), flush=True),
                        exit_position=settings.get("exit_position"), alarm_settings=alarm_settings)
    if args.auto_run:
        print("Auto Run enabled. Ctrl+C or move mouse to a screen corner to stop.", flush=True)
    try:
        while True:
            if not errors.empty():
                raise RuntimeError("Capture failed; monitoring and automation stopped") from errors.get()
            try:
                captured_at, block = chunks.get(timeout=1)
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
            wave = resample_audio(raw, args.capture_rate, audio_config.sample_rate)
            score, level = detector.probability(wave) if detector is not None else None, rms(wave)
            suspicious = score is not None and score >= shimmer_threshold
            print(json.dumps({"audio_seconds": captured / args.capture_rate,
                              "score": score, "rms": level,
                              "noise_db": 20 * math.log10(max(rms(block), 1e-10))}), flush=True)
            if detector is not None and latch.update(score, level):
                event = journal.record("shimmer", score=score, threshold=shimmer_threshold,
                                       audio_seconds=captured / args.capture_rate, speaker=speaker.name)
                args.event_dir.mkdir(parents=True, exist_ok=True)
                print(json.dumps(event), flush=True)
                save_audio(args.event_audio, wave, audio_config.sample_rate)
                stopped.set()
                notify_rare(lambda event, **fields: print(json.dumps(journal.record(event, **fields)), flush=True),
                        exit_position=settings.get("exit_position"), alarm_settings=alarm_settings)
                return
            if args.auto_run:
                now = time.monotonic()
                fresh = now - captured_at < 0.5 and chunks.empty() and errors.empty() and not stopped.is_set()
                noise = onset_gate.update(rms(block), captured_at - len(block) / args.capture_rate)
                if noise:
                    previous_backup = policy.backup_due
                    encounter_id = policy.begin(captured_at - len(block) / args.capture_rate) if fresh else None
                    if encounter_id is not None:
                        if previous_backup is not None:
                            print(json.dumps(journal.record("backup_cancelled", reason="Replacement encounter accepted", replacement_id=encounter_id)), flush=True)
                        print(json.dumps(journal.begin(encounter_id) | {"delay": args.run_delay, "scan_delay": args.run_delay - 0.5}), flush=True)
                    else:
                        print(json.dumps(journal.record("sound_ignored",
                            reason=policy.last_rejection if fresh else "Audio not fresh",
                            backup_preserved=policy.backup_due is not None,
                            backup_in_seconds=max(0, policy.backup_due - now) if policy.backup_due is not None else None,
                            pending_encounter=policy.pending["id"] if policy.pending else None)), flush=True)
                click_number = 1 if policy.pending else 2
                scan_gate.target(journal.current["id"] if journal.current else None, click_number, policy.next_due)
                if screen_checks and scan_gate.should_request(time.monotonic()):
                    # Discard any queued obsolete job; an already running job has
                    # its own encounter/click token and cannot approve this click.
                    try:
                        requests.get_nowait()
                    except queue.Empty:
                        pass
                    requests.put_nowait((scan_gate.key[0], 0, policy.next_due, click_number))
                    print(json.dumps(journal.record("scan_requested", click_number=click_number, seconds_before_click=0.5)), flush=True)
                while not vision_results.empty():
                    result = vision_results.get_nowait()
                    encounter_id, outcome, name, observed = result[:4]
                    details = result[4] if len(result) > 4 else {}
                    if outcome == "error":
                        stop_event("paused", "Name verification error: " + name)
                        return
                    if journal.current and encounter_id == journal.current["id"]:
                        if outcome in ("scan_complete", "scan_incomplete"):
                            if outcome == "scan_complete":
                                scan_gate.complete(encounter_id, details.get("click_number", 1))
                            print(json.dumps(journal.record(outcome, **details)), flush=True)
                            continue
                        if outcome == "corrupted":
                            stop_event("corrupted", "Purple name-header background detected")
                            return
                        if outcome == "legendary":
                            stop_event("legendary", "Name matched stop list", name)
                            return
                        policy.verify(encounter_id, outcome, observed)
                        print(json.dumps(journal.name_read(outcome, name, **details) | {"outcome": outcome}), flush=True)
                safe = fresh and not suspicious and latch.consecutive == 0
                action = policy.decide(time.monotonic(), safe, suspicious,
                                       scan_ready=not screen_checks or scan_gate.done)
                if action == "pause":
                    stop_event("paused", "Click skipped: shimmer suspicion, audio backlog, unfinished screen check, or overdue deadline")
                    return
                if action in ("click", "backup_click"):
                    ag.click(*click_position, _pause=False)
                    backup = action == "backup_click"
                    policy.clicked(time.monotonic(), backup=backup)
                    print(json.dumps(journal.record("run_clicked", position=click_position, click_number=2 if backup else 1)), flush=True)
                    if not backup:
                        print(json.dumps(journal.record("backup_scheduled", delay=policy.backup_delay)), flush=True)
    except KeyboardInterrupt:
        print("Monitoring stopped by user.", flush=True)
    finally:
        stopped.set()
        worker.join(timeout=3)
        if vision_thread is not None:
            vision_thread.join(timeout=1)


if __name__ == "__main__":
    main()
