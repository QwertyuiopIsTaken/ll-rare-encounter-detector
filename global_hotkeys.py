"""Windows global shortcuts, registered and polled on the GUI thread."""
import ctypes
from ctypes import wintypes
import os


def parse_hotkey(text):
    parts = [part.strip().casefold() for part in text.split("+")]
    if not parts or not parts[-1]:
        raise ValueError("Enter a shortcut such as F6 or Ctrl+Alt+S.")
    modifiers = 0
    for part in parts[:-1]:
        if part not in {"alt": 1, "ctrl": 2, "control": 2, "shift": 4, "win": 8}:
            raise ValueError(f"Unknown shortcut modifier: {part}")
        modifiers |= {"alt": 1, "ctrl": 2, "control": 2, "shift": 4, "win": 8}[part]
    key = parts[-1]
    if key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        code = 0x70 + int(key[1:]) - 1
    elif len(key) == 1 and key.isascii() and key.isalnum():
        code = ord(key.upper())
    elif key in {"space", "escape", "esc", "pause"}:
        code = {"space": 0x20, "escape": 0x1b, "esc": 0x1b, "pause": 0x13}[key]
    else:
        raise ValueError("Use F1–F24, a letter/digit, Space, Escape, or Pause with optional modifiers.")
    return modifiers, code


class GlobalHotkeys:
    IDS = {"start": 0x6a31, "stop": 0x6a32}

    def __init__(self, api=None):
        self.native = api is None and os.name == "nt"
        self.api = api if api is not None else (ctypes.windll.user32 if os.name == "nt" else None)
        self.bindings = {}
        if self.api is not None and api is None:
            self.api.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
            self.api.RegisterHotKey.restype = wintypes.BOOL
            self.api.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
            self.api.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]

    def apply(self, start, stop):
        parsed = {"start": parse_hotkey(start), "stop": parse_hotkey(stop)}
        if parsed["start"] == parsed["stop"]:
            raise ValueError("Start and Stop shortcuts must be different.")
        if self.api is None:
            raise ValueError("Global shortcuts require Windows.")
        old = self.bindings.copy()
        self.close()
        try:
            for action, (modifiers, key) in parsed.items():
                if not self.api.RegisterHotKey(None, self.IDS[action], modifiers | 0x4000, key):
                    code = ctypes.windll.kernel32.GetLastError() if self.native else 1409
                    reason = "already in use" if code == 1409 else f"unavailable (Windows error {code})"
                    raise ValueError(f"The {action} shortcut is {reason}. Choose another or check desktop permissions.")
                self.bindings[action] = (modifiers, key)
        except ValueError:
            self.close()
            for action, (modifiers, key) in old.items():
                if self.api.RegisterHotKey(None, self.IDS[action], modifiers | 0x4000, key):
                    self.bindings[action] = (modifiers, key)
            raise

    def poll(self):
        actions = []
        if self.api is not None:
            message = wintypes.MSG()
            while self.api.PeekMessageW(ctypes.byref(message), None, 0x312, 0x312, 1):
                for action, identifier in self.IDS.items():
                    if message.wParam == identifier:
                        actions.append(action)
        return actions

    def close(self):
        if self.api is not None:
            for action in self.bindings:
                self.api.UnregisterHotKey(None, self.IDS[action])
        self.bindings.clear()
