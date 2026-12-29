"""Smoke-test a freshly extracted release with Python absent from PATH."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--report", type=Path, default=ROOT / "build/bundle-self-test.json")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("This diagnostic requires Windows")
    report_path = args.report.resolve()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bundle test ", dir=ROOT / "build") as directory:
        folder = Path(directory).resolve()
        with zipfile.ZipFile(args.archive) as archive:
            for entry in archive.infolist():
                if not (folder / entry.filename).resolve().is_relative_to(folder):
                    raise ValueError("Archive contains an unsafe path")
            archive.extractall(folder)
        windows = Path(os.environ.get("SystemRoot", "C:/Windows"))
        env = os.environ.copy()
        for name in ("PYTHONHOME", "PYTHONPATH", "PYTHONUSERBASE"):
            env.pop(name, None)
        env.update({"PATH": str(windows / "System32") + os.pathsep + str(windows),
                    "PYTHONNOUSERSITE": "1", "LOCALAPPDATA": str(folder / "isolated user data"),
                    "PYINSTALLER_RESET_ENVIRONMENT": "1"})
        discovery = subprocess.run([str(windows / "System32/where.exe"), "python"],
                                   env=env, cwd=folder, capture_output=True)
        if discovery.returncode == 0:
            raise RuntimeError("Python is still available on the restricted PATH")
        executable = folder / "LoomianEncounterDetector/LoomianEncounterDetector.exe"
        result = subprocess.run([str(executable), "--self-test", "--report", str(report_path)],
            env=env, cwd=folder, capture_output=True, text=True, encoding="utf-8", timeout=180,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        print(result.stdout, end="")
        if result.stderr:
            print(result.stderr)
        if result.returncode or not report_path.is_file():
            raise SystemExit(result.returncode or 1)
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if not report["passed"] or not report["frozen"]:
            raise SystemExit("Packaged self-test did not pass")
        print("Extracted ZIP passed with Python absent from PATH and isolated settings.")


if __name__ == "__main__":
    main()
