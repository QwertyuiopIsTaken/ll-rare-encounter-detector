"""Standalone Esc -> L -> Enter test. Does not run the detector or alarm."""
import argparse
import ctypes
from ctypes import wintypes
import logging
import math
from pathlib import Path
import time

from encounter_detector.rare_alert import roblox_foreground


def send_exit(mouse, foreground=roblox_foreground, hold=0.15, gap=1.0, sleep=time.sleep):
    target = foreground()
    if target is None:
        logging.error("Roblox Player is not the focused window. No keys sent.")
        return False
    for index, key in enumerate(("esc", "l", "enter")):
        if foreground() != target:
            logging.error("Focus changed before %s; remaining keys cancelled.", key.upper())
            return False
        logging.info("Sending %s (hold %.2fs)", key.upper(), hold)
        mouse.keyDown(key, _pause=False)
        try:
            sleep(hold)
        finally:
            mouse.keyUp(key, _pause=False)
        if index < 2:
            logging.info("Waiting %.2fs for the menu", gap)
            sleep(gap)
    logging.info("All three keys sent. Check whether Roblox actually left the game.")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--countdown", type=int, default=5)
    parser.add_argument("--hold", type=float, default=0.15, help="Key hold duration in seconds")
    parser.add_argument("--gap", type=float, default=1.0, help="Wait between keys in seconds")
    args = parser.parse_args()
    if not 0 <= args.countdown <= 60 or not math.isfinite(args.hold) or not 0.01 <= args.hold <= 2 or not math.isfinite(args.gap) or not 0.1 <= args.gap <= 10:
        parser.error("countdown: 0-60; hold: 0.01-2 seconds; gap: 0.1-10 seconds")
    log = Path(__file__).resolve().parent.parent / "runtime/exit_test.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(log, mode="w", encoding="utf-8")])
    import pyautogui
    pyautogui.FAILSAFE = True
    logging.info("Exit test only. Focus Roblox during the countdown. Ctrl+C cancels.")
    logging.info("Mouse movement does NOT cancel this test. Log: %s", log)
    try:
        for remaining in range(args.countdown, 0, -1):
            logging.info("Starting in %s...", remaining)
            time.sleep(1)
        # Unlike the alarm workflow, select the target AFTER the user switches
        # from this terminal into the game.
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = wintypes.HWND
        window = user32.GetForegroundWindow()
        title = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowTextW(window, title, len(title))
        logging.info("Focused window: %r; recognized Roblox handle: %s", title.value, roblox_foreground())
        if not send_exit(pyautogui, hold=args.hold, gap=args.gap):
            parser.exit(1)
    except KeyboardInterrupt:
        logging.info("Test cancelled.")


if __name__ == "__main__":
    main()
