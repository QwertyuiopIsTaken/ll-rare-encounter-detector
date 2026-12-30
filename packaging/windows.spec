# Build with: python -m PyInstaller --noconfirm packaging/windows.spec
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules
from PyInstaller.utils.hooks.tcl_tk import tcltk_info

if not tcltk_info.available:
    raise RuntimeError("A working Tcl/Tk installation is required to build the desktop application")

root = Path(SPECPATH).parent
generated = root / "build/release-resources"
datas = [
    (str(root / "assets/logos/soundwave-sparkle.png"), "assets/logos"),
    (str(root / "saved_models/shimmer.pt"), "saved_models"),
    (str(root / "tests/fixtures/ordinary-header.png"), "assets/selftest"),
    (str(root / "tests/fixtures/corrupted-header.png"), "assets/selftest"),
    (str(generated / "THIRD_PARTY"), "THIRD_PARTY"),
]
for package in ("soundcard", "rapidocr_onnxruntime", "onnxruntime"):
    datas += collect_data_files(package)
binaries = collect_dynamic_libs("torchaudio") + collect_dynamic_libs("onnxruntime")
hiddenimports = collect_submodules("rapidocr_onnxruntime") + [
    "soundcard.mediafoundation", "_cffi_backend", "onnxruntime.capi.onnxruntime_pybind11_state",
    "tkinter", "tkinter.scrolledtext",
]
a = Analysis([str(root / "main.py")], pathex=[str(root)], binaries=binaries, datas=datas,
    hiddenimports=hiddenimports,
    excludes=["matplotlib", "pandas", "IPython", "notebook", "pytest", "tensorflow", "tensorboard",
              "sitecustomize", "usercustomize"],
    noarchive=False)
pyz = PYZ(a.pure)
# Console bootloader keeps worker stdout pipes functional. Hide only the
# console owned by a GUI launch; CREATE_NO_WINDOW handles background workers.
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="LoomianEncounterDetector",
    debug=False, strip=False, upx=False, console=True, hide_console="hide-early",
    icon=str(root / "assets/logos/soundwave-sparkle.png"))
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="LoomianEncounterDetector")
