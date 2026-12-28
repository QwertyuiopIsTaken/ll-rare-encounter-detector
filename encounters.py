"""Encounter onset gating and one-shot decisions, independent of audio/GUI APIs."""
import math
import re
import unicodedata
from difflib import SequenceMatcher

from run_automation import validate_interval


def validate_scan_delay(value, click_delay):
    value = float(value)
    if not math.isfinite(value) or not 0.2 <= value <= 4.0:
        raise ValueError("Wait before scanning must be between 0.2 and 4 seconds")
    if validate_interval(click_delay) < value + 1.0 - 1e-9:
        raise ValueError("Click delay must be at least 1 second longer than the wait before scanning (maximum click delay: 5 seconds)")
    return value


def normalize_name(text):
    text = unicodedata.normalize("NFKD", text).casefold()
    return "".join(c for c in text if c.isascii() and c.isalpha())


def parse_names(text):
    names = [part.strip() for part in re.split(r"[,;\n]+", text) if part.strip()]
    if any(not normalize_name(name) for name in names):
        raise ValueError("Names must contain letters")
    return {normalize_name(name): name for name in names}


def classify_name(text, confidence, protected, known, minimum=0.85):
    name = normalize_name(text)
    if not name:
        return "unreadable", ""
    # Near matches to a protected name stop conservatively; never fuzzy-approve
    # an ordinary name, since a typo could otherwise let a rare encounter go.
    for key, display in protected.items():
        if name == key or (len(key) >= 5 and SequenceMatcher(None, name, key).ratio() >= 0.8):
            return "legendary", display
    if confidence >= minimum and name in known:
        return "ordinary", known[name]
    return "unreadable", text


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
    def __init__(self, delay=2.5, verify_names=True):
        self.delay = validate_interval(delay)
        self.verify_names = verify_names
        self.pending = None
        self.serial = 0
        self.rearm_after = 0

    def begin(self, onset):
        if self.pending is not None or onset < self.rearm_after:
            return None
        self.serial += 1
        self.pending = {"id": self.serial, "onset": onset, "due": onset + self.delay,
                        "ordinary": not self.verify_names, "suspected": False}
        return self.serial

    def verify(self, encounter_id, outcome, completed_at=None):
        if self.pending and self.pending["id"] == encounter_id:
            self.pending["ordinary"] = (outcome == "ordinary" and
                (completed_at is None or completed_at <= self.pending["due"]))

    def decide(self, now, audio_safe, suspicious=False):
        if not self.pending:
            return "wait"
        event = self.pending
        event["suspected"] |= suspicious
        if now < event["due"]:
            return "wait"
        if (now > event["due"] + 0.35 or not audio_safe
                or event["suspected"] or not event["ordinary"]):
            return "pause"
        self.pending = None
        self.rearm_after = now + 1.0
        return "click"
