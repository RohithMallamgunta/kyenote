"""Microphone capture (16 kHz mono int16) and Bulbul playback, via sounddevice.

The microphone is opened when a hold starts and closed when it ends, so it is
only live while a Kyenote key is held.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

import numpy as np

log = logging.getLogger("kyenote.audio")

RATE = 16000
BLOCK = 1600  # 100 ms


def list_input_devices() -> list[str]:
    try:
        import sounddevice as sd

        names = []
        for info in sd.query_devices():
            if info.get("max_input_channels", 0) > 0 and info.get("name") and info["name"] not in names:
                names.append(info["name"])
        return names
    except Exception:
        return []


def _device_index(name: str):
    if not name:
        return None
    try:
        import sounddevice as sd

        for index, info in enumerate(sd.query_devices()):
            if info.get("name") == name and info.get("max_input_channels", 0) > 0:
                return index
    except Exception:
        pass
    return None


def float_to_pcm16(samples: np.ndarray) -> bytes:
    clipped = np.clip(samples, -1.0, 1.0)
    return (clipped * 32767.0).astype("<i2").tobytes()


def pcm_level(pcm: bytes) -> float:
    if not pcm:
        return 0.0
    arr = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    return float(min(1.0, np.sqrt(np.mean(arr * arr)) * 6.0))


def is_silent(pcm: bytes, threshold: float = 0.012, min_seconds: float = 0.25) -> bool:
    if len(pcm) < int(RATE * 2 * min_seconds):
        return True
    arr = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    return float(np.max(np.abs(arr))) < threshold


def refresh_devices() -> bool:
    """Re-initialises PortAudio so it sees the current devices. True if it ran."""
    try:
        import sounddevice as sd

        sd._terminate()
        sd._initialize()
        return True
    except Exception as exc:
        log.info("audio device refresh failed: %s", type(exc).__name__)
        return False


class Recorder:
    """One hold. Keeps every sample (for the clip/job fallback) and forwards 100 ms blocks to `sink`."""

    def __init__(self, device: str = "", max_seconds: float = 3600.0) -> None:
        self.device = device
        self.max_bytes = int(max_seconds * RATE * 2)
        self._chunks: list[bytes] = []
        self._size = 0
        self._sink: Callable[[bytes], None] | None = None
        self._stream = None
        self._lock = threading.Lock()
        self._level = 0.0
        self._level_at = 0.0  # monotonic time of the last audio block
        self.error = ""
        self.started_at = 0.0

    # A level older than this is stale (the stream stopped delivering blocks, e.g. a
    # Bluetooth headset switched profile): report silence instead of a frozen value.
    LEVEL_STALE_SECONDS = 0.4

    @property
    def level(self) -> float:
        if self._stream is None or time.monotonic() - self._level_at > self.LEVEL_STALE_SECONDS:
            return 0.0
        return self._level

    @level.setter
    def level(self, value: float) -> None:
        self._level = float(value or 0.0)
        self._level_at = time.monotonic()

    def start(self) -> bool:
        if self._open():
            return True
        # After sleep, a lock or a headset change, PortAudio's device list can be stale
        # (the old device handle is gone). Re-scan the devices once and try again.
        if refresh_devices():
            log.info("microphone: device list refreshed, retrying")
            self.error = ""
            if self._open():
                return True
        return False

    def _open(self) -> bool:
        try:
            import sounddevice as sd

            def callback(indata, frames, time_info, status):
                pcm = float_to_pcm16(indata[:, 0].copy())
                self._push(pcm)

            self._stream = sd.InputStream(
                samplerate=RATE, channels=1, dtype="float32", blocksize=BLOCK,
                device=_device_index(self.device), callback=callback,
            )
            self._stream.start()
            self.started_at = time.perf_counter()
            return True
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
            log.warning("microphone failed to open: %s", self.error)
            self._stream = None
            return False

    def _push(self, pcm: bytes) -> None:
        self.level = pcm_level(pcm)
        with self._lock:
            if self._size >= self.max_bytes:
                return
            self._chunks.append(pcm)
            self._size += len(pcm)
            sink = self._sink
        if sink is not None:
            try:
                sink(pcm)
            except Exception:
                log.exception("audio sink failed")

    def attach(self, sink: Callable[[bytes], None] | None) -> None:
        """Send everything recorded so far to `sink`, then each new block."""
        with self._lock:
            backlog = b"".join(self._chunks)
            self._sink = sink
        if sink is not None and backlog:
            sink(backlog)

    def stop(self) -> bytes:
        stream = self._stream
        self._stream = None
        self._level = 0.0
        self._level_at = 0.0
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        with self._lock:
            self._sink = None
            return b"".join(self._chunks)

    def current_pcm(self) -> bytes:
        with self._lock:
            return b"".join(self._chunks)

    @property
    def seconds(self) -> float:
        return self._size / (RATE * 2)


class LevelMeter:
    """Short-lived microphone level check for onboarding/settings."""

    def __init__(self) -> None:
        self._recorder: Recorder | None = None

    def start(self, device: str = "") -> str:
        self.stop()
        self._recorder = Recorder(device, max_seconds=5)
        self._recorder.max_bytes = 0  # keep nothing, only the level
        ok = self._recorder.start()
        return "" if ok else (self._recorder.error or "Microphone not available")

    def level(self) -> float:
        return self._recorder.level if self._recorder else 0.0

    def stop(self) -> None:
        if self._recorder is not None:
            self._recorder.stop()
            self._recorder = None


class Player:
    """Plays queued 16-bit PCM chunks in order, with pause/resume/stop and seeking.

    Every chunk stays on a timeline for the whole session, so the playback bar
    can jump back or forward (`seek`) across chunk boundaries. Chunks keep
    arriving while earlier ones play (read aloud streams them in).
    `on_chunk_start(tag)` / `on_chunk_end(tag)` are called from the audio thread;
    `on_chunk_end` fires once per chunk, also for chunks skipped by a forward jump,
    so the synthesiser keeps fetching ahead.
    """

    def __init__(self, open_stream: Callable | None = None) -> None:
        self._timeline: list[tuple[object, np.ndarray, int]] = []
        self._lock = threading.Condition()
        self._paused = False
        self._stopped = True
        self._ended = False
        self._thread: threading.Thread | None = None
        self._ci = 0
        self._offset = 0
        self._seek: float | None = None
        self._done_once: set[int] = set()
        self.position = 0.0  # 0..1 inside the current chunk
        self.on_chunk_start: Callable[[object], None] | None = None
        self.on_chunk_end: Callable[[object], None] | None = None
        self.on_idle: Callable[[], None] | None = None
        self.error = ""
        self._gen = 0
        self._open_stream = open_stream

    def start(self) -> None:
        """Starts a fresh playback session (any previous one is abandoned)."""
        with self._lock:
            self._gen += 1
            gen = self._gen
            self._stopped = False
            self._paused = False
            self._ended = False
            self._timeline = []
            self._ci = 0
            self._offset = 0
            self._seek = None
            self._done_once = set()
            self.position = 0.0
            self._lock.notify_all()
        self._thread = threading.Thread(target=self._run, args=(gen,), name="player", daemon=True)
        self._thread.start()

    def enqueue(self, tag, pcm: bytes, rate: int) -> None:
        arr = np.frombuffer(pcm, dtype="<i2").copy()
        with self._lock:
            if self._stopped:
                return
            self._timeline.append((tag, arr, rate))
            self._lock.notify_all()

    def pause(self) -> None:
        with self._lock:
            self._paused = True
            self._lock.notify_all()

    def resume(self) -> None:
        with self._lock:
            self._paused = False
            self._lock.notify_all()

    @property
    def paused(self) -> bool:
        return self._paused

    @property
    def active(self) -> bool:
        return not self._stopped

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            self._lock.notify_all()

    def finish_when_empty(self) -> None:
        with self._lock:
            self._ended = True
            self._lock.notify_all()

    def seek(self, seconds: float) -> None:
        """Jump by `seconds` (negative = back). Clamped to the audio received so far."""
        with self._lock:
            if self._stopped:
                return
            self._seek = (self._seek or 0.0) + float(seconds)
            self._lock.notify_all()

    # ------------------------------------------------------------ position
    def _elapsed_locked(self) -> float:
        total = 0.0
        for i, (_tag, arr, rate) in enumerate(self._timeline):
            if i >= self._ci:
                break
            total += len(arr) / max(1, rate)
        if self._ci < len(self._timeline):
            total += self._offset / max(1, self._timeline[self._ci][2])
        return total

    def elapsed(self) -> float:
        with self._lock:
            return self._elapsed_locked()

    def buffered(self) -> float:
        with self._lock:
            return sum(len(arr) / max(1, rate) for _t, arr, rate in self._timeline)

    @property
    def complete(self) -> bool:
        """True once every chunk has arrived (the total length is known)."""
        return self._ended

    def current(self) -> tuple[object, float]:
        """(tag of the chunk playing now, 0..1 inside it)."""
        with self._lock:
            if 0 <= self._ci < len(self._timeline):
                tag, arr, _rate = self._timeline[self._ci]
                return tag, self._offset / max(1, len(arr))
            if self._timeline:
                return self._timeline[-1][0], 1.0
            return None, 0.0

    def _apply_seek_locked(self) -> list:
        """Moves _ci/_offset; returns tags of chunks skipped forward (to report as ended)."""
        delta = self._seek or 0.0
        self._seek = None
        target = max(0.0, self._elapsed_locked() + delta)
        skipped = []
        pos = 0.0
        for i, (tag, arr, rate) in enumerate(self._timeline):
            length = len(arr) / max(1, rate)
            if target < pos + length or i == len(self._timeline) - 1:
                offset = int(min(length, max(0.0, target - pos)) * rate)
                for j in range(self._ci, i):
                    if j not in self._done_once:
                        self._done_once.add(j)
                        skipped.append(self._timeline[j][0])
                self._ci = i
                self._offset = min(offset, len(arr))
                return skipped
            pos += length
        return skipped

    # ------------------------------------------------------------ audio thread
    def _make_stream(self, rate: int):
        if self._open_stream is not None:
            return self._open_stream(rate)
        import sounddevice as sd

        stream = sd.OutputStream(samplerate=rate, channels=1, dtype="int16", blocksize=1024)
        stream.start()
        return stream

    def _run(self, gen: int = 0) -> None:
        if self._open_stream is None:
            try:
                import sounddevice  # noqa: F401
            except Exception as exc:
                self.error = f"Audio output unavailable: {exc}"
                log.warning(self.error)
                return
        stream = None
        stream_rate = 0
        started_ci = -1
        try:
            while True:
                skipped = []
                idle = False
                with self._lock:
                    while (self._ci >= len(self._timeline) and not self._ended and not self._stopped
                           and gen == self._gen and self._seek is None):
                        self._lock.wait(0.5)
                    if gen != self._gen or self._stopped:
                        break
                    if self._seek is not None:
                        skipped = self._apply_seek_locked()
                    if self._ci >= len(self._timeline):
                        if self._ended:
                            idle = True
                        else:
                            continue
                    else:
                        tag, arr, rate = self._timeline[self._ci]
                        ci = self._ci
                for t in skipped:
                    if self.on_chunk_end:
                        self.on_chunk_end(t)
                if idle:
                    if self.on_idle:
                        self.on_idle()
                    break
                if stream is None or rate != stream_rate:
                    if stream is not None:
                        stream.stop()
                        stream.close()
                    stream = self._make_stream(rate)
                    stream_rate = rate
                if ci != started_ci:
                    started_ci = ci
                    if self.on_chunk_start:
                        self.on_chunk_start(tag)
                step = max(256, rate // 20)
                total = max(1, len(arr))
                interrupted = False
                while True:
                    with self._lock:
                        while self._paused and not self._stopped and gen == self._gen and self._seek is None:
                            self._lock.wait(0.1)
                        if self._stopped or gen != self._gen or self._seek is not None:
                            interrupted = True
                            break
                        offset = self._offset
                        if offset >= len(arr):
                            break
                        block = arr[offset: offset + step]
                        self._offset = offset + len(block)
                    stream.write(block.reshape(-1, 1))
                    self.position = (offset + len(block)) / total
                if self._stopped or gen != self._gen:
                    break
                if interrupted:
                    continue
                with self._lock:
                    if self._seek is not None or self._ci != ci:
                        continue
                    first = ci not in self._done_once
                    self._done_once.add(ci)
                    self._ci = ci + 1
                    self._offset = 0
                if first and self.on_chunk_end:
                    self.on_chunk_end(tag)
        except Exception as exc:
            self.error = str(exc)
            log.warning("playback failed: %s", exc)
        finally:
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    pass
