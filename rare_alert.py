"""Five-second audible alert, followed by a cancellable ten-second exit wait."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import threading
import time


def roblox_foreground():
    if os.name != "nt":
        return None
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    user32.GetForegroundWindow.restype = wintypes.HWND
    window = user32.GetForegroundWindow()
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(0x1000, False, pid.value)
    if not handle:
        return None
    try:
        buffer, length = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
        kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
            if Path(buffer.value).name.casefold() == "robloxplayerbeta.exe":
                return window
        return None
    finally:
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle(handle)


def root_window_at(position):
    if os.name != "nt":
        return None
    user32 = ctypes.windll.user32
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    window = user32.WindowFromPoint(wintypes.POINT(int(position[0]), int(position[1])))
    return user32.GetAncestor(window, 2) if window else None


def start_alarm():
    failed = threading.Event()
    def beep():
        try:
            import winsound
            end = time.monotonic() + 5
            while time.monotonic() < end:
                duration = min(150, max(1, int((end - time.monotonic()) * 1000)))
                winsound.Beep(1000, duration)
                time.sleep(min(0.1, max(0, end - time.monotonic())))
        except Exception:
            failed.set()
    threading.Thread(target=beep, daemon=True).start()
    return failed


def run_alert(mouse, foreground, emit, alarm=start_alarm, clock=time.monotonic, sleep=time.sleep,
              exit_position=None, window_at=root_window_at):
    """Mouse movement during either phase permanently cancels the exit sequence."""
    origin, target = tuple(mouse.position()), foreground()
    started = clock()
    alarm_failed = alarm()
    emit("rare_alert", beep_seconds=5, exit_after_seconds=15,
         close_at_unix=time.time() + 15, auto_close_enabled=exit_position is not None)
    cancelled = None

    def cancellation():
        if tuple(mouse.position()) != origin:
            return "Mouse moved"
        if alarm_failed.is_set():
            return "Alarm playback failed"
        return None

    while clock() < started + 15:
        reason = cancellation()
        if reason and cancelled is None:
            cancelled = reason
            emit("auto_exit_cancelled", reason=reason)
        if cancelled and clock() >= started + 5:
            return
        sleep(min(0.05, max(0, started + 15 - clock())))
    if cancelled:
        return

    reason = cancellation()
    if reason:
        emit("auto_exit_cancelled", reason=reason)
        return
    if exit_position is None:
        emit("auto_exit_cancelled", reason="No window-close location selected (alarm only)")
        return
    current = foreground()
    if current is None or (target is not None and current != target):
        emit("auto_exit_cancelled", reason="Roblox is not focused or its window changed")
        return
    try:
        position = tuple(int(value) for value in exit_position)
        if len(position) != 2:
            raise ValueError("Expected X and Y")
    except (TypeError, ValueError, OverflowError):
        emit("auto_exit_cancelled", reason="Invalid window-close location")
        return
    if window_at(position) != current:
        emit("auto_exit_cancelled", reason="Selected close location is obscured or outside the Roblox window")
        return
    mouse.click(*position, _pause=False)
    emit("auto_exit_clicked", position=position)


def notify_rare(emit, exit_position=None):
    import pyautogui
    run_alert(pyautogui, roblox_foreground, emit, exit_position=exit_position)
