"""Win-key Start menu mask (v4): when a Kyenote chord fired during a Win press,
the Win key-up is held back and re-sent behind a mask key."""

from kyenote.hotkey import ChordEngine, HotkeyService
from kyenote.settings import DEFAULT_HOTKEYS

# Masking mechanics on the pre-final-round chords (users can still bind them).
OLD_HOTKEYS = {
    "dictate": ["shift", "win"], "edit": ["alt", "win"], "chooser": ["shift", "win", "alt"],
    "read_selection": ["alt", "win", "tab"], "read_area": ["shift", "win", "tab"],
    "pause": ["alt", "shift", "p"], "smart": ["ctrl", "shift", "space"],
}


def engine():
    return ChordEngine({k: list(v) for k, v in OLD_HOTKEYS.items()}, guard=0.0)


def test_new_default_dictate_masks_win_release():
    e = ChordEngine({k: list(v) for k, v in DEFAULT_HOTKEYS.items()}, guard=0.0)
    e.event("ctrl", True, 0)
    assert "start:dictate" in e.event("win", True, 0.01).actions
    e.event("ctrl", False, 1.0)
    up = e.event("win", False, 1.01)
    assert up.mask_release == "win" and up.swallow


def test_dictate_chord_masks_win_release():
    e = engine()
    e.event("shift", True, 0)
    eff = e.event("win", True, 0.01)
    assert "start:dictate" in eff.actions
    e.event("shift", False, 1.0)          # stop
    up = e.event("win", False, 1.01)
    assert up.mask_release == "win" and up.swallow


def test_win_alone_is_not_masked_so_start_still_opens():
    e = engine()
    e.event("win", True, 0)
    up = e.event("win", False, 0.2)
    assert up.mask_release == "" and not up.swallow


def test_tap_chord_masks_win_and_alt():
    e = engine()
    for k in ("shift", "alt", "win"):
        e.event(k, True, 0)
    effs = [e.event(k, False, 0.5) for k in ("shift", "alt", "win")]
    assert [x.mask_release for x in effs] == ["", "alt", "win"]


def test_release_order_win_first_still_masked():
    e = engine()
    e.event("alt", True, 0)
    e.event("win", True, 0.01)            # Voice Edit hold
    up = e.event("win", False, 0.5)
    assert up.mask_release == "win"
    up_alt = e.event("alt", False, 0.6)
    assert up_alt.mask_release == "alt"


def test_mask_is_one_shot_per_press():
    e = engine()
    e.event("shift", True, 0); e.event("win", True, 0)
    e.event("shift", False, 0.5); e.event("win", False, 0.6)
    e.event("win", True, 1.0)
    assert e.event("win", False, 1.2).mask_release == ""


def test_copilot_key_is_left_alone():
    e = ChordEngine({k: list(v) for k, v in OLD_HOTKEYS.items()})  # guarded
    e.event("win", True, 0); e.event("shift", True, 0)
    e.event("f23", True, 0.01)
    assert e.event("win", False, 0.2).mask_release == ""


def test_service_injects_mask_release(monkeypatch):
    import kyenote.hotkey as hk
    sent = []
    monkeypatch.setattr(hk, "_inject_mask_release", lambda vk: sent.append(vk))
    monkeypatch.setattr(hk, "_inject_dummy", lambda: None)
    svc = HotkeyService(lambda a: None, {k: list(v) for k, v in DEFAULT_HOTKEYS.items()})
    svc.engine.guard = 0.0
    svc.handle("alt", True, vk=0xA4)
    svc.handle("win", True, vk=0x5C)       # right Win
    svc.handle("alt", False, vk=0xA4)
    swallowed = svc.handle("win", False, vk=0x5C)
    assert swallowed and sent == [0xA4, 0x5C]
