"""Screenshots of every screen the beta round changed (offscreen, dummy key, no Sarvam calls).

    QT_QPA_PLATFORM=offscreen python scripts/smoke_beta.py [--out DIR]
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["KYENOTE_DATA_DIR"] = tempfile.mkdtemp(prefix="kyenote-beta-smoke-")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="/workspace/kyenote-smoke-beta")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    from PySide6.QtCore import QEventLoop, QPoint, QTimer
    from PySide6.QtGui import QFontDatabase
    from PySide6.QtWidgets import QApplication, QScrollArea

    from kyenote.app import Controller
    from kyenote.credentials import MemoryCredentialStore
    from kyenote.ui.theme import apply_theme

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    for font_path in Path("/home/box/.local/share/fonts").glob("NotoSans*.ttf"):
        QFontDatabase.addApplicationFont(str(font_path))
    apply_theme(app)
    shots: list[str] = []

    def pump(seconds: float = 0.15) -> None:
        loop = QEventLoop()
        QTimer.singleShot(int(seconds * 1000), loop.quit)
        loop.exec()

    def shot(widget, name: str) -> None:
        pump()
        widget.grab().save(str(out / f"{name}.png"))
        shots.append(name)
        print("  ", name)

    def scroll_to(root, widget, margin: int = 40) -> None:
        for area in root.findChildren(QScrollArea):
            if area.isVisible() and area.isAncestorOf(widget):
                area.ensureWidgetVisible(widget, 8, margin)
        pump(0.05)

    def scroll_top(root) -> None:
        for area in root.findChildren(QScrollArea):
            area.verticalScrollBar().setValue(0)

    def modal(name: str, opener, prepare=None) -> None:
        """Open a modal dialog, screenshot it, then close it."""
        def grab_it():
            dlg = QApplication.activeModalWidget()
            if dlg is None:
                for wdg in QApplication.topLevelWidgets():
                    if wdg.isVisible() and wdg.inherits("QDialog"):
                        dlg = wdg
            if dlg is None:
                print("   (no dialog for", name, ")")
                return
            if prepare:
                prepare(dlg)
            pump(0.1)
            dlg.grab().save(str(out / f"{name}.png"))
            shots.append(name)
            print("  ", name)
            dlg.reject()
        QTimer.singleShot(400, grab_it)
        opener()

    c = Controller(app, credentials=MemoryCredentialStore())
    ob = c.onboarding
    ob.key_tested(True, "Key works (dummy key for screenshots).")
    c._key = "sk_dummy_screenshot_key"
    ob.first_name.setText("Rohith")
    ob.resize(980, 720)
    from kyenote.ui.onboarding import STEPS

    print("setup")
    ob.go(STEPS.index("Dictation"))
    shot(ob, "setup-03-dictation")
    scroll_to(ob, ob.cleanup_box, 260)
    shot(ob, "setup-03-dictation-table-and-cleanup")
    scroll_to(ob, ob.try_box, 160)
    shot(ob, "setup-03-dictation-shared-try-box")
    ob.go(STEPS.index("Read aloud"))
    scroll_to(ob, ob.read_practice, 160)
    shot(ob, "setup-04-read-aloud-try-different-text")
    ob.go(STEPS.index("Mouse Orb"))
    shot(ob, "setup-05-mouse-orb")
    scroll_to(ob, ob.orb_images[-1] if ob.orb_images else ob.orb_box, 20)
    shot(ob, "setup-05-mouse-orb-scrolled")
    ob.go(len(STEPS) - 1)
    ob._next()
    pump(0.3)

    from kyenote.dictionary import new_entry
    s = c.settings
    s.welcome_seen = True
    s.dictionary = [new_entry("word", word=w_) for w_ in (
        "Kyenote", "Sarvam", "Rohith", "Bengaluru", "Hyderabad", "PySide", "Bulbul", "Saaras", "Mallamgunta", "Nike")]
    s.dictionary.append(new_entry("spelling", misspelling="kai note", correction="Kyenote", word="Kyenote"))
    s.usage_audio_seconds = 1800
    s.usage_llm_in = 200000
    s.usage_llm_out = 60000
    s.usage_tts_chars_v4 = 12000
    s.usage_by_feature = {"dictation": 9.0, "cleanup": 1.2, "smart": 0.8, "edit": 0.6, "read": 24.0, "transformers": 0.15}
    s.style_rule_list = ["Write amounts with ₹", "Use British spelling"]
    c.show_main()
    m = c.main
    m.resize(1280, 860)
    m._rebuild_dictionary()
    m._refresh_rules()
    m.refresh_stats()

    print("main window")
    m.show_section("home")
    shot(m, "home")
    m.home_orb_toggle.setChecked(False)
    shot(m, "home-mouse-orb-off")
    m.home_keys_toggle.setChecked(False)
    shot(m, "home-shortcuts-and-orb-off")
    m.home_orb_toggle.setChecked(True)
    m.home_keys_toggle.setChecked(True)

    m.show_section("dictation")
    scroll_top(m)
    shot(m, "dictation-smart-write-toggle")
    m.smart_toggle.setChecked(False)
    shot(m, "dictation-smart-write-off-greyed")
    m.smart_toggle.setChecked(True)
    scroll_to(m, m.emoji_card, 300)
    shot(m, "dictation-emoji-banner-and-style-rules")

    def emoji_search(dlg):
        from PySide6.QtWidgets import QLineEdit
        for le in dlg.findChildren(QLineEdit):
            le.setText("fire")
            break
    modal("dictation-emoji-guide-search-clear", m._emoji_guide, emoji_search)

    m.show_section("edit")
    scroll_to(m, m.edit_test, 120)
    shot(m, "voice-edit-try-different-text")
    m.show_section("read")
    scroll_to(m, m.read_box, 120)
    shot(m, "read-aloud-try-different-text")

    m.show_section("dictionary")
    scroll_top(m)
    shot(m, "dictionary-recents")
    scroll_to(m, m.dict_test, 120)
    m.dictation_landed(m.dict_test, "i met kai note today", "I met Kyenote today")
    m.dict_test.setPlainText("I met Kyenote today")
    shot(m, "dictionary-dictate-test")
    modal("dictionary-view-all", m._view_all_dictionary)

    m.show_section("transformers")
    scroll_top(m)
    shot(m, "transformers-new-magic-word-button")
    modal("transformers-new-magic-word-dialog",
          lambda: m._magic_dialog("New Magic Word", "formal", "rewrite the sentence before this as a polite email"))

    m.show_section("insights")
    scroll_to(m, m.usage_card, 200)
    shot(m, "insights-sarvam-usage-by-feature")

    m.show_section("settings")
    scroll_top(m)
    shot(m, "settings-top-general")
    scroll_to(m, m.bar_box, 200)
    shot(m, "settings-shortcuts-and-mouse-orb")
    scroll_to(m, m.cleanup_box, 120)
    shot(m, "settings-dictation-cleanup-grammar")
    rows = getattr(m, "model_rows", {})
    tiny = (rows.get("stt:tiny") or [None])[0]
    if tiny is not None:
        scroll_to(m, (rows.get("stt:large-v3-turbo") or [tiny])[0], 40)
        shot(m, "settings-offline-models")
        m.set_download_progress("stt:tiny", 0.42, "Downloading… 42%")
        shot(m, "settings-offline-models-downloading-cancel")
        m.set_download_paused("stt:tiny", "No internet. Download paused. Press Retry when you're back online.")
        shot(m, "settings-offline-models-no-internet-retry")
        # Pretend Tiny is installed (screenshots only; nothing is downloaded).
        import kyenote.offline as offline_mod
        offline_mod.stt_installed = lambda n: n == "tiny"
        offline_mod.installed_stt_models = lambda: ["tiny"]
        m.set_model_row("stt:tiny", True)
        c.settings.offline_stt_model = "tiny"
        m._refresh_model_rows()
        scroll_to(m, (rows.get("stt:large-v3-turbo") or [tiny])[0], 40)
        shot(m, "settings-offline-models-one-active-others-greyed")
        base = (rows.get("stt:base") or [None])[0]
        if base is not None:
            modal("settings-offline-models-switch-confirm", lambda: m._confirm_switch_model("base"))
        modal("settings-offline-models-delete-confirm", lambda: m._confirm_delete_model("stt:tiny"))
    scroll_to(m, m.change_key_btn, 120)
    shot(m, "settings-sarvam-account-credits")
    scroll_to(m, m.feedback_send_btn, 200)
    shot(m, "settings-feedback-form-and-uninstall")

    print("overlays")
    from kyenote.ui.overlays import FloatBar, MiniPill
    screen = QApplication.primaryScreen().availableGeometry()
    bar = FloatBar()
    bar.place_at(QPoint(screen.center().x(), screen.bottom() - 18))
    bar.show_bar()
    bar.expand()
    bar.hover = "read"
    shot(bar, "mouse-orb-four-options")
    bar.holding = "dictate"
    bar.drop_hot = True
    shot(bar, "mouse-orb-drag-onto-orb-for-hands-free")
    bar.holding = ""
    bar.drop_hot = False
    bar.collapse()
    pill = MiniPill()
    pill.show_state("listening", "listening", "Listening…")
    pill.set_handsfree(True)
    pill.level = 0.1
    shot(pill, "mouse-orb-hands-free-listening-pill")
    pill.show_state("message", "ok", "Saved to clipboard", 2)
    shot(pill, "mouse-orb-saved-to-clipboard")
    pill.hide_now()
    bar.hide_bar()
    side = FloatBar()
    side.place_at(QPoint(screen.right() - 4, screen.center().y()))
    side.show_bar()
    side.expand()
    shot(side, "mouse-orb-docked-right-vertical")
    side.collapse()
    side.listening = True
    side.level = 0.12
    shot(side, "mouse-orb-docked-vertical-listening")
    side.hide_bar()

    from kyenote.splash import Splash
    sp = Splash()
    sp.show()
    sp.step(45, "Getting ready…")
    shot(sp.win, "startup-splash")
    sp.close()

    print(f"{len(shots)} screenshots in {out}")
    c.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
