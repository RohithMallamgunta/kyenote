"""Uninstall helpers: which data to remove, and which processes are ours.

The batch file does the actual deletion. This module decides paths and
whether a python.exe / pythonw.exe belongs to this install's private
runtime (.venv or .python) — never a system Python or another project.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from kyenote import __version__

UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Kyenote"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "Kyenote"
CREDENTIAL_SERVICE = "Kyenote"
CREDENTIAL_USER = "sarvam_api_key"

PYTHON_NAMES = frozenset({"python.exe", "pythonw.exe"})
RECORDING_SECTIONS = ("dictation", "edit", "read")

# Folders we will never delete, even if settings point at them.
_FORBIDDEN_NAMES = frozenset({
    "windows", "system32", "syswow64", "program files", "program files (x86)",
    "programdata", "documents", "desktop", "downloads", "pictures", "music",
    "videos", "onedrive", "users",
})


def _resolve(path: str | Path) -> Path:
    return Path(path).expanduser().resolve()


def _is_under(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except (ValueError, OSError):
        return False


def process_belongs_to_install(exe_path: str | Path, install_dir: str | Path) -> bool:
    """True only if exe is python.exe/pythonw.exe inside install\\.venv or install\\.python."""
    if not exe_path or not install_dir:
        return False
    try:
        exe = _resolve(exe_path)
        install = _resolve(install_dir)
    except (OSError, RuntimeError):
        return False
    if exe.name.lower() not in PYTHON_NAMES:
        return False
    return _is_under(exe, install / ".venv") or _is_under(exe, install / ".python")


def default_data_dir(environ: dict | None = None, platform: str | None = None) -> Path:
    env = environ if environ is not None else os.environ
    plat = sys.platform if platform is None else platform
    override = (env.get("KYENOTE_DATA_DIR") or "").strip()
    if override:
        return Path(override)
    if plat == "win32":
        root = env.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(root) / "Kyenote"
    root = env.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(root) / "kyenote"


def settings_file(data: Path) -> Path:
    return Path(data) / "settings.json"


def recordings_from_settings(settings: dict | None, data: Path) -> Path | None:
    """A custom recordings folder, if it is outside the data directory."""
    if not settings:
        return None
    raw = str(settings.get("recordings_dir") or "").strip()
    if not raw:
        return None
    path = Path(raw).expanduser()
    try:
        resolved = path.resolve()
    except (OSError, RuntimeError):
        resolved = path
    if _is_under(resolved, Path(data)):
        return None
    return path


def is_safe_to_delete(path: Path, *, install: Path, home: Path | None = None) -> bool:
    """Refuse roots, profile folders, Windows/system trees, and the install dir itself."""
    try:
        path = path.resolve()
        install = install.resolve()
    except (OSError, RuntimeError):
        return False
    if not path.parts:
        return False
    # Drive or filesystem root (C:\ or /)
    if path.parent == path:
        return False
    if path == install or _is_under(path, install):
        return False
    home = (home or Path.home()).resolve()
    if path == home:
        return False
    name = path.name.casefold()
    if name in _FORBIDDEN_NAMES:
        return False
    # Immediate children of the user profile that are well-known folders
    if path.parent == home and name in _FORBIDDEN_NAMES | {"appdata", "application data"}:
        return False
    # Windows and Program Files trees
    parts = {p.casefold() for p in path.parts}
    if parts & {"windows", "system32", "syswow64", "program files", "program files (x86)"}:
        return False
    return True


def recordings_delete_targets(recordings: Path) -> list[Path]:
    """If the folder looks like it only holds Kyenote audio, delete it whole.

    Otherwise only the known section subfolders (dictation, edit, read) are
    returned, so a shared parent folder is not wiped.
    """
    if not recordings.exists() or not recordings.is_dir():
        return [recordings] if not recordings.exists() else []
    children = [p for p in recordings.iterdir() if p.name not in (".", "..")]
    known = {s.casefold() for s in RECORDING_SECTIONS}
    names = {p.name.casefold() for p in children}
    extras = [p for p in children if p.name.casefold() not in known]
    if not extras:
        return [recordings]
    return [p for p in children if p.name.casefold() in known]


def shortcut_paths(environ: dict | None = None) -> dict[str, Path]:
    env = environ if environ is not None else os.environ
    appdata = Path(env.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    userprofile = Path(env.get("USERPROFILE") or Path.home())
    return {
        "start_menu": appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Kyenote.lnk",
        "desktop": userprofile / "Desktop" / "Kyenote.lnk",
        "startup": appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Kyenote.lnk",
    }


def load_settings(data: Path) -> dict:
    path = settings_file(data)
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def plan(
    install_dir: str | Path,
    *,
    environ: dict | None = None,
    platform: str | None = None,
    home: Path | None = None,
    processes: list[tuple[int, str]] | None = None,
    settings: dict | None = None,
    keep_models: bool = False,
) -> dict:
    """Build an uninstall plan. `processes` is (pid, exe_path) if supplied."""
    env = environ if environ is not None else os.environ
    install = Path(install_dir)
    data = default_data_dir(env, platform)
    if settings is None:
        settings = load_settings(data)
    rec = recordings_from_settings(settings, data)
    home = home or Path(env.get("USERPROFILE") or Path.home())
    data_paths: list[str] = []
    if is_safe_to_delete(data, install=install, home=home):
        if keep_models and data.is_dir():
            # Everything except the downloaded models folder.
            data_paths.extend(str(p) for p in sorted(data.iterdir()) if p.name.casefold() != "models")
        else:
            data_paths.append(str(data))
    rec_paths: list[str] = []
    if rec is not None and is_safe_to_delete(rec, install=install, home=home):
        rec_paths.extend(str(p) for p in recordings_delete_targets(rec) or [rec])

    pids: list[int] = []
    if processes is not None:
        for pid, exe in processes:
            if process_belongs_to_install(exe, install):
                pids.append(int(pid))
    else:
        pids = [pid for pid, exe in _list_python_processes() if process_belongs_to_install(exe, install)]

    return {
        "install": str(install),
        "version": __version__,
        "data": data_paths,
        "recordings": rec_paths,
        "pids": pids,
        "shortcuts": {name: str(path) for name, path in shortcut_paths(env).items()},
        "run_value": RUN_VALUE,
        "uninstall_key": UNINSTALL_KEY,
        "credential_service": CREDENTIAL_SERVICE,
        "credential_user": CREDENTIAL_USER,
    }


def format_plan_file(plan_data: dict) -> str:
    """KEY=value lines the batch file can parse."""
    lines = [f"INSTALL={plan_data['install']}"]
    for path in plan_data.get("data") or []:
        lines.append(f"DATA={path}")
    for path in plan_data.get("recordings") or []:
        lines.append(f"RECORDINGS={path}")
    for pid in plan_data.get("pids") or []:
        lines.append(f"PID={pid}")
    for path in (plan_data.get("shortcuts") or {}).values():
        lines.append(f"SHORTCUT={path}")
    lines.append(f"RUN_VALUE={plan_data.get('run_value') or RUN_VALUE}")
    lines.append(f"UNINSTALL_KEY={plan_data.get('uninstall_key') or UNINSTALL_KEY}")
    lines.append(f"CREDENTIAL_SERVICE={plan_data.get('credential_service') or CREDENTIAL_SERVICE}")
    lines.append(f"CREDENTIAL_USER={plan_data.get('credential_user') or CREDENTIAL_USER}")
    return "\n".join(lines) + "\n"


def _list_python_processes() -> list[tuple[int, str]]:
    """Best-effort (pid, executable path) for python.exe / pythonw.exe on Windows."""
    if sys.platform != "win32":
        return []
    try:
        import subprocess
        cmd = [
            "powershell", "-NoProfile", "-Command",
            "Get-CimInstance Win32_Process | "
            "Where-Object { $_.Name -match '^pythonw?\\.exe$' } | "
            "ForEach-Object { '{0}|{1}' -f $_.ProcessId, $_.ExecutablePath }",
        ]
        out = subprocess.check_output(cmd, text=True, timeout=15, stderr=subprocess.DEVNULL)
    except Exception:
        return []
    rows: list[tuple[int, str]] = []
    for line in out.splitlines():
        if "|" not in line:
            continue
        pid_s, exe = line.split("|", 1)
        try:
            pid = int(pid_s.strip())
        except ValueError:
            continue
        rows.append((pid, exe.strip()))
    return rows


def delete_saved_key() -> None:
    """Remove the Sarvam API key from the current-user credential store, if present."""
    try:
        from kyenote.credentials import KeyringCredentialStore
        KeyringCredentialStore().delete()
    except Exception:
        pass



FROZEN_UNINSTALL_HINT = (
    "Couldn't open the uninstaller. Open Windows Settings → Apps → Installed apps, "
    "find Kyenote and choose Uninstall."
)


def is_frozen() -> bool:
    """True in the Kyenote.exe build (PyInstaller), False when run from source."""
    return getattr(sys, "frozen", False) is True


def install_root() -> Path:
    """Folder that contains setup.bat, run.bat and the kyenote package (from source), or
    Kyenote.exe and the Inno Setup uninstaller (the Kyenote-Setup.exe install)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def frozen_uninstaller(root: Path | None = None) -> Path | None:
    """The Inno Setup uninstaller (unins000.exe, or the newest unins###.exe) next to Kyenote.exe."""
    folder = root or install_root()
    try:
        found = sorted(folder.glob("unins[0-9][0-9][0-9].exe"))
    except OSError:
        return None
    return found[-1] if found else None


