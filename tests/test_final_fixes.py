"""Final build fixes (Rohith, 3 Dec 2026): setup Hello tip spacing, setup Dictation script row, 2x try box,
how-it-works card text, setup Mouse Orb title + On/Off switch, Dictionary tabs, tray popup logo and order,
sidebar text, taskbar icon refresh, SecretField Show button width."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel, QScrollArea  # noqa: E402

from kyenote.credentials import MemoryCredentialStore  # noqa: E402


def _app():
    return QApplication.instance() or QApplication([])


def _pump(n=6):
    for _ in range(n):
        QApplication.processEvents()


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    app = _app()
    from kyenote.app import Controller
    ctl = Controller(app, credentials=MemoryCredentialStore(), show_window=False)
    ctl._key = "sk_test_dummy"
    yield ctl
    try:
        ctl.quit()
    except Exception:
        pass
    from PySide6.QtCore import QCoreApplication, QEvent
    for widget in QApplication.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    QApplication.processEvents()


@pytest.fixture
def ob(c):
    from kyenote.ui.onboarding import OnboardingWindow
    c.settings.first_name = "Rohith"  # the Hello step needs a first name before Next
    win = OnboardingWindow(c.settings, ["Windows default", "Microphone Array (Intel Smart Sound Technology "
                                        "for Digital Microphones)"], lambda: 0.1, key_already_saved=True)
    win.resize(940, 640)
    win.show()
    _pump()
    yield win
    win.close()


@pytest.fixture
def m(c):
    c.settings.onboarding_complete = True
    c.show_main()
    c.main.resize(1180, 760)
    c.main.show()
    _pump()
    return c.main


def _overflow(win):
    areas = [a for a in win.findChildren(QScrollArea) if a.objectName() == "setupScroll" and a.isVisible()]
    return max(a.verticalScrollBar().maximum() for a in areas)


def _top(wd, ref):
    return wd.mapTo(ref, wd.rect().topLeft()).y()


# 1
def test_hello_mic_note_never_runs_into_the_quiet_tip(ob):
    ob.go(0)
    _pump()
    card = ob.quiet_tip.parentWidget()
    note_bottom = _top(ob.mic_note, card) + ob.mic_note.height()
    assert ob.mic_note.height() >= ob.mic_note.heightForWidth(ob.mic_note.width()) - 1
    assert _top(ob.quiet_tip, card) >= note_bottom + 4
    # a long device name does not squeeze the speaker card
    assert ob.speaker_btn.width() >= ob.speaker_btn.sizeHint().width()


# 2, 3, 4
def test_dictation_step_script_row_try_box_and_card_text(ob, c):
    from kyenote.ui.onboarding import DICTATION, FEATURE_HOW, TRY_BOX_HEIGHT
    ob.go(DICTATION)
    _pump()
    assert ob.dictation_more.isHidden()
    assert ob.script_checks.isVisibleTo(ob) and not ob.dictation_more.isAncestorOf(ob.script_checks)
    ob.script_checks.set_value("transcribe")
    assert c.settings.script_mode == "transcribe"
    ob.script_checks.set_value("translit")
    assert c.settings.script_mode == "translit"
    assert TRY_BOX_HEIGHT == 124 and ob.try_box.height() == 124
    assert _overflow(ob) == 0  # still one screen at 940 x 640
    texts = [lab.text() for card in ob.feature_cards for lab in card.findChildren(QLabel)]
    assert not any("Try saying" in x for x in texts)
    assert FEATURE_HOW["dictate"] in texts and FEATURE_HOW["edit"] in texts and FEATURE_HOW["smart"] in texts
    dictate = FEATURE_HOW["dictate"]
    assert "filler" in dictate and "cleaned up" in dictate and "Indian languages" in dictate


# 5
def test_mouse_orb_step_title_and_on_off_switch(ob, c):
    from kyenote.ui.onboarding import MOUSE_ORB
    from kyenote.ui import widgets as w
    ob.go(MOUSE_ORB)
    _pump()
    assert ob.orb_title.text() == "Mouse Orb" and ob.orb_title.isVisibleTo(ob)
    assert not isinstance(ob.orb_box, w.PillToggle)
    ob.orb_box.setChecked(True)
    assert ob.orb_box.text() == "On" and c.settings.show_bar is True
    ob.orb_box.click()
    assert ob.orb_box.text() == "Off" and c.settings.show_bar is False
    ob.go(0)
    _pump()


# 6
def test_dictionary_tabs_and_redirects(m):
    tabs, panes = m.page_tabs["dictionary"]
    assert len(panes) == 3
    assert panes[1].isAncestorOf(m.trigger_note) and panes[2].isAncestorOf(m.trigger_note_magic)
    assert "Whisper" in m.trigger_note.text() and m.trigger_note.text() == m.trigger_note_magic.text()
    texts = [lab.text() for lab in m.pages["dictionary"].findChildren(QLabel)]
    assert "Transformers" not in texts
    for key, index in (("dictionary", 0), ("snippets", 1), ("transformers", 1), ("magic_words", 2)):
        m.show_section("home")
        m.show_section(key)
        _pump(2)
        assert m.stack.currentWidget() is m.pages["dictionary"]
        assert tabs.index() == index, key
        assert panes[index].isVisible()
    assert m.dict_test_card.isVisible()  # "Test your dictionary" stays below every tab


# 7
def test_tray_popup_logo_on_top_open_above_quit(c):
    popup = c.tray_popup
    popup.refresh(None, False)
    popup.show()
    _pump()
    assert popup.brand.pixmap() is not None and not popup.brand.pixmap().isNull()
    y = lambda wd: _top(wd, popup)  # noqa: E731
    assert y(popup.brand) < y(popup.orb_toggle) < y(popup.read_button) < y(popup.open_button) < y(popup.quit_button)
    opened = []
    popup.open_main.connect(lambda: opened.append(1))
    popup.open_button.click()
    _pump()
    assert opened == [1]
    popup.apply_theme()  # theme switch keeps the logo
    assert not popup.brand.pixmap().isNull()
    popup.hide()


# 8
def test_sidebar_say_hi_text(m):
    from kyenote.ui.main_window import MEET_TEXT
    assert MEET_TEXT == "Say hi to the developer!" and m.meet_btn.text() == MEET_TEXT


# 9
def test_windows_get_the_icon_again_after_show(c, ob, m, monkeypatch):
    from kyenote.ui import theme as t
    calls = []
    real = t.app_icon
    monkeypatch.setattr(t, "app_icon", lambda: calls.append(1) or real())
    m.hide()
    m.show()
    _pump()
    import time
    end = time.time() + 1.2
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.02)
    assert len(calls) >= 2 and not m.windowIcon().isNull()


def test_splash_has_the_kyenote_icon():
    _app()
    from kyenote.splash import Splash
    s = Splash()
    try:
        assert not s.win.windowIcon().isNull()
        assert not QApplication.instance().windowIcon().isNull()
    finally:
        s.close()


# 10
def test_secret_field_show_button_fits_show_and_hide(ob):
    from kyenote.ui.onboarding import CONNECT
    ob.go(CONNECT)
    _pump()
    f = ob.key_field
    for _ in range(2):
        assert f.toggle.width() >= f.toggle.sizeHint().width(), f.toggle.text()
        f.toggle.click()
        _pump()
    ob.go(0)
    _pump()
