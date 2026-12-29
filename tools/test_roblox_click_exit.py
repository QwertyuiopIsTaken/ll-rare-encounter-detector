"""Test the saved Roblox Menu -> Leave -> Confirm points without the detector."""
import argparse
import json
import logging
import math
from pathlib import Path
import time

from encounter_detector.rare_alert import roblox_foreground, root_window_at

ROOT = Path(__file__).resolve().parent.parent
STEPS = ("menu", "leave", "confirm")


def send_click_exit(mouse, positions, foreground=roblox_foreground,
                    window_at=root_window_at, steps=STEPS, gap=1, hold=0, sleep=time.sleep):
    target = foreground()
    logging.info("Recognized focused Roblox window: %s", target)
    if target is None:
        logging.error("Roblox Player is not recognized as focused. No clicks sent.")
        return False
    for index, step in enumerate(steps):
        point = tuple(int(value) for value in positions[step])
        current, under_point = foreground(), window_at(point)
        logging.info("Step=%s position=%s focused_Roblox=%s window_at_point=%s",
                     step, point, current, under_point)
        if current != target:
            logging.error("Focus changed. Remaining clicks cancelled.")
            return False
        if under_point != target:
            logging.error("%s point does not belong to the focused Roblox window. Check the saved location or an overlapping window.", step)
            return False
        if hold:
            mouse.moveTo(*point, _pause=False)
            mouse.mouseDown(_pause=False)
            try:
                sleep(hold)
            finally:
                mouse.mouseUp(_pause=False)
        else:
            mouse.click(*point, _pause=False)
        logging.info("Clicked %s", step)
        if index < len(steps) - 1:
            sleep(gap)
    logging.info("Test clicks sent; verify the visible game result.")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--settings", type=Path, default=ROOT / "runtime/automation.json")
    parser.add_argument("--countdown", type=int, default=5)
    parser.add_argument("--gap", type=float, default=1, help="Seconds between clicks")
    parser.add_argument("--hold", type=float, default=0, help="Optional held mouse click in seconds; 0 matches the main program")
    parser.add_argument("--step", choices=("all", *STEPS), default="all", help="Test one button or the entire sequence")
    args = parser.parse_args()
    if not 0 <= args.countdown <= 60 or not math.isfinite(args.gap) or not .1 <= args.gap <= 10 or not math.isfinite(args.hold) or not 0 <= args.hold <= 2:
        parser.error("countdown: 0-60; gap: 0.1-10 seconds; hold: 0-2 seconds")
    steps = STEPS if args.step == "all" else (args.step,)
    try:
        positions = json.loads(args.settings.read_text(encoding="utf-8")).get("exit_positions") or {}
        positions = {step: tuple(int(value) for value in positions[step]) for step in steps}
        if any(len(point) != 2 for point in positions.values()):
            raise ValueError("Every location requires X and Y")
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        parser.error(f"Select and save the exit locations in the GUI first: {exc}")
    log = ROOT / "runtime/click_exit_test.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(log, mode="w", encoding="utf-8")])
    import pyautogui
    pyautogui.FAILSAFE = True
    logging.info("Saved points: %s; gap=%s; hold=%s", positions, args.gap, args.hold)
    logging.info("Focus Roblox during countdown. Mouse movement does NOT cancel this standalone test. Ctrl+C cancels.")
    try:
        for remaining in range(args.countdown, 0, -1):
            logging.info("Starting in %s...", remaining)
            time.sleep(1)
        if not send_click_exit(pyautogui, positions, steps=steps, gap=args.gap, hold=args.hold):
            parser.exit(1)
    except KeyboardInterrupt:
        logging.info("Test cancelled.")


if __name__ == "__main__":
    main()
