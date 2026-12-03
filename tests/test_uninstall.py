"""Uninstall path logic, process matching, and batch-file contracts."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from kyenote.uninstall import (
    default_data_dir,
    format_plan_file,
    is_safe_to_delete,
    launch_uninstaller,
    parse_plan_file,
    plan,
    process_belongs_to_install,
    recordings_delete_targets,
    recordings_from_settings,
    shortcut_paths,
    uninstall_bat,
)

REPO = Path(__file__).resolve().parents[1]
RUN_BAT_SHA = "16eaad333d371ce32fdb0e6a2dd3dbc3f915ddfa057145ed897b592bbbb7eaeb"


def _exe(root: Path, *parts: str) -> Path:
    path = root.joinpath(*parts)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path


# --------------------------------------------------------------------------- processes


def test_venv_pythonw_belongs(tmp_path: Path) -> None:
    inst = tmp_path / "Kyenote"
    exe = _exe(inst, ".venv", "Scripts", "pythonw.exe")
    assert process_belongs_to_install(exe, inst)


def test_private_python_belongs(tmp_path: Path) -> None:
    inst = tmp_path / "Kyenote"
    exe = _exe(inst, ".python", "tools", "python.exe")
    assert process_belongs_to_install(exe, inst)


def test_system_python_is_rejected(tmp_path: Path) -> None:
    inst = tmp_path / "Kyenote"
    inst.mkdir()
    exe = _exe(tmp_path, "Python312", "python.exe")
    assert not process_belongs_to_install(exe, inst)


def test_python_under_install_but_not_runtime_is_rejected(tmp_path: Path) -> None:
    inst = tmp_path / "Kyenote"
    exe = _exe(inst, "tools", "python.exe")
    assert not process_belongs_to_install(exe, inst)


def test_python3_name_is_rejected(tmp_path: Path) -> None:
    inst = tmp_path / "Kyenote"
    exe = _exe(inst, ".venv", "Scripts", "python3.exe")
    assert not process_belongs_to_install(exe, inst)


def test_lookalike_folder_next_to_install_is_rejected(tmp_path: Path) -> None:
    inst = tmp_path / "Kyenote"
    inst.mkdir()
    exe = _exe(tmp_path, "Kyenote-extra", ".venv", "Scripts", "pythonw.exe")
    assert not process_belongs_to_install(exe, inst)
    exe2 = _exe(tmp_path, "Kyenote.venv", "Scripts", "python.exe")
    assert not process_belongs_to_install(exe2, inst)


def test_empty_or_missing_paths_are_rejected(tmp_path: Path) -> None:
    inst = tmp_path / "Kyenote"
    inst.mkdir()
    assert not process_belongs_to_install("", inst)
    assert not process_belongs_to_install(inst / ".venv" / "Scripts" / "pythonw.exe", "")


def test_plan_collects_only_matching_pids(tmp_path: Path) -> None:
    inst = tmp_path / "Kyenote"
    ours = _exe(inst, ".venv", "Scripts", "pythonw.exe")
    also = _exe(inst, ".python", "tools", "python.exe")
    system = _exe(tmp_path, "Python312", "python.exe")
    other = _exe(tmp_path, "other", ".venv", "Scripts", "python.exe")
    env = {
        "LOCALAPPDATA": str(tmp_path / "AppData" / "Local"),
        "APPDATA": str(tmp_path / "AppData" / "Roaming"),
        "USERPROFILE": str(tmp_path),
    }
    result = plan(
        inst,
        environ=env,
        platform="win32",
        home=tmp_path,
        processes=[(11, str(ours)), (22, str(system)), (33, str(also)), (44, str(other))],
        settings={},
    )
    assert result["pids"] == [11, 33]


# --------------------------------------------------------------------------- data paths


def test_default_data_dir_windows(tmp_path: Path) -> None:
    env = {"LOCALAPPDATA": str(tmp_path / "Local")}
    assert default_data_dir(env, "win32") == tmp_path / "Local" / "Kyenote"


def test_default_data_dir_override(tmp_path: Path) -> None:
    env = {"KYENOTE_DATA_DIR": str(tmp_path / "custom"), "LOCALAPPDATA": str(tmp_path / "Local")}
    assert default_data_dir(env, "win32") == tmp_path / "custom"


def test_custom_recordings_outside_data(tmp_path: Path) -> None:
    data = tmp_path / "data"
    custom = tmp_path / "audio"
    custom.mkdir()
    assert recordings_from_settings({"recordings_dir": str(custom)}, data) == custom
    inside = data / "recordings"
    inside.mkdir(parents=True)
    assert recordings_from_settings({"recordings_dir": str(inside)}, data) is None
    assert recordings_from_settings({}, data) is None


def test_safe_to_delete_data_but_not_profile(tmp_path: Path) -> None:
    install = tmp_path / "install"
    install.mkdir()
    home = tmp_path / "home"
    (home / "Documents").mkdir(parents=True)
    (home / "Desktop").mkdir()
    (home / "Downloads").mkdir()
    data = home / "AppData" / "Local" / "Kyenote"
    data.mkdir(parents=True)
    assert is_safe_to_delete(data, install=install, home=home)
    assert not is_safe_to_delete(home, install=install, home=home)
    assert not is_safe_to_delete(home / "Documents", install=install, home=home)
    assert not is_safe_to_delete(home / "Desktop", install=install, home=home)
    assert not is_safe_to_delete(home / "Downloads", install=install, home=home)
    assert not is_safe_to_delete(install, install=install, home=home)
    assert not is_safe_to_delete(install / "kyenote", install=install, home=home)


def test_system_trees_are_not_safe(tmp_path: Path) -> None:
    install = tmp_path / "install"
    install.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    windows = tmp_path / "Windows" / "System32"
    windows.mkdir(parents=True)
    pf = tmp_path / "Program Files" / "Something"
    pf.mkdir(parents=True)
    assert not is_safe_to_delete(windows, install=install, home=home)
    assert not is_safe_to_delete(pf, install=install, home=home)
    # Drive / filesystem root
    assert not is_safe_to_delete(Path(tmp_path.anchor or "/"), install=install, home=home)


def test_recordings_delete_targets_keeps_foreign_files(tmp_path: Path) -> None:
    folder = tmp_path / "shared"
    (folder / "dictation").mkdir(parents=True)
    (folder / "edit").mkdir()
    (folder / "family-photos").mkdir()
    targets = recordings_delete_targets(folder)
    names = {p.name for p in targets}
    assert names == {"dictation", "edit"}
    assert folder not in targets


def test_recordings_delete_targets_whole_folder_when_only_ours(tmp_path: Path) -> None:
    folder = tmp_path / "recordings"
    (folder / "dictation").mkdir(parents=True)
    (folder / "edit").mkdir()
    (folder / "read").mkdir()
    assert recordings_delete_targets(folder) == [folder]


def test_plan_includes_safe_custom_recordings_and_shortcuts(tmp_path: Path) -> None:
    install = tmp_path / "Kyenote"
    install.mkdir()
    home = tmp_path / "home"
    local = home / "AppData" / "Local"
    roaming = home / "AppData" / "Roaming"
    data = local / "Kyenote"
    data.mkdir(parents=True)
    custom = tmp_path / "MyRecordings"
    (custom / "dictation").mkdir(parents=True)
    (data / "settings.json").write_text(
        '{"recordings_dir": "%s"}' % custom.as_posix(), encoding="utf-8"
    )
    env = {
        "LOCALAPPDATA": str(local),
        "APPDATA": str(roaming),
        "USERPROFILE": str(home),
    }
    result = plan(install, environ=env, platform="win32", home=home, processes=[])
    assert result["data"] == [str(data)]
    assert any(str(custom) in p or p == str(custom) for p in result["recordings"])
    shortcuts = shortcut_paths(env)
    assert shortcuts["start_menu"].name == "Kyenote.lnk"
    assert "Start Menu" in str(shortcuts["start_menu"])
    assert shortcuts["desktop"].name == "Kyenote.lnk"
    assert shortcuts["startup"].name == "Kyenote.lnk"


def test_plan_refuses_documents_as_recordings(tmp_path: Path) -> None:
    install = tmp_path / "Kyenote"
    install.mkdir()
    home = tmp_path / "home"
    docs = home / "Documents"
    docs.mkdir(parents=True)
    local = home / "AppData" / "Local"
    data = local / "Kyenote"
    data.mkdir(parents=True)
    env = {"LOCALAPPDATA": str(local), "APPDATA": str(home / "Roaming"), "USERPROFILE": str(home)}
    result = plan(
        install,
        environ=env,
        platform="win32",
        home=home,
        processes=[],
        settings={"recordings_dir": str(docs)},
    )
    assert result["data"] == [str(data)]
    assert result["recordings"] == []


def test_plan_file_roundtrip(tmp_path: Path) -> None:
    payload = {
        "install": str(tmp_path / "Kyenote"),
        "data": [str(tmp_path / "Local" / "Kyenote")],
        "recordings": [str(tmp_path / "rec")],
        "pids": [42, 99],
        "shortcuts": {"start_menu": str(tmp_path / "Kyenote.lnk")},
        "run_value": "Kyenote",
        "uninstall_key": r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Kyenote",
        "credential_service": "Kyenote",
        "credential_user": "sarvam_api_key",
    }
    text = format_plan_file(payload)
    assert "PID=42" in text and "PID=99" in text
    parsed = parse_plan_file(text)
    assert parsed["pids"] == [42, 99]
    assert parsed["data"] == payload["data"]
    assert parsed["recordings"] == payload["recordings"]
    assert parsed["run_value"] == "Kyenote"


def test_launch_uninstaller_refuses_non_windows(tmp_path: Path) -> None:
    bat = tmp_path / "uninstall.bat"
    bat.write_text("@echo off\r\n", encoding="ascii")
    with patch("kyenote.uninstall.sys") as sysmod:
        sysmod.platform = "linux"
        assert launch_uninstaller(tmp_path) is False
    with patch("kyenote.uninstall.sys") as sysmod, patch("subprocess.Popen") as popen:
        sysmod.platform = "win32"
        assert launch_uninstaller(tmp_path, delete_models=False) is True
        args = popen.call_args[0][0]
        assert args[:3] == ["cmd.exe", "/c", str(bat)] and args[3:] == ["/app", "KEEP"]
    with patch("kyenote.uninstall.sys") as sysmod, patch("subprocess.Popen") as popen:
        sysmod.platform = "win32"
        assert launch_uninstaller(tmp_path / "missing") is False
        popen.assert_not_called()


def test_uninstall_bat_helper_points_at_repo() -> None:
    assert uninstall_bat(REPO).is_file()
    assert uninstall_bat(REPO).name == "uninstall.bat"


# --------------------------------------------------------------------------- batch contracts


def _bat_bytes(name: str) -> bytes:
    return (REPO / name).read_bytes()


def test_all_bats_use_crlf() -> None:
    bats = list(REPO.glob("*.bat"))
    assert {p.name for p in bats} >= {"setup.bat", "run.bat", "uninstall.bat"}
    for path in bats:
        data = path.read_bytes()
        assert data.count(b"\n") - data.count(b"\r\n") == 0, f"{path.name} has LF-only lines"
        assert data.count(b"\r") == data.count(b"\r\n"), f"{path.name} has bare CR"


def test_run_bat_unchanged() -> None:
    import hashlib
    digest = hashlib.sha256(_bat_bytes("run.bat")).hexdigest()
    assert digest == RUN_BAT_SHA


def test_setup_bat_keeps_nuget_flow_and_appends_register() -> None:
    text = _bat_bytes("setup.bat").decode("ascii")
    # Final round: the shortcut itself is made by scripts/install_shortcuts.ps1 (timed child).
    helper = (REPO / "scripts" / "install_shortcuts.ps1").read_text(encoding="utf-8")
    assert "install_shortcuts.ps1" in text
    assert "Start Menu" in helper and "Kyenote.lnk" in helper
    assert "https://www.nuget.org/api/v2/package/python/3.12.8" in text
    for label in (":unpack", ":havepy", ":instpkgs", ":zipok", ":register"):
        assert label in text
    assert "echo Done. Double-click run.bat" in text
    assert "Package install failed" in text
    assert "Could not download Python" in text
    # Registration runs only after a successful pip install
    assert text.index("Package install failed") < text.index("call :register")
    assert text.index("call :register") < text.index("echo Done. Double-click run.bat")
    assert text.index("call :register") < text.index("\n:zipok")
    # ARP values
    assert r"HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Kyenote" in text
    assert "DisplayName" in text and "Kyenote" in text
    assert "DisplayVersion" in text and "1.0.0" in text
    assert "Publisher" in text and "Rohith Mallamgunta" in text
    assert "InstallLocation" in text
    assert "DisplayIcon" in text and "kyenote.ico" in text
    assert "UninstallString" in text and "QuietUninstallString" in text
    assert "uninstall.bat" in text
    assert "NoModify" in text and "NoRepair" in text
    assert "EstimatedSize" in text
    assert "reg add" in text
    # Start menu shortcut via WScript.Shell (in the helper), targeting run.bat
    assert "WScript.Shell" in helper and "run.bat" in helper
    # Final round: the desktop shortcut is now an installer checkbox (ticked by default);
    # console installs make it too, and uninstall removes it.
    setup_register = text[text.index(":register"):]
    assert "call :shortcuts 1 1" in setup_register
    # Existing error/success wording intact
    assert "Put setup.bat inside the unzipped Kyenote folder, next to requirements.txt." in text
    assert "The private Python in .python looks broken." in text


def test_setup_register_does_not_recurse_and_is_bounded() -> None:
    text = _bat_bytes("setup.bat").decode("ascii")
    register = text[text.index("\n:register"):]
    assert "Get-ChildItem" not in register
    assert "-Recurse" not in register
    assert "EstimatedSize" in register
    assert "SIZEKB=524288" in register
    assert "-NonInteractive" in register
    assert "WaitForExit(8000)" in register
    assert "<nul" in register
    # Final round: shortcuts come from a bounded helper script, not inline code.
    assert "install_shortcuts.ps1" in register
    helper = (REPO / "scripts" / "install_shortcuts.ps1").read_text(encoding="utf-8")
    assert "WScript.Shell" in helper and "Kyenote.lnk" in helper and "Start Menu" in helper


def test_uninstall_bat_contract() -> None:
    text = _bat_bytes("uninstall.bat").decode("ascii")
    assert "Uninstall Kyenote? [Y/N]" in text
    # v4: uninstall wipes all user data so a reinstall starts setup; models are optional.
    assert "Also delete downloaded offline models? [Y/N]" in text
    assert "your name, settings, dictionary, snippets and the saved Sarvam key" in text
    quiet_block = text[text.index("/quiet"):text.index("if /i \"%~1\"==\"/staged\"")]
    assert "MODE=DELETE" in quiet_block and "MODE=KEEP" not in text
    assert '"/app"' in text and "--keep-models" in text and "--delete-credentials" in text
    assert "cmdkey /delete:Kyenote" in text
    assert "kyenote-uninstall.bat" in text
    assert "/staged" in text
    # Process kill is path-limited
    assert "taskkill /PID" in text
    assert ".venv" in text and ".python" in text
    assert "pythonw" in text
    # Autostart, shortcuts, ARP key
    assert r"Software\Microsoft\Windows\CurrentVersion\Run" in text
    assert "Kyenote.lnk" in text
    assert r"Start Menu\Programs\Kyenote.lnk" in text
    assert r"Desktop\Kyenote.lnk" in text
    assert r"Startup\Kyenote.lnk" in text
    assert r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Kyenote" in text
    # Deletes the install folder and prints a summary
    assert "rmdir /s /q \"%INSTALL%\"" in text
    assert "Kyenote has been uninstalled." in text
    assert "removed install folder" in text
    # Must not aim at a system Python
    assert "C:\\Python" not in text
    assert "System32\\python" not in text
    assert "System Python" in text
    # Fallback plan only deletes %LOCALAPPDATA%\\Kyenote, not the user profile
    assert r"DATA=%LOCALAPPDATA%\Kyenote" in text
    assert "rmdir /s /q \"%USERPROFILE%\"" not in text
    assert "rmdir /s /q \"%SystemRoot%\"" not in text


def test_readme_mentions_old_copy() -> None:
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    assert "Uninstall old Kyenote" in readme
    assert "delete that folder" in readme
    assert "setup.bat" in readme and "registers" in readme.lower()


def test_plan_deletes_whole_data_dir_by_default(tmp_path: Path) -> None:
    inst = tmp_path / "install"; inst.mkdir()
    data = tmp_path / "data"; (data / "models" / "stt").mkdir(parents=True)
    (data / "settings.json").write_text("{}"); (data / "history.json").write_text("[]")
    env = {"KYENOTE_DATA_DIR": str(data), "USERPROFILE": str(tmp_path / "home")}
    p = plan(inst, environ=env, processes=[], settings={})
    assert p["data"] == [str(data)]


def test_plan_keep_models_lists_everything_else(tmp_path: Path) -> None:
    inst = tmp_path / "install"; inst.mkdir()
    data = tmp_path / "data"; (data / "models" / "stt").mkdir(parents=True)
    (data / "settings.json").write_text("{}"); (data / "history.json").write_text("[]")
    (data / "recordings").mkdir()
    env = {"KYENOTE_DATA_DIR": str(data), "USERPROFILE": str(tmp_path / "home")}
    p = plan(inst, environ=env, processes=[], settings={}, keep_models=True)
    names = sorted(Path(x).name for x in p["data"])
    assert names == ["history.json", "recordings", "settings.json"]


def test_uninstall_args_from_settings() -> None:
    from kyenote.uninstall import uninstall_args
    assert uninstall_args(True) == ["/app", "DELETE"]
    assert uninstall_args(False) == ["/app", "KEEP"]


def test_wiped_data_dir_means_setup_runs_again(tmp_path: Path, monkeypatch) -> None:
    """After an uninstall deletes the data dir, a fresh start has no name/settings,
    so onboarding (setup) is shown again."""
    from kyenote.settings import load_settings, settings_path
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path / "gone"))
    s = load_settings(settings_path())
    assert not s.onboarding_complete and not s.first_name
