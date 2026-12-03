"""Optional on-device STT and TTS, used only when the internet is down.

Sarvam stays the default whenever the device is online. These models are not
installed with Kyenote; the user can download or skip them in first-run setup
(and, for voices, on the Read Aloud page).
"""

from __future__ import annotations

import logging
import os
import shutil
import tarfile
import tempfile
import urllib.request
import wave
from pathlib import Path

from kyenote.paths import data_dir

log = logging.getLogger("kyenote.offline")

# Public Piper English voices (rhasspy). Indic Piper voices are uncommon and
# often incomplete, so we ship English male/female and say so in the UI.
PIPER_VOICES = {
    "male": {
        "id": "en_US-ryan-medium",
        "url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/medium/en_US-ryan-medium.onnx",
        "config": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/medium/en_US-ryan-medium.onnx.json",
    },
    "female": {
        "id": "en_US-lessac-medium",
        "url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx",
        "config": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json",
    },
}

STT_MODELS = ("tiny", "base", "large-v3-turbo")
# CTranslate2 conversions used by faster-whisper itself (see faster_whisper.utils._MODELS).
STT_REPOS = {
    "tiny": "Systran/faster-whisper-tiny",
    "base": "Systran/faster-whisper-base",
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
}
STT_INFO = {
    "tiny": {"title": "Faster-Whisper Tiny", "mb": 75,
             "note": "About 75 MB. Fastest, least accurate. English."},
    "base": {"title": "Faster-Whisper Base", "mb": 145,
             "note": "About 145 MB. A bit slower, usually clearer. English."},
    "large-v3-turbo": {"title": "Faster-Whisper large-v3-turbo", "mb": 1620,
                       "note": "About 1.6 GB. Most accurate; also understands Hindi, Tamil, Telugu and other "
                               "languages, though less well than Sarvam. Needs a fast PC."},
}
STT_FILES = ["config.json", "model.bin", "tokenizer.json", "vocabulary.*", "preprocessor_config.json"]
# Optional packages, installed into Kyenote's own Python the first time they're needed.
OFFLINE_PACKAGES = {
    "stt": ["faster-whisper>=1.0"],
    "tts": ["piper-tts>=1.2"],
}


FROZEN_PACKAGE_MISSING = (
    "This copy of Kyenote can't add the offline speech package. "
    "Reinstall Kyenote with the latest Kyenote-Setup.exe, or use the source version (setup.bat)."
)


def models_dir() -> Path:
    path = data_dir() / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path


def stt_dir(name: str = "") -> Path:
    path = models_dir() / "stt"
    path.mkdir(parents=True, exist_ok=True)
    return path / name if name else path


def tts_dir(name: str = "") -> Path:
    path = models_dir() / "tts"
    path.mkdir(parents=True, exist_ok=True)
    return path / name if name else path


def stt_model_dir(name: str) -> Path:
    """Plain-file model folder (no Hugging Face cache, no symlinks)."""
    return stt_dir() / name


def _legacy_stt_cache(name: str) -> Path | None:
    repo = STT_REPOS.get(name, "")
    if not repo:
        return None
    path = stt_dir() / ("models--" + repo.replace("/", "--"))
    return path if path.is_dir() else None


def stt_installed(name: str) -> bool:
    if name not in STT_MODELS:
        return False
    marker = stt_dir() / f"{name}.ready"
    if not marker.is_file():
        return False
    return (stt_model_dir(name) / "model.bin").is_file() or _legacy_stt_cache(name) is not None


def installed_stt_models() -> list[str]:
    return [name for name in STT_MODELS if stt_installed(name)]


def _pip_python() -> str:
    """The console python.exe next to Kyenote's pythonw.exe (pip needs a real console exe)."""
    import sys
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        sibling = exe.with_name("python.exe")
        if sibling.is_file():
            return str(sibling)
    return str(exe)


def package_ready(kind: str) -> bool:
    import importlib
    import importlib.util
    importlib.invalidate_caches()
    module = "faster_whisper" if kind == "stt" else "piper"
    return importlib.util.find_spec(module) is not None


