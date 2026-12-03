"""Online / offline detection. Sarvam stays the default when the network is up."""

from __future__ import annotations

import socket
import time

# Hosts we try (TCP 443). Any success means we treat the PC as online.
_TARGETS = (
    ("api.sarvam.ai", 443),
    ("1.1.1.1", 443),
    ("8.8.8.8", 443),
)
_CACHE_TTL = 4.0
_cached: tuple[float, bool] | None = None


def is_online(timeout: float = 1.2, force: bool = False) -> bool:
    global _cached
    now = time.monotonic()
    if not force and _cached and now - _cached[0] < _CACHE_TTL:
        return _cached[1]
    online = False
    for host, port in _TARGETS:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                online = True
                break
        except OSError:
            continue
    _cached = (now, online)
    return online


def reset() -> None:
    global _cached
    _cached = None
