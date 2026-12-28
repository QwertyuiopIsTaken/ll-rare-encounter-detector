"""Small desktop control panel; automation runs in a separately stoppable process."""
import json
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from click_position import select_click_position
from run_automation import validate_interval

ROOT = Path(__file__).resolve().parent


class AutomationGUI:
    def __init__(self, window):
        self.window = window
        self.process = None
        self.reader = None
        self.position = None
        self.closing = False
        self.stopping = False
        self.detected = False
        self.messages = queue.Queue()
        self.status = tk.StringVar(value="Stopped")
        self.location = tk.StringVar(value="No location selected")
        self.interval = tk.StringVar(value="2.5")
        self.score = tk.StringVar(value="Shimmer score: —")
        window.title("Shimmer Detector")
        window.resizable(False, False)
        frame = ttk.Frame(window, padding=20)
        frame.grid()
        ttk.Label(frame, text="Shimmer automation", font=("Segoe UI", 16)).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 15))
        self.select_button = ttk.Button(frame, text="Select click location", command=self.select)
        self.select_button.grid(row=1, column=0, sticky="ew", padx=(0, 12))
        ttk.Label(frame, textvariable=self.location).grid(row=1, column=1, sticky="w")
        ttk.Label(frame, text="Click interval (seconds)").grid(row=2, column=0, sticky="w", pady=(15, 4))
        self.interval_box = ttk.Spinbox(frame, from_=0.2, to=5, increment=0.1, textvariable=self.interval, width=12)
        self.interval_box.grid(row=2, column=1, sticky="w", pady=(15, 4))
        ttk.Label(frame, text="Maximum: 5 seconds. Overdue clicks are skipped.").grid(row=3, column=0, columnspan=2, sticky="w")
        self.start_button = ttk.Button(frame, text="Start", command=self.start)
        self.start_button.grid(row=4, column=0, sticky="ew", pady=15, padx=(0, 12))
        self.stop_button = ttk.Button(frame, text="Stop", command=self.stop, state="disabled")
        self.stop_button.grid(row=4, column=1, sticky="ew", pady=15)
        ttk.Label(frame, textvariable=self.status, wraplength=420).grid(row=5, column=0, columnspan=2, sticky="w")
        ttk.Label(frame, textvariable=self.score).grid(row=6, column=0, columnspan=2, sticky="w", pady=6)
        self.clear_button = ttk.Button(frame, text="Clear saved shimmer stop…", command=self.clear_stop)
        self.clear_button.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.after(100, self.poll)

    def select(self):
        self.window.withdraw()
        try:
            position = select_click_position(self.window)
            if position is not None:
                self.position = position
                self.location.set(f"X: {position[0]}   Y: {position[1]}")
        finally:
            self.window.deiconify()

    def set_running(self, running):
        for control in (self.select_button, self.interval_box, self.start_button, self.clear_button):
            control.configure(state="disabled" if running else "normal")
        self.stop_button.configure(state="normal" if running else "disabled")

    def start(self):
        if self.process is not None:
            return
        try:
            interval = validate_interval(self.interval.get())
            if self.position is None:
                raise ValueError("Select a click location first.")
            if (ROOT / "runtime/STOP.json").exists():
                raise ValueError("A saved shimmer stop exists. Review the encounter, then clear it before starting.")
            command = [sys.executable, "-u", str(ROOT / "live_detect.py"), "--auto-run",
                       "--click-position", *(str(x) for x in self.position), "--run-delay", str(interval)]
            self.process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE,
                                            stderr=subprocess.STDOUT, text=True,
                                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (ValueError, OSError) as exc:
            messagebox.showerror("Cannot start", str(exc), parent=self.window)
            return
        self.detected = self.stopping = False
        self.status.set("Starting model and collecting audio…")
        self.score.set("Shimmer score: —")
        self.set_running(True)
        self.reader = threading.Thread(target=self.read_output, args=(self.process,), daemon=True)
        self.reader.start()

    def read_output(self, process):
        # No Tk access from this thread. Always drain stdout to avoid blocking
        # the detector if its status pipe fills.
        log = ROOT / "runtime/gui.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("w", encoding="utf-8") as output:
            for line in process.stdout:
                output.write(line)
                output.flush()
                self.messages.put(line.strip())
        process.stdout.close()

    def stop(self):
        if self.process is not None and self.process.poll() is None:
            self.stopping = True
            self.process.terminate()
            self.status.set("Stopping…")
            self.stop_button.configure(state="disabled")

    def clear_stop(self):
        if self.process is None and messagebox.askyesno("Rearm detector", "Have you reviewed the encounter and want to clear the saved stop?", parent=self.window):
            (ROOT / "runtime/STOP.json").unlink(missing_ok=True)
            self.status.set("Saved stop cleared. Ready to start.")

    def poll(self):
        for _ in range(200):
            try:
                line = self.messages.get_nowait()
            except queue.Empty:
                break
            try:
                event = json.loads(line)
            except (ValueError, TypeError):
                continue
            if "score" in event:
                self.score.set(f"Shimmer score: {event['score']:.4f}")
                if not self.stopping and not self.detected:
                    self.status.set("Listening and automating")
            if event.get("event") == "shimmer":
                self.detected = True
                self.status.set("Shimmer detected — automation stopped.")
        if (self.process is not None and self.process.poll() is not None
                and not self.reader.is_alive() and self.messages.empty()):
            code = self.process.returncode
            self.process = None
            self.set_running(False)
            if not self.detected:
                self.status.set("Stopped" if self.stopping or code == 0 else "Automation stopped with an error. See runtime/gui.log.")
        if self.closing and self.process is None:
            self.window.destroy()
            return
        self.window.after(100, self.poll)

    def close(self):
        self.closing = True
        self.stop()


def main():
    # Match the coordinate system used by PyAutoGUI on scaled Windows displays.
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.SetProcessDPIAware()
    window = tk.Tk()
    AutomationGUI(window)
    window.mainloop()


if __name__ == "__main__":
    main()
