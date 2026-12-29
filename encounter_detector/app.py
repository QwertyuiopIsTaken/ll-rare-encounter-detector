"""Shared source/frozen entry point, including headless worker dispatch."""
import argparse
import sys


def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments and arguments[0] == "--worker":
        sys.argv = [sys.argv[0], *arguments[1:]]
        from .live_detect import main as monitor
        return monitor() or 0
    parser = argparse.ArgumentParser(description="Loomian Encounter Detector")
    parser.add_argument("--self-test", action="store_true", help="Offline bundle checks; no game input or window closing")
    parser.add_argument("--report", help="Write the self-test JSON report here")
    args = parser.parse_args(arguments)
    if args.self_test:
        from .self_test import run
        return run(args.report)
    if args.report:
        parser.error("--report requires --self-test")
    try:
        from .gui import main as desktop
        desktop()
    except Exception:
        import traceback
        from .paths import data_root
        folder = data_root() / "runtime"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "startup_error.log"
        path.write_text(traceback.format_exc(), encoding="utf-8")
        from tkinter import messagebox
        messagebox.showerror("Cannot start Encounter Detector", f"See {path} for details.")
        return 1
    return 0
