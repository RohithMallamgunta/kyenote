"""SendInput helpers: Ctrl+C / Ctrl+V and the dummy key. Windows only."""

from __future__ import annotations

import sys
import time

KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1
VK_CONTROL, VK_SHIFT, VK_MENU, VK_LWIN, VK_RWIN = 0x11, 0x10, 0x12, 0x5B, 0x5C
VK_LSHIFT, VK_RSHIFT, VK_LMENU, VK_RMENU, VK_LCONTROL, VK_RCONTROL = 0xA0, 0xA1, 0xA4, 0xA5, 0xA2, 0xA3
KYENOTE_MARK = 0x4B59454E  # "KYEN" in dwExtraInfo

_API = None


def _api():
    global _API
    if _API is not None:
        return _API
    import ctypes
    from ctypes import wintypes

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
    user32.SendInput.restype = wintypes.UINT
    user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
    user32.GetAsyncKeyState.restype = ctypes.c_short
    _API = (ctypes, user32, INPUT, KEYBDINPUT)
    return _API


def _send(events: list[tuple[int, bool]]) -> bool:
    if sys.platform != "win32":
        return False
    ctypes, user32, INPUT, KEYBDINPUT = _api()
    arr = (INPUT * len(events))()
    for i, (vk, up) in enumerate(events):
        arr[i].type = INPUT_KEYBOARD
        arr[i].u.ki = KEYBDINPUT(vk, 0, KEYEVENTF_KEYUP if up else 0, 0, KYENOTE_MARK)
    sent = user32.SendInput(len(events), arr, ctypes.sizeof(INPUT))
    return sent == len(events)


KEYEVENTF_EXTENDEDKEY = 0x0001
_EXTENDED = {VK_LWIN, VK_RWIN, VK_RMENU, VK_RCONTROL}


def mask_then_release(vk: int, mask_vk: int = 0xE8) -> bool:
    """Mask key down/up, then `vk` up, as one SendInput call (order guaranteed).

    Used for a Win/Alt release whose real key-up the hook held back after a
    Kyenote chord, so Windows sees "Win was used with another key" and keeps the
    Start menu (or the Alt menu bar) closed.
    """
    if sys.platform != "win32":
        return False
    ctypes, user32, INPUT, KEYBDINPUT = _api()
    events = [(mask_vk, 0), (mask_vk, KEYEVENTF_KEYUP),
              (vk, KEYEVENTF_KEYUP | (KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED else 0))]
    arr = (INPUT * len(events))()
    for i, (code, flags) in enumerate(events):
        arr[i].type = INPUT_KEYBOARD
        arr[i].u.ki = KEYBDINPUT(code, 0, flags, 0, KYENOTE_MARK)
    return user32.SendInput(len(events), arr, ctypes.sizeof(INPUT)) == len(events)


def tap_vk(vk: int) -> bool:
    return _send([(vk, False), (vk, True)])


def modifiers_down() -> list[int]:
    if sys.platform != "win32":
        return []
    _, user32, _, _ = _api()
    vks = (VK_LSHIFT, VK_RSHIFT, VK_LMENU, VK_RMENU, VK_LCONTROL, VK_RCONTROL, VK_LWIN, VK_RWIN)
    return [vk for vk in vks if user32.GetAsyncKeyState(vk) & 0x8000]


def wait_for_modifiers_released(timeout: float = 1.5) -> bool:
    """Ctrl+V while Win or Alt is still physically held would be a different shortcut."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if not modifiers_down():
            return True
        time.sleep(0.015)
    return not modifiers_down()


def send_ctrl(letter: str) -> bool:
    """Ctrl+<letter>. Any modifier still held is released first (with a dummy tap so Win/Alt don't act)."""
    vk = ord(letter.upper())
    held = modifiers_down()
    events: list[tuple[int, bool]] = []
    if held:
        events += [(0xE8, False), (0xE8, True)]
        events += [(m, True) for m in held]
    events += [(VK_CONTROL, False), (vk, False), (vk, True), (VK_CONTROL, True)]
    return _send(events)


KEYEVENTF_UNICODE = 0x0004
VK_RETURN = 0x0D


def type_unicode(text: str, chunk: int = 64) -> bool:
    """Types text as Unicode key events (the fallback when the clipboard is unavailable)."""
    if sys.platform != "win32":
        return False
    ctypes, user32, INPUT, KEYBDINPUT = _api()
    units: list[tuple[int, int]] = []  # (vk, scan)
    for ch in text.replace("\r\n", "\n"):
        if ch == "\n":
            units.append((VK_RETURN, 0))
            continue
        data = ch.encode("utf-16-le")
        for i in range(0, len(data), 2):
            units.append((0, int.from_bytes(data[i:i + 2], "little")))
    for start in range(0, len(units), chunk):
        part = units[start:start + chunk]
        arr = (INPUT * (len(part) * 2))()
        for i, (vk, scan) in enumerate(part):
            flags = KEYEVENTF_UNICODE if not vk else 0
            for j, up in enumerate((False, True)):
                item = arr[i * 2 + j]
                item.type = INPUT_KEYBOARD
                item.u.ki = KEYBDINPUT(vk, scan, flags | (KEYEVENTF_KEYUP if up else 0), 0, KYENOTE_MARK)
        if user32.SendInput(len(arr), arr, ctypes.sizeof(INPUT)) != len(arr):
            return False
        time.sleep(0.005)
    return True
