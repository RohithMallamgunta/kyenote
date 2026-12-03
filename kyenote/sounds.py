"""The quiet 'done' cue played once a dictation has been written into a field.

Windows only (stdlib winsound, asynchronous, no extra library). Everywhere else, and on any
problem, it does nothing: it must never get in the way of the paste path.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from kyenote.resources import resource_path

log = logging.getLogger("kyenote.sounds")

DONE_SOUND = "sounds/done.wav"


def done_sound_path() -> Path:
    return resource_path(*DONE_SOUND.split("/"))


def _winsound():
    """The winsound module on Windows, else None (a seam for tests)."""
    if sys.platform != "win32":
        return None
    import winsound
    return winsound


def play_done_sound() -> bool:
    """Starts the done cue without waiting for it. True if it was started; never raises."""
    try:
        ws = _winsound()
        if ws is None:
            return False
        path = done_sound_path()
        if not path.is_file():
            log.warning("done sound missing: %s", path)
            return False
        ws.PlaySound(str(path), ws.SND_FILENAME | ws.SND_ASYNC | ws.SND_NODEFAULT)
        return True
    except Exception:
        log.exception("could not play the done sound")
        return False
