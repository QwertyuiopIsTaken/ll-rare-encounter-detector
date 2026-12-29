"""Tabbed desktop controller. All UI updates and shortcuts run on the Tk thread."""
from datetime import datetime
import json
import math
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from .click_position import select_click_position, select_name_region
from .alarm_audio import AlarmSettings, start_alarm
from .detection_options import DetectionOptions
from .encounter_history import EncounterHistory
from .encounters import parse_names, EncounterOnset
from .global_hotkeys import GlobalHotkeys
from .run_automation import validate_interval, validate_backup_delay
from .paths import data_root, resource_root, model_path, worker_command

ROOT = data_root()


class AutomationGUI:
    def __init__(self, window, hotkeys=None):
        self.window, self.hotkeys = window, hotkeys or GlobalHotkeys()
        self.process = self.reader = None
        self.position = self.region = self.exit_position = None
        self.closing = self.stopping = self.detected = False
        self.selecting = False
        self.exit_deadline = None
        self.messages = queue.Queue()
        self.controls = []
        self.activity = "Ready. Complete Locations and choose your targets before starting."
        self.status = tk.StringVar(value=self.activity)
        self.countdown = tk.StringVar(value="No window close scheduled")
        self.score = tk.StringVar(value="Waiting for audio")
        self.location = tk.StringVar(value="Not selected")
        self.region_label = tk.StringVar(value="Not selected")
        self.exit_location = tk.StringVar(value="Not selected — alarm only")
        self.interval = tk.StringVar(value="4.0")
        self.backup_delay = tk.StringVar(value="8.0")
        self.noise_db = tk.StringVar(value="-38")
        self.alarm_seconds = tk.StringVar(value="5")
        self.close_delay = tk.StringVar(value="15")
        self.alarm_volume = tk.StringVar(value="100")
        self.alarm_audio = tk.StringVar(value="")
        self.alarm_audio_label = tk.StringVar(value="Default beep")
        self.preview_stop = None
        self.preview_status = tk.StringVar(value="")
        self.verify_names = tk.BooleanVar(value=False)
        self.detect_shimmer = tk.BooleanVar(value=True)
        self.detect_corrupted = tk.BooleanVar(value=False)
        self.start_key = tk.StringVar(value="F6")
        self.stop_key = tk.StringVar(value="F7")
        self.key_status = tk.StringVar(value="")
        self.target_status = tk.StringVar(value="At least one target must stay selected. OCR always logs names.")
        self.history = EncounterHistory(ROOT / "runtime/history.json")
        self.history_dirty, self.last_history_save = False, time.monotonic()
        window.title("Loomian Encounter Detector")
        self.window_icons = []
        icon_path = resource_root() / "assets/logos/soundwave-sparkle.png"
        if icon_path.is_file():
            logo = tk.PhotoImage(master=window, file=str(icon_path))
            self.window_icons = [logo.subsample(max(1, round(logo.width() / size)))
                                 for size in (16, 32, 48, 64)]
            # Tk needs these image references retained for the window lifetime.
            window.iconphoto(True, *self.window_icons)
        window.geometry("880x680")
        window.minsize(760, 580)
        window.option_add("*Font", "{Segoe UI} 10")
        style = ttk.Style(window)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("TNotebook.Tab", padding=(12, 7))
        outer = ttk.Frame(window, padding=16)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="Encounter Detector", font=("Segoe UI", 20, "bold")).pack(anchor="w")
        ttk.Label(outer, text="Listen for encounters, protect your targets, and review your finds.").pack(anchor="w", pady=(2, 14))
        self.tabs = ttk.Notebook(outer)
        self.tabs.pack(fill="both", expand=True)
        self.pages = {}
        for name in ("Controls", "Locations", "Targets", "Names", "Timers", "Keybinds", "History", "Help"):
            page = ttk.Frame(self.tabs, padding=18)
            self.tabs.add(page, text=name)
            self.pages[name] = page
        self.build_controls()
        self.build_locations()
        self.build_targets()
        self.build_timers()
        self.build_keys()
        self.build_history()
        self.build_help()
        self.load_settings()
        self.history.load(ROOT / "runtime/encounters.jsonl")
        for key in self.history.rows:
            self.show_history_row(key)
        self.apply_hotkeys(show_error=False)
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.after(100, self.poll)

    def card(self, page, title):
        frame = ttk.LabelFrame(self.pages[page], text=title, padding=14)
        frame.pack(fill="x", pady=(0, 14))
        return frame

    def build_controls(self):
        frame = self.card("Controls", "Automation")
        self.start_button = ttk.Button(frame, text="▶  Start", command=self.start)
        self.stop_button = ttk.Button(frame, text="■  Stop", command=self.stop, state="disabled")
        self.start_button.pack(side="left", ipadx=35, ipady=12, padx=(0, 14))
        self.stop_button.pack(side="left", ipadx=35, ipady=12)
        ttk.Label(self.pages["Controls"], textvariable=self.status, wraplength=730,
                  font=("Segoe UI", 12)).pack(anchor="w", pady=14)
        timer = self.card("Controls", "Automatic window close")
        ttk.Label(timer, textvariable=self.countdown, font=("Segoe UI", 22, "bold")).pack(anchor="w")
        ttk.Label(timer, text="Set alarm duration and total close time in Timers. Move your mouse to cancel closing.",
                  wraplength=700).pack(anchor="w", pady=(8, 0))
        ttk.Label(self.pages["Controls"], textvariable=self.score).pack(anchor="w", pady=8)
        ttk.Label(self.pages["Controls"], textvariable=self.key_status, wraplength=730).pack(anchor="w")

    def build_locations(self):
        for title, label, action in (("Run button", self.location, self.select),
                                      ("Animal name header", self.region_label, self.select_region),
                                      ("Roblox window close (X)", self.exit_location, self.select_exit)):
            frame = self.card("Locations", title)
            button = ttk.Button(frame, text="Select location" if title != "Animal name header" else "Select rectangle", command=action)
            button.pack(side="left", padx=(0, 18))
            self.controls.append(button)
            ttk.Label(frame, textvariable=label).pack(side="left")
        button = ttk.Button(self.pages["Locations"], text="Disable automatic closing", command=self.clear_exit)
        button.pack(anchor="w")
        self.controls.append(button)
        ttk.Label(self.pages["Locations"], text="Select the name header including its blue/purple background, without level or health bars. All selections are intercepted and do not activate the game buttons.", wraplength=720).pack(anchor="w", pady=14)

    def build_targets(self):
        frame = self.card("Targets", "Stop automation when any selected target is found")
        for label, var in (("A name from my list", self.verify_names), ("A shimmering sound", self.detect_shimmer),
                           ("A corrupted animal (purple header)", self.detect_corrupted)):
            button = ttk.Checkbutton(frame, text=label, variable=var, command=lambda v=var: self.target_changed(v))
            button.pack(anchor="w", pady=4)
            self.controls.append(button)
        button = ttk.Button(frame, text="Select all targets", command=self.all_targets)
        button.pack(anchor="w", pady=(8, 0))
        self.controls.append(button)
        ttk.Label(self.pages["Targets"], textvariable=self.target_status, wraplength=730).pack(anchor="w", pady=(0, 10))
        ttk.Label(self.pages["Targets"], text="Edit your protected-name list in the Names tab. Name reading remains active for History even when name targeting is off.", wraplength=720).pack(anchor="w", pady=10)
        ttk.Label(self.pages["Names"], text="Animal names — one per line or comma-separated", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        ttk.Label(self.pages["Names"], text="This list stops automation only when listed-name targeting is selected in Targets.", wraplength=720).pack(anchor="w", pady=10)
        self.names_box = ScrolledText(self.pages["Names"], height=12, wrap="word", font=("Segoe UI", 11))
        self.names_box.pack(fill="both", expand=True, pady=(6, 0))
        self.controls.append(self.names_box)

    def build_timers(self):
        columns = []
        for col in range(2):
            self.pages["Timers"].columnconfigure(col, weight=1, uniform="timers")
            column = ttk.Frame(self.pages["Timers"])
            column.grid(row=0, column=col, sticky="nsew", padx=(0, 10) if col == 0 else (10, 0))
            columns.append(column)
        def card(column, title):
            frame = ttk.LabelFrame(column, text=title, padding=8)
            frame.pack(fill="x", pady=(0, 6))
            return frame
        for title, var, lower, upper, note in (
            ("Delay after encounter (seconds)", self.interval, 4, 20, "Scan starts 0.5 seconds before each click."),
            ("Backup click delay (seconds)", self.backup_delay, 1, 60, "One retry after the first click, unless a replacement encounter is accepted."),
            ("Encounter sound threshold (dBFS)", self.noise_db, -80, -5, "More negative is more sensitive. Any loud speaker sound can trigger an encounter.")):
            frame = card(columns[0], title)
            box = ttk.Spinbox(frame, from_=lower, to=upper, increment=.5 if lower > 0 else 1, textvariable=var, width=12)
            box.pack(anchor="w")
            ttk.Label(frame, text=note, wraplength=280).pack(anchor="w", pady=(8, 0))
            self.controls.append(box)
        frame = card(columns[1], "Rare alert timing (seconds)")
        for label, var in (("Alarm plays for", self.alarm_seconds), ("Close after detection", self.close_delay)):
            row = ttk.Frame(frame)
            row.pack(fill="x", pady=3)
            ttk.Label(row, text=label).pack(side="left")
            box = ttk.Spinbox(row, from_=5, to=3600, increment=1, textvariable=var, width=8)
            box.pack(side="right")
            self.controls.append(box)
        ttk.Label(frame, text="Both minimum 5 seconds. Close time includes the alarm and must be at least as long.", wraplength=280).pack(anchor="w", pady=(6, 0))
        frame = card(columns[1], "Alarm volume (%)")
        volume = ttk.Spinbox(frame, from_=0, to=100, increment=5, textvariable=self.alarm_volume, width=8)
        volume.pack(anchor="w")
        self.controls.append(volume)
        ttk.Label(frame, text="0 is silent; 100 is full alarm volume. Windows volume stays unchanged.", wraplength=280).pack(anchor="w", pady=(6, 0))
        frame = card(columns[1], "Alarm audio")
        ttk.Label(frame, textvariable=self.alarm_audio_label, wraplength=280).pack(anchor="w")
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(6, 0))
        for label, action in (("Choose file…", self.choose_alarm_audio), ("Default beep", self.reset_alarm_audio)):
            button = ttk.Button(row, text=label, command=action)
            button.pack(side="left", padx=(0, 6))
            self.controls.append(button)
        self.test_alarm_button = ttk.Button(frame, text="Test alarm", command=self.test_alarm)
        self.test_alarm_button.pack(anchor="w", pady=(6, 0))
        self.controls.append(self.test_alarm_button)
        ttk.Label(frame, textvariable=self.preview_status, wraplength=280).pack(anchor="w")

    def test_alarm(self):
        if self.preview_stop is not None:
            self.preview_stop.set()
            self.test_alarm_button.configure(state="disabled")
            return
        if self.process is not None:
            return
        try:
            config = AlarmSettings.from_settings(self.settings())
            config.validate()
            stop, done = threading.Event(), threading.Event()
            failed = start_alarm(config, stop=stop, done=done)
        except (ValueError, OSError) as exc:
            messagebox.showerror("Test alarm", str(exc), parent=self.window)
            return
        self.preview_stop = stop
        self.test_alarm_button.configure(text="Stop preview")
        self.start_button.configure(state="disabled")
        self.preview_status.set("Preview only — no window close.")
        self.window.after(100, lambda: self.poll_alarm_preview(stop, done, failed))

    def poll_alarm_preview(self, stop, done, failed):
        if not done.is_set():
            self.window.after(100, lambda: self.poll_alarm_preview(stop, done, failed))
            return
        self.preview_stop = None
        self.test_alarm_button.configure(text="Test alarm", state="normal")
        self.start_button.configure(state="normal")
        self.preview_status.set("Playback failed. Check audio/output." if failed.is_set()
                                else "Preview stopped." if stop.is_set() else "Preview finished.")

    def choose_alarm_audio(self):
        path = filedialog.askopenfilename(parent=self.window, title="Select alarm audio",
            filetypes=[("Audio files", "*.wav *.mp3 *.ogg *.flac *.aiff *.aif"), ("All files", "*.*")])
        if path:
            try:
                AlarmSettings(audio_path=path).validate()
            except ValueError as exc:
                messagebox.showerror("Alarm audio", str(exc), parent=self.window)
                return
            self.alarm_audio.set(path)
            self.alarm_audio_label.set(Path(path).name)

    def reset_alarm_audio(self):
        self.alarm_audio.set("")
        self.alarm_audio_label.set("Default beep")

    def build_keys(self):
        frame = self.card("Keybinds", "Global keyboard shortcuts")
        for row, (label, var) in enumerate((("Start", self.start_key), ("Stop", self.stop_key))):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", padx=(0, 20), pady=8)
            entry = ttk.Entry(frame, textvariable=var, width=25)
            entry.grid(row=row, column=1)
            self.controls.append(entry)
        button = ttk.Button(frame, text="Apply shortcuts", command=self.apply_hotkeys)
        button.grid(row=2, column=0, columnspan=2, sticky="w", pady=12)
        self.controls.append(button)
        ttk.Label(self.pages["Keybinds"], text="Examples: F6, F7, Ctrl+Alt+S. Start and Stop must be different. Shortcuts work while Roblox is focused. If a shortcut is already in use, choose another.", wraplength=710).pack(anchor="w", pady=10)
        ttk.Label(self.pages["Keybinds"], textvariable=self.key_status, wraplength=710).pack(anchor="w")

    def build_history(self):
        frame = ttk.Frame(self.pages["History"])
        frame.pack(fill="both", expand=True)
        self.history_table = ttk.Treeview(frame, columns=("time", "name", "status"), show="headings")
        for key, label, width in (("time", "Encounter time", 185), ("name", "Animal name", 200), ("status", "Result", 230)):
            self.history_table.heading(key, text=label)
            self.history_table.column(key, width=width)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.history_table.yview)
        self.history_table.configure(yscrollcommand=scroll.set)
        self.history_table.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        ttk.Button(self.pages["History"], text="Clear encounter history", command=self.clear_history).pack(anchor="e", pady=(12, 0))
        ttk.Label(self.pages["History"], text="Clearing this history leaves diagnostic logs and OCR screenshots intact.").pack(anchor="w", pady=6)

    def build_help(self):
        help_text = """SETUP
1. Keep Roblox in windowed mode. Select Run, the name-header rectangle, and optionally the window's X button in Locations.
2. Choose at least one target. Add names if listed-name targeting is enabled. OCR always reads names for History.
3. Set encounter and backup delays. Select and apply your Start/Stop shortcuts.
4. Open Controls and Start. Use Stop or the global Stop shortcut whenever needed.

GAME AND AUDIO
Turn background music and ambient sounds off in the game. Keep other programs silent: speaker capture hears their audio too. Nearby players and abilities can produce false encounter sounds.

KEEP THE SCREEN FIXED
Do not move or resize Roblox after selecting locations. Keep the header and Run button unobscured. Avoid moving the mouse during automation; moving it during the rare-alert countdown cancels automatic closing.

CLICKING AND TARGETS
An encounter sound schedules a first click. Each first/backup click gets a fresh scan 0.5 seconds before it. Listed names and purple headers stop only when their targets are enabled. Shimmer inference is skipped when its target is off. Unknown OCR text does not by itself stop a click.
The backup is one extra click, not a repeating loop. A sound rejected during cooldown preserves the backup. A replacement encounter gets a new timer.

RARE ALERT
A detected target stops automation and plays the alarm before clicking the selected Roblox X. Timers controls alarm duration, volume, optional audio file and total time before closing. Defaults are a 5-second alarm and closing 15 seconds after detection. Both times must be at least 5 seconds; alarm duration cannot exceed total close time. Short audio files repeat; longer files stop at the alarm duration. Move the mouse or press Stop to cancel closing. Without an X location the alarm is notification-only.

RESTART AND HISTORY
Press Start again once the previous process has finished. No stop-flag deletion is required; old STOP.json files are ignored. History shows encounter times, names and outcomes. Clear History does not remove diagnostic logs.

LIMITS
The first successful flee cannot be undone by a later backup scan. Verify crop selection and timing in-game before unattended use. Saved unknown crops are in runtime/ocr_unknown; process errors are in runtime/gui.log.
"""
        box = ScrolledText(self.pages["Help"], wrap="word", font=("Segoe UI", 10))
        box.pack(fill="both", expand=True)
        box.insert("1.0", help_text)
        box.configure(state="disabled")

    def target_changed(self, changed):
        if not any(v.get() for v in (self.verify_names, self.detect_shimmer, self.detect_corrupted)):
            changed.set(True)
            self.target_status.set("At least one target is required; the last target was kept enabled.")
        else:
            self.target_status.set("OCR always logs names. Disabled target checks do not run.")

    def all_targets(self):
        for var in (self.verify_names, self.detect_shimmer, self.detect_corrupted): var.set(True)
        self.target_status.set("All targets selected.")

    def select_point(self, attribute, label, prompt):
        self.selecting = True
        self.window.withdraw()
        try:
            point = select_click_position(self.window, prompt=prompt)
            if point is not None:
                setattr(self, attribute, point)
                label.set(f"X {point[0]}, Y {point[1]}")
        finally:
            self.selecting = False
            self.window.deiconify()

    def select(self):
        self.select_point("position", self.location, "Click the Run button location. Escape cancels.")

    def select_exit(self):
        self.select_point("exit_position", self.exit_location, "Click the Roblox window X location. This selection will not close it. Escape cancels.")

    def clear_exit(self):
        self.exit_position = None
        self.exit_location.set("Not selected — alarm only")

    def select_region(self):
        self.selecting = True
        self.window.withdraw()
        try:
            region = select_name_region(self.window)
            if region:
                self.region = region
                self.region_label.set(f"{region['width']} × {region['height']} at {region['left']}, {region['top']}")
        finally:
            self.selecting = False
            self.window.deiconify()

    def settings(self):
        return {"position": self.position, "exit_position": self.exit_position, "name_region": self.region,
                "delay": self.interval.get(), "backup_delay": self.backup_delay.get(), "noise_db": self.noise_db.get(),
                "alarm_seconds": self.alarm_seconds.get(), "close_delay": self.close_delay.get(),
                "alarm_volume": self.alarm_volume.get(), "alarm_audio": self.alarm_audio.get(),
                "target_names": self.verify_names.get(), "detect_shimmer": self.detect_shimmer.get(),
                "detect_corrupted": self.detect_corrupted.get(), "stop_names": self.names_box.get("1.0", "end").strip(),
                "start_key": self.start_key.get(), "stop_key": self.stop_key.get()}

    def save_settings(self):
        path = ROOT / "runtime/automation.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.settings(), indent=2), encoding="utf-8")
        return path

    def load_settings(self):
        try:
            data = json.loads((ROOT / "runtime/automation.json").read_text(encoding="utf-8"))
            self.position, self.region, self.exit_position = data.get("position"), data.get("name_region"), data.get("exit_position")
            self.interval.set(str(max(4, min(20, float(data.get("delay", 4))))))
            self.backup_delay.set(data.get("backup_delay", "8"))
            self.noise_db.set(data.get("noise_db", "-38"))
            self.alarm_seconds.set(data.get("alarm_seconds", "5"))
            self.close_delay.set(data.get("close_delay", "15"))
            self.alarm_volume.set(data.get("alarm_volume", "100"))
            self.alarm_audio.set(data.get("alarm_audio") or "")
            self.alarm_audio_label.set(Path(self.alarm_audio.get()).name if self.alarm_audio.get() else "Default beep")
            options = DetectionOptions.from_settings(data)
            self.verify_names.set(options.names)
            self.detect_shimmer.set(options.shimmer)
            self.detect_corrupted.set(options.corrupted)
            if not any((options.names, options.shimmer, options.corrupted)): self.detect_shimmer.set(True)
            self.names_box.insert("1.0", data.get("stop_names", ""))
            self.start_key.set(data.get("start_key", "F6"))
            self.stop_key.set(data.get("stop_key", "F7"))
            for point, label in ((self.position, self.location), (self.exit_position, self.exit_location)):
                if point: label.set(f"X {point[0]}, Y {point[1]}")
            if self.region: self.region_label.set(f"{self.region['width']} × {self.region['height']} selected")
        except (OSError, ValueError, TypeError, KeyError):
            pass

    def apply_hotkeys(self, show_error=True):
        try:
            self.hotkeys.apply(self.start_key.get(), self.stop_key.get())
            self.key_status.set(f"Global shortcuts: Start {self.start_key.get()} · Stop {self.stop_key.get()}")
            self.save_settings()
        except (ValueError, OSError) as exc:
            self.key_status.set(str(exc))
            if show_error: messagebox.showerror("Shortcuts", str(exc), parent=self.window)

    def set_running(self, running):
        for control in self.controls: control.configure(state="disabled" if running else "normal")
        self.start_button.configure(state="disabled" if running else "normal")
        self.stop_button.configure(state="normal" if running else "disabled")

    def start(self):
        if self.process is not None: return
        if getattr(self, "preview_stop", None) is not None: return
        if getattr(self, "selecting", False): return
        try:
            interval = validate_interval(self.interval.get())
            backup = validate_backup_delay(self.backup_delay.get())
            AlarmSettings.from_settings(self.settings()).validate()
            options = DetectionOptions(self.verify_names.get(), self.detect_shimmer.get(), self.detect_corrupted.get())
            options.validate(parse_names(self.names_box.get("1.0", "end")) if options.names else None)
            EncounterOnset(float(self.noise_db.get()))
            if self.position is None or self.region is None:
                raise ValueError("Select the Run location and name-header rectangle in Locations. OCR is required for history.")
            path = self.save_settings()
            command = worker_command(["--auto-run", "--click-position", *self.position,
                "--run-delay", interval, "--backup-delay", backup, "--settings", path,
                "--model", model_path(), "--event-dir", ROOT / "runtime",
                "--event-audio", ROOT / "runtime/detected.wav"])
            self.process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", env=os.environ | {"PYTHONIOENCODING": "utf-8"},
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (ValueError, OSError) as exc:
            messagebox.showerror("Cannot start", str(exc), parent=self.window)
            return
        self.detected = self.stopping = False
        self.exit_deadline = None
        self.countdown.set("No window close scheduled")
        self.activity = "Listening — waiting for an encounter"
        self.status.set("Starting model/OCR and collecting audio…")
        self.score.set("Waiting for audio")
        self.set_running(True)
        self.tabs.select(self.pages["Controls"])
        self.reader = threading.Thread(target=self.read_output, args=(self.process,), daemon=True)
        self.reader.start()

    def read_output(self, process):
        path = ROOT / "runtime/gui.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as output:
            for line in process.stdout:
                output.write(line)
                output.flush()
                self.messages.put(line.strip())
        process.stdout.close()

    def stop(self):
        if self.process is not None and self.process.poll() is None:
            self.stopping = True
            self.process.terminate()
            self.exit_deadline = None
            self.countdown.set("Automatic closing cancelled")
            self.status.set("Stopping…")
            self.stop_button.configure(state="disabled")

    def show_history_row(self, key):
        row = self.history.rows[key]
        values = (datetime.fromtimestamp(row["time"]).strftime("%Y-%m-%d %H:%M:%S"), row["name"], row["status"])
        if self.history_table.exists(key): self.history_table.item(key, values=values)
        else: self.history_table.insert("", "end", iid=key, values=values)

    def clear_history(self):
        self.history.clear()
        self.history_table.delete(*self.history_table.get_children())
        self.history_dirty = False

    def handle_event(self, event):
        key = self.history.ingest(event)
        if key:
            self.show_history_row(key)
            self.history_dirty = True
        if "score" in event:
            score = event["score"]
            text = f"Shimmer score: {score:.4f}" if score is not None else "Shimmer model off"
            if "noise_db" in event: text += f" · Volume {event['noise_db']:.1f} dBFS"
            self.score.set(text)
        kind = event.get("event")
        if kind == "encounter": self.activity = "Encounter heard — waiting for its scan/click"
        if kind == "name_checked": self.activity = f"Name: {event.get('name') or 'unknown'}"
        if kind == "run_clicked": self.activity = f"Click {event.get('click_number', 1)} sent"
        if kind == "backup_scheduled": self.activity = f"Backup click scheduled in {event['delay']:g} seconds"
        if kind == "backup_cancelled": self.activity = "Replacement encounter accepted; backup cancelled"
        if not self.detected and not self.stopping: self.status.set(self.activity)
        if kind in {"legendary", "corrupted", "shimmer", "paused"}:
            self.detected = True
            self.status.set(f"{kind.title()}: {event.get('name', '')} {event.get('reason', '')}".strip())
        if kind == "rare_alert":
            seconds = event.get("exit_after_seconds", 15)
            self.exit_deadline = event.get("close_at_unix", time.time() + seconds) if event.get("auto_close_enabled", True) else None
            self.countdown.set(f"{seconds:g} seconds" if self.exit_deadline else "Alarm only — close location not selected")
            self.status.set("Target found. Move the mouse to cancel automatic closing.")
        if kind == "auto_exit_cancelled":
            self.exit_deadline = None
            self.countdown.set("Automatic closing cancelled")
            self.status.set(event["reason"])
        if kind == "auto_exit_clicked":
            self.exit_deadline = None
            self.countdown.set("Window close click sent")

    def poll(self):
        for action in self.hotkeys.poll():
            self.start() if action == "start" else self.stop()
        for _ in range(200):
            try: line = self.messages.get_nowait()
            except queue.Empty: break
            try: self.handle_event(json.loads(line))
            except (ValueError, TypeError): continue
        if self.exit_deadline is not None:
            remaining = max(0, math.ceil(self.exit_deadline - time.time()))
            self.countdown.set(f"{remaining} seconds until window close")
        if self.history_dirty and time.monotonic() - self.last_history_save >= 1:
            self.history.save()
            self.history_dirty = False
            self.last_history_save = time.monotonic()
        if self.process is not None and self.process.poll() is not None and not self.reader.is_alive() and self.messages.empty():
            code = self.process.returncode
            self.process = None
            self.set_running(False)
            if self.stopping: self.status.set("Stopped")
            elif not self.detected: self.status.set("Stopped" if code == 0 else "Process error — see runtime/gui.log")
            if self.exit_deadline is not None:
                self.exit_deadline = None
                self.countdown.set("Automatic closing ended")
        if self.closing and self.process is None:
            self.hotkeys.close()
            self.history.save()
            self.window.destroy()
            return
        self.window.after(100, self.poll)

    def close(self):
        if self.preview_stop is not None:
            self.preview_stop.set()
        try: self.save_settings()
        except OSError: pass
        self.closing = True
        self.stop()


def main():
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.SetProcessDPIAware()
    window = tk.Tk()
    AutomationGUI(window)
    window.mainloop()


if __name__ == "__main__":
    main()
