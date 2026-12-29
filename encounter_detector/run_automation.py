"""Shared click-delay validation and position selection."""
import math
from .click_position import select_click_position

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
