"""Putting text into the focused app.

Order of attempts:
1. Kyenote's own text box (onboarding practice): insert directly.
2. Same window and field as when the user started? If not, don't paste into the
   wrong place: copy instead and say "Copied: press Ctrl+V".
3. Classic Win32 Edit/RichEdit (old Notepad, WordPad, legacy apps): EM_REPLACESEL.
   No clipboard involved at all.
4. Everything else: save the user's clipboard, put our text on it (Win32, rendered
   immediately, retried while another app holds the clipboard), wait until
   the user has let go of Win/Alt/Shift, check our text is STILL on the clipboard,
   send Ctrl+V, then restore the user's clipboard once the target has had time to
   read it (only if nothing else changed it meanwhile). Pastes run one at a time,
   so a second result can never overwrite the clipboard while the first is still
   being read. Text Kyenote itself put on the clipboard is never saved as "the
   user's clipboard" and restored later: that is how an old Smart Write result
   could come back in place of a new dictation.
   The restore also requires the clipboard's change counter to be unchanged, so a
   newer copy by the user (or anything else) is never overwritten. When the focused
   field can be read, Kyenote checks that Ctrl+V changed it; if not, it retries once,
   then leaves the text on the clipboard and says "Couldn't type it, press Ctrl+V".
5. If the clipboard can't be opened, type the text as Unicode key events.

When the paste can't land, the text stays on the clipboard and in the 24-hour
Clipboard page.
"""

from __future__ import annotations

import logging
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Protocol

from .win.focus import FocusInfo, same_field

log = logging.getLogger("kyenote.paste")

# How long our text stays on the clipboard after Ctrl+V before the user's own
# clipboard is put back. Browsers and editors read the clipboard asynchronously,
# and a busy one (a big paste, a heavy page) can take well over a second; if the
# user's clipboard is restored before the app reads it, the app pastes the OLD
# clipboard instead of the dictation. Long texts get extra time.
RESTORE_DELAY_MS = 1500
RESTORE_EXTRA_PER_CHAR_MS = 2
RESTORE_EXTRA_FREE_CHARS = 200
RESTORE_MAX_MS = 6000
MODIFIER_WAIT_MS = 1500
TYPE_FALLBACK_LIMIT = 2000
OWN_TEXTS_KEPT = 30
BUSY_GIVE_UP_S = 20.0
# After Ctrl+V, look at the field (when it can be read) to notice a paste that changed nothing.
VERIFY_FIRST_MS = 350
VERIFY_SECOND_MS = 900


_NO_SNAPSHOT = object()  # _fallback(): the clipboard was not touched yet, nothing to put back


def _same(clip: str | None, text: str) -> bool:
    if clip is None:
        return False
    return clip.replace("\r\n", "\n") == text.replace("\r\n", "\n")


def restore_delay_for(text: str, base_ms: int = RESTORE_DELAY_MS) -> int:
    """Base delay, plus extra time for long texts (bigger pastes are read more slowly)."""
    extra = max(0, len(text) - RESTORE_EXTRA_FREE_CHARS) * RESTORE_EXTRA_PER_CHAR_MS
    return int(max(base_ms, min(RESTORE_MAX_MS, base_ms + extra)))


@dataclass
class PasteResult:
    ok: bool
    reason: str  # pasted | empty | focus_changed | elevated | no_window | send_failed | clipboard_busy | not_landed
    method: str  # own | em | ctrl_v | typed | clipboard | none
    target: FocusInfo | None = None


class PastePort(Protocol):
    def own_insert(self, text: str) -> bool: ...
    def foreground(self) -> FocusInfo: ...
    def em_replace(self, hwnd: int, text: str) -> bool: ...
    def snapshot(self) -> object: ...
    def set_text(self, text: str) -> bool: ...
    def clipboard_text(self) -> str | None: ...
    def restore(self, snapshot: object) -> None: ...
    def modifiers_held(self) -> bool: ...
    def send_paste(self) -> bool: ...
    def type_text(self, text: str) -> bool: ...
    def after(self, ms: int, fn: Callable[[], None]) -> None: ...
    def remember(self, text: str, reason: str) -> None: ...


