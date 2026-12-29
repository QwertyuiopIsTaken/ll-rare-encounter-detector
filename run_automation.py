"""Shared click-delay validation and position selection."""
import math
from click_position import select_click_position

MAX_CLICK_INTERVAL = 20.0
MIN_CLICK_INTERVAL = 4.0


def validate_interval(value):
    value = float(value)
    if not math.isfinite(value) or not MIN_CLICK_INTERVAL <= value <= MAX_CLICK_INTERVAL:
        raise ValueError("Encounter delay must be between 4 and 20 seconds")
    return value


def validate_backup_delay(value):
    value = float(value)
    if not math.isfinite(value) or not 1 <= value <= 60:
        raise ValueError("Backup delay must be between 1 and 60 seconds")
    return value


class CursorMotion:
    """Advance a visible cursor glide without sleeping on the audio thread."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.due = self.started = self.origin = self.arrived = None

    def tick(self, mouse, target, due, now):
        if due != self.due:
            self.reset()
            self.due = due
        if due is None or now < due - 0.8:
            return False
        if self.started is None:
            self.started = now
            self.origin = tuple(mouse.position())
        elif self.arrived is not None and tuple(mouse.position()) != tuple(target):
            self.started = now
            self.origin = tuple(mouse.position())
            self.arrived = None
        fraction = min(1.0, max(0.0, (now - self.started) / 0.5))
        if self.arrived is None:
            point = [round(a + (b - a) * fraction) for a, b in zip(self.origin, target)]
            mouse.moveTo(*point, duration=0, _pause=False)
            if fraction >= 1:
                self.arrived = now
        return self.arrived is not None and now - self.arrived >= 0.1
