"""Classic Win32 Edit / RichEdit controls (old Notepad, many dialogs).

Ported from the good idea in the earlier attempt: instead of Ctrl+V, insert with
EM_REPLACESEL and read the selection with EM_GETSEL + WM_GETTEXT. These are
system messages (< WM_USER), so Windows marshals their buffers across processes.
"""

from __future__ import annotations

import sys

EM_GETSEL = 0x00B0
EM_SETSEL = 0x00B1
EM_REPLACESEL = 0x00C2
WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
SMTO_ABORTIFHUNG = 0x0002
TIMEOUT_MS = 400


def _api():
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SendMessageTimeoutW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                                           wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t))
    user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
    return ctypes, wintypes, user32


def _send(hwnd: int, msg: int, wparam=0, lparam=0) -> int | None:
    ctypes, wintypes, user32 = _api()
    result = ctypes.c_size_t()
    ok = user32.SendMessageTimeoutW(hwnd, msg, wparam, lparam, SMTO_ABORTIFHUNG, TIMEOUT_MS, ctypes.byref(result))
    if not ok:
        return None
    return int(result.value)


def get_text(hwnd: int, limit: int = 200_000) -> str | None:
    if sys.platform != "win32" or not hwnd:
        return None
    ctypes, _, _ = _api()
    length = _send(hwnd, WM_GETTEXTLENGTH)
    if length is None:
        return None
    length = min(length, limit)
    buf = ctypes.create_unicode_buffer(length + 1)
    got = _send(hwnd, WM_GETTEXT, length + 1, ctypes.addressof(buf))
    if got is None:
        return None
    return buf.value


def get_selection(hwnd: int) -> tuple[int, int] | None:
    if sys.platform != "win32" or not hwnd:
        return None
    packed = _send(hwnd, EM_GETSEL)
    if packed is None:
        return None
    start, end = packed & 0xFFFF, (packed >> 16) & 0xFFFF
    if end == 0xFFFF or start == 0xFFFF:
        # The packed form only holds 16 bits; for long text use the out-params
        # (EM_GETSEL is a system message, so Windows marshals them).
        ctypes, wintypes, _ = _api()
        s, e = wintypes.DWORD(), wintypes.DWORD()
        if _send(hwnd, EM_GETSEL, ctypes.addressof(s), ctypes.addressof(e)) is not None and e.value >= s.value:
            start, end = int(s.value), int(e.value)
    return start, end


def _positions_text(hwnd: int, rich: bool) -> str | None:
    """Text whose indexes match EM_GETSEL/EM_SETSEL: Edit counts \r\n as two characters,
    RichEdit counts a line break as one (\r)."""
    text = get_text(hwnd)
    if text is not None and rich:
        text = text.replace("\r\n", "\r")
    return text


def selected_text(hwnd: int, rich: bool = False) -> tuple[str, int, int] | None:
    text = _positions_text(hwnd, rich)
    sel = get_selection(hwnd)
    if text is None or sel is None:
        return None
    start, end = sel
    return text[start:end].replace("\r\n", "\n").replace("\r", "\n"), start, end


def set_selection(hwnd: int, start: int, end: int) -> bool:
    return _send(hwnd, EM_SETSEL, start, end) is not None


def replace_selection(hwnd: int, text: str) -> bool:
    """Inserts `text` over the selection (undoable with the control's own Ctrl+Z)."""
    if sys.platform != "win32" or not hwnd:
        return False
    ctypes, _, _ = _api()
    buf = ctypes.create_unicode_buffer(text.replace("\r\n", "\n").replace("\n", "\r\n"))
    return _send(hwnd, EM_REPLACESEL, 1, ctypes.addressof(buf)) is not None


def find_and_select(hwnd: int, needle: str, rich: bool = False) -> bool:
    text = _positions_text(hwnd, rich)
    if not text or not needle:
        return False
    plain = needle.replace("\r\n", "\n")
    form = plain.replace("\n", "\r") if rich else plain.replace("\n", "\r\n")
    index = text.rfind(form)
    if index < 0:
        return False
    return set_selection(hwnd, index, index + len(form))


def select_all(hwnd: int) -> bool:
    return set_selection(hwnd, 0, -1)
