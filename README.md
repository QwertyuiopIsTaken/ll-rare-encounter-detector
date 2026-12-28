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

## Automatically click Run

For the desktop control panel, run:

```powershell
python main.py
```

Choose **Select click location**, click the desired spot in the overlay, set the interval, then press **Start**. **Stop** or closing the GUI terminates its automation process. Controls remain locked until the process has exited. The panel displays current status and shimmer score; errors are logged in `runtime/gui.log`. Settings can be changed while stopped. After a detection, review the encounter and use **Clear saved shimmer stop…** before restarting.

Intervals are limited to **0.2–5 seconds** in both the GUI and command line. Typed values outside that range are rejected. A click more than 0.5 seconds overdue, or more than 5 seconds after its scheduling reference, is discarded and its listening timer restarts. At the five-second setting, scheduling begins at 4.75 seconds to leave a polling margin. Audio safety checks always take priority: the program can postpone or skip clicks while shimmer is suspected or audio is behind. This is not a guarantee that a click occurs every five seconds.

The GUI uses Tkinter included with the tested Windows Python installation. No new packages are needed. The command-line interface remains available:

```powershell
python -m pip install -r requirements-automation.txt
python live_detect.py --auto-run
```

A translucent overlay appears over the primary display. Click once at the location you want the program to click (usually the Run button). That selection click is intercepted by the overlay and is not sent to the game. Press Escape to cancel. Keep the game in the same position afterward; this mode does not inspect the screen or verify that Run is visible.

The program collects a full audio window, then requires 2.5 seconds of uninterrupted negative predictions before clicking. It repeats at that position at most once every 2.5 seconds while no shimmer is detected. `--run-delay 3.5` changes the interval. Audio monitoring continues during the interval. A pending positive prediction, stop flag, capture problem, or audio backlog blocks clicking and restarts the listening delay. Confirmed shimmer saves the event and stops the program.

You can skip the overlay with `python live_detect.py --auto-run --click-position 1000 750`. Coordinates are converted to built-in Python integers before clicking or logging. The trained model is unchanged. OpenCV and the old button image are no longer needed for automation.

Ctrl+C stops the program. PyAutoGUI's corner fail-safe remains enabled and aborts the next click when the mouse is in a screen corner. Review and remove any existing `runtime/STOP.json` only when you intend to rearm. Without `--auto-run`, the program only monitors audio. This mode only clicks the selected location; it does not move the character to start encounters.

Automated tests cover interval timing, interruption by positive predictions, and NumPy coordinate serialization. The selection overlay and actual game clicking require a manual test; no real clicks were issued during implementation.

## Checks

```powershell
python -m unittest discover -s tests -v
```

Tests cover actual overlap and tail retention, MP3 round trips, source leakage prevention, short-file/tail inference, shared preprocessing, threshold ties, stop latching, and capture-thread overflow handling with a simulated recorder. Live hardware capture and game integration require a manual test.
