"""Kyenote.exe (PyInstaller build installed by Kyenote-Setup.exe): frozen-only code paths."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from kyenote import uninstall

REPO = Path(__file__).resolve().parent.parent


def _frozen_sys(exe: Path, platform: str = "win32") -> SimpleNamespace:
    return SimpleNamespace(frozen=True, executable=str(exe), platform=platform, _MEIPASS=str(exe.parent / "_internal"))


def test_is_frozen_only_for_a_real_true(tmp_path: Path) -> None:
    assert uninstall.is_frozen() is False
    with patch("kyenote.uninstall.sys", _frozen_sys(tmp_path / "Kyenote.exe")):
        assert uninstall.is_frozen() is True
    # A MagicMock'd sys (as older tests use) must not count as frozen.
    with patch("kyenote.uninstall.sys") as sysmod:
        sysmod.platform = "win32"
        assert uninstall.is_frozen() is False


def test_install_root_is_the_exe_folder_when_frozen(tmp_path: Path) -> None:
    assert uninstall.install_root() == REPO
    with patch("kyenote.uninstall.sys", _frozen_sys(tmp_path / "Kyenote.exe")):
        assert uninstall.install_root() == tmp_path.resolve()


def test_frozen_uninstaller_picks_newest_unins_exe(tmp_path: Path) -> None:
    assert uninstall.frozen_uninstaller(tmp_path) is None
    (tmp_path / "unins000.exe").write_bytes(b"MZ")
    (tmp_path / "unins000.dat").write_bytes(b"x")
    assert uninstall.frozen_uninstaller(tmp_path) == tmp_path / "unins000.exe"
    (tmp_path / "unins001.exe").write_bytes(b"MZ")
    assert uninstall.frozen_uninstaller(tmp_path) == tmp_path / "unins001.exe"


@pytest.mark.parametrize("launch", ["launch_uninstaller", "launch_uninstaller_window"])
def test_frozen_launches_inno_uninstaller_not_the_bat(tmp_path: Path, launch: str) -> None:
    exe = tmp_path / "Kyenote.exe"
    exe.write_bytes(b"MZ")
    (tmp_path / "unins000.exe").write_bytes(b"MZ")
    with patch("kyenote.uninstall.sys", _frozen_sys(exe)), patch("subprocess.Popen") as popen:
        assert getattr(uninstall, launch)() is True
        assert popen.call_args[0][0] == [str(tmp_path.resolve() / "unins000.exe")]


@pytest.mark.parametrize("launch", ["launch_uninstaller", "launch_uninstaller_window"])
def test_frozen_without_uninstaller_reports_false(tmp_path: Path, launch: str) -> None:
    exe = tmp_path / "Kyenote.exe"
    with patch("kyenote.uninstall.sys", _frozen_sys(exe)), patch("subprocess.Popen") as popen:
        assert getattr(uninstall, launch)() is False
        popen.assert_not_called()
    with patch("kyenote.uninstall.sys", _frozen_sys(exe, platform="linux")), patch("subprocess.Popen") as popen:
        assert getattr(uninstall, launch)() is False
        popen.assert_not_called()


def test_startup_entry_points_at_kyenote_exe_when_frozen(tmp_path: Path) -> None:
    from kyenote import winstart

    exe = tmp_path / "Kyenote.exe"
    with patch.object(winstart.sys, "frozen", True, create=True), patch.object(winstart.sys, "executable", str(exe)):
        assert winstart.launch_command() == f'"{exe}"'
    assert "run_module" in winstart.launch_command()  # from source: unchanged


def test_frozen_never_runs_pip_through_kyenote_exe() -> None:
    from kyenote import offline

    calls = []
    with patch.object(offline, "package_ready", return_value=False), \
            patch.object(sys, "frozen", True, create=True):
        with pytest.raises(RuntimeError) as err:
            offline.ensure_packages("stt", runner=lambda *a, **k: calls.append(a))
    assert calls == []
    assert "Kyenote-Setup.exe" in str(err.value)


def test_source_build_still_runs_pip() -> None:
    from kyenote import offline

    calls = []

    def runner(cmd, **kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    with patch.object(offline, "package_ready", side_effect=[False, True]):
        offline.ensure_packages("tts", runner=runner)
    assert calls and calls[0][1:4] == ["-m", "pip", "install"]


def test_installer_startup_option_uses_install_options(tmp_path: Path, monkeypatch) -> None:
    import importlib

    main_mod = importlib.import_module("kyenote.__main__")
    seen = []
    monkeypatch.setattr("kyenote.install_options.main", lambda argv: seen.append(argv) or 0)
    monkeypatch.setattr(main_mod, "_run", lambda: pytest.fail("the app must not start"))
    assert main_mod.main(["--startup", "on"]) == 0
    assert main_mod.main(["--startup", "off"]) == 0
    assert seen == [["--startup", "on"], ["--startup", "off"]]


def test_installer_startup_option_really_saves_setting(tmp_path: Path, monkeypatch) -> None:
    import importlib

    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    main_mod = importlib.import_module("kyenote.__main__")
    assert main_mod.main(["--startup", "on"]) == 0
    from kyenote.settings import load_settings, settings_path

    assert load_settings(settings_path()).start_with_windows is True
    assert main_mod.main(["--startup", "off"]) == 0
    assert load_settings(settings_path()).start_with_windows is False


def test_plain_start_still_runs_the_app(monkeypatch) -> None:
    import importlib

    main_mod = importlib.import_module("kyenote.__main__")
    monkeypatch.setattr(main_mod, "_run", lambda: 7)
    assert main_mod.main([]) == 7


def test_crash_box_points_frozen_users_at_the_installer(monkeypatch) -> None:
    from kyenote import startup

    shown = []
    monkeypatch.setattr(startup, "show_error", lambda title, text: shown.append(text))
    monkeypatch.setattr(startup, "write_crash", lambda body=None: None)
    startup.report_crash("Traceback\nModuleNotFoundError: No module named 'x'")
    assert "setup.bat" in shown[-1] and "run.bat debug" in shown[-1]
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    startup.report_crash("Traceback\nModuleNotFoundError: No module named 'x'")
    assert "Kyenote-Setup.exe" in shown[-1]
    assert "setup.bat" not in shown[-1] and "run.bat" not in shown[-1]


def test_inno_script_matches_the_app() -> None:
    iss = (REPO / "packaging" / "kyenote.iss").read_text(encoding="utf-8")
    assert "{localappdata}\\Programs\\Kyenote" in iss
    assert "PrivilegesRequired=lowest" in iss
    assert "assets\\logo\\kyenote.ico" in iss
    assert 'AppUserModelID: "Kyenote.App"' in iss  # same id as splash.prepare_process
    assert "--startup on" in iss  # same mechanism as setup.bat / Settings
    assert uninstall.RUN_KEY in iss and uninstall.RUN_VALUE in iss
    for label in ("Start menu", "desktop shortcut", "sign in", "Run Kyenote now"):
        assert label in iss


def test_forget_key_option_deletes_saved_key_only(monkeypatch) -> None:
    import importlib

    main_mod = importlib.import_module("kyenote.__main__")
    calls = []
    monkeypatch.setattr("kyenote.uninstall.delete_saved_key", lambda: calls.append(1))
    monkeypatch.setattr(main_mod, "_run", lambda: pytest.fail("the app must not start"))
    assert main_mod.main(["--forget-key"]) == 0
    assert calls == [1]
    monkeypatch.setattr(main_mod, "_run", lambda: 5)
    assert main_mod.main(["--forget-key", "extra"]) == 5  # anything else starts the app as before
