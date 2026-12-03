# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Kyenote tray app.

Build on Windows:  pyinstaller packaging/kyenote.spec --noconfirm
Result: dist/Kyenote/Kyenote.exe (onedir, so Qt plugins stay beside it).
Then:  iscc packaging/kyenote.iss  ->  Kyenote-Setup.exe (see packaging/build_setup.sh for wine).
Assets are read through kyenote.resources.bundle_root() (sys._MEIPASS when frozen).
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

root = Path(SPECPATH).resolve().parent
assets = root / "assets"
for needed in ("fonts/Inter-Regular.ttf", "fonts/Sora.ttf", "logo/kyenote.ico", "logo/kyenote-icon-256.png",
               "setup/mouse-orb-options.gif", "setup/mouse-orb-handsfree.gif", "setup/mouse-orb-edge.gif"):
    if not (assets / needed).is_file():
        raise SystemExit(f"asset missing: {assets / needed}")

datas = [(str(assets), "assets")]
binaries = []
hidden = collect_submodules("kyenote")

# sounddevice ships the PortAudio DLL as package data; uiautomation ships its own DLLs.
# The offline speech packages (faster-whisper + CTranslate2, piper-tts + ONNX Runtime) are
# bundled when they are installed in the build Python: Kyenote.exe has no pip to add them
# later (see kyenote.offline.ensure_packages). Missing ones are skipped.
for package in ("sounddevice", "_sounddevice_data", "keyring", "uiautomation", "comtypes",
                "faster_whisper", "ctranslate2", "onnxruntime", "av", "tokenizers", "piper"):
    try:
        collected = collect_all(package)
    except Exception:
        continue
    datas += collected[0]
    binaries += collected[1]
    hidden += collected[2]

hidden += collect_submodules("winrt")
hidden += ["keyring.backends.Windows", "websockets.asyncio.client", "httpx", "PySide6.QtSvg"]

a = Analysis(
    [str(root / "kyenote" / "__main__.py")],
    pathex=[str(root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQml", "PySide6.QtQuick",
              "PySide6.Qt3DCore", "PySide6.QtPdf", "PySide6.QtMultimedia", "tkinter", "pytest",
              "setuptools", "pip", "PyInstaller"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Kyenote",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    icon=str(assets / "logo" / "kyenote.ico"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Kyenote",
)