def uninstall_bat(root: Path | None = None) -> Path:
    return (root or install_root()) / "uninstall.bat"


def uninstall_args(delete_models: bool = True) -> list[str]:
    """Arguments for a run started from Settings (the app already confirmed)."""
    return ["/app", "DELETE" if delete_models else "KEEP"]


def _launch_frozen_uninstaller(root: Path | None = None) -> bool:
    """Kyenote.exe build: open the Inno Setup uninstaller (it asks about your data itself)."""
    exe = frozen_uninstaller(root)
    if exe is None or not exe.is_file():
        return False
    import subprocess
    subprocess.Popen([str(exe)], cwd=str(exe.parent))
    return True


def launch_uninstaller(root: Path | None = None, *, delete_models: bool = True) -> bool:
    """Run uninstall.bat in a console window. Returns False if we cannot."""
    bat = uninstall_bat(root)
    if sys.platform != "win32":
        return False
    if is_frozen():
        return _launch_frozen_uninstaller(root)
    if not bat.is_file():
        return False
    import subprocess
    subprocess.Popen(["cmd.exe", "/c", str(bat), *uninstall_args(delete_models)],
                     cwd=str(bat.parent), creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0x10))
    return True


def launch_uninstaller_window(root: Path | None = None) -> bool:
    """Open the uninstall window (uninstall.bat with no arguments). Kyenote keeps running until
    the user confirms there; the uninstaller then closes it. Returns False if we cannot."""
    bat = uninstall_bat(root)
    if sys.platform == "win32" and is_frozen():
        return _launch_frozen_uninstaller(root)
    if sys.platform != "win32" or not bat.is_file():
        return False
    import subprocess
    # A console of its own, so the typed prompts still work if the window can't open.
    subprocess.Popen(["cmd.exe", "/c", str(bat)], cwd=str(bat.parent),
                     creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0x10))
    return True


