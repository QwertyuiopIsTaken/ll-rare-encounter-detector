"""Keep bundled resources separate from writable, per-user application data."""
import os
from pathlib import Path
import sys


def resource_root():
    return Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent


def data_root():
    if not getattr(sys, "frozen", False):
        return resource_root()
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    return base / "LoomianEncounterDetector"


def model_path():
    return resource_root() / "saved_models/shimmer.pt"


def worker_command(arguments):
    if getattr(sys, "frozen", False):
        return [sys.executable, "--worker", *map(str, arguments)]
    return [sys.executable, "-u", "-m", "encounter_detector.live_detect", *map(str, arguments)]
