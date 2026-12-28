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

1. Select the click location (usually the Run button).
2. Select the **name rectangle** by dragging around only the animal's name, excluding level numbers and other UI text.
3. Enter names to stop for in the textbox, one per line or separated by commas. Matching ignores capitalization, spaces and punctuation. These can be any names you want to keep, not only legendaries.
4. Set **Wait before scanning** (default 1.2 seconds) to let the encounter transition finish. Set **Delay after encounter** for the click (default 2.5 seconds, maximum 5). Both times are measured from the sound onset; leave at least 1 second between scan start and click. For example, scan at 2 seconds and click at 3.5 seconds. Keep name checking enabled and press Start.

The settings and name list are saved in `runtime/automation.json`. Stop or closing the GUI terminates the automation process. Review a stopped encounter before using **Clear saved stop / rearm...** to restart. Errors are recorded in `runtime/gui.log`.

There is **no periodic clicking**. After at least 0.6 seconds of quiet, a rise above the encounter volume threshold creates one pending click, scheduled X seconds from the detected onset. Timing is quantized by the 0.2-second capture hop. Sustained sound does not keep creating clicks. There is a one-second refractory period after a click. The volume detector responds to any sufficiently loud speaker sound, including other apps or menu effects; it is not an animal-call classifier. Keep music off and other output quiet. The GUI shows block volume in dBFS: make the encounter threshold more negative for quieter calls, or less negative to ignore small noises. Calibrate with normal gameplay first.

Shimmer detection runs continuously. Any positive shimmer prediction blocks the pending click; confirmed shimmer stops the program and saves the event. A suspicion that does not confirm still pauses at the pending deadline rather than risking a click. Set X long enough for the actual in-game shimmer and name animation to appear. Very short delays can miss later shimmer, or pause because there is not enough time to read the name; start with 2.5 seconds and test.

Name checks use offline RapidOCR and capture only the selected rectangle through MSS. No screenshots are uploaded. Up to four reads are spread through the delay, starting after the configurable wait (default 1.2 seconds) for the name UI to settle, with a final check near the deadline. The OCR work runs separately from audio processing. Listed names and near matches stop immediately and conservatively. Ordinary approval requires the final two reads to agree at confidence >= 0.85 and match the known-name catalog. Unknown, low-confidence or inconsistent names pause automation. Errors also inhibit clicking.

`assets/known-names.txt` initially contains the names from the 55 supplied call files. Add other ordinary animal names there if they are encountered; otherwise those names will correctly remain unverified and pause the program. The stop list always takes precedence over this catalog. Keep the game window fixed and the name region unobscured; the program cannot establish that a name belongs to a new encounter if the game continues showing its previous name throughout the verification period.

A recognized ordinary name permits **one** click when X seconds has elapsed. There is no early 4.75-second eligibility at the five-second setting anymore. Verification must finish by the scheduled time. The next audio check can dispatch an approved click up to 0.35 seconds afterward; a longer stall, audio backlog, or missing approval causes a saved pause instead of a late click. Nothing is automatically retried after such a pause. Safety checks take precedence over the delay.

The checkbox can explicitly disable name checks for audio-only automation, in which case silent legendaries are not protected by vision. The command-line equivalent using saved GUI settings is:

```powershell
python live_detect.py --auto-run --settings runtime/automation.json --click-position 1000 750 --run-delay 2.5
```

The CLI delay and coordinates are supplied by its arguments; the settings file supplies the name region, stop list, name-check toggle and encounter volume threshold. Without `--auto-run`, the CLI remains an audio-only monitor. Without a settings file, `--auto-run` uses sound-triggered clicks with name verification disabled. No screen template matching is used.

Ctrl+C stops the CLI; PyAutoGUI's corner fail-safe aborts the next click when the pointer is in a screen corner. Actual gameplay capture, UI timing, and OCR accuracy require an in-game test. Do not cover the selected click location or name rectangle with the GUI.

## Checks

```powershell
python -m unittest discover -s tests -v
```

Tests cover actual overlap and tail retention, MP3 round trips, source leakage prevention, short-file/tail inference, shared preprocessing, threshold ties, stop latching, and capture-thread overflow handling with a simulated recorder. Live hardware capture and game integration require a manual test.
