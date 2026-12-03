"""v5 round (Rohith, 1 Dec 2026): orb level never freezes, option bubble drag / dock /
fly-back for hands-free, and the tray popup's offline + missing-models warnings."""

from __future__ import annotations

import time

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from kyenote.credentials import MemoryCredentialStore


def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    app = qapp()
    from kyenote.app import Controller
    from kyenote.ui import theme as theme_mod

    theme_mod.apply_theme(app)
    ctl = Controller(app, credentials=MemoryCredentialStore(), show_window=False)
    ctl._key = "sk_test_dummy"
    ctl.settings.first_name = "Ada"
    yield ctl
    try:
        ctl.quit()
    except Exception:
        pass


def _bar(centre=QPoint(600, 500)):
    qapp()
    from kyenote.ui.overlays import FloatBar
    bar = FloatBar()
    bar.place_at(centre)
    bar.show_bar()
    return bar


# ------------------------------------------------------------------ 2: frozen orb level
def test_orb_repaints_and_resets_when_listening_stops():
    bar = _bar()
    state = {"on": True, "level": 0.5}
    bar.state_source = lambda: (state["on"], state["level"])
    repaints = []
    bar.update = lambda *a: repaints.append(1)
    bar._tick()
    assert bar.listening and bar.level == pytest.approx(0.5)
    state["on"] = False
    repaints.clear()
    bar._tick()
    # The bug: this frame was never repainted, so the last "voice" bars stayed on screen.
    assert not bar.listening and bar.level == 0.0 and repaints
    bar.hide_bar()


def test_orb_level_decays_when_speech_stops_and_errors_clear_listening():
    bar = _bar()
    state = {"on": True, "level": 0.6}
    bar.state_source = lambda: (state["on"], state["level"])
    bar._tick()
    state["level"] = 0.0  # silence while still listening
    for _ in range(20):
        bar._tick()
    assert bar.listening and bar.level == 0.0

    def broken():
        raise RuntimeError("audio thread went away")
    bar.state_source = broken
    bar._tick()
    assert not bar.listening and bar.level == 0.0
    bar.hide_bar()


def test_orb_state_comes_from_the_live_session_only(c):
    class S:
        level = 0.4
    c.pill.show_listening("dictate")
    c.pill.level = 0.9
    c.session = None
    assert c._orb_state() == (False, 0.0)  # pill left in "listening" with no take: not listening
    c.session, c._session_live = S(), True
    assert c._orb_state() == (True, 0.4)
    c._session_live = False
    assert c._orb_state() == (False, 0.0)
    c.session = None


def test_recorder_level_goes_to_zero_when_stale_or_stopped():
    from kyenote.audio import Recorder
    r = Recorder()
    r._stream = object()
    r.level = 0.3
    assert r.level == pytest.approx(0.3)
    r._level_at = time.monotonic() - 5  # the stream stopped delivering blocks
    assert r.level == 0.0
    r.level = 0.3
    r._stream = None
    r.stop()
    assert r.level == 0.0


def test_mini_pill_starts_each_take_at_zero_level(c):
    c.pill.show_listening("dictate")
    c.pill.update_listening(0.8)
    assert c.pill.mini.level == pytest.approx(0.8)
    c.pill.show_working("Writing…")
    c.pill.show_listening("dictate")
    assert c.pill.mini.level == 0.0
    c.pill.hide_pill()
    assert c.pill.level == 0.0 and c.pill.mini.level == 0.0


# ------------------------------------------------------------------ 3: drag, dock, fly back
def _drag_to_orb(bar, kind="dictate", events=None, release=True):
    bar.expand()
    start = bar.option_centres()[kind]
    QTest.mousePress(bar, Qt.MouseButton.LeftButton, pos=start)
    mid = (start + bar.pill_rect().center()) / 2
    QTest.mouseMove(bar, mid)
    return start, mid


def test_dragged_bubble_follows_the_cursor():
    bar = _bar()
    start, mid = _drag_to_orb(bar)
    assert bar.holding == "dictate" and bar.drag_pos == mid
    QTest.mouseMove(bar, bar.pill_rect().center())
    assert bar.drop_hot and bar.drag_pos == bar.pill_rect().center()
    bar.grab()  # paints the moving bubble without errors
    QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=bar.pill_rect().center())
    bar.hide_bar()


