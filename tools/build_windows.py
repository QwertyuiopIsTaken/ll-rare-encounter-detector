"""Build a portable Windows folder and ZIP, including dependency notices."""
import argparse
import hashlib
from importlib.metadata import distributions
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import zipfile

from encounter_detector import __version__

ROOT = Path(__file__).resolve().parent.parent


def prepare_notices():
    folder = ROOT / "build/release-resources/THIRD_PARTY"
    folder.mkdir(parents=True, exist_ok=True)
    packages = []
    for dist in distributions():
        name = dist.metadata.get("Name", "unknown")
        packages.append({"name": name, "version": dist.version})
        target = folder / name.replace("/", "_").replace("\\", "_")
        for entry in dist.files or []:
            path = Path(str(entry))
            if path.name.lower().startswith(("license", "copying", "notice", "copyright")):
                source = Path(dist.locate_file(entry))
                if source.is_file():
                    target.mkdir(parents=True, exist_ok=True)
                    # Preserve the original dependency-relative path to avoid collisions.
                    safe = Path(*[part for part in path.parts if part not in ("..", ".")])
                    output = target / safe
                    output.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, output)
    (folder / "BUILD_ENVIRONMENT.json").write_text(json.dumps(sorted(packages, key=lambda p: p["name"].lower()), indent=2), encoding="utf-8")
    (folder / "README.txt").write_text("Dependency notices collected from the build environment. BUILD_ENVIRONMENT.json lists all installed build packages; not all are necessarily bundled. Original license terms remain applicable.\n", encoding="utf-8")


def archive():
    bundle = ROOT / "dist/LoomianEncounterDetector"
    if not (bundle / "LoomianEncounterDetector.exe").is_file():
        raise FileNotFoundError("Build the Windows executable first")
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if not python_license.is_file():
        raise FileNotFoundError("The Python runtime license is required for distribution")
    notices = bundle / "_internal/THIRD_PARTY/Python"
    notices.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(python_license, notices / "LICENSE.txt")
    shutil.copyfile(ROOT / "docs/WINDOWS_RELEASE.md", bundle / "START_HERE.txt")
    release = ROOT / "release"
    release.mkdir(exist_ok=True)
    target = release / f"LoomianEncounterDetector-{__version__}-windows-x64.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as output:
        for file in sorted(bundle.rglob("*")):
            if file.is_file():
                output.write(file, Path(bundle.name) / file.relative_to(bundle))
    with target.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    checksum = target.with_suffix(".zip.sha256")
    checksum.write_text(f"{digest}  {target.name}\n", encoding="ascii")
    print(json.dumps({"archive": str(target), "bytes": target.stat().st_size, "sha256": digest}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-only", action="store_true", help="Package an already built and checked app")
    args = parser.parse_args()
    if sys.platform != "win32" or platform.machine().lower() not in ("amd64", "x86_64"):
        parser.error("Build this release on 64-bit Windows")
    if sys.version_info[:3] == (3, 12, 0):
        parser.error("Python 3.12.0 has a frozen-code bug. Use Python 3.12.1+ or tools.prepare_build_python.")
    if not args.archive_only:
        if not (ROOT / "saved_models/shimmer.pt").is_file():
            parser.error("The trained saved_models/shimmer.pt checkpoint is required")
        prepare_notices()
        work = ROOT / "build" / ("pyinstaller-" + platform.python_version())
        subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--workpath", str(work),
                        str(ROOT / "packaging/windows.spec")], cwd=ROOT, check=True)
    archive()


if __name__ == "__main__":
    main()
