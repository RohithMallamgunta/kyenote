"""Global shortcuts through a WH_KEYBOARD_LL hook.

Defaults (rebindable in Settings):
  Ctrl+Win         hold to dictate
  Alt+Win          hold to voice-edit
  Ctrl+Alt+Win     hold for Smart Write (when turned on)
  Shift+Alt+Win    Read Aloud chooser (1-4: read / summarize, selection / screen area)

Rules:
  * A chord matches only when exactly its keys are down, so the Office key
    (Ctrl+Shift+Alt+Win) and AltGr never match.
  * A hold chord whose keys are a subset of another chord (Ctrl+Win inside
    Ctrl+Alt+Win, Alt+Win inside Shift+Alt+Win) waits ~120 ms before it starts, and a
    longer chord during a hold cancels the hold quietly, so the superset never also
    triggers the subset action.
  * The Copilot key sends LWin+LShift+F23. A hold chord that contains Shift+Win waits
    ~120 ms before starting and is cancelled if F23 arrives.
  * Win and Alt key-downs are never swallowed. When a Kyenote chord fired during a
    Win (or Alt) press, the key-UP is held back and re-sent as one injected sequence:
    mask key (unassigned VK 0xE8) down/up, then the Win/Alt up. This is the
    AutoHotkey / PowerToys "menu mask" technique, so Start and the menu bar don't
    open on release. A mask key is also tapped when the chord fires. Tab (or any
    non-modifier key in a chord) is swallowed.
  * A longer chord during a hold cancels the hold (no paste); Esc cancels too.

ChordEngine is pure and unit-tested. HotkeyService runs the Windows hook.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

log = logging.getLogger("kyenote.hotkey")

MODIFIERS = frozenset({"ctrl", "shift", "alt", "win"})
HOLD_ACTIONS = ("dictate", "edit", "smart")
TAP_ACTIONS = ("chooser", "pause")
COPILOT_KEY = "f23"
GUARD_SECONDS = 0.12
SPACE_DOUBLE_TAP = 0.4
DUMMY_VK = 0xE8
MODAL_KEYS = {"1", "2", "3", "4", "esc", "up", "down", "enter", "space"}
# Hook watchdog (the hook thread wakes every WATCH_EVERY_S).
WATCH_EVERY_S = 10.0
WATCH_GAP_S = 30.0  # a tick this late means the PC slept or the process was frozen
REFRESH_EVERY_S = 300.0  # safety net: re-install every 5 minutes while no key is held
WM_TIMER = 0x0113
WM_KYENOTE_REFRESH = 0x0400 + 0x4B  # WM_USER + 'K'


@dataclass
class Effect:
    actions: list[str] = field(default_factory=list)
    swallow: bool = False
    dummy: bool = False
    # A Win/Alt key-up that must be masked: swallow it and inject mask + key-up.
    mask_release: str = ""


def needs_guard(keys: frozenset) -> bool:
    return {"shift", "win"} <= set(keys)


class ChordEngine:
    def __init__(self, bindings: dict[str, list[str]], guard: float = GUARD_SECONDS) -> None:
        self.guard = guard
        self.set_bindings(bindings)
        self.down: set[str] = set()
        self.active: str | None = None
        self.pending: tuple[str, float] | None = None
        self.latched: str | None = None
        self.swallowed: set[str] = set()
        self.paused = False
        self._space_taps: list[float] = []
        # Win/Alt keys that were part of a fired chord in this press.
        self.masked: set[str] = set()

    def set_bindings(self, bindings: dict[str, list[str]]) -> None:
        self.bindings = {a: frozenset(k.lower() for k in keys) for a, keys in bindings.items() if keys}

    def _guarded(self, action: str) -> bool:
        """Wait a moment before starting this hold: the Copilot key (Shift+Win), or a longer
        chord that contains these keys (Ctrl+Win inside Ctrl+Alt+Win) may still be coming."""
        keys = self.bindings.get(action, frozenset())
        if needs_guard(keys):
            return True
        return any(other != action and keys < other_keys for other, other_keys in self.bindings.items())

    def reset(self) -> None:
        self.down.clear()
        self.active = None
        self.pending = None
        self.latched = None
        self.swallowed.clear()
        self._space_taps.clear()
        self.masked.clear()

    def _mask_held(self) -> None:
        self.masked |= self.down & {"win", "alt"}

    def _match(self) -> str | None:
        current = frozenset(self.down)
        for action, keys in self.bindings.items():
            if keys == current:
                return action
        return None

    def prune(self, still_down: Callable[[str], bool], except_key: str = "") -> None:
        """Drops keys whose key-up we never saw (e.g. Win+L locked the PC)."""
        for key in list(self.down):
            if key != except_key and key in MODIFIERS and not still_down(key):
                self.down.discard(key)

    def event(self, key: str, down: bool, now: float | None = None) -> Effect:
        now = time.monotonic() if now is None else now
        effect = Effect()
        repeat = down and key in self.down
        stale_active = ""
        if down and not repeat and self.active and key in self.bindings.get(self.active, frozenset()):
            # A fresh press of a key that belongs to the running hold: its release was
            # never seen (PC locked, an admin window had focus, the hook was reset).
            # Without this the engine stayed "holding" and the shortcut did nothing.
            stale_active = self.active
            self.active = None
            self._space_taps.clear()
        if down:
            self.down.add(key)
        else:
            self.down.discard(key)

        # A Win/Alt release after a Kyenote chord: mask it so Start/menus stay shut.
        if not down and key in self.masked:
            self.masked.discard(key)
            effect.mask_release = key
            effect.swallow = True
        # Swallow the key-up of anything whose key-down we swallowed.
        if not down and key in self.swallowed:
            self.swallowed.discard(key)
            effect.swallow = True
        if repeat:
            effect.swallow = key in self.swallowed
            return effect
        if stale_active:
            effect.actions.append(f"cancel:{stale_active}")
        if self.paused:
            return effect

        if key == "esc" and down:
            if self.active:
                effect.actions.append(f"cancel:{self.active}")
                self.active = None
            if self.pending:
                effect.actions.append(f"disarm:{self.pending[0]}")
                self.pending = None
            effect.actions.append("escape")
            return effect

        if key == COPILOT_KEY and down:
            # The Copilot key (LWin+LShift+F23) is Windows' own; leave its Win-up alone.
            self.masked.clear()
        if key == COPILOT_KEY and down and self.pending:
            effect.actions.append(f"disarm:{self.pending[0]}")
            self.pending = None
            return effect

        match = self._match()

        if self.active:
            binding = self.bindings.get(self.active, frozenset())
            if not down and key in binding:
                effect.actions.append(f"stop:{self.active}")
                self.active = None
                self._space_taps.clear()
                return effect
            # Double-tap Space during a dictation hold cancels and is not typed.
            # A single tap does nothing (and must not cancel, and is swallowed).
            if self.active == "dictate" and key == "space":
                effect.swallow = True
                if down:
                    self.swallowed.add("space")
                    taps = [t for t in self._space_taps if now - t <= SPACE_DOUBLE_TAP]
                    taps.append(now)
                    self._space_taps = taps
                    if len(taps) >= 2:
                        effect.actions.append(f"cancel:{self.active}")
                        self.active = None
                        self._space_taps.clear()
                return effect
            if down and key not in binding:
                # A longer Kyenote chord (e.g. Ctrl+Win -> Ctrl+Alt+Win) replaces the hold
                # quietly ("disarm"); any other key cancels it with the usual notice.
                effect.actions.append(f"{'disarm' if match else 'cancel'}:{self.active}")
                self.active = None
                self._space_taps.clear()
                # fall through: the longer chord may be a tap action (e.g. the chooser)
            else:
                return effect

        if self.pending:
            action, _ = self.pending
            binding = self.bindings.get(action, frozenset())
            if (down and key not in binding) or (not down and key in binding):
                effect.actions.append(f"disarm:{action}")
                self.pending = None

        if self.latched and self.bindings.get(self.latched) != frozenset(self.down):
            self.latched = None

        if down and match:
            keys = self.bindings[match]
            if keys & {"win", "alt"}:
                self._mask_held()
            if match in HOLD_ACTIONS:
                effect.dummy = bool(keys & {"win", "alt"})
                if self._guarded(match) and self.guard > 0:
                    self.pending = (match, now)
                    effect.actions.append(f"arm:{match}")
                else:
                    self.active = match
                    effect.actions.append(f"arm:{match}")
                    effect.actions.append(f"start:{match}")
            elif self.latched != match:
                self.latched = match
                effect.dummy = bool(keys & {"win", "alt"})
                effect.actions.append(f"fire:{match}")
            if key not in MODIFIERS:
                self.swallowed.add(key)
                effect.swallow = True
        elif down and key not in MODIFIERS:
            # A non-modifier that belongs to the live hold chord stays swallowed.
            for action in filter(None, (self.active, self.pending[0] if self.pending else None)):
                if key in self.bindings.get(action, frozenset()):
                    self.swallowed.add(key)
                    effect.swallow = True
        return effect

    def tick(self, now: float | None = None) -> list[str]:
        """Confirms a guarded hold once the Copilot window has passed."""
        now = time.monotonic() if now is None else now
        if not self.pending:
            return []
        action, armed = self.pending
        if now - armed < self.guard:
            return []
        self.pending = None
        if self.bindings.get(action, frozenset()) <= self.down:
            self.active = action
            return [f"start:{action}"]
        return [f"disarm:{action}"]


# ---------------------------------------------------------------- key names

_VK_NAMES = {
    0x10: "shift", 0xA0: "shift", 0xA1: "shift",
    0x11: "ctrl", 0xA2: "ctrl", 0xA3: "ctrl",
    0x12: "alt", 0xA4: "alt", 0xA5: "alt",
    0x5B: "win", 0x5C: "win",
    0x09: "tab", 0x1B: "esc", 0x20: "space", 0x0D: "enter",
    0x26: "up", 0x28: "down", 0x25: "left", 0x27: "right",
    0x08: "backspace", 0x2E: "delete", 0x2D: "insert", 0x24: "home", 0x23: "end",
    0x21: "pageup", 0x22: "pagedown", 0x14: "capslock", 0x90: "numlock", 0x91: "scrolllock",
    0x5D: "menu", 0xC0: "`", 0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/",
    0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'",
}


def vk_name(vk: int) -> str:
    if vk in _VK_NAMES:
        return _VK_NAMES[vk]
    if 0x70 <= vk <= 0x87:
        return f"f{vk - 0x6F}"
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        return chr(vk).lower()
    if 0x60 <= vk <= 0x69:
        return f"num{vk - 0x60}"
    return f"vk{vk:02x}"


NAME_TO_VKS = {
    "shift": (0x10, 0xA0, 0xA1), "ctrl": (0x11, 0xA2, 0xA3), "alt": (0x12, 0xA4, 0xA5), "win": (0x5B, 0x5C),
}

DISPLAY = {"win": "Win", "shift": "Shift", "alt": "Alt", "ctrl": "Ctrl", "tab": "Tab", "esc": "Esc",
           "space": "Space", "enter": "Enter"}
ORDER = ["ctrl", "shift", "alt", "win"]


def describe(keys) -> str:
    keys = list(keys)
    mods = [k for k in ORDER if k in keys]
    rest = sorted(k for k in keys if k not in ORDER)
    return " + ".join(DISPLAY.get(k, k.upper() if len(k) <= 3 else k.title()) for k in mods + rest)


ACTION_NAMES = {
    "dictate": "Dictate", "edit": "Voice Edit", "chooser": "the Read Aloud chooser",
    "pause": "Pause shortcuts", "smart": "Smart Dictate",
}

# Shortcuts people use every day in Windows and in most apps. Kyenote swallows its
# chord keys, so taking one of these would break it everywhere.
COMMON_SHORTCUTS: dict[frozenset, str] = {
    frozenset({"ctrl", "s"}): "Save", frozenset({"ctrl", "c"}): "Copy",
    frozenset({"ctrl", "v"}): "Paste", frozenset({"ctrl", "x"}): "Cut",
    frozenset({"ctrl", "z"}): "Undo", frozenset({"ctrl", "y"}): "Redo",
    frozenset({"ctrl", "a"}): "Select all", frozenset({"ctrl", "f"}): "Find",
    frozenset({"ctrl", "p"}): "Print", frozenset({"ctrl", "n"}): "New",
    frozenset({"ctrl", "o"}): "Open", frozenset({"ctrl", "w"}): "Close tab",
    frozenset({"ctrl", "t"}): "New tab", frozenset({"ctrl", "tab"}): "Next tab",
    frozenset({"ctrl", "shift", "esc"}): "Task Manager",
    frozenset({"ctrl", "shift", "t"}): "Reopen tab", frozenset({"ctrl", "shift", "v"}): "Paste as plain text",
    frozenset({"win", "l"}): "Lock the PC", frozenset({"win", "d"}): "Show desktop",
    frozenset({"win", "e"}): "File Explorer", frozenset({"win", "r"}): "Run",
    frozenset({"win", "tab"}): "Task View", frozenset({"win", "i"}): "Settings",
    frozenset({"win", "v"}): "Clipboard history", frozenset({"win", "."}): "Emoji panel",
    frozenset({"win", "h"}): "Windows voice typing", frozenset({"win", "a"}): "Quick settings",
    frozenset({"win", "x"}): "Quick Link menu", frozenset({"win", "s"}): "Search",
    frozenset({"shift", "win", "s"}): "Snipping Tool", frozenset({"win", "p"}): "Project",
    frozenset({"win", "k"}): "Cast", frozenset({"win", "m"}): "Minimise all",
    frozenset({"win", "n"}): "Notifications", frozenset({"win", "g"}): "Game Bar",
    frozenset({"alt", "tab"}): "Switch windows", frozenset({"alt", "f4"}): "Close window",
    frozenset({"alt", "space"}): "Window menu", frozenset({"alt", "esc"}): "Cycle windows",
    frozenset({"shift", "alt", "tab"}): "Switch windows",
    frozenset({"alt", "shift"}): "Switch keyboard layout",
    frozenset({"ctrl", "shift"}): "Switch keyboard layout",
}


def common_shortcut(keys) -> str:
    """Name of the everyday shortcut these keys belong to, or ''."""
    keyset = frozenset(keys)
    if keyset in COMMON_SHORTCUTS:
        return COMMON_SHORTCUTS[keyset]
    non_mods = keyset - MODIFIERS
    mods = keyset & MODIFIERS
    if len(non_mods) == 1:
        (key,) = non_mods
        if mods == {"win"}:
            return "a Windows shortcut"
        if mods == {"ctrl"} and (len(key) == 1 or key in ("enter", "space", "backspace", "delete")):
            return "an app shortcut"
        if mods == {"alt"} and len(key) == 1:
            return "an app menu shortcut"
        if mods == {"win", "shift"} and key in ("left", "right", "up", "down"):
            return "moving windows between screens"
        if mods == {"win"} and key.isdigit():
            return "a taskbar shortcut"
    return ""


def validate_binding(action: str, keys: list[str], bindings: dict[str, list[str]]) -> str:
    """Returns '' if usable, else a plain reason (shown inside the shortcut dialog)."""
    keyset = set(keys)
    if not keyset:
        return "Press at least two keys."
    non_mods = keyset - MODIFIERS
    if len(keyset) < 2 and not any(k.startswith("f") and k[1:].isdigit() for k in non_mods):
        return "Use at least two keys (or a single F-key)."
    shown = describe(keyset)
    if {"ctrl", "win"} <= keyset and non_mods:
        # Ctrl+Win+D / Left / Right / F4 are Windows virtual-desktop shortcuts. Modifier-only
        # Ctrl+Win chords (the default Dictate and Smart Write keys) are fine.
        return f"{shown}: Ctrl + Win + a key is used by Windows (virtual desktops). Pick another chord."
    if {"ctrl", "alt"} <= keyset and "win" not in keyset:
        return f"{shown}: Ctrl + Alt types characters on Indian keyboard layouts (AltGr). Pick another chord."
    if {"win", "space"} <= keyset:
        return f"{shown} switches the input language in Windows. Pick another chord."
    if "esc" in keyset:
        return "Esc is used to cancel. Pick another chord."
    for other, other_keys in bindings.items():
        if other != action and other_keys and set(other_keys) == keyset:
            return f"{shown} is already used by {ACTION_NAMES.get(other, other.replace('_', ' '))}. Pick another, or change that one first."
    common = common_shortcut(keyset)
    if common:
        return f"{shown} is {common if common.startswith(('a ', 'an ', 'moving')) else common + ' in Windows and most apps'}. Pick another chord."
    if action in HOLD_ACTIONS and not (keyset & MODIFIERS) and len(non_mods) > 1:
        return "Hold shortcuts need a modifier key (Shift, Alt or Win) or a single F-key."
    return ""


# ---------------------------------------------------------------- service


class HotkeyService:
    """Runs the hook thread. `on_action` receives strings such as 'start:dictate' (from the hook thread)."""

    def __init__(self, on_action: Callable[[str], None], bindings: dict[str, list[str]]) -> None:
        self.on_action = on_action
        self.engine = ChordEngine(bindings)
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self.available = sys.platform == "win32"
        self.error = ""
        self._capture: Callable[[list[str]], None] | None = None
        self._capture_keys: set[str] = set()
        self._capture_down: set[str] = set()
        self._capture_preexisting: set[str] = set()
        self._capture_progress: Callable[[list[str]], None] | None = None
        self._stopping = False
        self._refresh_reason = ""
        self.modal: Callable[[str], bool] | None = None
        self.masked_releases: list[str] = []  # for tests/diagnostics
        # Watchdog state (see _watch): Windows silently removes a low-level hook after
        # sleep, a lock, or a callback that was too slow, and nothing tells the app.
        self.last_key_at = 0.0
        self.reinstalls = 0
        self._last_tick_wall = 0.0
        self._last_refresh_wall = 0.0
        self._was_locked = False
        self._reinstall = None  # set by the hook thread: callable(reason)
        self.on_refresh: Callable[[str], None] | None = None

    def set_bindings(self, bindings: dict[str, list[str]]) -> None:
        with self._lock:
            self.engine.set_bindings(bindings)
            self.engine.reset()

    def set_paused(self, paused: bool) -> None:
        with self._lock:
            self.engine.paused = paused

    def capture(self, callback: Callable[[list[str]], None] | None,
                progress: Callable[[list[str]], None] | None = None) -> None:
        """Records the next chord (all keys pressed until every key is released).

        `progress` gets the keys pressed so far on every new key-down, so the
        shortcut dialog can fill in "Shift + Win + D" live. Pass None to stop.
        """
        with self._lock:
            self._capture = callback
            self._capture_progress = progress if callback is not None else None
            self._capture_keys = set()
            self._capture_down = set()
            self._capture_preexisting = set(self.engine.down)
            if callback is None:
                self.engine.reset()

    def start(self) -> None:
        if self._thread is not None or not self.available:
            if not self.available:
                log.info("global shortcuts need Windows; hook not started")
            return
        self._thread = threading.Thread(target=self._win_loop, name="hotkeys", daemon=True)
        self._thread.start()

    def alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def ensure_alive(self) -> bool:
        """Restarts the hook thread if it died. True if a restart happened."""
        if not self.available or self._stopping:
            return False
        if self._thread is not None and not self._thread.is_alive():
            log.warning("hotkey thread had stopped; starting it again")
            self._thread = None
            self.error = ""
            self.start()
            return True
        return False

    def request_refresh(self, reason: str) -> None:
        """Asks the hook thread to re-install the hook (e.g. the PC woke up)."""
        if self._thread_id and sys.platform == "win32":
            import ctypes

            self._refresh_reason = reason
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_KYENOTE_REFRESH, 0, 0)

    def watch(self, now_wall: float, locked: bool, idle: bool) -> str:
        """Pure decision for the watchdog tick. Returns a reason to re-install, or ''.

        * a tick that came much later than scheduled: the PC slept (or the process was frozen)
        * the PC was just unlocked
        * every REFRESH_EVERY_S while nothing is held, as a safety net
        """
        reason = ""
        if self._last_tick_wall and now_wall - self._last_tick_wall > WATCH_GAP_S:
            reason = "resume"
        elif self._was_locked and not locked:
            reason = "unlock"
        elif idle and self._last_refresh_wall and now_wall - self._last_refresh_wall >= REFRESH_EVERY_S:
            reason = "periodic"
        self._last_tick_wall = now_wall
        self._was_locked = locked
        if not self._last_refresh_wall:
            self._last_refresh_wall = now_wall
        if reason:
            self._last_refresh_wall = now_wall
        return reason

    def engine_idle(self) -> bool:
        with self._lock:
            e = self.engine
            return not e.down and not e.active and not e.pending and self._capture is None

    def after_reinstall(self, reason: str) -> None:
        """Clears key state that may be stale after a lock or sleep, and tells the app."""
        self.reinstalls += 1
        if reason in ("resume", "unlock"):
            with self._lock:
                self.engine.reset()
        log.info("keyboard hook re-installed (%s, #%d)", reason, self.reinstalls)
        if self.on_refresh is not None:
            try:
                self.on_refresh(reason)
            except Exception:
                log.exception("hotkey refresh callback failed")

    def stop(self) -> None:
        self._stopping = True
        if self._thread_id and sys.platform == "win32":
            import ctypes

            ctypes.windll.user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)  # WM_QUIT

    # Called by the hook for every key. Returns True to swallow.
    def handle(self, name: str, down: bool, still_down: Callable[[str], bool] | None = None,
               vk: int = 0) -> bool:
        self.last_key_at = time.monotonic()
        actions: list[str] = []
        dummy = False
        swallow = False
        mask_release = ""
        with self._lock:
            if self._capture is not None:
                if down:
                    if name in self._capture_preexisting:
                        return False
                    new_key = name not in self._capture_keys
                    self._capture_keys.add(name)
                    self._capture_down.add(name)
                    progress = getattr(self, "_capture_progress", None)
                    if new_key and progress is not None:
                        keys_now = sorted(self._capture_keys)
                        threading.Thread(target=progress, args=(keys_now,), daemon=True).start()
                    return True
                if name in self._capture_down:
                    self._capture_down.discard(name)
                    if not self._capture_down:
                        callback, keys = self._capture, sorted(self._capture_keys)
                        self._capture = None
                        self._capture_progress = None
                        self.engine.reset()
                        threading.Thread(target=callback, args=(keys,), daemon=True).start()
                    return True
                self._capture_preexisting.discard(name)
                return False
            modal = self.modal
            if modal is not None and name in MODAL_KEYS and not (self.engine.down & MODIFIERS):
                if down:
                    if modal(name):
                        self.engine.swallowed.add(name)
                        return True
                elif name in self.engine.swallowed:
                    self.engine.swallowed.discard(name)
                    return True
            if still_down is not None:
                self.engine.prune(still_down, except_key=name)
            effect = self.engine.event(name, down)
            actions, dummy, swallow = effect.actions, effect.dummy, effect.swallow
            mask_release = effect.mask_release
            if mask_release:
                self.masked_releases.append(mask_release)
            if any(a.startswith("arm:") for a in actions) and self.engine.pending:
                threading.Timer(self.engine.guard + 0.005, self._tick).start()
        if dummy:
            threading.Timer(0, _inject_dummy).start()
        if mask_release:
            # Re-send the held-back key-up right away, behind a mask key.
            _inject_mask_release(vk or _DEFAULT_VK.get(mask_release, 0))
        for action in actions:
            self.on_action(action)
        return swallow

    def _tick(self) -> None:
        with self._lock:
            actions = self.engine.tick()
        for action in actions:
            self.on_action(action)

    def _win_loop(self) -> None:  # pragma: no cover - Windows only
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        WH_KEYBOARD_LL = 13
        WM_KEYDOWN, WM_SYSKEYDOWN = 0x0100, 0x0104
        LLKHF_INJECTED = 0x10
        LRESULT = ctypes.c_ssize_t

        class KBDLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.SetWindowsHookExW.argtypes = (ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD)
        user32.SetWindowsHookExW.restype = wintypes.HHOOK
        user32.CallNextHookEx.argtypes = (wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.CallNextHookEx.restype = LRESULT
        user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
        user32.GetAsyncKeyState.restype = ctypes.c_short
        user32.UnhookWindowsHookEx.argtypes = (wintypes.HHOOK,)
        user32.GetMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE
        kernel32.GetModuleHandleW.argtypes = (wintypes.LPCWSTR,)

        def still_down(name: str) -> bool:
            return any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in NAME_TO_VKS.get(name, ()))

        def handler(n_code, w_param, l_param):
            try:
                if n_code == 0:
                    info = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                    if not (info.flags & LLKHF_INJECTED) and info.vkCode != DUMMY_VK:
                        down = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)
                        if self.handle(vk_name(info.vkCode), down, still_down, vk=info.vkCode):
                            return 1
            except Exception:
                log.exception("hotkey handler failed")
            return user32.CallNextHookEx(None, n_code, w_param, l_param)

        self._proc = HOOKPROC(handler)  # keep a reference for the life of the hook
        self._thread_id = kernel32.GetCurrentThreadId()
        user32.SetTimer.argtypes = (wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p)
        user32.SetTimer.restype = ctypes.c_size_t
        state = {"hook": None}

        def install(reason: str) -> bool:
            # Runs on this thread only, so no key event is handled half-way through.
            old = state["hook"]
            if old:
                user32.UnhookWindowsHookEx(old)
                state["hook"] = None
            hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, kernel32.GetModuleHandleW(None), 0)
            if not hook:
                self.error = f"SetWindowsHookEx failed ({ctypes.get_last_error()})"
                log.error(self.error)
                return False
            state["hook"] = hook
            self.error = ""
            return True

        if not install("start"):
            return
        log.info("keyboard hook installed")
        user32.SetTimer(None, 0, int(WATCH_EVERY_S * 1000), None)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_TIMER and not msg.hWnd:
                try:
                    reason = self.watch(time.time(), _session_locked(), self.engine_idle())
                    if reason and install(reason):
                        self.after_reinstall(reason)
                except Exception:
                    log.exception("hotkey watchdog failed")
                continue
            if msg.message == WM_KYENOTE_REFRESH:
                reason = self._refresh_reason or "requested"
                if install(reason):
                    self.after_reinstall(reason)
                continue
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        if state["hook"]:
            user32.UnhookWindowsHookEx(state["hook"])


def _session_locked() -> bool:  # pragma: no cover - Windows only
    """True while the lock screen (or another secure desktop) has the input."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        user32 = ctypes.windll.user32
        user32.OpenInputDesktop.restype = ctypes.c_void_p
        desk = user32.OpenInputDesktop(0, False, 0x0100)  # DESKTOP_SWITCHDESKTOP
        if not desk:
            return True
        try:
            buf = ctypes.create_unicode_buffer(256)
            needed = ctypes.c_uint(0)
            user32.GetUserObjectInformationW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                                                         ctypes.c_uint, ctypes.POINTER(ctypes.c_uint))
            if user32.GetUserObjectInformationW(desk, 2, buf, ctypes.sizeof(buf), ctypes.byref(needed)):
                return buf.value.lower() != "default"
            return False
        finally:
            user32.CloseDesktop.argtypes = (ctypes.c_void_p,)
            user32.CloseDesktop(desk)
    except Exception:
        return False


def _inject_dummy() -> None:  # pragma: no cover - Windows only
    if sys.platform != "win32":
        return
    from kyenote.win import input as winput

    winput.tap_vk(DUMMY_VK)


_DEFAULT_VK = {"win": 0x5B, "alt": 0xA4}


def _inject_mask_release(vk: int) -> None:  # pragma: no cover - Windows only
    if sys.platform != "win32" or not vk:
        return
    from kyenote.win import input as winput

    winput.mask_then_release(vk)


def pretty_key(key: str) -> str:
    return DISPLAY.get(key, key.upper() if len(key) <= 3 else key.title())
