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


def run_alert(mouse, foreground, emit, alarm=start_alarm, clock=time.monotonic, sleep=time.sleep):
    """Mouse movement during either phase permanently cancels the exit sequence."""
    origin, target = tuple(mouse.position()), foreground()
    started = clock()
    alarm_failed = alarm()
    emit("rare_alert", beep_seconds=5, exit_after_seconds=15)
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

    def allowed():
        reason = cancellation()
        if reason:
            emit("auto_exit_cancelled", reason=reason)
            return False
        if target is None or foreground() != target:
            emit("auto_exit_cancelled", reason="Roblox is not focused")
            return False
        return True

    for index, key in enumerate(("esc", "l", "enter")):
        if not allowed():
            return
        mouse.press(key, _pause=False)
        emit("auto_exit_key", key=key)
        if index < 2:
            until = clock() + 0.4
            while clock() < until:
                if not allowed():
                    return
                sleep(min(0.05, max(0, until - clock())))
    emit("auto_exit_sent")


def notify_rare(emit):
    import pyautogui
    run_alert(pyautogui, roblox_foreground, emit)
