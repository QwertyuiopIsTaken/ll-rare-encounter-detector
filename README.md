# Loomian shimmer detector

Mixes the supplied animal calls with `shimmer.mp3`, trains a binary CNN, and detects shimmer in audio files or Windows speaker loopback. The CNN and training pipeline are adapted from `C:/Users/ricky/ml-audio-processing`. This project uses overlapping sounds instead of the old music-transition task. Original source projects and input audio are preserved. The old drum checkpoints are incompatible; train a new model.

The current workspace already includes generated MP3s and a trained `saved_models/shimmer.pt`. You can run inference or live monitoring immediately with the installed dependencies. See [RESULTS.md](RESULTS.md) for measured synthetic-test results and their limits. Choose a new `--output` path if you rerun generation or training.

Run commands from this project directory in PowerShell. Python 3.10 or newer is required; this workspace was tested with Python 3.12. Install dependencies with:

```powershell
python -m pip install -r requirements.txt
```

Install matching `torch` and `torchaudio` releases (CPU wheels work). MP3 decoding and encoding use SoundFile/libsndfile; SoundFile 0.13.1 Windows wheels include the necessary codec. No FFmpeg is required.

If an earlier installation produces `RuntimeError: Numpy is not available`, restore compatible packages with `python -m pip install "numpy==1.26.4" "opencv-python==4.11.0.86"`, then restart the running Python program. The requirements constrain NumPy below 2 and OpenCV below 4.12 to support the existing PyTorch 2.2 Windows build.

## Mix two complete sounds

```powershell
python mix_audio.py pair encounter-sounds/Babore-call.ogg shimmer.mp3 babore-shimmer.mp3
python mix_audio.py pair encounter-sounds/Twilat-call.ogg shimmer.mp3 twilat-shimmer.mp3 --offset 0.15 --shimmer-db -6
```

Both start at the same time by default. `--offset` delays shimmer; gains are in dB. Output keeps the longest tail and is scaled if needed to prevent clipping. `--duration` adds padding but refuses to truncate either input. A single-pair export uses 44.1 kHz mono by default.

To export all 55 complete call/shimmer overlays as MP3s under `combined-sounds/`:

```powershell
python mix_audio.py pairs
```

These clean full-length files are separate from the varied training windows described below. Do not randomly split these together with their augmented derivatives; use the generated manifest's source assignments.

## Generate labeled MP3s

```powershell
python mix_audio.py dataset
```

With the supplied 55 calls and the default 12 variants, this exports **1,320 MP3s** plus `dataset/manifest.json`. Each call produces 12 shimmer-positive / negative pairs. Variants include different volumes, offsets, partial shimmer windows, and low-level noise. Every sixth pair has no call, giving shimmer-only positives and quiet negatives. No background music is added. Training files use 16 kHz mono and four-second windows.

Files are under `dataset/{train,validation,test}/{shimmer,no_shimmer}/`. Calls are split by original file content **before** mixing; duplicate source files stay together. The default split uses 39 training, 8 validation, and 8 test animals. The manifest records labels, original sources, hashes, gains and offsets. All splits use the same single shimmer template, so these are tests of synthetic mixtures with unseen calls, not independent real recordings of shimmer.

Use `--variants 30 --output dataset_v2` for more variants. Output directories must be empty to prevent stale files from contaminating training. More synthetic copies cannot replace diverse real gameplay audio.

## Train and predict

```powershell
python train.py
python inference.py babore-shimmer.mp3
python inference.py encounter-sounds/Babore-call.ogg
```

Training uses a logits-based loss, small frequency masks, early stopping on validation loss, and a threshold calibrated on validation scores. `--max-fpr 0.01` sets an **empirical validation-window** false-positive limit; it does not guarantee a live false-alarm rate. With 96 negative validation windows, this allows zero observed false positives. The held-out test split is evaluated after model/threshold selection. Check `saved_models/shimmer.metrics.json` for precision, recall, confusion counts, and per-file test scores. The checkpoint stores preprocessing and threshold settings so inference uses the same parameters.

Useful options: `--epochs 25`, `--patience 6`, `--device cpu`, `--threads 4`, `--output saved_models/another.pt`, and `--manifest dataset_v2/manifest.json`. Existing model outputs are preserved; choose a new filename for another run. Predictions are scores, not calibrated probabilities of an actual rare encounter.

