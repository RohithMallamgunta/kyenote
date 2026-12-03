"""Start-up safety: crash log, native-crash log, a visible error box, and guards for
optional subsystems. Uses only the standard library, so it works even when a
dependency (PySide6, numpy...) failed to import."""

from __future__ import annotations

import logging
import os
import sys
import time
import traceback
from pathlib import Path

log = logging.getLogger("kyenote")

_NATIVE_LOG = None
FAILED: list[str] = []  # optional parts that failed to start (shown in the log)


def logs_dir() -> Path:
    """%LOCALAPPDATA%\\Kyenote\\logs (created if missing, e.g. right after uninstall)."""
    try:
        from kyenote.paths import data_dir

        base = data_dir()
    except Exception:
        root = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        base = Path(os.environ.get("KYENOTE_DATA_DIR") or os.path.join(root, "Kyenote"))
    path = Path(base) / "logs"
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        path = Path(os.environ.get("TEMP") or os.environ.get("TMP") or "/tmp")
    return path


def enable_native_crash_log() -> None:
    """faulthandler writes a stack to logs\\native-crash.log if a DLL crashes the process."""
    global _NATIVE_LOG
    try:
        import faulthandler

        _NATIVE_LOG = open(logs_dir() / "native-crash.log", "a", encoding="utf-8")  # noqa: SIM115
        _NATIVE_LOG.write(f"\n--- Kyenote start {time.strftime('%Y-%m-%d %H:%M:%S')} (pid {os.getpid()})\n")
        _NATIVE_LOG.flush()
        faulthandler.enable(file=_NATIVE_LOG, all_threads=True)
    except Exception:
        pass


def write_crash(text: str | None = None) -> Path | None:
    body = text or traceback.format_exc()
    try:
        path = logs_dir() / "crash.log"
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')}  Python {sys.version.split()[0]}  "
                     f"{sys.executable}\n{body}\n")
        return path
    except Exception:
        return None


def show_error(title: str, message: str) -> None:
    """A message box that needs no Qt (Qt itself may be what failed)."""
    if sys.platform == "win32":
        try:
            import ctypes

            MB_OK, MB_ICONERROR, MB_SETFOREGROUND, MB_TOPMOST = 0x0, 0x10, 0x10000, 0x40000
            ctypes.windll.user32.MessageBoxW(None, message, title, MB_OK | MB_ICONERROR | MB_SETFOREGROUND | MB_TOPMOST)
            return
        except Exception:
            pass
    if sys.stderr is not None:
        try:
            sys.stderr.write(f"{title}: {message}\n")
        except Exception:
            pass


def report_crash(text: str | None = None) -> None:
    """Log the current exception (or `text`) and tell the user where the log is."""
    body = text or traceback.format_exc()
    path = write_crash(body)
    try:
        log.critical("Kyenote could not start:\n%s", body)
    except Exception:
        pass
    last = body.strip().splitlines()[-1] if body.strip() else "Unknown error"
    where = str(path) if path else str(logs_dir())
    frozen = getattr(sys, "frozen", False) is True  # Kyenote.exe from Kyenote-Setup.exe
    hint = ""
    if "ModuleNotFoundError" in body or "ImportError" in body or "DLL load failed" in body:
        hint = ("\n\nA file looks missing or damaged. Run Kyenote-Setup.exe again to repair it." if frozen
                else "\n\nA package looks missing or damaged. Run setup.bat again, then run.bat.")
    tail = "" if frozen else "\n\nFor a window with the full error, run:  run.bat debug"
    show_error("Kyenote could not start",
               f"Kyenote hit an error while starting and had to close.\n\n{last}{hint}\n\n"
               f"Details were saved to:\n{where}{tail}")


def install_excepthooks() -> None:
    """Uncaught errors in Qt slots or threads go to the log instead of vanishing (pythonw)."""
    import threading

    def hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            return
        log.error("Uncaught error:\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))

    sys.excepthook = hook
    threading.excepthook = lambda a: log.error(
        "Uncaught error in thread %s:\n%s", getattr(a.thread, "name", "?"),
        "".join(traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback)))


def optional(name: str, fn, default=None):
    """Run an optional start-up step; on failure log it and carry on without it."""
    try:
        return fn()
    except Exception:
        FAILED.append(name)
        log.exception("%s failed to start; Kyenote continues without it", name)
        return default
