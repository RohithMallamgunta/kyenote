#!/usr/bin/env bash
# Build Kyenote-Setup.exe on Linux under wine (Windows Python 3.12 + PyInstaller, Inno Setup 6).
#   WINEPREFIX   prefix with Inno Setup at C:\InnoSetup6 (default /workspace/winetest/prefix)
#   WINPY        Windows python.exe with requirements.txt + pyinstaller (+ faster-whisper,
#                piper-tts to bundle the offline speech packages)
#   OUT          output folder for Kyenote-Setup.exe (default: repo root)
# On Windows just run:  pyinstaller packaging\kyenote.spec --noconfirm  &&  iscc packaging\kyenote.iss
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
export WINEPREFIX="${WINEPREFIX:-/workspace/winetest/prefix}" WINEDEBUG=-all
WINPY="${WINPY:-/workspace/winetest/app/.venv/Scripts/python.exe}"
WORK="${WORK:-/workspace/kyenote-build}"
OUT="${OUT:-$REPO}"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$REPO/kyenote/__init__.py")"
winpath() { winepath -w "$1"; }
mkdir -p "$WORK"
rm -rf "$WORK/dist" "$WORK/work"
wine "$WINPY" -m PyInstaller "$(winpath "$REPO/packaging/kyenote.spec")" --noconfirm \
  --distpath "$(winpath "$WORK/dist")" --workpath "$(winpath "$WORK/work")"
test -f "$WORK/dist/Kyenote/Kyenote.exe"
wine 'C:\InnoSetup6\ISCC.exe' /Q "/DAppVersion=$VERSION" "/DDistDir=$(winpath "$WORK/dist/Kyenote")" \
  "/DOutDir=$(winpath "$OUT")" "$(winpath "$REPO/packaging/kyenote.iss")"
ls -la "$OUT/Kyenote-Setup.exe"
sha256sum "$OUT/Kyenote-Setup.exe"
