"""The Windows clipboard, read and written directly through Win32. Windows only.

Why not Qt's QClipboard for the paste text:
* Qt puts data on the clipboard through OLE with *delayed rendering*: the text is
  only produced when another app asks for it, by a message to Kyenote's UI thread.
  If that thread is busy for a moment (saving History, the audio file, redrawing),
  the target app's Ctrl+V gets nothing, or gives up. Here the text is written
  immediately (SetClipboardData with real data), so the target never waits on us.
* QClipboard.text() answers from Qt's own cached copy while Qt owns the clipboard,
  so "is our text still on the clipboard?" could say yes when the app sees other
  data. Here every read is a real read of the system clipboard.
* OpenClipboard fails when another app (a clipboard manager, Phone Link, a browser)
  holds it for a moment. Every open is retried for up to ~0.5 s.

The temporary text is marked so Windows clipboard history (Win+V), cloud clipboard
and clipboard managers skip it.
"""

from __future__ import annotations

import logging
import sys
import time

log = logging.getLogger("kyenote.paste")

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
OPEN_TRIES = 25
OPEN_WAIT_S = 0.02

_EXCLUDE_FORMATS = (
    ("ExcludeClipboardContentFromMonitorProcessing", b"\x00\x00\x00\x00"),
    ("CanIncludeInClipboardHistory", b"\x00\x00\x00\x00"),
    ("CanUploadToCloudClipboard", b"\x00\x00\x00\x00"),
)

_API = None


def available() -> bool:
    return sys.platform == "win32"


def _api():  # pragma: no cover - Windows only
    global _API
    if _API is not None:
        return _API
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.OpenClipboard.argtypes = (wintypes.HWND,)
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = (wintypes.UINT,)
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.SetClipboardData.argtypes = (wintypes.UINT, wintypes.HANDLE)
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.RegisterClipboardFormatW.argtypes = (wintypes.LPCWSTR,)
    user32.RegisterClipboardFormatW.restype = wintypes.UINT
    user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
    user32.IsClipboardFormatAvailable.argtypes = (wintypes.UINT,)
    user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
    kernel32.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = (wintypes.HGLOBAL,)
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = (wintypes.HGLOBAL,)
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = (wintypes.HGLOBAL,)
    kernel32.GlobalFree.restype = wintypes.HGLOBAL
    kernel32.GlobalSize.argtypes = (wintypes.HGLOBAL,)
    kernel32.GlobalSize.restype = ctypes.c_size_t
    _API = (ctypes, user32, kernel32)
    return _API


def sequence() -> int:
    """Windows' clipboard change counter: it moves every time anyone writes the clipboard."""
    if not available():
        return 0
    _, user32, _ = _api()
    return int(user32.GetClipboardSequenceNumber())


_OWNER = 0


def _owner(user32) -> int:  # pragma: no cover - Windows only
    """A hidden message-only window that owns the clipboard while we write it.

    With OpenClipboard(NULL), EmptyClipboard sets the owner to NULL and Windows then
    refuses SetClipboardData (documented for SetClipboardData), so writes need a real window.
    """
    global _OWNER
    if _OWNER:
        return _OWNER
    import ctypes
    from ctypes import wintypes

    user32.CreateWindowExW.argtypes = (wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                       wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID)
    user32.CreateWindowExW.restype = wintypes.HWND
    HWND_MESSAGE = wintypes.HWND(-3)
    hwnd = user32.CreateWindowExW(0, "STATIC", "Kyenote clipboard", 0, 0, 0, 0, 0, HWND_MESSAGE, None, None, None)
    _OWNER = int(hwnd or 0)
    return _OWNER


def _open(user32, write: bool = False) -> bool:  # pragma: no cover - Windows only
    owner = _owner(user32) if write else 0
    for attempt in range(OPEN_TRIES):
        if user32.OpenClipboard(owner or None):
            if attempt:
                log.info("clipboard opened after %d retries (another app held it)", attempt)
            return True
        time.sleep(OPEN_WAIT_S)
    log.warning("clipboard stayed locked by another app")
    return False


def _global(ctypes, kernel32, data: bytes):  # pragma: no cover - Windows only
    handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not handle:
        return None
    ptr = kernel32.GlobalLock(handle)
    if not ptr:
        kernel32.GlobalFree(handle)
        return None
    ctypes.memmove(ptr, data, len(data))
    kernel32.GlobalUnlock(handle)
    return handle


def set_text(text: str) -> int:
    """Puts `text` on the clipboard (rendered now, hidden from Win+V history).

    Returns the clipboard sequence number after the write, or 0 on failure.
    """
    if not available():
        return 0
    ctypes, user32, kernel32 = _api()
    payload = text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-16-le") + b"\x00\x00"
    if not _open(user32, write=True):
        return 0
    ok = False
    try:
        if not user32.EmptyClipboard():
            log.warning("EmptyClipboard failed (%d)", ctypes.get_last_error())
            return 0
        handle = _global(ctypes, kernel32, payload)
        if handle is None or not user32.SetClipboardData(CF_UNICODETEXT, handle):
            if handle is not None:
                kernel32.GlobalFree(handle)
            log.warning("SetClipboardData failed (%d)", ctypes.get_last_error())
            return 0
        ok = True
        for name, value in _EXCLUDE_FORMATS:
            fmt = user32.RegisterClipboardFormatW(name)
            extra = _global(ctypes, kernel32, value) if fmt else None
            if extra is not None and not user32.SetClipboardData(fmt, extra):
                kernel32.GlobalFree(extra)
    finally:
        user32.CloseClipboard()
    return sequence() if ok else 0


def get_text() -> str | None:
    """The text on the system clipboard right now ('' when it holds no text, None if locked)."""
    if not available():
        return None
    ctypes, user32, kernel32 = _api()
    if not _open(user32):
        return None
    try:
        if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            return ""
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            size = kernel32.GlobalSize(handle)
            raw = ctypes.string_at(ptr, size)
        finally:
            kernel32.GlobalUnlock(handle)
        text = raw.decode("utf-16-le", errors="replace")
        end = text.find("\x00")
        if end >= 0:
            text = text[:end]
        return text.replace("\r\n", "\n")
    finally:
        user32.CloseClipboard()
