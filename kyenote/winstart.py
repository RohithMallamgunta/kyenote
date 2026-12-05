"""Start with Windows, via the current-user Run key. No admin, no code signing."""

from __future__ import annotations

import sys

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "Kyenote"


def launch_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    exe = sys.executable
    if exe.lower().endswith("python.exe"):
        exe = exe[: -len("python.exe")] + "pythonw.exe"
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    return f'"{exe}" -c "import os,sys;os.chdir(r\'{root}\');sys.path.insert(0,r\'{root}\');import runpy;runpy.run_module(\'kyenote\',run_name=\'__main__\')"'


def apply_start_with_windows(enabled: bool, command: str | None = None) -> str:
    command = command or launch_command()
    if sys.platform != "win32":
        if enabled:
            return "Start with Windows is saved. It is applied when Kyenote runs on Windows."
        return "Kyenote will not start with Windows."
    import winreg

    if enabled:
        # A clean Windows profile may not have a Run key yet.
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, command)
            return "Kyenote will start when you sign in."
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE)
    except FileNotFoundError:
        return "Kyenote will not start when you sign in."
    with key:
        try:
            winreg.DeleteValue(key, RUN_NAME)
        except FileNotFoundError:
            pass
        return "Kyenote will not start when you sign in."


def start_with_windows_registered() -> bool:
    """True when the current-user Run key has a Kyenote entry (Windows only)."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _kind = winreg.QueryValueEx(key, RUN_NAME)
            return bool(str(value or "").strip())
    except OSError:
        return False
