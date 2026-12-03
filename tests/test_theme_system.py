"""System default theme: settings, resolution, the Settings picker, and live restyle."""

from __future__ import annotations

import json

import pytest
from PySide6.QtWidgets import QApplication

from kyenote.settings import THEME_CHOICES, THEMES, Settings, load_settings, save_settings
from kyenote.ui import theme as theme_mod
from kyenote.ui.theme import resolve_theme, set_theme


def qapp():
    return QApplication.instance() or QApplication([])


def test_new_settings_default_to_system():
    assert Settings().theme == "system"
    assert Settings().normalised().theme == "system"
    assert "system" in THEMES
    assert THEME_CHOICES == (("light", "Light"), ("dark", "Dark"), ("system", "System default"))


def test_existing_light_and_dark_are_kept(tmp_path):
    for name in ("light", "dark"):
        s = Settings(theme=name).normalised()
        assert s.theme == name
        path = tmp_path / f"{name}.json"
        save_settings(path, s)
        raw = json.loads(path.read_text(encoding="utf-8"))
        assert raw["theme"] == name
        assert load_settings(path).theme == name


def test_unknown_theme_falls_back_to_system(tmp_path):
    assert Settings(theme="").normalised().theme == "system"
    assert Settings(theme="weird").normalised().theme == "system"
    assert Settings(theme="Follow system").normalised().theme == "system"
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"theme": "auto"}), encoding="utf-8")
    assert load_settings(path).theme == "system"
    assert load_settings(tmp_path / "missing.json").theme == "system"


def test_resolve_theme_never_returns_system(monkeypatch):
    monkeypatch.setattr(theme_mod, "_qt_color_scheme", lambda: "dark")
    monkeypatch.setattr(theme_mod, "_windows_apps_use_light_theme", lambda: True)
    assert resolve_theme("system") == "dark"
    assert resolve_theme("light") == "light"
    assert resolve_theme("dark") == "dark"
    assert resolve_theme("") == "dark"
    assert resolve_theme("unknown") == "dark"
    pal = set_theme("system")
    assert pal.name == "dark" and theme_mod.P.name == "dark"


def test_resolve_uses_qt_color_scheme_before_registry(monkeypatch):
    monkeypatch.setattr(theme_mod, "_qt_color_scheme", lambda: "light")
    monkeypatch.setattr(theme_mod, "_windows_apps_use_light_theme", lambda: False)
    assert resolve_theme("system") == "light"
    monkeypatch.setattr(theme_mod, "_qt_color_scheme", lambda: "dark")
    assert resolve_theme("system") == "dark"
    # Forced light/dark still win over the system signal
    assert resolve_theme("light") == "light"
    assert resolve_theme("dark") == "dark"


def test_resolve_falls_back_to_registry_then_light(monkeypatch):
    monkeypatch.setattr(theme_mod, "_qt_color_scheme", lambda: None)
    monkeypatch.setattr(theme_mod, "_windows_apps_use_light_theme", lambda: False)
    assert resolve_theme("system") == "dark"
    monkeypatch.setattr(theme_mod, "_windows_apps_use_light_theme", lambda: True)
    assert resolve_theme("system") == "light"
    monkeypatch.setattr(theme_mod, "_windows_apps_use_light_theme", lambda: None)
    assert resolve_theme("system") == "light"


def test_windows_registry_errors_and_values(monkeypatch):
    class FakeKey:
        def __init__(self, value):
            self.value = value

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def query(_key, name):
        assert name == "AppsUseLightTheme"
        return FakeKey.value, 4  # REG_DWORD

    import types, sys
    fake = types.ModuleType("winreg")
    fake.HKEY_CURRENT_USER = 1
    fake.OpenKey = lambda *_a, **_k: FakeKey(FakeKey.value)
    fake.QueryValueEx = query
    monkeypatch.setitem(sys.modules, "winreg", fake)

    FakeKey.value = 0
    assert theme_mod._windows_apps_use_light_theme() is False
    FakeKey.value = 1
    assert theme_mod._windows_apps_use_light_theme() is True

    def boom(*_a, **_k):
        raise OSError("no key")

    fake.OpenKey = boom
    assert theme_mod._windows_apps_use_light_theme() is None


@pytest.fixture
def ctl(tmp_path, monkeypatch):
    monkeypatch.setenv("KYENOTE_DATA_DIR", str(tmp_path))
    app = qapp()
    from kyenote.app import Controller
    from kyenote.credentials import MemoryCredentialStore

    theme_mod.apply_theme(app, "light")
    c = Controller(app, credentials=MemoryCredentialStore(), show_window=False)
    c._key = "sk_test_dummy_theme_key"
    c.settings.first_name = "Ada"
    c.settings.onboarding_complete = True
    yield c
    try:
        c.quit()
    except Exception:
        pass
    from PySide6.QtCore import QCoreApplication, QEvent
    for widget in QApplication.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QApplication.processEvents()


def test_settings_picker_shows_system_default(ctl):
    ctl.show_main()
    box = ctl.main.theme_box
    labels = [box.itemText(i) for i in range(box.count())]
    values = [box.itemData(i) for i in range(box.count())]
    assert labels == ["Light", "Dark", "System default"]
    assert values == ["light", "dark", "system"]


def test_tray_popup_restyles_when_theme_changes(ctl):
    popup = ctl.tray_popup
    ctl._on_theme("light")
    popup.apply_theme()
    light = popup.panel.styleSheet()
    assert theme_mod.LIGHT.paper in light
    assert theme_mod.DARK.paper not in light
    # Changing the palette without restyling the popup would leave the old colours
    theme_mod.apply_theme(ctl.app, "dark")
    stale = popup.panel.styleSheet()
    assert theme_mod.LIGHT.paper in stale
    ctl._on_theme("dark")
    dark = popup.panel.styleSheet()
    assert theme_mod.DARK.paper in dark
    assert theme_mod.LIGHT.paper not in dark
    assert theme_mod.DARK.ink in dark
    assert ctl.settings.theme == "dark"
    assert theme_mod.P.name == "dark"
    # Toggles, Recent card and Read Aloud controls pick up the new palette
    assert theme_mod.DARK.ink in popup.orb_toggle.styleSheet()
    assert theme_mod.DARK.card in dark  # Recent card lives in the panel sheet
    assert "trayRecentEntry" in dark


def test_on_theme_keeps_system_preference_and_restyles(ctl, monkeypatch):
    monkeypatch.setattr(theme_mod, "_qt_color_scheme", lambda: "dark")
    monkeypatch.setattr(theme_mod, "_windows_apps_use_light_theme", lambda: True)
    ctl.show_main()
    ctl._on_theme("system")
    assert ctl.settings.theme == "system"
    assert ctl.main.theme_box.value() == "system"
    assert theme_mod.P.name == "dark"
    assert theme_mod.DARK.paper in ctl.tray_popup.panel.styleSheet()
    # A later Windows/Qt flip while System default is selected re-applies the palette
    monkeypatch.setattr(theme_mod, "_qt_color_scheme", lambda: "light")
    ctl._apply_system_theme_if_needed()
    assert ctl.settings.theme == "system"
    assert ctl.main.theme_box.value() == "system"
    assert theme_mod.P.name == "light"
    assert theme_mod.LIGHT.paper in ctl.tray_popup.panel.styleSheet()
    # Forced Light/Dark are left alone when the system changes
    ctl._on_theme("dark")
    monkeypatch.setattr(theme_mod, "_qt_color_scheme", lambda: "light")
    ctl._apply_system_theme_if_needed()
    assert ctl.settings.theme == "dark" and theme_mod.P.name == "dark"
