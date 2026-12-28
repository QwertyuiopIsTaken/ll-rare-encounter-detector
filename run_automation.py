"""Shared click-delay validation and position selection."""
import math
from click_position import select_click_position

MAX_CLICK_INTERVAL = 5.0
MIN_CLICK_INTERVAL = 0.2


def validate_interval(value):
    value = float(value)
    if not math.isfinite(value) or not MIN_CLICK_INTERVAL <= value <= MAX_CLICK_INTERVAL:
        raise ValueError("Click interval must be between 0.2 and 5 seconds")
    return value
