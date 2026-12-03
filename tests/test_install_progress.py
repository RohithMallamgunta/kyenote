"""setup.bat's CMD progress bar (scripts/install_progress.py)."""

import importlib.util
import io
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("install_progress", ROOT / "scripts" / "install_progress.py")
ip = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ip)


def test_reads_requirements_and_names():
    reqs = ip.read_requirements(str(ROOT / "requirements.txt"))
    assert "PySide6-Essentials>=6.6" in reqs
    assert any(r.startswith("uiautomation") and "sys_platform" in r for r in reqs)
    assert ip.package_name('winrt-runtime>=2.0; sys_platform == "win32"') == "winrt-runtime"


def test_bar_fills_and_reports_failure(tmp_path):
    req = tmp_path / "r.txt"
    req.write_text("# comment\nalpha>=1\nbeta\n\ngamma; sys_platform == 'win32'\n")
    calls = []

    def ok(cmd, **kw):
        calls.append(cmd[4])
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    out = io.StringIO()
    assert ip.main([str(req)], runner=ok, out=out) == 0
    assert calls == ["alpha>=1", "beta", "gamma; sys_platform == 'win32'"]
    text = out.getvalue()
    assert "[" + "#" * ip.WIDTH + "] 100%" in text and "  0%" in text

    def bad(cmd, **kw):
        return SimpleNamespace(returncode=1, stdout="", stderr="ERROR: no matching distribution")

    out = io.StringIO()
    assert ip.main([str(req)], runner=bad, out=out) == 1
    assert "Could not install alpha" in out.getvalue() and "no matching distribution" in out.getvalue()


def test_setup_bat_uses_progress_and_keeps_crlf():
    raw = (ROOT / "setup.bat").read_bytes()
    assert raw.count(b"\r\n") == raw.count(b"\n")
    text = raw.decode()
    assert "scripts\\install_progress.py requirements.txt" in text
    # Fallback still there, and the private NuGet Python 3.12.8 approach is unchanged.
    assert "pip install -r requirements.txt" in text
    assert "nuget.org/api/v2/package/python/3.12.8" in text
