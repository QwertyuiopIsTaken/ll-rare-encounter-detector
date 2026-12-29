"""Offline release diagnostics: never click, send keys, or close game windows."""
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import traceback

from . import __version__
from .paths import model_path, resource_root, worker_command


def run(report_path=None):
    import sys
    checks = []

    def check(name, function):
        try:
            details = function()
            checks.append({"name": name, "passed": True, "details": details})
        except Exception:
            checks.append({"name": name, "passed": False, "error": traceback.format_exc()})

    def model():
        import numpy as np
        from .inference import ShimmerDetector
        detector = ShimmerDetector(model_path())
        score = detector.probability(np.zeros(detector.config.samples, dtype=np.float32))
        if not 0 <= score <= 1:
            raise ValueError("Non-finite model output")
        return {"score_on_silence": score, "threshold": detector.threshold}

    def vision():
        import cv2
        from .name_vision import make_engine, read_name
        from .header_color import purple_header_stats
        base = resource_root() / "assets/selftest"
        # Source checkout uses the same fixtures without duplicating files.
        if not base.exists():
            base = resource_root() / "tests/fixtures"
        ordinary = cv2.imread(str(base / "ordinary-header.png"))
        corrupted = cv2.imread(str(base / "corrupted-header.png"))
        if ordinary is None or corrupted is None:
            raise ValueError("Bundled image fixtures are missing")
        text, confidence = read_name(make_engine(), ordinary)
        if text.casefold() != "mochibi":
            raise ValueError(f"Bundled OCR read {text!r} instead of Mochibi")
        if purple_header_stats(ordinary)["detected"] or not purple_header_stats(corrupted)["detected"]:
            raise ValueError("Color classification failed")
        return {"name": text, "confidence": confidence, "colors": "blue/purple passed"}

    def audio():
        import numpy as np
        import soundfile as sf
        # Import on this thread before start_alarm initializes its worker COM.
        import soundcard as sc
        from .alarm_audio import AlarmSettings, start_alarm, audio_chunks
        speakers = sc.all_speakers()
        if not speakers:
            raise ValueError("No output devices available")
        # Exercise the default beep synthesis and a custom WAV without audible output.
        settings = AlarmSettings(volume_percent=0)
        if sum(len(block) for block in audio_chunks(settings)) != 220500:
            raise ValueError("Default beep duration mismatch")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "silent-test.wav"
            sf.write(path, np.zeros(800, dtype=np.float32), 8000)
            with sf.SoundFile(path) as source:
                if sum(len(block) for block in audio_chunks(settings, source, 8000)) != 40000:
                    raise ValueError("Custom audio loop failed")
        done = threading.Event()
        failed = start_alarm(settings, done=done)
        if not done.wait(15) or failed.is_set():
            raise ValueError("Silent playback initialization/streaming failed")
        return {"devices": len(speakers), "silent_playback": "passed"}

    def desktop():
        import tkinter as tk
        import mss
        import pyautogui
        from . import gui
        class NoHotkeys:
            def apply(self, *args): pass
            def poll(self): return []
            def close(self): pass
        with tempfile.TemporaryDirectory() as directory:
            original = gui.ROOT
            window = tk.Tk()
            window.withdraw()
            try:
                gui.ROOT = Path(directory)
                controller = gui.AutomationGUI(window, hotkeys=NoHotkeys())
                window.update_idletasks()
                if len(controller.window_icons) != 4:
                    raise ValueError("Window logo missing")
                controller.close()
                window.update()
                with mss.mss() as screen:
                    displays = len(screen.monitors) - 1
                size = tuple(pyautogui.size())
                return {"tabs": len(controller.pages), "displays": displays, "screen_size": size}
            finally:
                gui.ROOT = original
                try:
                    window.destroy()
                except tk.TclError:
                    pass

    def worker():
        result = subprocess.run(worker_command(["--list-devices"]), capture_output=True,
            text=True, encoding="utf-8", timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode:
            raise RuntimeError(result.stderr or result.stdout)
        devices = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
        if not devices or "id" not in devices[0]:
            raise ValueError("Worker pipe returned no devices")
        return {"worker_exit_code": result.returncode, "devices": len(devices)}

    def isolation():
        if not getattr(sys, "frozen", False):
            return "Source run; isolation is checked in the packaged executable"
        import numpy
        import torch
        import cv2
        import onnxruntime
        import rapidocr_onnxruntime
        import soundcard
        import soundfile
        root = resource_root().resolve()
        for module in (numpy, torch, cv2, onnxruntime, rapidocr_onnxruntime, soundcard, soundfile):
            if not Path(module.__file__).resolve().is_relative_to(root):
                raise ValueError(f"Dependency loaded from outside the bundle: {module.__name__}")
        return "All checked dependencies loaded from the bundle"

    for name, function in (("model", model), ("ocr_and_color", vision), ("alarm_audio", audio),
                           ("desktop_and_logo", desktop), ("detector_subprocess", worker),
                           ("runtime_isolation", isolation)):
        check(name, function)
    import platform
    report = {"version": __version__, "python_version": platform.python_version(),
              "frozen": bool(getattr(sys, "frozen", False)),
              "passed": all(item["passed"] for item in checks), "checks": checks,
              "limits": "Same-machine smoke test; no live gameplay, clicks, or clean-VM validation."}
    text = json.dumps(report, indent=2)
    if report_path:
        destination = Path(report_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(text, encoding="utf-8")
    print(text, flush=True)
    return 0 if report["passed"] else 1
