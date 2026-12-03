"""Installs requirements.txt one package at a time with a progress bar in the console.

Used by setup.bat so the CMD window shows how far the install has got instead of
sitting silent. Standard library only (it runs before anything is installed).

    python scripts/install_progress.py requirements.txt
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

WIDTH = 30


def read_requirements(path: str) -> list[str]:
    items = []
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.split(" #", 1)[0].strip()
            if not line or line.startswith("#") or line.startswith("-"):
                continue
            items.append(line)
    return items


def package_name(requirement: str) -> str:
    name = requirement.split(";", 1)[0]
    for sep in ("<", ">", "=", "!", "~", "[", " "):
        name = name.split(sep, 1)[0]
    return name.strip()


def bar(done: int, total: int, label: str) -> str:
    frac = done / total if total else 1.0
    filled = int(round(WIDTH * frac))
    text = f"\r  [{'#' * filled}{'-' * (WIDTH - filled)}] {int(frac * 100):3d}%  {label}"
    return text[:78].ljust(78)


def main(argv: list[str] | None = None, runner=subprocess.run, out=sys.stdout) -> int:
    argv = sys.argv[1:] if argv is None else argv
    path = argv[0] if argv else "requirements.txt"
    reqs = read_requirements(path)
    total = len(reqs)
    if not total:
        out.write("Nothing to install.\n")
        return 0
    out.write(f"Installing {total} Kyenote components (this can take a few minutes)...\n")
    flags = {"creationflags": 0x08000000} if os.name == "nt" else {}
    started = time.time()
    lines = os.environ.get("KYENOTE_PROGRESS_LINES") == "1"  # setup's window reads these
    for i, req in enumerate(reqs):
        name = package_name(req)
        if lines:
            out.write(f"\n@@ {i} {total} {name}\n")
        out.write(bar(i, total, f"{name}..."))
        out.flush()
        result = runner(
            [sys.executable, "-m", "pip", "install", req, "--disable-pip-version-check",
             "--progress-bar", "off", "-q"],
            capture_output=True, text=True, **flags,
        )
        if result.returncode != 0:
            out.write("\n")
            out.write(f"Could not install {name}.\n")
            tail = ((result.stderr or "") + (result.stdout or "")).strip().splitlines()[-8:]
            for line in tail:
                out.write(f"    {line}\n")
            return 1
    if lines:
        out.write(f"\n@@ {total} {total} done\n")
    out.write(bar(total, total, f"done in {int(time.time() - started)}s"))
    out.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