def test_drop_docks_the_bubble_in_the_orb_until_tick_or_cross():
    bar = _bar()
    bar.handsfree.connect(bar.set_handsfree)  # the app accepts hands-free
    small = bar.pill_rect().size()
    _drag_to_orb(bar)
    QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=bar.pill_rect().center())
    assert bar.handsfree_kind == "dictate" and not bar.expanded and not bar.flying()
    assert bar.pill_rect().width() > small.width()  # larger orb with the bubble inside
    bar.enterEvent(None)
    assert not bar.expanded  # hovering doesn't pop the options open while docked
    bar.grab()
    bar.set_handsfree("")  # ✓ / ✕
    assert bar.handsfree_kind == "" and bar.expanded and bar.flying()
    kind, p0 = bar._fly_point()
    assert kind == "dictate"
    bar._fly = (*bar._fly[:3], time.monotonic() - 1, bar._fly[4])
    bar._fly_step()
    assert not bar.flying()
    bar.hide_bar()


def test_refused_hands_free_and_drop_elsewhere_fly_back():
    bar = _bar()
    holds = []
    bar.hold.connect(lambda k, d: holds.append((k, d)))
    _drag_to_orb(bar)
    QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=bar.pill_rect().center())
    assert bar.handsfree_kind == "" and bar.flying()  # nobody accepted it: back home
    bar.finish_fly()
    start, mid = _drag_to_orb(bar, "edit")
    QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=mid)
    assert holds[-1] == ("edit", False) and bar.flying()
    bar.hide_bar()


def test_escape_while_dragging_flies_back_and_runs_nothing(c, monkeypatch):
    bar = c.bar
    bar.place_at(QPoint(600, 500))
    bar.show_bar()

    class S:
        level = 0.0
        def cancel(self):
            pass
    _drag_to_orb(bar)
    c.session, c.session_kind, c._session_live = S(), "dictate", True
    c._cancel_hold("dictate")
    assert bar.holding == "" and bar.flying() and c.session is None
    bar.hide_bar()


@pytest.mark.parametrize("where", ["left", "right", "top"])
def test_docked_bubble_on_edges_and_flipped(where):
    screen = qapp().primaryScreen().availableGeometry()
    centre = {"left": QPoint(screen.left() + 5, screen.center().y()),
              "right": QPoint(screen.right() - 5, screen.center().y()),
              "top": QPoint(screen.center().x(), screen.top() + 10)}[where]
    bar = _bar(centre)
    bar.handsfree.connect(bar.set_handsfree)
    _drag_to_orb(bar, "smart")
    QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=bar.pill_rect().center())
    assert bar.handsfree_kind == "smart"
    assert screen.contains(bar.geometry())
    if where in ("left", "right"):
        assert bar.side == where and bar.pill_rect().height() > bar.pill_rect().width()
    else:
        assert bar.flip
    bar.set_handsfree("")
    assert screen.contains(bar.geometry()) and bar.flying()
    bar.hide_bar()


# ------------------------------------------------------------------ 4: tray warnings
def test_missing_models_text_names_the_missing_ones():
    from kyenote.ui.tray_popup import missing_models_text
    assert missing_models_text(False, False) == ""
    assert "Faster-Whisper" in missing_models_text(True, False) and "Piper" not in missing_models_text(True, False)
    assert "Piper" in missing_models_text(False, True) and "Whisper" not in missing_models_text(False, True)
    both = missing_models_text(True, True)
    assert "Faster-Whisper" in both and "Piper" in both


