"""Installer helper: `python -m kyenote.install_options --startup on|off`.

setup.bat's last step ("Start Kyenote when I sign in to Windows") uses this so the installer
and the app's own Settings switch share one mechanism (the current-user Run key, see
winstart.py) and one saved value (settings.json `start_with_windows`). Standard library +
Kyenote's settings only; never touches the Sarvam key.
"""

from __future__ import annotations

import argparse
import sys


def set_startup(enabled: bool) -> str:
    from kyenote.settings import load_settings, save_settings, settings_path
    from kyenote.winstart import apply_start_with_windows

    note = apply_start_with_windows(bool(enabled))
    path = settings_path()
    settings = load_settings(path)
    settings.start_with_windows = bool(enabled)
    save_settings(path, settings)
    return note


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kyenote.install_options")
    parser.add_argument("--startup", choices=("on", "off"), required=True)
    args = parser.parse_args(argv)
    try:
        print(set_startup(args.startup == "on"))
    except Exception as exc:  # the installer only logs this; it never fails the install
        print(f"Couldn't change the startup setting: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
