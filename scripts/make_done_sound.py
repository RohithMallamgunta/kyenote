"""Builds assets/sounds/done.wav (the quiet 'dictation written' cue) from the user's own file.

usage: python scripts/make_done_sound.py <source.wav> <out.wav>
Peak is set to -20 dBFS, 4 ms fade-in, 50 ms fade-out ending at 0.71 s (audible part), 20 ms of silence after.
"""
import sys
import wave

import numpy as np

PEAK_DB = -20.0
AUDIBLE_S = 0.71
FADE_IN_S = 0.004
FADE_OUT_S = 0.050
TAIL_S = 0.02


def main(src: str, dst: str) -> None:
    with wave.open(src) as w:
        rate, n = w.getframerate(), w.getnframes()
        assert w.getnchannels() == 1 and w.getsampwidth() == 2
        x = np.frombuffer(w.readframes(n), "<i2").astype(np.float64) / 32768
    x = x[: int(AUDIBLE_S * rate)]
    x = x * (10 ** (PEAK_DB / 20) / np.abs(x).max())
    fi, fo = int(FADE_IN_S * rate), int(FADE_OUT_S * rate)
    x[:fi] *= np.linspace(0, 1, fi)
    x[-fo:] *= np.linspace(1, 0, fo)
    x = np.concatenate([x, np.zeros(int(TAIL_S * rate))])
    with wave.open(dst, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.round(x * 32767).astype("<i2").tobytes())


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
