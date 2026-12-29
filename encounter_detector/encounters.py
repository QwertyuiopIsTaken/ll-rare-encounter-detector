"""Encounter onset gating and one-shot decisions, independent of audio/GUI APIs."""
import math
import re
import unicodedata
import json
from pathlib import Path
import time

from .run_automation import validate_interval, validate_backup_delay


def scan_delay(click_delay):
    return validate_interval(click_delay) - 0.5


def normalize_name(text):
    text = unicodedata.normalize("NFKD", text).casefold()
    return "".join(c for c in text if c.isascii() and c.isalpha())


def parse_names(text):
    names = [part.strip() for part in re.split(r"[,;\n]+", text) if part.strip()]
    if any(not normalize_name(name) for name in names):
        raise ValueError("Names must contain letters")
    return {normalize_name(name): name for name in names}


def classify_name(text, confidence, protected):
    name = normalize_name(text)
    if not name:
        return "unreadable", ""
    if name in protected:
        return "legendary", protected[name]
    return "not_listed", text.strip()


class EncounterOnset:
    def __init__(self, threshold_db=-38, quiet_seconds=0.6):
        if not math.isfinite(threshold_db) or not -80 <= threshold_db <= -5:
            raise ValueError("Encounter threshold must be between -80 and -5 dBFS")
        self.threshold = 10 ** (threshold_db / 20)
        self.quiet_seconds = quiet_seconds
        self.quiet_since = None
        self.armed = False

    def update(self, level, now):
        if level < self.threshold * 0.6:
            if self.quiet_since is None:
                self.quiet_since = now
            if now - self.quiet_since >= self.quiet_seconds:
                self.armed = True
        elif level >= self.threshold:
            self.quiet_since = None
            if self.armed:
                self.armed = False
                return True
        else:
            self.quiet_since = None
        return False


class EncounterPolicy:
    def __init__(self, delay=4.0, verify_names=True, backup_delay=8.0):
        self.delay = validate_interval(delay)
        self.backup_delay = validate_backup_delay(backup_delay)
        self.verify_names = verify_names
        self.pending = None
        self.serial = 0
        self.rearm_after = 0
        self.backup_due = None
        self.last_rejection = None

    @property
    def next_due(self):
        return self.pending["due"] if self.pending else self.backup_due

    def cancel_backup(self):
        cancelled = self.backup_due is not None
        self.backup_due = None
        return cancelled

    def clicked(self, now, backup=False):
        self.backup_due = None if backup else now + self.backup_delay

    def begin(self, onset):
        self.last_rejection = None
        if self.pending is not None:
            self.last_rejection = "Encounter already pending"
            return None
        if onset < self.rearm_after:
            self.last_rejection = "Post-click cooldown"
            return None
        # Cancel only after accepting the replacement: rejected ability sounds
        # must never leave us with neither a backup nor a pending encounter.
        self.cancel_backup()
        self.serial += 1
        self.pending = {"id": self.serial, "onset": onset, "due": onset + self.delay,
                        "suspected": False}
        return self.serial

    def verify(self, encounter_id, outcome, completed_at=None):
        if self.pending and self.pending["id"] == encounter_id:
            if outcome in ("legendary", "corrupted"):
                self.pending["suspected"] = True

    def decide(self, now, audio_safe, suspicious=False, scan_ready=True):
        if suspicious:
            self.cancel_backup()
        if not self.pending:
            if self.backup_due is not None and now >= self.backup_due:
                if now > self.backup_due + 0.35 or not audio_safe:
                    self.cancel_backup()
                    return "pause"
                if not scan_ready:
                    return "wait"
                self.cancel_backup()
                return "backup_click"
            return "wait"
        event = self.pending
        event["suspected"] |= suspicious
        if now < event["due"]:
            return "wait"
        if (now > event["due"] + 0.35 or not audio_safe
                or event["suspected"]):
            return "pause"
        if not scan_ready:
            return "wait"
        self.pending = None
        self.rearm_after = now + 1.0
        return "click"


class ClickScanGate:
    """A first-click result must never authorize its later backup click."""
    def __init__(self):
        self.key = None
        self.requested = self.done = False

    def target(self, encounter_id, click_number, due):
        key = (encounter_id, click_number, due)
        if key != self.key:
            self.key = key
            self.requested = self.done = False

    def should_request(self, now):
        if self.key[2] is not None and not self.requested and now >= self.key[2] - 0.5:
            self.requested = True
            return True
        return False

    def complete(self, encounter_id, click_number):
        if self.key and self.key[:2] == (encounter_id, click_number):
            self.done = True


class EncounterJournal:
    """Append encounter lifecycle records, retaining the best available OCR name."""
    def __init__(self, path):
        self.path = Path(path)
        self.current = None
        self.session_id = str(time.time_ns())

    def begin(self, encounter_id):
        self.current = {"id": encounter_id, "name": "unknown", "name_status": "pending"}
        return self.record("encounter")

    def name_read(self, outcome, name, **details):
        if name.strip():
            self.current["name"] = name.strip()
        self.current["name_status"] = outcome
        return self.record("name_checked", ocr_text=name, **details)

    def record(self, event, **fields):
        row = {"event": event, "time_unix": time.time(), "session_id": self.session_id,
               **(self.current or {"id": None, "name": "unknown", "name_status": "not_scanned"}), **fields}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(row, ensure_ascii=False) + "\n")
        return row