def parse_plan_file(text: str) -> dict:
    data: list[str] = []
    recordings: list[str] = []
    pids: list[int] = []
    shortcuts: list[str] = []
    install = ""
    run_value = RUN_VALUE
    uninstall_key = UNINSTALL_KEY
    for raw in text.splitlines():
        if "=" not in raw:
            continue
        key, value = raw.split("=", 1)
        key = key.strip()
        if key == "INSTALL":
            install = value
        elif key == "DATA":
            data.append(value)
        elif key == "RECORDINGS":
            recordings.append(value)
        elif key == "PID":
            try:
                pids.append(int(value.strip()))
            except ValueError:
                continue
        elif key == "SHORTCUT":
            shortcuts.append(value)
        elif key == "RUN_VALUE":
            run_value = value
        elif key == "UNINSTALL_KEY":
            uninstall_key = value
    return {
        "install": install,
        "data": data,
        "recordings": recordings,
        "pids": pids,
        "shortcuts": shortcuts,
        "run_value": run_value,
        "uninstall_key": uninstall_key,
    }


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Kyenote uninstall planner")
    parser.add_argument("--install", required=True, help="Install folder")
    parser.add_argument("--write-plan", required=True, help="Path to write the plan file")
    parser.add_argument("--delete-credentials", action="store_true")
    parser.add_argument("--keep-models", action="store_true")
    args = parser.parse_args(argv)
    data = plan(args.install, keep_models=args.keep_models)
    Path(args.write_plan).write_text(format_plan_file(data), encoding="utf-8")
    if args.delete_credentials:
        delete_saved_key()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
