"""v4 offline models: why Tiny/Base failed on Windows, and the fixed download path."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from kyenote import offline


def test_requirements_never_installed_faster_whisper():
    # Root cause of the Windows failure: setup.bat installs requirements.txt only,
    # which has no faster-whisper, so download_stt raised "not installed".
    req = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text()
    assert "faster-whisper" not in req
    assert offline.OFFLINE_PACKAGES["stt"] == ["faster-whisper>=1.0"]


def test_three_dictation_models_including_turbo():
    assert offline.STT_MODELS == ("tiny", "base", "large-v3-turbo")
    assert offline.STT_REPOS["large-v3-turbo"] == "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
    assert "Hindi" in offline.STT_INFO["large-v3-turbo"]["note"]


def test_ensure_packages_runs_pip_when_missing(monkeypatch):
    calls = []
    state = {"ready": False}
    monkeypatch.setattr(offline, "package_ready", lambda kind: state["ready"])

    def runner(cmd, **kwargs):
        calls.append(cmd)
        state["ready"] = True
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    offline.ensure_packages("stt", runner=runner)
    assert calls and calls[0][1:4] == ["-m", "pip", "install"] and "faster-whisper>=1.0" in calls[0]


def test_ensure_packages_reports_pip_failure(monkeypatch):
    monkeypatch.setattr(offline, "package_ready", lambda kind: False)

    def runner(cmd, **kwargs):
        return SimpleNamespace(returncode=1, stdout="", stderr="ERROR: No matching distribution found")

    with pytest.raises(RuntimeError) as err:
        offline.ensure_packages("stt", runner=runner)
    assert "internet" in str(err.value)


def test_download_uses_plain_local_dir_and_marks_ready(monkeypatch, tmp_path):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(offline, "ensure_packages", lambda kind, progress=None: None)
    seen = {}

    def snapshot(repo_id, local_dir, allow_patterns):
        seen.update(repo=repo_id, local_dir=local_dir, patterns=allow_patterns)
        Path(local_dir, "model.bin").write_bytes(b"x" * 10)
        Path(local_dir, "config.json").write_text("{}")
        return local_dir

    loaded = []
    fractions = []
    msg = offline.download_stt("base", progress=fractions.append, snapshot=snapshot, loader=loaded.append)
    assert seen["repo"] == "Systran/faster-whisper-base"
    assert Path(seen["local_dir"]) == tmp_path / "models" / "stt" / "base"
    assert "model.bin" in seen["patterns"]
    assert loaded == [seen["local_dir"]]
    assert offline.stt_installed("base") and "ready" in msg
    assert fractions[-1] == 1.0
    offline.delete_stt("base")
    assert not offline.stt_installed("base")
    assert not (tmp_path / "models" / "stt" / "base").exists()


def test_download_failure_is_plain_and_not_marked(monkeypatch, tmp_path):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(offline, "ensure_packages", lambda kind, progress=None: None)

    def snapshot(**kw):
        raise OSError("connection reset")

    with pytest.raises(RuntimeError) as err:
        offline.download_stt("tiny", snapshot=snapshot, loader=lambda p: None)
    assert "Couldn't download Faster-Whisper Tiny" in str(err.value)
    assert not offline.stt_installed("tiny")


def test_legacy_v3_cache_still_counts_as_installed(monkeypatch, tmp_path):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    stt = tmp_path / "models" / "stt"
    (stt / "models--Systran--faster-whisper-tiny").mkdir(parents=True)
    (stt / "tiny.ready").write_text("ok")
    assert offline.stt_installed("tiny")
    assert offline.installed_stt_models() == ["tiny"]


def test_whisper_language_rules():
    assert offline.whisper_language("tiny", "hi-IN") == "en"
    assert offline.whisper_language("large-v3-turbo", "hi-IN") == "hi"
    assert offline.whisper_language("large-v3-turbo", "auto") is None
