"""UI Automation: read and select text in other apps. Windows only.

Uses the `uiautomation` package (a thin wrapper over UIAutomationCore via
comtypes). Every call is wrapped so a misbehaving app just means "not
available" and Kyenote falls back to the clipboard.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass

log = logging.getLogger("kyenote.uia")

_AUTO = None


def _auto():
    global _AUTO
    if _AUTO is None:
        if sys.platform != "win32":
            raise RuntimeError("UI Automation needs Windows")
        import uiautomation as auto

        auto.SetGlobalSearchTimeout(1.0)
        _AUTO = auto
    return _AUTO


class _ComScope:
    def __enter__(self):
        self._scope = None
        try:
            auto = _auto()
            self._scope = auto.UIAutomationInitializerInThread(debug=False)
            self._scope.__enter__()
        except Exception:
            self._scope = None
        return self

    def __exit__(self, *exc):
        if self._scope is not None:
            try:
                self._scope.__exit__(*exc)
            except Exception:
                pass
        return False


@dataclass
class FieldText:
    selection: str | None = None
    value: str | None = None  # whole field text, if small enough to read
    control_type: str = ""
    is_password: bool = False
    is_document: bool = False
    readonly: bool = False


def focused_field(max_value: int = 20000) -> FieldText | None:
    try:
        with _ComScope():
            auto = _auto()
            ctrl = auto.GetFocusedControl()
            if ctrl is None:
                return None
            out = FieldText(control_type=str(getattr(ctrl, "ControlTypeName", "") or ""))
            try:
                out.is_password = bool(ctrl.IsPassword)
            except Exception:
                out.is_password = False
            out.is_document = out.control_type == "DocumentControl"
            if out.is_password:
                return out
            text_pattern = _pattern(ctrl, auto.PatternId.TextPattern)
            if text_pattern is not None:
                try:
                    ranges = text_pattern.GetSelection() or []
                    parts = [r.GetText(-1) for r in ranges]
                    out.selection = "".join(p for p in parts if p)
                except Exception:
                    out.selection = None
                try:
                    whole = text_pattern.DocumentRange.GetText(max_value + 1)
                    if whole is not None and len(whole) <= max_value:
                        out.value = whole
                except Exception:
                    pass
            value_pattern = _pattern(ctrl, auto.PatternId.ValuePattern)
            if value_pattern is not None:
                try:
                    out.readonly = bool(value_pattern.IsReadOnly)
                    if out.value is None:
                        value = value_pattern.Value
                        if value is not None and len(value) <= max_value:
                            out.value = value
                except Exception:
                    pass
            return out
    except Exception as exc:
        log.info("UIA read failed: %s", type(exc).__name__)
        return None


def select_text(needle: str, whole: bool = False) -> bool:
    """Selects `needle` (the last occurrence) in the focused field, or the whole field."""
    try:
        with _ComScope():
            auto = _auto()
            ctrl = auto.GetFocusedControl()
            pattern = _pattern(ctrl, auto.PatternId.TextPattern) if ctrl else None
            if pattern is None:
                return False
            document = pattern.DocumentRange
            if whole:
                document.Select(waitTime=0.05)
                return True
            found = document.FindText(needle, True, False)  # search backward: the newest text
            if not found:
                return False
            found.Select(waitTime=0.05)
            return True
    except Exception as exc:
        log.info("UIA select failed: %s", type(exc).__name__)
        return False


def field_contains(needle: str) -> bool | None:
    field = focused_field(max_value=200000)
    if field is None or field.value is None:
        return None
    return needle in field.value or needle.replace("\n", "\r") in field.value


def _pattern(ctrl, pattern_id):
    try:
        return ctrl.GetPattern(pattern_id)
    except Exception:
        return None
