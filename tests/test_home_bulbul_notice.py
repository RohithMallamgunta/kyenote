"""Home: dismissible amber notice while Read Aloud uses a Bulbul model (v4 flash / v3).
Hidden for free models, dismissal saved in settings and never undone by picking Bulbul again."""

from __future__ import annotations

from kyenote.settings import Settings, load_settings, save_settings
from tests.test_final_round import c, m  # noqa: F401  (fixtures)

TEXT = ("Read Aloud is using Bulbul, which uses a lot of Sarvam credits. "
        "Switch to a free model for everyday reading.")


def _pick(m, model):
    m.tts_model.set_value(model)
    if m.settings.tts_model != model:  # set_value may not emit on every combo type
        m._tts_model_changed()
    assert m.settings.tts_model == model


def test_notice_text_and_default_visible(m):
    n = m.home_cost_notice
    assert n.text.text() == TEXT
    assert m.settings.tts_model == "bulbul:v4-flash"
    assert not n.isHidden()
    assert n.close_btn.text() == "✕" and n.settings_btn.text() == "Read Aloud settings"


def test_notice_only_for_bulbul_models(m):
    _pick(m, "piper")
    assert m.home_cost_notice.isHidden()
    _pick(m, "bulbul:v3")
    assert not m.home_cost_notice.isHidden()
    _pick(m, "bulbul:v4-flash")
    assert not m.home_cost_notice.isHidden()


def test_dismiss_is_saved_and_never_nags_again(m):
    m.home_cost_notice.close_btn.click()
    assert m.home_cost_notice.isHidden()
    assert m.settings.bulbul_notice_dismissed is True
    _pick(m, "piper")
    _pick(m, "bulbul:v3")
    assert m.home_cost_notice.isHidden()
    m.show_section("home")
    assert m.home_cost_notice.isHidden()


def test_tray_model_change_updates_home(m):
    m.settings.tts_model = "piper"
    m.sync_read_voice()
    assert m.home_cost_notice.isHidden()
    m.settings.tts_model = "bulbul:v4-flash"
    m.sync_read_voice()
    assert not m.home_cost_notice.isHidden()


def test_link_opens_read_aloud_settings(m):
    m.home_cost_notice.settings_btn.click()
    assert m.stack.currentWidget() is m.pages["read"]


def test_dismissal_persists_across_restart(tmp_path):
    s = Settings()
    assert s.bulbul_notice_dismissed is False
    s.bulbul_notice_dismissed = True
    path = tmp_path / "settings.json"
    save_settings(path, s)
    assert load_settings(path).bulbul_notice_dismissed is True


def test_dismissed_setting_hides_notice_in_a_new_window(c):
    c.settings.first_name = "Ada"
    c.settings.onboarding_complete = True
    c.settings.bulbul_notice_dismissed = True
    c.show_main()
    assert c.main.home_cost_notice.isHidden()


def test_notice_restyles_for_dark_and_light(m):
    from kyenote.ui import theme as t
    for name in ("dark", "light"):
        m.apply_theme_now(name)
        css = m.home_cost_notice.styleSheet()
        assert t.P.warn_bg in css and t.P.warn in css
    m.apply_theme_now("light")


def test_notice_sits_with_the_home_banners(m):
    # UI2: the Home notices share one notice box (one row each), above the "New in this beta" note.
    notices = m.home_notices.notices()
    assert notices.index(m.disk_banner) < notices.index(m.home_cost_notice)
    lay = m.home_notices.parentWidget().layout()
    assert lay.indexOf(m.home_notices) < lay.indexOf(m.home_new)
