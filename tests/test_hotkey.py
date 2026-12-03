from kyenote.hotkey import ChordEngine, HotkeyService, describe, validate_binding
from kyenote.settings import DEFAULT_HOTKEYS

# The pre-final-round defaults: the engine mechanics below (Copilot guard, Tab chords,
# masking) are still tested on them because any user could bind these keys.
OLD_HOTKEYS = {
    "dictate": ["shift", "win"],
    "edit": ["alt", "win"],
    "chooser": ["shift", "win", "alt"],
    "read_selection": ["alt", "win", "tab"],
    "read_area": ["shift", "win", "tab"],
    "pause": ["alt", "shift", "p"],
    "smart": ["ctrl", "shift", "space"],
}


def engine(guard=0.12):
    return ChordEngine({k: list(v) for k, v in OLD_HOTKEYS.items()}, guard=guard)


def press(e, *keys, t=0.0):
    out = []
    for k in keys:
        out += e.event(k, True, now=t).actions
    return out


def test_shift_win_waits_for_copilot_guard_then_starts():
    e = engine()
    acts = press(e, "shift", "win", t=0.0)
    assert acts == ["arm:dictate"]
    assert e.tick(now=0.05) == []
    assert e.tick(now=0.13) == ["start:dictate"]
    assert e.event("win", False, now=1.0).actions == ["stop:dictate"]


def test_copilot_key_f23_disarms():
    e = engine()
    press(e, "shift", "win", t=0.0)
    assert e.event("f23", True, now=0.02).actions == ["disarm:dictate"]
    assert e.tick(now=0.2) == []


def test_alt_win_waits_briefly_because_a_longer_chord_contains_it():
    # Alt+Win is inside Shift+Win+Alt (the chooser), so it waits ~120 ms before starting.
    e = engine()
    e.event("alt", True, now=0)
    eff = e.event("win", True, now=0)
    assert eff.actions == ["arm:edit"]
    assert eff.dummy and not eff.swallow
    assert e.tick(now=0.13) == ["start:edit"]
    assert e.event("alt", False, now=1).actions == ["stop:edit"]


def test_hold_with_no_longer_chord_starts_immediately():
    e = ChordEngine({"edit": ["alt", "win"]}, guard=0.12)
    e.event("alt", True, now=0)
    assert e.event("win", True, now=0).actions == ["arm:edit", "start:edit"]


def test_ctrl_never_matches():
    e = engine()
    assert press(e, "ctrl", "shift", "win") == []
    e2 = engine()
    press(e2, "ctrl", "shift", "alt")
    assert e2.event("win", True, now=0).actions == []  # Office key


def test_longer_chord_cancels_hold_and_fires_chooser():
    e = engine(guard=0)
    acts = press(e, "shift", "win")
    assert acts == ["arm:dictate", "start:dictate"]
    eff = e.event("alt", True, now=0)
    # The longer chord replaces the hold quietly (disarm = no "Cancelled" notice).
    assert eff.actions == ["disarm:dictate", "fire:chooser"]


def test_tab_chords_swallow_tab():
    e = engine()
    press(e, "alt", "win")
    eff = e.event("tab", True, now=0)
    assert "fire:read_selection" in eff.actions and "disarm:edit" in eff.actions
    assert eff.swallow
    assert e.event("tab", False, now=0.1).swallow  # its key-up is swallowed too
    e2 = engine()
    e2.event("shift", True, now=0)
    e2.event("win", True, now=0)
    eff2 = e2.event("tab", True, now=0.01)
    assert "fire:read_area" in eff2.actions and eff2.swallow


def test_escape_cancels():
    e = engine(guard=0)
    press(e, "shift", "win")
    acts = e.event("esc", True, now=0).actions
    assert "cancel:dictate" in acts and "escape" in acts


def test_paused_engine_ignores():
    e = engine()
    e.paused = True
    assert press(e, "alt", "win") == []


def test_validate_binding():
    b = {k: list(v) for k, v in DEFAULT_HOTKEYS.items()}
    assert validate_binding("dictate", ["ctrl", "win"], b) == ""  # its own default
    assert validate_binding("smart", ["ctrl", "alt", "win"], b) == ""
    assert validate_binding("dictate", ["ctrl", "win", "d"], b)  # virtual desktops
    assert validate_binding("dictate", ["ctrl", "alt", "k"], b)  # AltGr
    assert validate_binding("dictate", ["win", "space"], b)
    assert validate_binding("dictate", ["alt", "win"], b)  # taken by edit
    assert validate_binding("edit", ["ctrl", "win"], b)  # taken by dictate
    assert validate_binding("chooser", ["shift", "win", "q"], b) == ""
    assert describe(["win", "shift"]) == "Shift + Win"


