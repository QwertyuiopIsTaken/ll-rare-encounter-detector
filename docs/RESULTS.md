# Verification results

The supplied files were processed and the new model was trained in this workspace.

| Artifact | Result |
| --- | --- |
| `combined-sounds/` | 55 complete animal-call + shimmer MP3 overlays, 44.1 kHz mono |
| `dataset/` | 1,320 four-second MP3s, 16 kHz mono; 660 per class |
| Split sizes | 936 training / 192 validation / 192 test clips |
| Source split | 39 training / 8 validation / 8 test animal calls |
| `saved_models/shimmer.pt` | Best checkpoint from epoch 23 of 25, CPU training |
| Decision threshold | 0.5009341805707663, selected using validation only |
| Held-out synthetic test | 96 true positives, 96 true negatives, 0 false positives, 0 false negatives |
| Synthetic test precision / recall | 100% / 100% on these clips |
| Automated checks | 10 tests passed |

The test calls were excluded from training. All splits still share the same supplied shimmer template. These results measure synthetic mixtures with unseen calls; real gameplay accuracy and false stops per hour are **unmeasured**. The 192 test variants come from eight source calls, not 192 independent recording sessions.

Additional smoke checks:

- All 55 complete overlays scored above the saved threshold. These include training-source calls and are not a second independent accuracy estimate.
- A simulated rolling stream with a held-out `Geklow-call.ogg` and shimmer beginning at 2 seconds triggered at 3 seconds. The matching normal-call stream did not trigger. This used 0.2-second hops, left-padded startup windows, and two consecutive hits, matching the live decision path. It excludes real capture and wall-clock processing delays.
- The Windows Realtek output device was enumerated successfully. Hardware recording was not started during verification.
- `saved_models/shimmer.metrics.json` contains full training history and test scores. `saved_models/streaming_check.json` contains the extra synthetic stream results.

These measurements describe the initial audio-model verification. Launch the current desktop controller with `python main.py`; stop flags are no longer created or required. See [README](../README.md) for the tabbed GUI, target choices, global shortcuts, history, and window-close countdown. Actual game behavior still requires an in-game test.
