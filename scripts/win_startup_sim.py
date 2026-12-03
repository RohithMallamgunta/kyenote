"""Start Kyenote as if on Windows (sys.platform='win32', fake user32/kernel32/... DLLs).

Catches import-time and startup errors in Windows-only code paths that Linux tests never
run: bad ctypes argtypes (each call's args are converted through its argtypes), missing
modules, exceptions in Controller start-up. Usage:
    QT_QPA_PLATFORM=offscreen python scripts/win_startup_sim.py [--with-key] [--onboarded]
Exit code 0 = the app reached the event loop and quit cleanly.
"""
from __future__ import annotations

import ctypes
import os
import sys
import tempfile
import threading
import traceback
import types

# Import third-party packages on the real platform first.
import sysconfig as _sc; _sc.get_config_vars()
try:
    import __future__  # noqa
except ImportError:
    pass
try:
    import argparse  # noqa
except ImportError:
    pass
try:
    import ast  # noqa
except ImportError:
    pass
try:
    import asyncio  # noqa
except ImportError:
    pass
try:
    import base64  # noqa
except ImportError:
    pass
try:
    import collections  # noqa
except ImportError:
    pass
try:
    import concurrent  # noqa
except ImportError:
    pass
try:
    import ctypes  # noqa
except ImportError:
    pass
try:
    import dataclasses  # noqa
except ImportError:
    pass
try:
    import datetime  # noqa
except ImportError:
    pass
try:
    import difflib  # noqa
except ImportError:
    pass
try:
    import hashlib  # noqa
except ImportError:
    pass
try:
    import html  # noqa
except ImportError:
    pass
try:
    import importlib  # noqa
except ImportError:
    pass
try:
    import io  # noqa
except ImportError:
    pass
try:
    import json  # noqa
except ImportError:
    pass
try:
    import logging  # noqa
except ImportError:
    pass
try:
    import math  # noqa
except ImportError:
    pass
try:
    import operator  # noqa
except ImportError:
    pass
try:
    import os  # noqa
except ImportError:
    pass
try:
    import pathlib  # noqa
except ImportError:
    pass
try:
    import platform  # noqa
except ImportError:
    pass
try:
    import re  # noqa
except ImportError:
    pass
try:
    import shutil  # noqa
except ImportError:
    pass
try:
    import socket  # noqa
except ImportError:
    pass
try:
    import subprocess  # noqa
except ImportError:
    pass
try:
    import sys  # noqa
except ImportError:
    pass
try:
    import tarfile  # noqa
except ImportError:
    pass
try:
    import tempfile  # noqa
except ImportError:
    pass
try:
    import threading  # noqa
except ImportError:
    pass
try:
    import time  # noqa
except ImportError:
    pass
try:
    import typing  # noqa
except ImportError:
    pass
try:
    import unicodedata  # noqa
except ImportError:
    pass
try:
    import urllib  # noqa
except ImportError:
    pass
try:
    import uuid  # noqa
except ImportError:
    pass
try:
    import wave  # noqa
except ImportError:
    pass
try:
    import zipfile  # noqa
except ImportError:
    pass
try:
    import zoneinfo  # noqa
except ImportError:
    pass
import zoneinfo; zoneinfo.ZoneInfo('Asia/Kolkata')
import types
import asyncio, subprocess, shutil, platform, uuid, socket, concurrent.futures, logging.handlers  # noqa: E401,F401
import httpx  # noqa: F401
import keyring  # noqa: F401
try:
    import sounddevice  # noqa: F401
except OSError:  # no PortAudio on this box; the Windows wheel bundles it
    _sd = types.ModuleType("sounddevice")
    _sd.query_devices = lambda *a, **k: []
    _sd.default = types.SimpleNamespace(device=(None, None))
    _sd.PortAudioError = OSError
    _sd._terminate = _sd._initialize = lambda: None
    class _Stream:
        def __init__(self, *a, **k): raise OSError("no audio device in the simulator")
    _sd.InputStream = _sd.RawInputStream = _sd.OutputStream = _sd.RawOutputStream = _Stream
    sys.modules["sounddevice"] = _sd
import numpy  # noqa: F401
import PySide6.QtWidgets  # noqa: F401
import PySide6.QtNetwork  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CALLS: list[str] = []
ERRORS: list[str] = []
SPECIAL = {"GetMessageW": 0, "GetForegroundWindow": 0x1234, "GetClipboardSequenceNumber": 7,
           "WaitForSingleObject": 0x102}


class FakeFunc:
    def __init__(self, dll, name):
        self.dll, self.__name__ = dll, name
        self.argtypes = None
        self.restype = ctypes.c_int
        self.errcheck = None

    def __call__(self, *args):
        CALLS.append(f"{self.dll}.{self.__name__}")
        if self.argtypes is not None:
            if len(args) != len(self.argtypes):
                ERRORS.append(f"{self.dll}.{self.__name__}: {len(args)} args, argtypes has {len(self.argtypes)}")
            for i, (a, t) in enumerate(zip(args, self.argtypes)):
                try:
                    t.from_param(a)
                except Exception as exc:  # what real ctypes would raise as ArgumentError
                    raise ctypes.ArgumentError(f"{self.dll}.{self.__name__} argument {i + 1}: {exc}") from None
        if self.__name__.startswith("GetMessage") and threading.current_thread() is not threading.main_thread():
            threading.Event().wait(0.2)
        return SPECIAL.get(self.__name__, 1)