FALLBACK_MESSAGES = {
    "focus_changed": "Copied: press Ctrl+V (the window changed)",
    "elevated": "Copied: press Ctrl+V (that window runs as administrator)",
    "no_window": "Copied: press Ctrl+V",
    "send_failed": "Copied: press Ctrl+V",
    "clipboard_busy": "Couldn't reach the clipboard. Text saved in Kyenote → Clipboard",
    "not_landed": "Couldn't type it, press Ctrl+V",
    "no_text_box": "Couldn't find a text box. Copied: press Ctrl+V",
    "incognito": "Couldn't type it here. Incognito Mode is on, so it wasn't copied either.",
}


class PasteRoutine:
    def __init__(self, port: PastePort, restore_ms: int = RESTORE_DELAY_MS, wait_ms: int = MODIFIER_WAIT_MS) -> None:
        self.port = port
        self.restore_ms = restore_ms
        self.wait_ms = wait_ms
        self._token = 0  # one per insert; a stale restore can never touch a newer paste
        self._own_texts: deque[str] = deque(maxlen=OWN_TEXTS_KEPT)  # everything we ever put on the clipboard
        self._busy = False
        self._busy_since = 0.0
        self._queue: list[tuple] = []
        # Incognito Mode: () -> bool. When it returns True the text is still inserted, but it is
        # never left on the clipboard (the user's clipboard is always put back, or cleared) and
        # never handed to remember() (Kyenote's Clipboard page).
        self.private: Callable[[], bool] | None = None

    def _private(self) -> bool:
        try:
            return bool(self.private and self.private())
        except Exception:
            return False

    # ------------------------------------------------------------------ public
    def insert(self, text: str, target: FocusInfo | None, done: Callable[[PasteResult], None],
               check_field: bool = False) -> None:
        """check_field: Dictate and Smart Write. When Kyenote is sure no text box has the focus,
        the text goes on the clipboard ("no_text_box") instead of a Ctrl+V into nowhere."""
        if not text or not text.strip():
            done(PasteResult(False, "empty", "none"))
            return
        if self._busy and time.monotonic() - self._busy_since < BUSY_GIVE_UP_S:
            # The previous paste has not been read by its target yet. Wait for it, so we do
            # not swap the clipboard under it (it would paste this text instead of its own).
            self._queue.append((text, target, done, check_field))
            log.info("paste queued behind a running paste (queue=%d)", len(self._queue))
            return
        self._start(text, target, done, check_field)

    @property
    def busy(self) -> bool:
        """A paste is still running (its target may not have read the clipboard yet)."""
        return self._busy and time.monotonic() - self._busy_since < BUSY_GIVE_UP_S

    def user_copied(self, text: str) -> None:
        """The user deliberately copied `text` (e.g. Copy in the tray). It is theirs now:
        a later paste must save and restore it like any other user copy, even if Kyenote
        put the same text on the clipboard earlier."""
        if text:
            kept = [t for t in self._own_texts if t != text]
            self._own_texts.clear()
            self._own_texts.extend(kept)

    # ------------------------------------------------------------------ internals
    def _own(self, text: str) -> None:
        self._own_texts.append(text)

    def _is_own(self, clip: str | None) -> bool:
        return bool(clip) and clip in self._own_texts

    def _release(self, token: int) -> None:
        """The clipboard is free again: run the next queued paste, if any."""
        if token != self._token:
            return
        self._busy = False
        if self._queue:
            item = self._queue.pop(0)
            self._start(*item)

    def _start(self, text: str, target: FocusInfo | None, done: Callable[[PasteResult], None],
               check_field: bool = False) -> None:
        port = self.port
        self._token += 1
        token = self._token
        self._busy = True
        self._busy_since = time.monotonic()

        def finish(result: PasteResult) -> None:
            log.info("paste #%d len=%d -> %s via %s", token, len(text), result.reason, result.method)
            done(result)

        def free_now() -> None:
            self._release(token)

        if port.own_insert(text):
            finish(PasteResult(True, "pasted", "own"))
            free_now()
            return
        fg = port.foreground()
        if not fg.hwnd:
            self._fallback(text, "no_window", finish, fg)
            free_now()
            return
        if target is not None and target.hwnd and not same_field(target, fg):
            self._fallback(text, "focus_changed", finish, fg)
            free_now()
            return
        if fg.elevated:
            self._fallback(text, "elevated", finish, fg)
            free_now()
            return
        if check_field and target is not None and self._sure_no_field(fg):
            self._fallback(text, "no_text_box", finish, fg)
            free_now()
            return
        if fg.can_replace_sel and fg.focus and port.em_replace(fg.focus, text):
            finish(PasteResult(True, "pasted", "em", fg))
            free_now()
            return

        # What the user had on the clipboard. If that is something Kyenote put there earlier
        # (a previous dictation or Smart Write that was never restored), it is not the user's:
        # restoring it later is exactly how an OLD result gets pasted in place of a new one.
        current = port.clipboard_text()
        private = self._private()
        keep_ours = self._is_own(current) and not private
        # Incognito: a leftover Kyenote text is not the user's either, so the clipboard is
        # cleared afterwards (restore(None)) instead of being left holding this result.
        snapshot = None if (keep_ours or (private and self._is_own(current))) else port.snapshot()
        if keep_ours:
            log.info("paste #%d: clipboard held Kyenote's own earlier text; it will not be restored", token)
        self._own(text)
        if not port.set_text(text):
            if len(text) <= TYPE_FALLBACK_LIMIT and port.type_text(text):
                finish(PasteResult(True, "pasted", "typed", fg))
                free_now()
                return
            if private:
                self._put_back(text, snapshot)
                finish(PasteResult(False, "incognito", "none", fg))
            else:
                port.remember(text, "clipboard_busy")
                finish(PasteResult(False, "clipboard_busy", "none", fg))
            free_now()
            return
        state = {"seq": self._seq(), "probe": None, "retried": False}

        def ours_on_clipboard() -> bool:
            return _same(port.clipboard_text(), text)

        def send() -> bool:
            # The modifier wait can take a while, and other apps (clipboard managers, phone
            # sync, a remote desktop) can write the clipboard meanwhile. Ctrl+V must paste
            # OUR text or nothing: re-check with a real read right before the key press.
            if not ours_on_clipboard():
                log.warning("paste #%d: clipboard changed before Ctrl+V (seq %s -> %s); setting it again",
                            token, state["seq"], self._seq())
                if not port.set_text(text) or not ours_on_clipboard():
                    state["why"] = "clipboard_changed"
                    log.warning("paste #%d: aborted, the clipboard does not hold the new text", token)
                    return False
                state["seq"] = self._seq()
            state["probe"] = self._probe()
            if not port.send_paste():
                state["why"] = "sendinput_failed"
                return False
            return True

        def restore() -> None:
            try:
                seq_now = self._seq()
                unchanged = not state["seq"] or not seq_now or seq_now == state["seq"]
                if token == self._token and not keep_ours and unchanged and ours_on_clipboard():
                    port.restore(snapshot)
                elif token == self._token and not keep_ours:
                    log.info("paste #%d: clipboard changed since the paste; not restoring", token)
            finally:
                free_now()

        def check_landed(step: int) -> None:
            """A Ctrl+V that changed nothing in a readable field did not land."""
            before = state["probe"]
            if before is None:
                port.after(remaining_restore(), restore)
                finish(PasteResult(True, "pasted", "ctrl_v", fg))
                return
            after_probe = self._probe()
            if after_probe is None or after_probe != before:
                port.after(remaining_restore(), restore)
                finish(PasteResult(True, "pasted", "ctrl_v", fg))
                return
            if step == 0:
                port.after(VERIFY_SECOND_MS, lambda: check_landed(1))  # slow apps: look once more
                return
            if not state["retried"] and port.foreground().hwnd == fg.hwnd:
                state["retried"] = True
                log.warning("paste #%d: the field did not change after Ctrl+V; retrying once", token)
                if (ours_on_clipboard() or (port.set_text(text) and ours_on_clipboard())) and port.send_paste():
                    state["seq"] = self._seq()
                    port.after(VERIFY_SECOND_MS, lambda: check_landed(1))
                    return
            # Leave the text on the clipboard (no restore) so Ctrl+V by hand works.
            log.warning("paste #%d: not_landed (field unchanged after Ctrl+V%s)", token,
                        " and a retry" if state["retried"] else "")
            if private:
                self._put_back(text, snapshot)
                finish(PasteResult(False, "incognito", "none", fg))
                free_now()
                return
            if not ours_on_clipboard():
                port.set_text(text)
            port.remember(text, "not_landed")
            finish(PasteResult(False, "not_landed", "clipboard", fg))
            free_now()

        sent_at = {"t": 0.0}

        def remaining_restore() -> int:
            spent = int((time.monotonic() - sent_at["t"]) * 1000) if sent_at["t"] else 0
            return max(VERIFY_FIRST_MS, restore_delay_for(text, self.restore_ms) - spent)

        def action() -> bool:
            if not send():
                return False
            sent_at["t"] = time.monotonic()
            port.after(VERIFY_FIRST_MS if state["probe"] is not None else 0, lambda: check_landed(0))
            return True

        def on_fail() -> None:
            log.warning("paste #%d: %s", token, state.get("why", "send_failed"))
            free_now()

        self._wait_then(action, text, finish, fg, "ctrl_v", on_failure=on_fail, report_success=False,
                        snapshot=snapshot if private else _NO_SNAPSHOT)

    def _sure_no_field(self, fg: FocusInfo) -> bool:
        checker = getattr(self.port, "no_text_field", None)
        if checker is None:
            return False
        try:
            return bool(checker(fg))
        except Exception:
            log.exception("text-box check failed; pasting as usual")
            return False

    def _seq(self) -> int:
        fn = getattr(self.port, "sequence", None)
        try:
            return int(fn()) if fn else 0
        except Exception:
            return 0

    def _probe(self) -> object | None:
        fn = getattr(self.port, "field_probe", None)
        try:
            return fn() if fn else None
        except Exception:
            return None

    def _wait_then(self, action: Callable[[], bool], text: str, done, fg: FocusInfo, method: str,
                   on_failure: Callable[[], None] | None = None, report_success: bool = True,
                   snapshot: object = _NO_SNAPSHOT) -> bool:
        """Waits (without blocking) until modifiers are released, then runs action."""
        port = self.port
        state = {"waited": 0}

        def step() -> None:
            if port.modifiers_held() and state["waited"] < self.wait_ms:
                state["waited"] += 20
                port.after(20, step)
                return
            if action():
                if report_success:
                    done(PasteResult(True, "pasted", method, fg))
            else:
                self._fallback(text, "send_failed", done, fg, snapshot=snapshot)
                if on_failure is not None:
                    on_failure()

        step()
        return True

    def _put_back(self, text: str, snapshot: object) -> None:
        """Incognito: take our text off the clipboard again (the user's clipboard, or empty)."""
        try:
            if _same(self.port.clipboard_text(), text):
                self.port.restore(snapshot)
        except Exception:
            log.exception("incognito: could not put the clipboard back")

    def _fallback(self, text: str, reason: str, done, fg: FocusInfo | None, snapshot: object = _NO_SNAPSHOT) -> None:
        if self._private():
            # Incognito: never leave the result on the clipboard or in Kyenote's Clipboard page.
            # If it is already on the clipboard (a failed Ctrl+V), put the user's clipboard back.
            if snapshot is not _NO_SNAPSHOT:
                self._put_back(text, snapshot)
            done(PasteResult(False, "incognito", "none", fg))
            return
        self._own(text)
        stored = self.port.set_text(text)
        self.port.remember(text, reason)
        done(PasteResult(False, reason if stored else "clipboard_busy", "clipboard", fg))


def fallback_message(result: PasteResult) -> str:
    return FALLBACK_MESSAGES.get(result.reason, "Copied: press Ctrl+V")
