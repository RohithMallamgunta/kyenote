"""Final round installer: four checkboxes on the last screen (Start menu, desktop shortcut,
start when I sign in, run now), all ticked; console installs get the defaults; startup uses
the app's own Run-key mechanism and keeps the Settings switch in step; bounded helpers;
"Opening Kyenote..." while it starts; uninstall removes the desktop shortcut too."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BAT = ROOT / "setup.bat"
GUI = ROOT / "scripts" / "setup_gui.ps1"
SHORTCUTS = ROOT / "scripts" / "install_shortcuts.ps1"
UNINSTALL = ROOT / "uninstall.bat"


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def test_bat_files_stay_crlf():
    for path in (BAT, UNINSTALL, ROOT / "run.bat"):
        raw = path.read_bytes()
        assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b""), path.name


def test_console_install_does_the_defaults_and_gui_skips_them():
    bat = _text(BAT)
    reg = bat[bat.index(":register"):]
    assert 'if "%KYENOTE_SKIP_SHORTCUTS%"=="1" exit /b 0' in reg
    assert "call :shortcuts 1 1" in reg  # Start menu + desktop
    assert '"%PIPPY%" -m kyenote.install_options --startup on' in reg
    assert "install_shortcuts.ps1" in reg and "WaitForExit(8000)" in reg
    # The ARP entry is still written before the shortcuts step (uninstall needs it).
    assert reg.index("UninstallString") < reg.index("KYENOTE_SKIP_SHORTCUTS")
    # The GUI still recognises the step and the success line.
    assert "echo Registering Kyenote in the Start menu..." in bat
    assert "echo Done. Double-click run.bat" in bat


def test_powershell_lines_have_balanced_quotes_for_cmd():
    # cmd toggles quoting on every ", so an odd count would expose & | < > to cmd.
    for line in _text(BAT).split("\r\n") + _text(UNINSTALL).split("\r\n"):
        if line.lstrip().lower().startswith("powershell") and "-Command" in line:
            assert line.count('"') % 2 == 0, line[:80]
            inner = line[line.index('"'):line.rindex('"') + 1]
            assert "%" not in inner or "%PYURL%" in inner or "%PYZIP%" in inner, line[:80]


def test_gui_has_four_ticked_checkboxes_and_acts_on_them():
    gui = _text(GUI)
    for label in ("Add Kyenote to the Start menu", "Add a desktop shortcut",
                  "Start Kyenote when I sign in to Windows", "Run Kyenote now"):
        assert f"'{label}'" in gui
    assert "$cb.Checked = $true" in gui
    assert "$psi.EnvironmentVariables['KYENOTE_SKIP_SHORTCUTS'] = '1'" in gui
    apply = gui[gui.index("function Apply-Options"):gui.index("$primary.Add_Click")]
    assert "install_shortcuts.ps1" in apply and " 8000 " in apply
    assert "-m kyenote.install_options --startup " in apply
    assert "$optStart.Checked" in apply and "$optDesk.Checked" in apply and "$optLogin.Checked" in apply
    assert "run.bat" in apply and "Opening Kyenote..." in apply
    click = gui[gui.index("$primary.Add_Click"):]
    assert "Apply-Options ($optRun.Checked)" in click
    # Closing with X after a good install still applies the ticks, without running.
    assert "Apply-Options $false $false" in gui
    assert "$primary.Text = 'Finish'" in gui


@pytest.mark.skipif(not (shutil.which("pwsh") or Path("/tmp/pwsh/pwsh").exists()), reason="no PowerShell parser")
def test_powershell_scripts_parse():
    pwsh = shutil.which("pwsh") or "/tmp/pwsh/pwsh"
    for path in (GUI, SHORTCUTS, ROOT / "scripts" / "uninstall_gui.ps1"):
        cmd = ("$t=$null;$e=$null;[void][System.Management.Automation.Language.Parser]::ParseFile("
               f"'{path}',[ref]$t,[ref]$e); $e.Count")
        out = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-Command", cmd],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20,
        )
        assert out.returncode == 0, (path.name, out.stdout, out.stderr)
        assert out.stdout.strip().splitlines()[-1] == "0", (path.name, out.stdout, out.stderr)


def test_shortcut_helper_uses_real_folders():
    ps = _text(SHORTCUTS)
    assert "GetFolderPath('Desktop')" in ps and "GetFolderPath('Programs')" in ps
    assert "run.bat" in ps and "kyenote.ico" in ps


def test_uninstall_removes_desktop_startup_and_start_menu():
    un = _text(UNINSTALL)
    assert r"%USERPROFILE%\Desktop\Kyenote.lnk" in un
    assert "GetFolderPath('Desktop')" in un
    assert r"Start Menu\Programs\Kyenote.lnk" in un
    assert r'reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v Kyenote' in un


def test_install_options_saves_the_setting(tmp_path, monkeypatch):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    from kyenote import install_options
    assert install_options.main(["--startup", "on"]) == 0
    data = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert data["start_with_windows"] is True and data["onboarding_complete"] is False
    assert install_options.main(["--startup", "off"]) == 0
    data = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert data["start_with_windows"] is False


def test_install_options_keeps_existing_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    from kyenote.settings import SETTINGS_VERSION
    (tmp_path / "settings.json").write_text(json.dumps({
        "version": SETTINGS_VERSION, "first_name": "Rohith", "onboarding_complete": True,
        "hotkeys": {"edit": ["f9"]}}), encoding="utf-8")
    from kyenote import install_options
    install_options.main(["--startup", "on"])
    data = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert data["first_name"] == "Rohith" and data["onboarding_complete"] is True
    assert data["hotkeys"]["edit"] == ["f9"]  # a re-run setup never resets current shortcuts


def test_installer_startup_uses_the_apps_mechanism():
    src = (ROOT / "kyenote" / "install_options.py").read_text(encoding="utf-8")
    assert "apply_start_with_windows" in src  # same Run key + command as the Settings switch


def test_app_picks_up_a_startup_entry_added_by_setup(monkeypatch):
    from types import SimpleNamespace
    from kyenote.app import Controller
    import kyenote.winstart as ws
    monkeypatch.setattr(ws, "start_with_windows_registered", lambda: True)
    saved = []
    fake = SimpleNamespace(settings=SimpleNamespace(start_with_windows=False), schedule_save=lambda: saved.append(1))
    Controller._sync_start_with_windows(fake)
    assert fake.settings.start_with_windows is True and saved == [1]
