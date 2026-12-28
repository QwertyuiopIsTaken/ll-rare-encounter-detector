"""Fixed-position click scheduling; no screenshots or image matching."""
import math
from click_position import select_click_position

MAX_CLICK_INTERVAL = 5.0
MIN_CLICK_INTERVAL = 0.2


def validate_interval(value):
    value = float(value)
    if not math.isfinite(value) or not MIN_CLICK_INTERVAL <= value <= MAX_CLICK_INTERVAL:
        raise ValueError("Click interval must be between 0.2 and 5 seconds")
    return value


class FixedClickPolicy:
    def __init__(self, position, wait_seconds=2.5):
        wait_seconds = validate_interval(wait_seconds)
        self.position = tuple(int(value) for value in position)
        if len(self.position) != 2:
            raise ValueError("Expected two screen coordinates")
        self.wait_seconds = wait_seconds
        self.safe_since = None
        self.last_click = None

    def ready(self, now, audio_safe):
        if not audio_safe:
            self.safe_since = None
            return False
        if self.safe_since is None:
            self.safe_since = now
        reference = max(self.safe_since, self.last_click if self.last_click is not None else self.safe_since)
        elapsed = now - reference
        # Leave one polling margin at the five-second cap. Never catch up a
        # stale click after a stall; require a new listening interval instead.
        if elapsed > min(MAX_CLICK_INTERVAL, self.wait_seconds + 0.5):
            self.safe_since = now
            return False
        return elapsed >= min(self.wait_seconds, MAX_CLICK_INTERVAL - 0.25)

    def mark_clicked(self, now):
        self.last_click = now