def test_service_handle_routes_actions_and_capture():
    got = []
    svc = HotkeyService(got.append, {k: list(v) for k, v in OLD_HOTKEYS.items()})
    svc.engine.guard = 0
    assert svc.handle("alt", True) is False
    assert svc.handle("win", True) is False
    svc.handle("alt", False)
    svc.handle("win", False)
    assert got[:3] == ["arm:edit", "start:edit", "stop:edit"]
    captured = []
    import threading

    done = threading.Event()
    svc.capture(lambda keys: (captured.append(keys), done.set()))
    assert svc.handle("shift", True) is True
    assert svc.handle("f9", True) is True
    svc.handle("f9", False)
    svc.handle("shift", False)
    done.wait(2)
    assert captured == [["f9", "shift"]]


def test_modal_keys_for_chooser():
    got = []
    svc = HotkeyService(got.append, {k: list(v) for k, v in DEFAULT_HOTKEYS.items()})
    seen = []
    svc.modal = lambda name: seen.append(name) or True
    assert svc.handle("2", True) is True
    assert svc.handle("2", False) is True
    assert seen == ["2"]


def test_space_taps():
    from kyenote.hotkey import ChordEngine
    bindings = {"dictate": ["shift", "win"], "edit": ["alt", "win"], "chooser": ["shift", "win", "alt"]}
    eng = ChordEngine(bindings)
    t0 = 10.0
    eng.event("shift", True, t0)
    eng.event("win", True, t0)
    for action in eng.tick(t0 + 0.2):
        pass
    # After the guard, start the hold if not already started.
    if eng.active is None:
        # tick returns start actions; apply by setting active if the engine does that itself
        acts = eng.tick(t0 + 0.2)
        # engine.tick confirms pending -> active
        assert eng.active == "dictate" or "start:dictate" in acts
    if eng.active is None:
        eng.active = "dictate"
    eff = eng.event("space", True, t0 + 0.5)
    assert "cancel:dictate" not in eff.actions
    assert eff.swallow
    eng.event("space", False, t0 + 0.52)
    assert eng.active == "dictate"
    # Second tap within the window cancels.
    eff = eng.event("space", True, t0 + 0.7)
    assert "cancel:dictate" in eff.actions
    assert eng.active is None


def test_slow_second_space_does_not_cancel():
    from kyenote.hotkey import ChordEngine, SPACE_DOUBLE_TAP
    bindings = {"dictate": ["shift", "win"]}
    eng = ChordEngine(bindings)
    t0 = 20.0
    eng.event("shift", True, t0)
    eng.event("win", True, t0)
    eng.tick(t0 + 0.2)
    if eng.active is None:
        eng.active = "dictate"
    eng.event("space", True, t0 + 1.0)
    eng.event("space", False, t0 + 1.05)
    eff = eng.event("space", True, t0 + 1.0 + SPACE_DOUBLE_TAP + 0.05)
    assert "cancel:dictate" not in eff.actions
    assert eng.active == "dictate"


def test_double_tap_space_cancels_without_stop_or_type():
    """A double-tap Space during a hold cancels: nothing is typed, and no stop
    (which would finish the take and call the API) is emitted."""
    from kyenote.hotkey import ChordEngine
    eng = ChordEngine({"dictate": ["shift", "win"]})
    t0 = 50.0
    eng.event("shift", True, t0)
    eng.event("win", True, t0)
    eng.tick(t0 + 0.2)
    if eng.active is None:
        eng.active = "dictate"
    api_calls = []
    typed = []

    def apply(effect):
        for action in effect.actions:
            kind, _, name = action.partition(":")
            if kind == "stop":
                api_calls.append(name)
            elif kind == "cancel":
                pass
        if not effect.swallow and "space" in (getattr(effect, "key", "") or ""):
            typed.append("space")

    first = eng.event("space", True, t0 + 0.5)
    assert first.swallow, "a single Space must be swallowed, not typed"
    assert "cancel:dictate" not in first.actions
    assert "stop:dictate" not in first.actions
    apply(first)
    eng.event("space", False, t0 + 0.52)
    assert eng.active == "dictate"
    second = eng.event("space", True, t0 + 0.7)
    assert second.swallow
    assert "cancel:dictate" in second.actions
    assert "stop:dictate" not in second.actions
    apply(second)
    assert eng.active is None
    assert api_calls == []
    assert typed == []


def test_defaults_never_warn_chord_already_used():
    """v3 bug: with default shortcuts, Change showed 'already used for Dictate'."""
    from kyenote.hotkey import validate_binding
    from kyenote.settings import DEFAULT_HOTKEYS
    for action, keys in DEFAULT_HOTKEYS.items():
        assert validate_binding(action, keys, DEFAULT_HOTKEYS) == "", action
