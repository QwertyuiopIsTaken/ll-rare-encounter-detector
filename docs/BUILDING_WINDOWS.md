# Building a Windows release

Build on 64-bit Windows with a patched Python 3.12 (at least 3.12.1) and a trained `saved_models/shimmer.pt`. Python 3.12.0 has a known frozen-code bug and is rejected by the builder. The spec bundles the model, offline RapidOCR models/configuration, logo, SoundCard headers, native libraries and dependency notices. Runtime settings, screenshots, logs, training datasets and input encounter audio are excluded.

```powershell
python -m pip install -r requirements-build.txt
python -m unittest discover -s tests
python -m tools.build_windows
python -m tools.check_windows_bundle release/LoomianEncounterDetector-0.1.0-beta.1-windows-x64.zip
```

If your installed Python is 3.12.0, `python -m tools.prepare_build_python` downloads the official Python 3.12.10 embeddable runtime into `build/python-3.12.10`, reusing the installed CPython-3.12-compatible dependency wheels and Tcl/Tk for building. It does not install, upgrade, or register Python in Windows. Build with `build/python-3.12.10/python.exe -m tools.build_windows` instead. The released app includes the patched interpreter and is checked for dependencies loaded from outside its bundle.

The app folder is `dist/LoomianEncounterDetector`. The distributable ZIP and SHA-256 checksum are in `release/`. Build intermediates and release artifacts are Git-ignored. Change `encounter_detector.__version__` for a new release. The build uses PyInstaller's console bootloader with its own GUI-launch console hidden; this preserves stdout pipes for the background detector process. Frozen workers run the same executable with `--worker`, rather than trying to invoke an external Python interpreter.

`tools.check_windows_bundle` extracts the ZIP into a new path containing spaces, removes Python directories from PATH, clears Python path/home variables, isolates LOCALAPPDATA, and runs the executable's offline self-test. It checks model inference, OCR/color, silent playback, the desktop/logo, worker stdout and bundled dependency locations. It never sends game input or records speaker output. This catches packaging mistakes but does not prove compatibility with a clean Windows installation or real gameplay.

Publication uses an existing GitHub login from GH_TOKEN/GITHUB_TOKEN or Git's credential helper. Tokens are kept in memory and never printed or written into artifacts. Push the source commit first, then prepare release notes and run:

```powershell
python -m tools.github_release --list
python -m tools.github_release --tag v0.1.0-beta.1 --target YOUR_PUSHED_COMMIT --notes release/notes.md --asset release/LoomianEncounterDetector-0.1.0-beta.1-windows-x64.zip --asset release/LoomianEncounterDetector-0.1.0-beta.1-windows-x64.zip.sha256
```

The publisher creates a draft, uploads both assets, and only then publishes it as a prerelease. If an upload fails, the draft remains unpublished; a retry resumes only matching assets/commit, and never replaces a published release. Repository visibility is unchanged. The publisher is specific to this project's GitHub repository.

After the maintainer confirmed the initial packaged app worked, the existing release was marked stable and latest on GitHub. Its original beta tag, artifact names and checksums were preserved. For future builds, keep the initial prerelease workflow, then promote a successfully tested release through GitHub's release settings.