def ensure_packages(kind: str, progress=None, runner=None) -> None:
    """Install faster-whisper (stt) or piper-tts (tts) into Kyenote's Python if missing.

    v3 never installed these (they are not in requirements.txt), which is why the
    Tiny/Base downloads failed on Windows right after setup.
    """
    if package_ready(kind):
        return
    import subprocess
    import sys
    if getattr(sys, "frozen", False) is True:
        # Kyenote.exe has no pip: running "Kyenote.exe -m pip" would just start Kyenote again.
        raise RuntimeError(FROZEN_PACKAGE_MISSING)
    if progress:
        progress(0.02)
    cmd = [_pip_python(), "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
           "--progress-bar", "off", *OFFLINE_PACKAGES[kind]]
    log.info("installing offline packages: %s", " ".join(OFFLINE_PACKAGES[kind]))
    run = runner or subprocess.run
    kwargs = {"capture_output": True, "text": True, "timeout": 1800}
    if sys.platform == "win32":
        kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    result = run(cmd, **kwargs)
    if getattr(result, "returncode", 1) != 0:
        tail = ((getattr(result, "stderr", "") or "") + (getattr(result, "stdout", "") or "")).strip().splitlines()[-3:]
        log.error("pip failed: %s", " | ".join(tail))
        raise RuntimeError(
            "Couldn't install the offline speech package. Check your internet connection and try again. "
            + (f"({tail[-1][:160]})" if tail else "")
        )
    if not package_ready(kind):
        raise RuntimeError("The offline speech package installed but can't be loaded. Restart Kyenote and try again.")
    if progress:
        progress(0.1)


def _dir_size(path: Path) -> int:
    total = 0
    for item in path.rglob("*"):
        try:
            if item.is_file():
                total += item.stat().st_size
        except OSError:
            pass
    return total


def tts_installed(kind: str) -> bool:
    info = PIPER_VOICES.get(kind)
    if not info:
        return False
    return (tts_dir(info["id"]) / f"{info['id']}.onnx").is_file()


def any_stt_installed() -> bool:
    return any(stt_installed(n) for n in STT_MODELS)


def any_tts_installed() -> bool:
    return any(tts_installed(k) for k in PIPER_VOICES)


class DownloadCancelled(Exception):
    """The user pressed Cancel. Partial files are removed."""


class DownloadPaused(Exception):
    """The connection dropped. The partial file is kept so Retry resumes from where it stopped."""


# A read that gets no bytes for this long means the connection is gone: pause quickly
# instead of hanging (v4 sat at 43% for about five minutes with the internet off).
STALL_SECONDS = 6.0
# Files in each model repository (checked against Hugging Face, Nov 2026).
STT_FILE_LIST = {
    "tiny": ["config.json", "tokenizer.json", "vocabulary.txt", "model.bin"],
    "base": ["config.json", "tokenizer.json", "vocabulary.txt", "model.bin"],
    "large-v3-turbo": ["config.json", "preprocessor_config.json", "tokenizer.json", "vocabulary.json", "model.bin"],
}
HF_RESOLVE = "https://huggingface.co/{repo}/resolve/main/{file}"


def _is_network_error(exc: BaseException) -> bool:
    import socket
    import urllib.error
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code >= 500 or exc.code in (408, 429)
    return isinstance(exc, (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError))


