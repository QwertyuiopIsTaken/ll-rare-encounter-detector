"""Prepare a project-local patched Python 3.12 builder without changing Windows Python."""
import hashlib
from pathlib import Path
import subprocess
import sys
from urllib.request import urlretrieve
import zipfile

ROOT = Path(__file__).resolve().parent.parent
VERSION = "3.12.10"


def main():
    if sys.platform != "win32" or sys.version_info[:2] != (3, 12):
        raise SystemExit("Run this with the installed Windows Python 3.12 dependency environment")
    folder = ROOT / f"build/python-{VERSION}"
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder.parent / f"python-{VERSION}-embed-amd64.zip"
    if not archive.exists():
        urlretrieve(f"https://www.python.org/ftp/python/{VERSION}/python-{VERSION}-embed-amd64.zip", archive)
    with zipfile.ZipFile(archive) as package:
        for entry in package.infolist():
            if not (folder / entry.filename).resolve().is_relative_to(folder.resolve()):
                raise ValueError("Unsafe path in Python archive")
        package.extractall(folder)
    # Reuse CPython-3.12-compatible installed wheels and Tcl/Tk for building.
    # The patched interpreter and bundled standard library take priority.
    original = Path(sys.base_prefix)
    paths = ["python312.zip", ".", str(original / "Lib"), str(original / "DLLs"),
             str(original / "Lib/site-packages"), str(ROOT), "import site", ""]
    (folder / "python312._pth").write_text("\n".join(paths), encoding="utf-8")
    # Process wheel .pth files too (notably pywin32's DLL/path bootstrap).
    # Only the build interpreter reads this; it is not shipped in the app.
    (folder / "sitecustomize.py").write_text(
        "import site, os\nsite.addsitedir(" + repr(str(original / "Lib/site-packages")) + ")\n"
        + "os.environ.setdefault('TCL_LIBRARY', " + repr(str(original / "tcl/tcl8.6")) + ")\n"
        + "os.environ.setdefault('TK_LIBRARY', " + repr(str(original / "tcl/tk8.6")) + ")\n", encoding="utf-8")
    python = folder / "python.exe"
    subprocess.run([str(python), "-c", "import sys, tkinter, torch, PyInstaller, pythoncom; print(sys.version); print(tkinter.Tcl().eval('info library')); print('Builder dependencies loaded')"], check=True)
    with archive.open("rb") as source:
        print("Official Python archive SHA-256:", hashlib.file_digest(source, "sha256").hexdigest())
    print("Build command:", python, "-m tools.build_windows")


if __name__ == "__main__":
    main()