Before relying on automatic stopping, collect separate music-off gameplay sessions containing normal calls, menu/UI sounds, battles, and actual shimmer events. Keep whole recording sessions separate across training, validation, and final testing. Include those real negative sounds in the next dataset, then measure missed events and false stops per hour on long untouched recordings. Short synthetic-window scores cannot establish those event-level results. The current generator does not automatically ingest labeled gameplay sessions.

## Live speaker loopback and automation integration

```powershell
python live_detect.py --list-devices
python live_detect.py
# Optional: use an exact id printed above:
python live_detect.py --speaker "OUTPUT_DEVICE_ID" --hits 2
```

This listens to the default output device, including other applications using that device. It never changes speaker volume or mute. Capture runs independently of inference; an overflow or device error stops monitoring with an error instead of silently dropping audio. Recording starts only when you run the live command. The output device should already be playing at its normal volume, with game music disabled.

The detector checks a rolling four-second window every 0.2 seconds, including left-padded startup windows. Two consecutive positive, non-silent windows trigger by default. It prints a JSON event, creates `runtime/STOP.json`, saves the triggering window as `runtime/detected.wav`, and exits. Processing latency and partial-shimmer performance must be tested on your machine. Correlated overlapping windows do not provide independent confirmations.

In monitoring-only mode, your separate automation must honor the stop flag. For example, add this check before every action and during waits:

```python
from pathlib import Path
import time

STOP_FILE = Path(r"C:\Users\ricky\ll-rare-encounter-detector\runtime\STOP.json")

def interruptible_wait(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if STOP_FILE.exists():
            raise SystemExit("Shimmer detected; automation stopped")
        time.sleep(min(0.05, max(0, end - time.monotonic())))

# Check STOP_FILE before every game action as well.
```

Also stop automation if the detector process exits unexpectedly or stops producing status updates. Review the recorded event before deleting the stop file and rearming. The live command refuses to start with an existing stop flag. `--threshold` overrides calibration and `--hits` changes consecutive-window confirmation; tune these using real recordings.