class FakeDLL:
    def __init__(self, name, *a, **k):
        self._name = str(name).lower().replace(".dll", "")
        self._funcs = {}

    def __getattr__(self, attr):
        if attr.startswith("_"):
            raise AttributeError(attr)
        return self._funcs.setdefault(attr, FakeFunc(self._name, attr))

    def __getitem__(self, attr):
        return getattr(self, attr)


class FakeLoader:
    def __init__(self):
        self._dlls = {}

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return self._dlls.setdefault(name.lower(), FakeDLL(name))

    def LoadLibrary(self, name):
        return getattr(self, name)


_dlls: dict[str, FakeDLL] = {}
ctypes.WinDLL = lambda name, *a, **k: _dlls.setdefault(str(name).lower(), FakeDLL(name))
ctypes.OleDLL = ctypes.WinDLL
ctypes.windll = FakeLoader()
ctypes.oledll = FakeLoader()
ctypes.WINFUNCTYPE = ctypes.CFUNCTYPE
ctypes.get_last_error = lambda: 0
ctypes.set_last_error = lambda v: 0
ctypes.FormatError = lambda *a: "fake"
ctypes.WinError = lambda *a: OSError("fake WinError")
ctypes.HRESULT = ctypes.c_long

# Windows-only modules (never present on Linux): stubs that fail the way a missing feature would.
winreg = types.ModuleType("winreg")
for k, v in dict(HKEY_CURRENT_USER=1, KEY_READ=1, KEY_SET_VALUE=2, KEY_ALL_ACCESS=3, REG_SZ=1).items():
    setattr(winreg, k, v)


class _Key:
    def __enter__(self): return self
    def __exit__(self, *a): return False


winreg.OpenKey = winreg.CreateKey = winreg.OpenKeyEx = lambda *a, **k: _Key()
winreg.QueryValueEx = lambda *a: (_ for _ in ()).throw(FileNotFoundError())
winreg.SetValueEx = winreg.DeleteValue = winreg.CloseKey = lambda *a, **k: None
sys.modules["winreg"] = winreg
msvcrt = types.ModuleType("msvcrt")
msvcrt.getwch = lambda: ""
sys.modules["msvcrt"] = msvcrt

data = tempfile.mkdtemp(prefix="kyenote-winsim-")
os.environ["KYENOTE_DATA_DIR"] = data          # fresh, as right after uninstall
os.environ.setdefault("USERNAME", "rohith")
os.environ["LOCALAPPDATA"] = data

# Keyring: as after uninstall (no saved key) unless --with-key (a dummy key, never the real one).
import keyring
from keyring.backend import KeyringBackend


class MemKeyring(KeyringBackend):
    priority = 1
    store: dict = {}

    def get_password(self, s, u): return self.store.get((s, u))
    def set_password(self, s, u, p): self.store[(s, u)] = p
    def delete_password(self, s, u): self.store.pop((s, u), None)


keyring.set_keyring(MemKeyring())
os.environ.pop("SARVAM_API_KEY", None)  # never use the real key here

sys.platform = "win32"

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import kyenote.app as app_mod  # noqa: E402

if "--with-key" in sys.argv:
    MemKeyring.store[("Kyenote", "sarvam_api_key")] = "sk_dummy_0000"
if "--onboarded" in sys.argv:
    from kyenote.paths import data_dir
    from kyenote.settings import load_settings, save_settings, settings_path
    sp = settings_path(data_dir())
    st = load_settings(sp)
    st.onboarding_complete = True
    st.user_name = getattr(st, "user_name", "") or "Rohith"
    save_settings(sp, st)

_real_exec = QApplication.exec
SHOWN: list[str] = []


def _exec(self):
    def report():
        for w in QApplication.topLevelWidgets():
            if w.isVisible():
                SHOWN.append(f"{type(w).__name__}:{w.windowTitle()!r}")
        self.quit()
    QTimer.singleShot(4000, report)
    return _real_exec()


QApplication.exec = _exec
orig_hook = sys.excepthook
UNCAUGHT: list[str] = []
sys.excepthook = lambda *e: UNCAUGHT.append("".join(traceback.format_exception(*e)))
threading.excepthook = lambda a: UNCAUGHT.append("thread: " + "".join(
    traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback)))

code = None
try:
    code = app_mod.main()
except SystemExit as exc:
    code = exc.code
except BaseException:
    UNCAUGHT.append("main(): " + traceback.format_exc())
print("exit code:", code)
print("visible windows at 4 s:", SHOWN)
print("distinct Win32 calls:", len(set(CALLS)))
for e in ERRORS:
    print("ARGTYPES MISMATCH:", e)
for u in UNCAUGHT:
    print("UNCAUGHT:", u)
log = os.path.join(data, "logs", "kyenote.log")
if os.path.exists(log):
    bad = [l for l in open(log, encoding="utf-8") if " ERROR " in l or " WARNING " in l or "Traceback" in l]
    print("log warnings/errors:", len(bad))
    for l in bad[:30]:
        print("  ", l.rstrip()[:300])
sys.exit(0 if code == 0 and not UNCAUGHT and not ERRORS and SHOWN else 1)