def _download(url: str, dest: Path, progress=None, *, cancel=None, on_bytes=None,
              stall_seconds: float = STALL_SECONDS, opener=None) -> None:
    """Download a file, resuming a previous .part with an HTTP Range request.

    progress(fraction) is called with 0..1 when the size is known (-1 when not).
    on_bytes(done, total) reports raw byte counts. cancel() returning True stops the
    download and removes the partial file (DownloadCancelled). A dropped or stalled
    connection raises DownloadPaused within about `stall_seconds`, keeping the
    partial file so the next call continues from where it stopped.
    """
    import urllib.error
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    have = tmp.stat().st_size if tmp.is_file() else 0
    headers = {"User-Agent": "Kyenote/1.0"}
    if have:
        headers["Range"] = f"bytes={have}-"
    req = urllib.request.Request(url, headers=headers)
    open_url = opener or urllib.request.urlopen
    if cancel is not None and cancel():
        tmp.unlink(missing_ok=True)
        raise DownloadCancelled()
    try:
        src = open_url(req, timeout=stall_seconds)
    except urllib.error.HTTPError as exc:
        if exc.code == 416 and have:
            # The .part is already complete.
            tmp.replace(dest)
            if progress:
                progress(1.0)
            return
        if _is_network_error(exc):
            raise DownloadPaused(str(exc)) from exc
        raise
    except Exception as exc:
        if _is_network_error(exc):
            raise DownloadPaused(str(exc)) from exc
        raise
    with src:
        status = getattr(src, "status", None) or getattr(src, "code", 200) or 200
        length = int(src.headers.get("Content-Length") or 0)
        if have and status != 206:
            have = 0  # the server ignored Range: start again
        total = (have + length) if length else 0
        read = have
        try:
            with open(tmp, "ab" if have else "wb") as out:
                while True:
                    if cancel is not None and cancel():
                        raise DownloadCancelled()
                    chunk = src.read(64 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    read += len(chunk)
                    if on_bytes:
                        on_bytes(read, total)
                    if progress:
                        progress(min(1.0, read / total) if total else -1.0)
        except DownloadCancelled:
            tmp.unlink(missing_ok=True)
            raise
        except Exception as exc:
            if _is_network_error(exc):
                raise DownloadPaused(str(exc)) from exc
            raise
    if total and read < total:
        raise DownloadPaused("the connection closed early")
    tmp.replace(dest)
    if progress:
        progress(1.0)


def _fetch_stt_files(name: str, target: Path, progress=None, cancel=None, opener=None) -> None:
    """Downloads the model's files one by one (resumable). Progress 0.1 .. 0.9."""
    repo = STT_REPOS[name]
    expected = STT_INFO[name]["mb"] * 1024 * 1024
    files = STT_FILE_LIST[name]
    done_before = 0
    for fname in files:
        dest = target / fname
        if dest.is_file():
            done_before += dest.stat().st_size
            continue

        def on_bytes(done: int, _total: int, base=done_before) -> None:
            if progress:
                progress(0.1 + 0.8 * min(1.0, (base + done) / max(1, expected)))

        _download(HF_RESOLVE.format(repo=repo, file=fname), dest, cancel=cancel, on_bytes=on_bytes, opener=opener)
        done_before += dest.stat().st_size if dest.is_file() else 0


def partial_stt(name: str) -> bool:
    """True when a paused download left files behind (Retry continues it)."""
    folder = stt_model_dir(name)
    return folder.is_dir() and not stt_installed(name) and any(folder.iterdir())


def download_stt(name: str, progress=None, *, snapshot=None, loader=None, cancel=None, opener=None) -> str:
    """Download a faster-whisper model into the Kyenote data folder and check it loads.

    Files go into models/stt/<name>/ as plain files (snapshot_download with
    local_dir), so Windows never needs symlinks or Developer Mode, and paths stay short.
    Raises RuntimeError with a plain message on failure.
    """
    if name not in STT_MODELS:
        raise RuntimeError(f"Unknown local model: {name}")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    ensure_packages("stt", progress)
    target = stt_model_dir(name)
    target.mkdir(parents=True, exist_ok=True)
    if snapshot is None:
        # Own resumable fetcher: pauses within seconds when the internet drops,
        # resumes with a Range request, and can be cancelled.
        try:
            _fetch_stt_files(name, target, progress, cancel, opener)
        except DownloadCancelled:
            shutil.rmtree(target, ignore_errors=True)
            raise
        except DownloadPaused:
            raise
        except Exception as exc:
            log.exception("model download failed")
            raise RuntimeError(f"Couldn't download {STT_INFO[name]['title']}. Check your internet connection "
                               f"and free disk space, then try again. ({type(exc).__name__})") from exc
        snapshot = _already_fetched
    expected = STT_INFO[name]["mb"] * 1024 * 1024
    stop = {"done": False}

    def watch() -> None:
        import time
        while not stop["done"]:
            if progress:
                progress(0.1 + 0.8 * min(1.0, _dir_size(target) / max(1, expected)))
            time.sleep(0.7)

    import threading
    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    try:
        snapshot(repo_id=STT_REPOS[name], local_dir=str(target), allow_patterns=STT_FILES)
    except Exception as exc:
        log.exception("model download failed")
        raise RuntimeError(f"Couldn't download {STT_INFO[name]['title']}. Check your internet connection "
                           f"and free disk space, then try again. ({type(exc).__name__})") from exc
    finally:
        stop["done"] = True
        # Let the watcher finish its last tick so a stale 10-90% never lands after "ready".
        watcher.join(timeout=2.0)
    if not (target / "model.bin").is_file():
        raise RuntimeError(f"{STT_INFO[name]['title']} downloaded incompletely. Try again.")
    if progress:
        progress(0.92)
    try:
        (loader or _load_whisper)(str(target))
    except Exception as exc:
        log.exception("model load failed")
        raise RuntimeError(f"{STT_INFO[name]['title']} downloaded but couldn't start ({exc}).") from exc
    (stt_dir() / f"{name}.ready").write_text("ok", encoding="utf-8")
    shutil.rmtree(target / ".cache", ignore_errors=True)
    if progress:
        progress(1.0)
    return f"{STT_INFO[name]['title']} is ready."


def _already_fetched(**_kwargs) -> None:
    return None


def _load_whisper(path_or_name: str, **kwargs):
    from faster_whisper import WhisperModel  # type: ignore
    return WhisperModel(path_or_name, device="cpu", compute_type="int8", **kwargs)


def delete_stt(name: str = "") -> None:
    root = stt_dir()
    names = [name] if name else list(STT_MODELS)
    for item in names:
        _WHISPER_CACHE.pop(item, None)
        (root / f"{item}.ready").unlink(missing_ok=True)
        shutil.rmtree(root / item, ignore_errors=True)
        legacy = _legacy_stt_cache(item)
        if legacy is not None:
            shutil.rmtree(legacy, ignore_errors=True)
    if not any(stt_installed(n) for n in STT_MODELS):
        # Nothing left: drop any shared Hugging Face blobs/locks too.
        shutil.rmtree(root, ignore_errors=True)


def _wav_to_float32(path: str | Path, target_rate: int = 16000):
    """Load a WAV with the stdlib so we don't depend on PyAV/ffmpeg."""
    import numpy as np
    with wave.open(str(path), "rb") as fh:
        rate = fh.getframerate()
        channels = fh.getnchannels()
        width = fh.getsampwidth()
        frames = fh.readframes(fh.getnframes())
    if width == 2:
        audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    elif width == 4:
        audio = np.frombuffer(frames, dtype=np.int32).astype(np.float32) / 2147483648.0
    else:
        raise RuntimeError("Unsupported WAV sample width.")
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    if rate != target_rate and audio.size > 1:
        duration = audio.size / float(rate)
        new_len = max(1, int(duration * target_rate))
        audio = np.interp(
            np.linspace(0, audio.size - 1, new_len),
            np.arange(audio.size),
            audio,
        ).astype(np.float32)
    return audio


_WHISPER_CACHE: dict[str, object] = {}


def whisper_language(model: str, language: str = "") -> str | None:
    """Tiny/Base are used for English; large-v3-turbo follows the dictation language (None = detect)."""
    if model != "large-v3-turbo":
        return "en"
    code = (language or "").split("-")[0].lower()
    if not code or code == "auto":
        return None
    return code


def transcribe_local(wav_path: str | Path, model: str = "tiny", language: str = "") -> str:
    if not stt_installed(model):
        raise RuntimeError("No local speech model is installed.")
    if not package_ready("stt"):
        raise RuntimeError("The offline speech package is missing. Download the model again in Settings.")
    whisper = _WHISPER_CACHE.get(model)
    if whisper is None:
        local = stt_model_dir(model)
        if (local / "model.bin").is_file():
            whisper = _load_whisper(str(local))
        else:  # v3 installs kept the Hugging Face cache layout
            whisper = _load_whisper(model, download_root=str(stt_dir()))
        _WHISPER_CACHE.clear()
        _WHISPER_CACHE[model] = whisper
    audio = _wav_to_float32(wav_path)
    segments, _info = whisper.transcribe(audio, language=whisper_language(model, language))
    return " ".join(seg.text.strip() for seg in segments).strip()


def transcribe_pcm(pcm: bytes, rate: int, model: str = "tiny", language: str = "") -> str:
    fd, path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        with wave.open(path, "wb") as fh:
            fh.setnchannels(1)
            fh.setsampwidth(2)
            fh.setframerate(rate)
            fh.writeframes(pcm)
        return transcribe_local(path, model, language)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def download_tts(kind: str, progress=None, cancel=None) -> str:
    info = PIPER_VOICES.get(kind)
    if not info:
        raise RuntimeError("Choose a male or female offline voice.")
    ensure_packages("tts", None)
    folder = tts_dir(info["id"])
    onnx = folder / f"{info['id']}.onnx"
    cfg = folder / f"{info['id']}.onnx.json"
    def _report(fraction: float, start: float, span: float) -> None:
        if progress:
            if fraction < 0:
                progress(start)
            else:
                progress(start + max(0.0, min(1.0, fraction)) * span)

    if not onnx.is_file():
        _download(info["url"], onnx, progress=lambda f: _report(f, 0.0, 0.9), cancel=cancel)
    elif progress:
        progress(0.9)
    if not cfg.is_file():
        _download(info["config"], cfg, progress=lambda f: _report(f, 0.9, 0.1), cancel=cancel)
    if progress:
        progress(1.0)
    return f"The {kind} Piper voice is ready. Offline voices can read English only."


def delete_tts(kind: str = "") -> None:
    _PIPER_CACHE.clear()
    if kind:
        info = PIPER_VOICES.get(kind)
        if info:
            shutil.rmtree(tts_dir(info["id"]), ignore_errors=True)
        return
    if tts_dir().exists():
        shutil.rmtree(tts_dir(), ignore_errors=True)


_PIPER_CACHE: dict = {}


def synthesize_local(text: str, kind: str = "female", pace: float = 1.0) -> tuple[bytes, int]:
    """Piper (English only). `pace` > 1 speaks faster."""
    info = PIPER_VOICES.get(kind) or PIPER_VOICES["female"]
    onnx = tts_dir(info["id"]) / f"{info['id']}.onnx"
    if not onnx.is_file():
        raise RuntimeError(f"The {kind} Piper voice isn't downloaded yet. Get it in Settings, Offline models.")
    try:
        from piper import PiperVoice  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "The offline voice engine (piper-tts) is not installed yet. Download the voice again in Settings."
        ) from exc
    voice = _PIPER_CACHE.get(str(onnx))
    if voice is None:
        voice = PiperVoice.load(str(onnx))
        _PIPER_CACHE.clear()
        _PIPER_CACHE[str(onnx)] = voice
    syn = None
    if pace and abs(pace - 1.0) > 0.01:
        try:
            from piper import SynthesisConfig  # type: ignore

            syn = SynthesisConfig(length_scale=1.0 / max(0.5, min(2.0, pace)))
        except Exception:
            syn = None
    chunks = voice.synthesize(text, syn_config=syn) if syn is not None else voice.synthesize(text)
    pcm_parts: list[bytes] = []
    rate = 22050
    for chunk in chunks:
        if hasattr(chunk, "audio_int16_bytes"):
            rate = getattr(chunk, "sample_rate", rate) or rate
            pcm_parts.append(chunk.audio_int16_bytes)
        else:
            raise RuntimeError("Unexpected Piper audio format.")
    if not pcm_parts:
        raise RuntimeError("Piper produced no audio.")
    return b"".join(pcm_parts), int(rate)


# Keep the unused tarfile import from triggering linters if we later add packed models.
_ = tarfile
