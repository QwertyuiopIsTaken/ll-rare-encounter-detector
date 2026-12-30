# Windows release

1. Extract the entire ZIP into a normal folder, such as Downloads or Documents.
2. Open the extracted LoomianEncounterDetector folder and double-click LoomianEncounterDetector.exe.
3. Keep the _internal folder next to the executable. Python and pip are not needed.
4. Configure Locations, Targets, Names and Timers before Start. Settings from another computer are not included.

The selected logo, trained shimmer model and offline OCR models are included.
Settings, history, logs and unknown OCR crops are saved under:
%LOCALAPPDATA%\LoomianEncounterDetector\runtime

Use windowed Roblox and select its Run button, name header and optional window X location. Keep Roblox fixed and unobscured. Turn background music and ambient sounds off, and keep other programs silent. The program captures speaker output, so sounds from other apps or nearby players may trigger encounters. Mouse movement during a target alert cancels automatic window closing. Use Test alarm to preview audio without detection or closing Roblox.

The maintainer confirmed the packaged app works and promoted the existing build to a stable release. Its original beta build tag, filenames, embedded version and executable are retained so existing downloads and checksums stay valid. This is an unsigned build. Basic bundle diagnostics were run on the developer's Windows machine with Python excluded from the launch environment; clean-install testing remains unverified. The model's synthetic test results do not establish live-game accuracy.

Optional offline diagnostics, from a terminal in the extracted folder:
LoomianEncounterDetector.exe --self-test --report self-test.json

Diagnostics check model inference, OCR, color detection, silent audio playback, GUI resources and the detector subprocess. They do not record speaker output, click, send keys or close Roblox. They briefly create a hidden GUI and use a temporary settings directory.

Third-party dependency licenses and build versions are in _internal\THIRD_PARTY. The archive's separate .sha256 file provides its download checksum.