Loopback records all output channels before downmixing, following [SoundCard's Windows/WASAPI guidance](https://soundcard.readthedocs.io/en/stable/). Model training follows PyTorch's [BCEWithLogitsLoss](https://docs.pytorch.org/docs/stable/generated/torch.nn.modules.loss.BCEWithLogitsLoss.html) guidance.

## Encounter-triggered automation and name checks

```powershell
python -m pip install -r requirements-automation.txt
python main.py
```

1. Select the click location (usually Run).
2. Select the name-header rectangle around the animal name and its colored background.
3. Enter names to stop for in the textbox, one per line or comma-separated. An empty list is allowed for name logging without name-based stopping.
4. Set **Delay after encounter**, from **4 to 20 seconds** (default 4). Press Start.

Both the GUI and CLI enforce this delay range. Older saved settings below 4 seconds are raised to 4 when the GUI opens. The separate wait-before-scanning control is removed; its old saved value is ignored. Scanning now starts **0.5 seconds before each scheduled click**, including the backup: a 5-second first-click delay scans at 4.5 seconds; an 8-second backup delay scans 7.5 seconds after the first click. Settings are saved in `runtime/automation.json`.

After 0.6 seconds of quiet, a volume rise above the encounter threshold schedules the first click from the detected sound onset. Sound detection has 0.2-second timing resolution. Sustained sound does not repeatedly click, and there is a one-second refractory period after each click. The volume gate reacts to any sufficiently loud speaker audio, not exclusively animal calls. Keep music off and other apps quiet; use the displayed block volume to adjust the dBFS threshold.

After the first click actually completes, a **single backup click** is scheduled using the GUI's **Backup click delay** (1-60 seconds, default **8 seconds**, preserving the previous local setting). This is separate from the 4-20 second encounter delay. The selected value is saved and drives the timer, status text and `backup_scheduled.delay` log field.

A backup is cancelled for a sound only **after** the program accepts that sound as a replacement encounter and schedules its new first click. Sounds rejected during the one-second post-click cooldown, during an already pending encounter, or because audio is stale leave the backup intact. The log records `sound_ignored`, a reason, `backup_preserved`, and remaining backup time. An accepted replacement produces `backup_cancelled` with its `replacement_id`, followed by the new `encounter` event. Sound triggering remains volume-based: an ability sound outside the cooldown can still become an encounter, but it schedules a replacement click instead of leaving automation idle. No header-transition confirmation is required.

Shimmer suspicion still cancels the backup, and confirmed shimmer, purple detection, or a protected-name match stops all automation. Stale audio or an overdue backup never causes a catch-up click. The backup does not schedule a third click. Click logs include `click_number` (1 or 2).

Both the first and backup clicks go directly to the selected screen coordinates. There is no cursor glide or hover wait, and cursor arrival does not gate the click. Audio, shimmer, protected-name, purple-header and overdue-click checks still apply.

Enable **Stop on corrupted animals (purple header)** in the GUI to detect the purple header shown in the supplied example. This setting is saved and is off by default. Select the header strip containing the animal name **and its colored background**, excluding the health/energy bars and level area. The same rectangle is used for OCR and color detection. Normal blue headers do not trigger this check.

The color check runs on each scheduled name-region capture, starting 0.5 seconds before each click. It requires purple to cover at least 30% of the selected rectangle and at least 65% of its sufficiently saturated, non-dark pixels. White lettering and dark scenery are excluded from the color comparison. It runs before OCR and can independently stop an animal that makes no shimmer or whose name is unreadable. Name reading can be disabled while purple detection remains enabled; no OCR model is loaded in that mode. A corrupted detection stops the process, preventing both first and backup clicks, saves `runtime/STOP.json`, and logs an event with `event: "corrupted"`. The logged name can be unknown if color detection stops the process before any OCR read.

Color thresholds were tested against the supplied purple/blue header images and brightness variants. Other lighting, filters, or an incorrectly selected region require an in-game check. Reselect the region if it contains only letters or includes large unrelated areas.

Both the first and backup clicks require their own completed name/color check when those options are enabled. A first-click result cannot approve the backup. Protected-name or purple matches stop the process before dispatch. Unreadable results still follow the existing continue rule. If checks do not finish by 0.35 seconds after the scheduled time, automation pauses rather than issuing an unchecked/overdue click. Audio monitoring continues while the screen worker runs. `scan_requested`, `scan_complete` and `scan_incomplete` logs carry the click number.

The backup check mainly protects encounters where the first click missed or was blocked. It cannot recover an animal already fled from by the first click. Nearby-player sounds can still trigger a timer; this change does not introduce header-transition confirmation or classify which player made the sound.

The OCR worker captures only the selected rectangle and takes two fresh reads, starting 0.5 seconds and 0.3 seconds before each click. Images stay local. A name stops automation **only if it exactly matches a GUI stop-list entry after normalization** (capitalization, spacing and punctuation are ignored). Fuzzy near-matches are no longer used. There is no known-name catalog or ordinary-name approval step. Unknown, low-confidence, inconsistent or unreadable OCR results allow clicking once that click's screen check finishes. An unfinished screen check is an operational failure and cannot authorize a click. If a protected name is not read correctly, it cannot stop automation. The retired `assets/known-names.txt` file is not used; any existing local copy is preserved and ignored by Git.

Shimmer detection continues independently throughout the delay and still stops automation on confirmation. A shimmer suspicion, audio backlog, capture/OCR error, unfinished screen check, or a click more than 0.35 seconds overdue can still pause the program for an operational reason. Name-reading failure by itself does not pause it. Late OCR results are still logged; a late protected-name match stops further automation but cannot undo an already completed click. Keep the region unobscured and test with normal gameplay.

When an OCR read has no usable name (or returns literal `unknown`), the exact selected crop is saved under **`runtime/ocr_unknown/`**. Up to two crops can be saved per click, one per failed attempt. Filenames, metadata and log rows identify `click_number` (1 or 2). Each PNG has a JSON sidecar containing the encounter ID, attempt number, selected rectangle, raw returned OCR text and confidence. `name_checked` events include `crop_path` and `diagnostic_path`; these are local files, not full-screen captures. A save failure is logged as `diagnostic_error` and does not change click scheduling. These files help distinguish a wrong crop, transition timing and OCR recognition problems. The uncertain-lettering fallback has been removed: each read uses only the original crop.

Each encounter has an ID. The GUI log `runtime/gui.log` includes encounter, name-read, click and stop events. `runtime/encounters.jsonl` appends these encounter records across runs. Every record carries the encounter ID, best observed name and reading status. Each name-read record also includes raw `ocr_text`; if nothing was read, the name is explicitly `unknown`. A later blank read does not erase a previously observed name. When name checking is disabled, names cannot be read and are logged as unknown. A shimmer stop before the first scan can also have an unknown name. IDs are local to each run; timestamps distinguish sessions.

Stop or closing the GUI terminates its automation process. Review a stopped encounter before clearing its saved stop and restarting. The GUI must not cover the click position or name rectangle.

The CLI equivalent using saved GUI settings is:

```powershell
python live_detect.py --auto-run --settings runtime/automation.json --click-position 1000 750 --run-delay 5 --backup-delay 8
```

CLI coordinates and first-click delay come from the arguments. `--backup-delay` overrides the saved backup delay; otherwise its saved value or the 8-second default is used. The settings supply the name region, stop-list text, name-check toggle and noise threshold. The purple-header toggle is independent of name reading. Without a settings file, automation is audio-only; without `--auto-run`, the CLI only monitors audio. Ctrl+C stops the CLI and PyAutoGUI's corner fail-safe remains enabled. In-game OCR accuracy and transition timing require manual testing.

## Rare-animal alarm and three-click leave sequence

The GUI has three separate location selectors under **Automatic leave**:

1. **Select Menu**: choose the Roblox menu button.
2. Open that menu manually, then use **Select Leave** to choose its Leave button.
3. Click Leave manually to display its confirmation, then use **Select Confirm** to choose the confirmation button. The overlay selection does not activate that button. Dismiss the confirmation after setup and return to the game before starting automation.

Each selection is intercepted by the overlay. You may open/close the menus manually between selections. Keep the Roblox window in the same position and size. All three points are required when auto-exit is configured; partial setup blocks Start with a clear message. **Disable auto-exit / clear locations** clears all three points for alarm-only notifications. Settings are saved as `exit_positions` with `menu`, `leave`, and `confirm` entries in `runtime/automation.json`. The previous single window-close coordinate is ignored and is never reused for this sequence.

A shimmer, protected-name match or purple-header detection stops automation and starts a five-second beep alarm. It then waits ten more seconds. If the user has not moved the mouse, it clicks **Menu**, waits **one second**, clicks **Leave**, waits **one second**, then clicks **Confirm**. There is no window-close click or keyboard exit sequence in the main program. Operational pauses and OCR/capture errors do not trigger automatic leaving.

Mouse movement during the alarm, countdown or pauses between clicks cancels the remaining sequence. Automatic cursor movement to a selected point is expected and does not count as user acknowledgement. The alarm still finishes its five seconds. Mouse movement is polled about every 50 milliseconds. Before each click, Roblox Player must be focused and the selected point must belong to that same window; lost focus or an obscured/out-of-window target cancels the rest. A browser Roblox page is not treated as Roblox Player. Failed alarm playback cancels auto-exit. System volume and mute settings are not changed.

The GUI displays each step and stays responsive. Stop or closing the GUI terminates the waiting detector process. The saved stop flag remains and prevents automatic rearming. Logs include `rare_alert`, `auto_exit_cancelled`, `auto_exit_clicked` (with `step`), and `auto_exit_complete`. Completion means the three clicks were sent; leaving the game is not visually verified. The standalone keyboard test remains a diagnostic only and is not used by the main program.

No extra packages are required. Tests simulate click order, menu waits, user versus automatic mouse movement, focus/target checks, incomplete setup and cancellation. The actual Roblox menu sequence requires an in-game test; no real leave clicks were issued during implementation.

## Checks

```powershell
python -m unittest discover -s tests -v
```

Tests cover actual overlap and tail retention, MP3 round trips, source leakage prevention, short-file/tail inference, shared preprocessing, threshold ties, stop latching, and capture-thread overflow handling with a simulated recorder. Live hardware capture and game integration require a manual test.
