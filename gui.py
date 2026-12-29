"""Small desktop control panel; automation runs in a separately stoppable process."""
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from click_position import select_click_position, select_name_region
from encounters import parse_names, EncounterOnset
from run_automation import validate_interval, validate_backup_delay

ROOT = Path(__file__).resolve().parent


class AutomationGUI:
    def __init__(self, window):
        self.window = window
        self.process = None
        self.reader = None
        self.position = None
        self.exit_positions = {step: None for step in ("menu", "leave", "confirm")}
        self.region = None
        self.activity = "Listening — waiting for an encounter"
        self.closing = False
        self.stopping = False
        self.detected = False
        self.messages = queue.Queue()
        self.status = tk.StringVar(value="Stopped")
        self.location = tk.StringVar(value="No location selected")
        self.interval = tk.StringVar(value="4.0")
        self.score = tk.StringVar(value="Shimmer score: —")
        window.title("Shimmer Detector")
        window.resizable(False, False)
        frame = ttk.Frame(window, padding=20)
        frame.grid()
        ttk.Label(frame, text="Shimmer automation", font=("Segoe UI", 16)).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 15))
        self.select_button = ttk.Button(frame, text="Select click location", command=self.select)
        self.select_button.grid(row=1, column=0, sticky="ew", padx=(0, 12))
        ttk.Label(frame, textvariable=self.location).grid(row=1, column=1, sticky="w")
        ttk.Label(frame, text="Delay after encounter (seconds)").grid(row=2, column=0, sticky="w", pady=(15, 4))
        self.interval_box = ttk.Spinbox(frame, from_=4, to=20, increment=0.1, textvariable=self.interval, width=12)
        self.interval_box.grid(row=2, column=1, sticky="w", pady=(15, 4))
        ttk.Label(frame, text="Delay: 4-20 seconds. One backup click if no replacement encounter is accepted.").grid(row=3, column=0, columnspan=2, sticky="w")
        self.region_label = tk.StringVar(value="No name region selected")
        self.region_button = ttk.Button(frame, text="Select name rectangle", command=self.select_region)
        self.region_button.grid(row=4, column=0, sticky="ew", pady=10, padx=(0, 12))
        ttk.Label(frame, textvariable=self.region_label).grid(row=4, column=1, sticky="w")
        self.verify_names = tk.BooleanVar(value=True)
        self.verify_box = ttk.Checkbutton(frame, text="Read names and stop on matches from the list", variable=self.verify_names)
        self.verify_box.grid(row=5, column=0, columnspan=2, sticky="w")
        self.detect_corrupted = tk.BooleanVar(value=False)
        self.corrupted_box = ttk.Checkbutton(frame, text="Stop on corrupted animals (purple header)", variable=self.detect_corrupted)
        self.corrupted_box.grid(row=10, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.backup_delay = tk.StringVar(value="8.0")
        ttk.Label(frame, text="Backup click delay (seconds)").grid(row=11, column=0, sticky="w", pady=(8, 0))
        self.backup_box = ttk.Spinbox(frame, from_=1, to=60, increment=0.5, textvariable=self.backup_delay, width=12)
        self.backup_box.grid(row=11, column=1, sticky="w", pady=(8, 0))
        self.exit_locations = {step: tk.StringVar(value="Not selected") for step in self.exit_positions}
        self.exit_buttons = {}
        exit_frame = ttk.LabelFrame(frame, text="Automatic leave: select all three locations", padding=8)
        exit_frame.grid(row=16, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        for row, step in enumerate(("menu", "leave", "confirm")):
            button = ttk.Button(exit_frame, text=f"Select {step.title()}", command=lambda step=step: self.select_exit(step))
            button.grid(row=row, column=0, sticky="ew", padx=(0, 10), pady=2)
            self.exit_buttons[step] = button
            ttk.Label(exit_frame, textvariable=self.exit_locations[step]).grid(row=row, column=1, sticky="w")
        self.exit_clear = ttk.Button(exit_frame, text="Disable auto-exit / clear locations", command=self.clear_exit)
        self.exit_clear.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Label(frame, text="Stop for these names — one per line, or comma-separated").grid(row=6, column=0, columnspan=2, sticky="w", pady=(10, 3))
        self.names_box = tk.Text(frame, height=5, width=48, wrap="word")
        self.names_box.grid(row=7, column=0, columnspan=2, sticky="ew")
        self.noise_db = tk.StringVar(value="-38")
        ttk.Label(frame, text="Encounter volume threshold (dBFS)").grid(row=8, column=0, sticky="w", pady=(10, 3))
        self.noise_box = ttk.Spinbox(frame, from_=-80, to=-5, increment=1, textvariable=self.noise_db, width=12)
        self.noise_box.grid(row=8, column=1, sticky="w", pady=(10, 3))
        ttk.Label(frame, text="More negative = more sensitive. Keep game music off.").grid(row=9, column=0, columnspan=2, sticky="w")
        self.start_button = ttk.Button(frame, text="Start", command=self.start)
        self.start_button.grid(row=12, column=0, sticky="ew", pady=15, padx=(0, 12))
        self.stop_button = ttk.Button(frame, text="Stop", command=self.stop, state="disabled")
        self.stop_button.grid(row=12, column=1, sticky="ew", pady=15)
        ttk.Label(frame, textvariable=self.status, wraplength=420).grid(row=13, column=0, columnspan=2, sticky="w")
        ttk.Label(frame, textvariable=self.score).grid(row=14, column=0, columnspan=2, sticky="w", pady=6)
        self.clear_button = ttk.Button(frame, text="Clear saved shimmer stop…", command=self.clear_stop)
        self.clear_button.grid(row=15, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.load_settings()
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

    def select_region(self):
        self.window.withdraw()
        try:
            region = select_name_region(self.window)
            if region is not None:
                self.region = region
                self.region_label.set(f"{region['width']} × {region['height']} at {region['left']}, {region['top']}")
        finally:
            self.window.deiconify()

    def select_exit(self, step):
        self.window.withdraw()
        try:
            position = select_click_position(self.window, prompt=f"Click the Roblox {step.upper()} button location to select it.\nThe selection will not activate the button. Escape cancels.")
            if position is not None:
                self.exit_positions[step] = position
                self.exit_locations[step].set(f"X {position[0]}, Y {position[1]}")
        finally:
            self.window.deiconify()

    def clear_exit(self):
        for step in self.exit_positions:
            self.exit_positions[step] = None
            self.exit_locations[step].set("Not selected")

    def settings(self):
        return {"position": self.position, "name_region": self.region,
                "exit_positions": self.exit_positions,
                "detect_corrupted": self.detect_corrupted.get(),
                "backup_delay": self.backup_delay.get(),
                "delay": self.interval.get(), "verify_names": self.verify_names.get(),
                "stop_names": self.names_box.get("1.0", "end").strip(), "noise_db": self.noise_db.get()}

    def save_settings(self):
        path = ROOT / "runtime/automation.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.settings(), indent=2), encoding="utf-8")
        return path

    def load_settings(self):
        try:
            data = json.loads((ROOT / "runtime/automation.json").read_text(encoding="utf-8"))
            self.position = data.get("position")
            saved_exit = data.get("exit_positions") or {}
            for step in self.exit_positions:
                self.exit_positions[step] = saved_exit.get(step)
                if self.exit_positions[step]:
                    x, y = self.exit_positions[step]
                    self.exit_locations[step].set(f"X {x}, Y {y}")
            self.region = data.get("name_region")
            self.interval.set(str(max(4.0, min(20.0, float(data.get("delay", 4.0))))))
            self.noise_db.set(data.get("noise_db", "-38"))
            self.verify_names.set(data.get("verify_names", True))
            self.detect_corrupted.set(data.get("detect_corrupted", False))
            self.backup_delay.set(data.get("backup_delay", "8.0"))
            self.names_box.insert("1.0", data.get("stop_names", ""))
            if self.position:
                self.location.set(f"X: {self.position[0]}   Y: {self.position[1]}")
            if self.region:
                self.region_label.set(f"{self.region['width']} × {self.region['height']} selected")
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def set_running(self, running):
        for control in (self.select_button, self.interval_box, self.start_button, self.clear_button,
                        self.region_button, self.verify_box, self.names_box, self.noise_box, self.corrupted_box, self.backup_box, *self.exit_buttons.values(), self.exit_clear):
            control.configure(state="disabled" if running else "normal")
        self.stop_button.configure(state="normal" if running else "disabled")

    def start(self):
        if self.process is not None:
            return
        try:
            interval = validate_interval(self.interval.get())
            backup_delay = validate_backup_delay(self.backup_delay.get())
            if self.position is None:
                raise ValueError("Select a click location first.")
            if (ROOT / "runtime/STOP.json").exists():
                raise ValueError("A saved shimmer stop exists. Review the encounter, then clear it before starting.")
            EncounterOnset(float(self.noise_db.get()))
            if self.verify_names.get() or self.detect_corrupted.get():
                if not self.region:
                    raise ValueError("Select the name-header rectangle, including its background.")
            parse_names(self.names_box.get("1.0", "end"))
            if any(self.exit_positions.values()) and not all(self.exit_positions.values()):
                raise ValueError("Select Menu, Leave and Confirm locations, or clear all to use alarm only.")
            settings_path = self.save_settings()
            command = [sys.executable, "-u", str(ROOT / "live_detect.py"), "--auto-run",
                       "--click-position", *(str(x) for x in self.position), "--run-delay", str(interval), "--backup-delay", str(backup_delay), "--settings", str(settings_path)]
            self.process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE,
                                            stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                            env=os.environ | {"PYTHONIOENCODING": "utf-8"},
                                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (ValueError, OSError) as exc:
            messagebox.showerror("Cannot start", str(exc), parent=self.window)
            return
        self.detected = self.stopping = False
        self.activity = "Listening — waiting for an encounter"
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
                volume = f" | Volume: {event['noise_db']:.1f} dBFS" if "noise_db" in event else ""
                self.score.set(f"Shimmer score: {event['score']:.4f}" + volume)
                if not self.stopping and not self.detected:
                    self.status.set(self.activity)
            kind = event.get("event")
            if kind == "encounter":
                self.activity = "Encounter heard — checking name and listening for shimmer"
                self.status.set(self.activity)
            if kind == "name_checked":
                self.activity = f"Name: {event.get('name') or 'unknown'} ({event.get('outcome', event.get('name_status', 'unknown'))})"
                self.status.set(self.activity)
            if kind == "run_clicked":
                self.activity = "Clicked once — waiting for the next encounter"
                self.status.set(self.activity)
            if kind == "backup_scheduled":
                self.activity = f"First click sent — backup in {event['delay']:g} seconds unless a replacement encounter is accepted"
                self.status.set(self.activity)
            if kind == "backup_cancelled":
                self.activity = "New encounter heard — backup click cancelled"
                self.status.set(self.activity)
            if kind in ("legendary", "paused", "corrupted"):
                self.detected = True
                self.status.set(f"{event.get('name', '')} {event.get('reason', kind)} — stopped")
            if kind == "shimmer":
                self.detected = True
                self.status.set("Shimmer detected — automation stopped.")
            if kind == "rare_alert":
                self.status.set("Rare animal found! Alarm: 5 seconds, then 10 seconds to move your mouse and cancel exit.")
            if kind == "auto_exit_cancelled":
                self.status.set(f"Automatic exit cancelled: {event['reason']}. Automation remains stopped.")
            if kind == "auto_exit_clicked":
                self.status.set(f"Exit step clicked: {event.get('step', 'unknown')}. Automation remains stopped.")
            if kind == "auto_exit_complete":
                self.status.set("Menu, Leave and Confirm clicked. Automation remains stopped.")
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
        try:
            self.save_settings()
        except OSError:
            pass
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