def test_tray_popup_shows_offline_and_model_warnings(c, monkeypatch):
    from kyenote import network, offline
    monkeypatch.setattr(offline, "any_stt_installed", lambda: False)
    monkeypatch.setattr(offline, "any_tts_installed", lambda: True)
    monkeypatch.setattr(network, "is_online", lambda **k: False)
    monkeypatch.setattr("kyenote.app.run_in_thread", lambda fn, done: done(fn()))
    monkeypatch.setattr(c, "ui", lambda fn: fn())
    monkeypatch.setattr(c.tray, "geometry", lambda: QRect(1800, 1040, 24, 24))
    c.show_tray_popup()
    p = c.tray_popup
    assert not p.offline_note.isHidden() and "Internet is off" in p.offline_note.text()
    assert not p.models_note.isHidden() and "Faster-Whisper" in p.models_note.text()
    assert "Piper" not in p.models_note.text()
    p.hide()
    monkeypatch.setattr(network, "is_online", lambda **k: True)
    monkeypatch.setattr(offline, "any_stt_installed", lambda: True)
    c.show_tray_popup()
    assert p.offline_note.isHidden() and p.models_note.isHidden()
    p.hide()


# ------------------------------------------------------------------ setup Mouse Orb pictures: GIF first
def _tiny_gif(frames=2) -> bytes:
    """A 1x1 animated GIF (two frames, loops forever), no image library needed."""
    out = bytearray(b"GIF89a\x01\x00\x01\x00\x80\x00\x00" b"\x00\x00\x00\xff\xff\xff")
    out += b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"
    for i in range(frames):
        out += b"\x21\xf9\x04\x00\x05\x00\x00\x00"  # 50 ms per frame
        out += b"\x2c\x00\x00\x00\x00\x01\x00\x01\x00\x00" + b"\x02\x02" + (b"\x44\x01" if i == 0 else b"\x4c\x01") + b"\x00"
    out += b"\x3b"
    return bytes(out)


def test_mouse_orb_step_prefers_gif_and_falls_back_to_png(tmp_path, monkeypatch):
    qapp()
    import kyenote.resources as res
    from kyenote.settings import Settings
    from kyenote.ui import onboarding

    setup = tmp_path / "assets" / "setup"
    setup.mkdir(parents=True)
    real = res.resource_path("setup", "mouse-orb-options.png")
    for name in ("mouse-orb-options", "mouse-orb-handsfree", "mouse-orb-edge"):
        (setup / f"{name}.png").write_bytes(real.read_bytes())
    (setup / "mouse-orb-options.gif").write_bytes(_tiny_gif())
    monkeypatch.setattr(res, "resource_path", lambda *parts: tmp_path.joinpath("assets", *parts))

    ob = onboarding.OnboardingWindow(Settings(), [], lambda: 0.0, key_already_saved=True)
    ob.first_name.setText("Ada")
    ob._name_changed()
    assert len(ob.orb_images) == 3 and len(ob.orb_movies) == 1
    movie = ob.orb_movies[0]
    assert ob.orb_images[0].movie() is movie and ob.orb_images[1].pixmap() is not None
    from PySide6.QtGui import QMovie
    assert movie.state() != QMovie.MovieState.Running  # not on the Mouse Orb step yet
    ob.go(onboarding.MOUSE_ORB)
    assert movie.state() == QMovie.MovieState.Running
    ob.go(onboarding.MOUSE_ORB - 1)  # v5: Mouse Orb is the last step, so leave it by going back
    assert movie.state() == QMovie.MovieState.NotRunning
    ob.go(onboarding.MOUSE_ORB)
    ob.close()
    assert movie.state() == QMovie.MovieState.NotRunning


def test_broken_gif_falls_back_to_the_png(tmp_path, monkeypatch):
    qapp()
    import kyenote.resources as res
    from kyenote.settings import Settings
    from kyenote.ui import onboarding

    setup = tmp_path / "assets" / "setup"
    setup.mkdir(parents=True)
    real = res.resource_path("setup", "mouse-orb-options.png")
    (setup / "mouse-orb-options.png").write_bytes(real.read_bytes())
    (setup / "mouse-orb-options.gif").write_bytes(b"not a gif")
    monkeypatch.setattr(res, "resource_path", lambda *parts: tmp_path.joinpath("assets", *parts))
    ob = onboarding.OnboardingWindow(Settings(), [], lambda: 0.0, key_already_saved=True)
    assert len(ob.orb_images) == 1 and ob.orb_movies == []
    assert not ob.orb_images[0].pixmap().isNull()
    ob.close()
