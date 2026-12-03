"""Local silence skip and trim, so all-silent takes are never sent to Sarvam.

Sarvam bills audio even when nobody spoke. We measure level on this PC, drop
all-silent holds, and trim long leading and trailing silence from real speech.
"""

from __future__ import annotations

import io
import wave
from dataclasses import dataclass

import numpy as np

RATE = 16000
SAMPLE_WIDTH = 2
FRAME_MS = 20
# Peak / RMS gates, tuned on 16-bit PCM. Speech at a normal mic level is far above this.
PEAK_THRESHOLD = 0.02
RMS_THRESHOLD = 0.008
PAD_MS = 120
# A take shorter than this after trimming is treated as empty.
MIN_SPEECH_MS = 200


@dataclass
class SilenceResult:
    pcm: bytes
    silent: bool
    trimmed_ms: int = 0
    duration_ms: int = 0
    speech_ms: int = 0


def _array(pcm: bytes) -> np.ndarray:
    if not pcm:
        return np.zeros(0, dtype=np.float32)
    # Odd trailing byte is dropped so the view stays aligned.
    if len(pcm) % 2:
        pcm = pcm[:-1]
    return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0


def _pcm(arr: np.ndarray) -> bytes:
    clipped = np.clip(arr, -1.0, 1.0)
    return (clipped * 32767.0).astype("<i2").tobytes()


def frame_energies(pcm: bytes, rate: int = RATE, frame_ms: int = FRAME_MS) -> np.ndarray:
    arr = _array(pcm)
    frame = max(1, int(rate * frame_ms / 1000))
    if arr.size < frame:
        return np.array([float(np.sqrt(np.mean(arr * arr)))] if arr.size else np.array([0.0], dtype=np.float32),
                        dtype=np.float32)
    n = (arr.size // frame) * frame
    frames = arr[:n].reshape(-1, frame)
    return np.sqrt(np.mean(frames * frames, axis=1))


def is_silent(pcm: bytes, rate: int = RATE, peak: float = PEAK_THRESHOLD,
              rms: float = RMS_THRESHOLD, min_seconds: float = MIN_SPEECH_MS / 1000) -> bool:
    arr = _array(pcm)
    if arr.size < int(rate * min_seconds):
        return True
    if float(np.max(np.abs(arr))) < peak and float(np.sqrt(np.mean(arr * arr))) < rms:
        return True
    # Also silent if no frame crosses the RMS gate (a single click shouldn't pass).
    energies = frame_energies(pcm, rate)
    speech_frames = int(np.sum(energies >= rms))
    return speech_frames * FRAME_MS < MIN_SPEECH_MS


def trim_silence(pcm: bytes, rate: int = RATE, rms: float = RMS_THRESHOLD,
                 pad_ms: int = PAD_MS) -> SilenceResult:
    """Drop long leading and trailing silence; keep a short pad around speech."""
    arr = _array(pcm)
    duration_ms = int(1000 * arr.size / max(1, rate))
    if arr.size == 0:
        return SilenceResult(b"", True, 0, 0, 0)
    frame = max(1, int(rate * FRAME_MS / 1000))
    energies = frame_energies(pcm, rate)
    speech = np.where(energies >= rms)[0]
    if speech.size == 0:
        return SilenceResult(b"", True, duration_ms, duration_ms, 0)
    voiced_ms = int(speech.size * FRAME_MS)
    pad = max(0, int((pad_ms / FRAME_MS)))
    start_f = max(0, int(speech[0]) - pad)
    end_f = min(len(energies), int(speech[-1]) + 1 + pad)
    start = start_f * frame
    end = min(arr.size, end_f * frame)
    trimmed = arr[start:end]
    kept_ms = int(1000 * trimmed.size / max(1, rate))
    trimmed_ms = duration_ms - kept_ms
    if voiced_ms < MIN_SPEECH_MS:
        return SilenceResult(_pcm(trimmed), True, trimmed_ms, duration_ms, voiced_ms)
    return SilenceResult(_pcm(trimmed), False, trimmed_ms, duration_ms, kept_ms)


def analyse(pcm: bytes, rate: int = RATE, enabled: bool = True) -> SilenceResult:
    """If `enabled`, trim and flag all-silent takes. Otherwise return the original audio."""
    if not enabled:
        arr = _array(pcm)
        ms = int(1000 * arr.size / max(1, rate))
        return SilenceResult(pcm, False, 0, ms, ms)
    return trim_silence(pcm, rate)


def write_wav(path, pcm: bytes, rate: int = RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(SAMPLE_WIDTH)
        w.setframerate(rate)
        w.writeframes(pcm)


def read_wav(path) -> tuple[bytes, int]:
    with wave.open(str(path), "rb") as w:
        return w.readframes(w.getnframes()), w.getframerate()


def sine_pcm(seconds: float, freq: float = 440.0, amplitude: float = 0.25, rate: int = RATE) -> bytes:
    n = int(seconds * rate)
    t = np.arange(n, dtype=np.float32) / rate
    return _pcm(amplitude * np.sin(2 * np.pi * freq * t))


def silence_pcm(seconds: float, rate: int = RATE) -> bytes:
    return b"\x00\x00" * int(seconds * rate)


def pcm_to_wav_bytes(pcm: bytes, rate: int = RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(SAMPLE_WIDTH)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()
