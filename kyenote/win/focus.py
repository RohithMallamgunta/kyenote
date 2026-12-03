"""Which window and field has focus, and whether Kyenote may type into it. Windows only."""

from __future__ import annotations

import sys
from dataclasses import dataclass

EDIT_CLASSES = ("edit", "richedit20w", "richedit20a", "richedit50w", "richeditd2dpt", "tmemo", "tedit",
                "windowsforms10.edit", "windowsforms10.richedit")
ES_PASSWORD = 0x0020
GWL_STYLE = -16


@dataclass
class FocusInfo:
    hwnd: int = 0  # top-level foreground window
    focus: int = 0  # focused child control
    focus_class: str = ""
    window_class: str = ""
    title: str = ""
    pid: int = 0
    process: str = ""
    elevated: bool = False
    password: bool = False

    @property
    def field_id(self) -> str:
        return f"{self.hwnd}:{self.focus}"

    @property
    def can_replace_sel(self) -> bool:
        """Classic Win32 Edit / RichEdit (old Notepad, WordPad, many legacy apps): insert with EM_REPLACESEL."""
        cls = self.focus_class.lower()
        return cls == "edit" or cls.startswith("richedit20") or cls.startswith("richedit50")

    @property
    def is_classic_edit(self) -> bool:
        cls = self.focus_class.lower()
        return any(cls.startswith(name) for name in EDIT_CLASSES)


def _user32():
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    return ctypes, wintypes, user32


def foreground() -> FocusInfo:
    if sys.platform != "win32":
        return FocusInfo()
    ctypes, wintypes, user32 = _user32()

    class GUITHREADINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hwndActive", wintypes.HWND),
                    ("hwndFocus", wintypes.HWND), ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                    ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND), ("rcCaret", wintypes.RECT)]

    hwnd = user32.GetForegroundWindow()
    info = FocusInfo(hwnd=int(hwnd or 0))
    if not hwnd:
        return info
    pid = wintypes.DWORD()
    tid = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    info.pid = int(pid.value)
    gti = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    if user32.GetGUIThreadInfo(tid, ctypes.byref(gti)):
        info.focus = int(gti.hwndFocus or 0)
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    info.window_class = buf.value
    user32.GetWindowTextW(hwnd, buf, 256)
    info.title = buf.value
    if info.focus:
        user32.GetClassNameW(info.focus, buf, 256)
        info.focus_class = buf.value
        style = user32.GetWindowLongPtrW(info.focus, GWL_STYLE)
        if info.is_classic_edit and info.focus_class.lower().startswith("edit") and style & ES_PASSWORD:
            info.password = True
    info.process = process_name(info.pid)
    info.elevated = is_elevated(info.pid) and not is_elevated(None)
    return info


def process_name(pid: int) -> str:
    if sys.platform != "win32" or not pid:
        return ""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(520)
        buf = ctypes.create_unicode_buffer(520)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value.rsplit("\\", 1)[-1].lower()
        return ""
    finally:
        kernel32.CloseHandle(handle)


def is_elevated(pid: int | None) -> bool:
    """True if the process runs elevated. Kyenote can't send keys into an elevated window (UIPI)."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    if pid is None:
        process = kernel32.GetCurrentProcess()
        close = False
    else:
        process = kernel32.OpenProcess(0x1000, False, pid)
        close = True
        if not process:
            # Access denied to a limited query usually means it is elevated (or protected).
            return ctypes.get_last_error() == 5
    token = wintypes.HANDLE()
    try:
        if not advapi32.OpenProcessToken(process, 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
            return False
        elevation = wintypes.DWORD()
        size = wintypes.DWORD()
        ok = advapi32.GetTokenInformation(token, 20, ctypes.byref(elevation), ctypes.sizeof(elevation), ctypes.byref(size))
        kernel32.CloseHandle(token)
        return bool(ok and elevation.value)
    finally:
        if close:
            kernel32.CloseHandle(process)


def same_field(a: FocusInfo, b: FocusInfo) -> bool:
    if not a.hwnd or a.hwnd != b.hwnd:
        return False
    return not a.focus or not b.focus or a.focus == b.focus


def set_foreground(hwnd: int) -> bool:
    if sys.platform != "win32" or not hwnd:
        return False
    ctypes, wintypes, user32 = _user32()
    return bool(user32.SetForegroundWindow(hwnd))


DOCUMENT_PROCESSES = ("winword.exe", "excel.exe", "powerpnt.exe", "onenote.exe", "soffice.bin", "wps.exe")
