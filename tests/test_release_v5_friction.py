"""Release v5 (Rohith, 2 Dec 2026): less friction.

Five setup steps (Dictation covers Dictate, Voice Edit and Smart Write with one shared try-it
box, plus the Sarvam clean-up tick box), Whisper as the only trigger word (old Murmur / Trigger /
Kyenote settings migrate), Transformers moved into the Dictionary page under "Words", the three
Home switches in one row above Insights, a Settings search box, "Say hi to developer", and
Rate Kyenote ready for a prefilled Google Form link."""

from __future__ import annotations

import json

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QWidget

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
    ctl.settings.last_name = "Lovelace"
    yield ctl
    try:
        ctl.quit()
    except Exception:
        pass


@pytest.fixture
def m(c):
    c.settings.onboarding_complete = True
    c.show_main()
    return c.main


@pytest.fixture
def ob(c):
    c.show_onboarding()
    c.onboarding.key_tested(True, "ok")
    return c.onboarding


def _y(widget, top):
    return widget.mapTo(top, widget.rect().topLeft()).y()


# ------------------------------------------------------------------ 1: setup has 5 steps
def test_setup_has_five_steps_in_order(ob):
    from kyenote.ui import onboarding as o
    assert o.STEPS == ("Hello!", "Connect Sarvam", "Dictation", "Read aloud", "Mouse Orb")
    assert ob.stack.count() == 5 and len(ob.step_labels) == 5
    assert [lab.text().split(None, 1)[1] for lab in ob.step_labels] == list(o.STEPS)
    assert o.MOUSE_ORB == 4 and o.READ_ALOUD == 3 and o.DICTATION == 2
    assert not hasattr(ob, "_done")  # no separate Done step


def test_connect_step_title_reads_connect_sarvam(ob):
    page = ob.stack.widget(1)
    titles = [lab.text() for lab in page.findChildren(QLabel)]
    assert "Connect Sarvam" in titles


def test_back_next_and_finish_walk_all_five_steps(c, ob):
    ob.first_name.setText("Ada")
    ob._name_changed()
    ob.go(0)
    seen = []
    for _ in range(10):
        seen.append(ob.stack.currentIndex())
        assert ob.next.isEnabled()  # tests on a page never block Next
        if ob.stack.currentIndex() == 4:
            break
        ob._next()
    assert seen == [0, 1, 2, 3, 4]
    assert ob.next.text() == "Finish" and not ob.skip.isVisible()
    ob.back.click()
    assert ob.stack.currentIndex() == 3 and ob.next.text() == "Next"
    ob.go(99)
    assert ob.stack.currentIndex() == 4
    ob._next()
    assert c.settings.onboarding_complete is True and c.main is not None


def test_only_the_key_and_first_name_gate_setup(ob):
    ob.key_ok = False
    ob.first_name.setText("Ada")
    ob._name_changed()
    ob.go(4)
    assert ob.stack.currentIndex() == 1  # no key: stays on Connect Sarvam
    assert not ob.next.isEnabled()
    ob.key_tested(True, "ok")
    for step in (2, 3, 4):
        ob.go(step)
        assert ob.next.isEnabled() and ob.next.isVisibleTo(ob)


def test_next_is_outside_the_scrolling_page(ob):
    # The nav row is not inside any step page, so Next never scrolls away.
    for i in range(ob.stack.count()):
        assert not ob.stack.widget(i).isAncestorOf(ob.next)


def test_dictation_step_has_one_shared_try_box_for_three_features(c, ob, monkeypatch):
    from kyenote.ui import widgets as w
    from kyenote.ui.onboarding import DICTATION
    page = ob.stack.widget(DICTATION)
    assert ob.dictate_box is ob.edit_box is ob.smart_box is ob.try_box
    assert page.isAncestorOf(ob.try_box)
    from PySide6.QtWidgets import QPlainTextEdit
    assert len(page.findChildren(QPlainTextEdit)) == 1
    holds = [h.text() for h in page.findChildren(w.HoldButton)]
    assert holds == ["Hold to dictate", "Hold to edit", "Hold to Smart Dictate"]
    for action in ("dictate", "edit", "smart"):
        assert page.isAncestorOf(ob._cap_rows[action][0])
    calls = []
    monkeypatch.setattr(c, "_screen_hold", lambda kind, down: calls.append((kind, down)))
    ob.try_box.setPlainText("hey can u send it")
    for kind in ("dictate", "edit", "smart"):
        ob.try_holds[kind].pressed.emit()
        ob.try_holds[kind].released.emit()
    assert calls == [("dictate", True), ("dictate", False), ("edit", True), ("edit", False),
                     ("smart", True), ("smart", False)]


def test_less_used_dictation_choices_are_folded_but_still_work(c, ob):
    assert ob.dictation_more.isHidden()
    ob.dictation_more_button.click()
    assert not ob.dictation_more.isHidden()
    ob.silence_box.setChecked(False)
    assert c.settings.silence_skip is False
    ob.script_checks.set_value("transcribe")
    ob._script("transcribe")
    assert c.settings.script_mode == "transcribe"
    ob.ob_stt.set_value("tiny")
    ob._ob_stt()
    assert c.settings.offline_stt_model == "tiny"
    ob.dictation_more_button.click()
    assert ob.dictation_more.isHidden()
    assert ob.read_more.isHidden() and ob.read_more.isAncestorOf(ob.voice_picker)


# ------------------------------------------------------------------ 1b: Sarvam clean-up tick box
def test_cleanup_tick_on_dictation_step_is_on_for_new_users_and_synced(c, ob, m):
    from kyenote.ui import widgets as w
    from kyenote.ui.onboarding import DICTATION
    assert isinstance(ob.cleanup_box, w.TickCheck)
    assert ob.stack.widget(DICTATION).isAncestorOf(ob.cleanup_box)
    assert c.settings.sarvam_cleanup is True and ob.cleanup_box.isChecked()
    ob.cleanup_box.setChecked(False)
    assert c.settings.sarvam_cleanup is False
    assert m.cleanup_box.isChecked() is False  # Settings → Dictation control follows
    ob.cleanup_box.setChecked(True)
    assert m.cleanup_box.isChecked() is True


def test_cleanup_default_does_not_override_a_saved_choice(tmp_path):
    from kyenote.settings import Settings, load_settings, save_settings
    assert Settings().sarvam_cleanup is True  # new users
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"version": 2, "first_name": "Ada"}), encoding="utf-8")
    assert load_settings(path).sarvam_cleanup is False  # an older install never had it: stays off
    for saved in (True, False):
        path.write_text(json.dumps({"version": 2, "sarvam_cleanup": saved}), encoding="utf-8")
        assert load_settings(path).sarvam_cleanup is saved
    missing = tmp_path / "nothing-here" / "settings.json"
    assert load_settings(missing).sarvam_cleanup is True
    s = Settings(sarvam_cleanup=False)
    save_settings(path, s)
    assert load_settings(path).sarvam_cleanup is False


# ------------------------------------------------------------------ 2: Whisper only
@pytest.mark.parametrize("old", ["Murmur", "Trigger", "Kyenote", "murmur", "Whisper", "", "Banana"])
def test_saved_trigger_words_migrate_to_whisper(tmp_path, old):
    from kyenote.settings import load_settings
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"version": 2, "trigger_word": old}), encoding="utf-8")
    assert load_settings(path).trigger_word == "Whisper"


def test_only_whisper_fires():
    from kyenote.transformers import has_trigger, transform
    snips = [{"trigger": "my email", "expansion": "ada@example.com"}]
    for chosen in ("Whisper", "Murmur", "Trigger", "Kyenote"):
        assert transform("Whisper my email", snippets=snips, trigger_word=chosen) == "ada@example.com"
        assert transform("whisper, uh, my email.", snippets=snips, trigger_word=chosen) == "ada@example.com"
        for word in ("Murmur", "Trigger", "Kyenote", "Murmer", "Mur mur"):
            text = f"{word} my email"
            assert transform(text, snippets=snips, trigger_word=chosen) == text
            assert not has_trigger(text, chosen)
    assert transform("Whisper do math two plus two") == "4"


def test_vocabulary_sends_whisper_not_murmur():
    from kyenote.settings import Settings
    vocab = Settings(trigger_word="Murmur").normalised().vocabulary()
    words = [v["word"] for v in vocab]
    assert "Whisper" in words and "Murmur" not in words and "Trigger" not in words


def _texts(widget):
    from PySide6.QtWidgets import QAbstractButton, QLineEdit, QPlainTextEdit
    out = []
    for child in widget.findChildren(QWidget):
        if isinstance(child, (QLabel, QAbstractButton)):
            out.append(child.text())
        if isinstance(child, (QLineEdit, QPlainTextEdit)):
            out.append(child.placeholderText())
        out.append(child.toolTip())
    return " ".join(out)


def test_no_ui_text_mentions_the_removed_trigger_words(m, ob):
    import re
    for widget in (m, ob):
        text = _texts(widget)
        hits = [x for x in re.findall(r"\b(Murmur|Trigger)\b[^,.)]{0,20}", text)
                if not re.search(r"Faster-Whisper|Whisper large", x)]
        bad = [h for h in re.findall(r"(?<!Faster-)(?<!-)\bMurmur\b(?! large)", text)]
        assert not bad, hits
    assert "Whisper my email" in _texts(m.pages["dictionary"])


# ------------------------------------------------------------------ 3: Dictionary page
def test_dictionary_page_has_words_then_transformers_with_snippets_and_magic_words(m):
    from kyenote.ui.main_window import NAV_TOP
    m.resize(1180, 820)
    m.show()
    m.show_section("dictionary")
    for _ in range(3):
        QApplication.processEvents()
    page = m.pages["dictionary"]
    inner = page.widget()
    # Final build (Rohith): three tabs, Words / Snippets / Magic Words; no "Transformers" section.
    heads = [m.words_heading, m.snippets_heading, m.magic_heading]
    assert [h.text() for h in heads] == ["Words", "Snippets", "Magic Words"]
    assert all(inner.isAncestorOf(h) for h in heads)
    tabs, panes = m.page_tabs["dictionary"]
    assert len(panes) == 3
    assert panes[0].isAncestorOf(m.words_heading) and panes[0].isAncestorOf(m.dict_hold)  # Words test stays with Words
    assert panes[1].isAncestorOf(m.snippets_heading) and panes[1].isAncestorOf(m.add_snippet_btn)
    assert panes[2].isAncestorOf(m.magic_heading) and panes[2].isAncestorOf(m.add_magic_btn)
    assert m.transformers_heading is m.snippets_heading  # older name, same place
    for name in ("add_snippet_btn", "add_magic_btn", "snip_list", "magic_list", "trans_test", "trans_hold"):
        obj = getattr(m, name)
        target = obj if isinstance(obj, QWidget) else obj.parentWidget()
        assert inner.isAncestorOf(target), name
    assert "transformers" not in m.pages
    assert "transformers" not in [k for k, *_ in NAV_TOP] and "transformers" not in m.nav_buttons


def test_old_transformers_links_open_the_dictionary_page(m):
    for key in ("transformers", "snippets", "magic_words"):
        m.show_section("home")
        m.show_section(key)
        assert m.stack.currentWidget() is m.pages["dictionary"]
    m.show_section("dictionary")
    assert m.pages["dictionary"].verticalScrollBar().value() == 0


def test_snippet_and_magic_word_edit_delete_still_work_on_the_dictionary_page(c, m, monkeypatch):
    c.settings.snippets = [{"trigger": "my email", "expansion": "a@b.com", "created": 1.0}]
    m._rebuild_snippets()
    monkeypatch.setattr(m, "_snippet_dialog", lambda *a, **k: {"trigger": "my mail", "expansion": "z@b.com"})
    m._edit_snip(c.settings.snippets[0])
    assert [s["trigger"] for s in c.settings.snippets] == ["my mail"]
    monkeypatch.setattr("kyenote.ui.main_window.confirm_delete", lambda *a, **k: True)
    m._delete_snip(c.settings.snippets[0])
    assert c.settings.snippets == []
    c.settings.magic_words = [{"keyword": "formal", "instruction": "make it formal", "created": 1.0}]
    m._rebuild_magic()
    m._delete_magic(c.settings.magic_words[0])
    assert c.settings.magic_words == []


# ------------------------------------------------------------------ 4: Home switches
def test_home_switches_are_three_stacked_tiles_beside_shortcuts(c, m):
    page = m.pages["home"]
    inner = page.widget()
    toggles = [m.home_keys_toggle, m.home_orb_toggle, m.home_incognito_toggle]
    assert [t.text() for t in toggles] == ["Keyboard shortcuts", "Mouse Orb", "Incognito Mode"]
    m.resize(1180, 820)
    m.show()
    m.show_section("home")
    for _ in range(3):
        QApplication.processEvents()
    # UI2 design: the three switches are stacked tiles beside Shortcuts, below "Your voice at work".
    xs = {t.mapTo(inner, t.rect().topLeft()).x() for t in toggles}
    ys = [_y(t, inner) for t in toggles]
    assert len(xs) == 1 and ys == sorted(ys) and len(set(ys)) == 3  # one column of three
    assert _y(m.home_keys_card, inner) > _y(m.home_metrics, inner)
    assert abs(_y(m.home_keys_card, inner) - _y(m.home_shortcuts, inner)) < 20  # same row as Shortcuts
    # Behaviour unchanged: Incognito syncs with the tray/controller; switches stay bright when off.
    m.home_incognito_toggle.setChecked(True)
    assert c.settings.incognito is True
    m.home_orb_toggle.setChecked(False)
    assert c.settings.show_bar is False
    assert m.home_orb_card.graphicsEffect() is None and m.home_orb_card.property("ky_off") is True


# ------------------------------------------------------------------ 5: Settings search
def _visible_groups(m):
    # UI2: Settings has tabs; a group counts as shown when it is visible within its own tab
    # (while searching, every tab's matches are shown together).
    return [w.text() for w in m.pages["settings"].widget().findChildren(QLabel)
            if w.property("ky_group") and w.isVisibleTo(m.settings_pane_of(w))]


def _shown(m, widget):
    return widget.isVisibleTo(m.settings_pane_of(widget))


def test_settings_search_filters_live_and_restores(c, m):
    before = json.dumps(c.settings.__dict__, default=str, sort_keys=True)
    all_groups = _visible_groups(m)
    assert "General" in all_groups and "Uninstall" in all_groups
    inner = m.pages["settings"].widget()
    m.settings_search.setText("CLEAN")  # case-insensitive
    assert _visible_groups(m) == ["Dictation"]
    assert m.cleanup_box.isVisibleTo(inner) and not m.mic_combo.isVisibleTo(inner)
    assert not m.settings_no_match.isVisibleTo(inner)
    m.settings_search.setText("uninstall")
    assert _visible_groups(m) == ["Uninstall"] and m.uninstall_btn.isVisibleTo(inner)
    m.settings_search.setText("theme")
    assert _visible_groups(m) == ["General"] and m.theme_box.isVisibleTo(inner)
    assert not m.start_box.isVisibleTo(inner)
    m.settings_search.setText("zzqx nothing")
    assert _visible_groups(m) == [] and m.settings_no_match.isVisibleTo(inner)
    m.settings_search.setText("")
    assert _visible_groups(m) == all_groups and not m.settings_no_match.isVisibleTo(inner)
    assert _shown(m, m.mic_combo) and _shown(m, m.start_box)
    assert json.dumps(c.settings.__dict__, default=str, sort_keys=True) == before


def test_settings_search_section_title_shows_the_whole_section(m):
    inner = m.pages["settings"].widget()
    m.settings_search.setText("offline models")
    assert _visible_groups(m) == ["Offline models"]
    assert m.stt_tiny_row.isVisibleTo(inner) and m.settings_tts_male.isVisibleTo(inner)


def test_settings_search_esc_and_x_clear(m):
    m.show()
    m.show_section("settings")
    m.settings_search.setText("clean")
    m.settings_search.setFocus()
    QTest.keyClick(m.settings_search, Qt.Key.Key_Escape)
    assert m.settings_search.text() == ""
    assert m.settings_search.isClearButtonEnabled()


def test_settings_search_keeps_rows_own_hidden_state(m):
    inner = m.pages["settings"].widget()
    assert m.feedback_body.isHidden()
    m.settings_search.setText("report")
    m.settings_search.setText("")
    assert m.feedback_body.isHidden()  # search never shows a row's own hidden parts
    m.key_result.show_text("Saved.", "ok")
    m.settings_search.setText("api key")
    assert m.key_result.isVisibleTo(inner)


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_settings_search_works_in_both_themes(m, theme):
    m.apply_theme_now(theme)
    m.settings_search.setText("mouse orb")
    assert "Shortcuts and Mouse Orb" in _visible_groups(m)
    m.settings_search.clear()
    assert len(_visible_groups(m)) > 5


def test_settings_controls_still_work_after_wrapping(c, m):
    m.cleanup_box.setChecked(False)
    assert c.settings.sarvam_cleanup is False
    m.silence_box.setChecked(False)
    assert c.settings.silence_skip is False
    m.bar_box.setChecked(False)
    assert c.settings.show_bar is False and m.home_orb_toggle.isChecked() is False


# ------------------------------------------------------------------ Say hi to developer
def test_meet_the_developer_is_now_say_hi_to_developer(c, m, monkeypatch):
    from kyenote.ui.main_window import MEET_TEXT
    from kyenote.ui.dialogs import AppDialog
    assert MEET_TEXT == "Say hi to the developer!"  # final build (Rohith)
    assert m.meet_btn.text() == MEET_TEXT
    assert "Meet the developer" not in _texts(m)
    assert MEET_TEXT in _texts(m.pages["settings"])
    titles = []
    monkeypatch.setattr(AppDialog, "exec", lambda self: titles.append(self.windowTitle()) or 0)
    c.open_meet_developer()
    assert titles and "Meet the developer" not in titles[0]


# ------------------------------------------------------------------ Rating form link
FORM_VIEW = (
    "https://docs.google.com/forms/d/e/1FAIpQLSfy9fTZ1_6a--RNVXWhjSGpKekKtoTs308xgTDKavOpj_zUbg/viewform"
)


def test_rating_form_is_wired_and_maps_the_0_to_10_scale():
    from urllib.parse import parse_qs, urlsplit
    from kyenote import feedback
    assert feedback.rating_form_ready()
    assert feedback.RATING_FORM_URL == FORM_VIEW
    assert feedback.RATING_ENTRY_SCORE == "entry.1133297301"
    assert feedback.RATING_ENTRY_COMMENT == "entry.1318129008"
    assert feedback.rating_form_score(0) == 0
    assert feedback.rating_form_score(3.5) == 7
    assert feedback.rating_form_score(5) == 10
    url = feedback.rating_url(3.5, "test")
    assert url == (
        FORM_VIEW + "?usp=pp_url&entry.1133297301=7&entry.1318129008=test"
    )
    # empty comment is omitted; the email field is never prefilled
    empty = feedback.rating_url(5, "   ")
    parts = urlsplit(empty)
    q = parse_qs(parts.query, keep_blank_values=True)
    assert q["entry.1133297301"] == ["10"] and "entry.1318129008" not in q
    assert "entry.127359470" not in q and "entry.127359470" not in empty


def test_rating_form_encodes_unicode_and_newlines_and_stays_under_2000():
    from urllib.parse import parse_qs, unquote, urlsplit
    from kyenote import feedback
    comment = "Loved it — café\nनमस्ते"
    url = feedback.rating_url(4, comment)
    parts = urlsplit(url)
    q = parse_qs(parts.query)
    assert q["entry.1133297301"] == ["8"]
    assert q["entry.1318129008"] == [comment]
    # newlines and unicode are percent-encoded, not left raw and not as '+'
    raw_q = parts.query
    assert "%0A" in raw_q and "café" not in raw_q and "नमस्ते" not in raw_q
    assert "+" not in raw_q.split("entry.1318129008=")[1]
    assert unquote(q["entry.1318129008"][0]) == comment or q["entry.1318129008"] == [comment]
    long = ("x" * 80 + "你好") * 40
    trimmed = feedback.rating_url(1, long)
    assert len(trimmed) <= feedback.RATING_URL_MAX
    got = parse_qs(urlsplit(trimmed).query)["entry.1318129008"][0]
    assert got and got != long and long.startswith(got)


def test_rating_falls_back_to_email_when_the_form_is_not_configured(monkeypatch):
    from kyenote import feedback
    monkeypatch.setattr(feedback, "RATING_FORM_URL", "")
    monkeypatch.setattr(feedback, "RATING_ENTRY_SCORE", "")
    monkeypatch.setattr(feedback, "RATING_ENTRY_COMMENT", "")
    monkeypatch.setattr(feedback, "RATING_PREFILL_LINK", "")
    assert not feedback.rating_form_ready()
    assert feedback.rating_url(4.5, "nice").startswith("mailto:jpr7547@gmail.com")


def test_rating_prefill_link_is_parsed_when_explicit_ids_are_empty(monkeypatch):
    from urllib.parse import parse_qs, urlsplit
    from kyenote import feedback
    monkeypatch.setattr(feedback, "RATING_FORM_URL", "")
    monkeypatch.setattr(feedback, "RATING_ENTRY_SCORE", "")
    monkeypatch.setattr(feedback, "RATING_ENTRY_COMMENT", "")
    monkeypatch.setattr(feedback, "RATING_ENTRY_INFO", "")
    link = ("https://docs.google.com/forms/d/e/ABC/viewform?usp=pp_url"
            "&entry.111=4.5&entry.222=Great+app&entry.333=info")
    monkeypatch.setattr(feedback, "RATING_PREFILL_LINK", link)
    assert feedback.rating_form_config() == (
        "https://docs.google.com/forms/d/e/ABC/viewform", "entry.111", "entry.222", "entry.333")
    url = feedback.rating_url(3.5, "Too many steps")
    parts = urlsplit(url)
    q = parse_qs(parts.query)
    assert parts.netloc == "docs.google.com" and q["entry.111"] == ["7"]
    assert q["entry.222"] == ["Too many steps"] and "entry.333" in q
    monkeypatch.setattr(feedback, "RATING_PREFILL_LINK", "not a link")
    assert not feedback.rating_form_ready()


def test_send_rating_opens_the_form_and_falls_back_to_email_if_the_browser_fails(c, m, monkeypatch):
    from kyenote.ui import dialogs as dmod
    from kyenote.ui import send_mail as sm
    from kyenote import feedback
    monkeypatch.setattr(dmod, "confirm", lambda *a, **k: True)
    opened, notes = [], []
    monkeypatch.setattr(c, "_open_browser", lambda url, opened=opened: opened.append(url) or True)
    monkeypatch.setattr(c, "_toast", lambda text, kind="ok", notes=notes: notes.append(text))
    c._send_rating(3.5, "test")
    assert opened == [feedback.rating_url(3.5, "test")]
    assert any("Submit" in n for n in notes)

    opened.clear(); notes.clear(); seen = []
    class Fake:
        choice = "gmail"
        def gmail_url(self):
            return "https://mail.google.com/mail/?view=cm&to=jpr7547@gmail.com"
        mailto_url = "mailto:jpr7547@gmail.com"
    monkeypatch.setattr(c, "_open_browser", lambda url: False)
    monkeypatch.setattr(sm, "ask_send_mail", lambda *a, **k: seen.append(True) or Fake())
    c._send_rating(3.5, "test")
    assert seen and not opened


# ------------------------------------------------------------------ Examples are clearly examples
def test_snippet_examples_are_marked_as_examples_and_muted(c, m):
    lines = m.snippet_example_lines
    assert len(lines) == 2  # UI2 design: two example lines
    for line in lines:
        assert line.text().startswith("Example:") and "Whisper" in line.text()
        assert line.property("ky_role") == "muted"
    card = m.snippet_examples_card
    text = _texts(card)
    assert "Examples only (not set up)" in text
    c.settings.snippets = []
    m._rebuild_snippets()
    assert "add your own" in _texts(m.pages["dictionary"]).lower()


def test_empty_states_tell_new_users_to_add_their_own(c, m):
    c.settings.snippets = []
    c.settings.magic_words = []
    m._rebuild_snippets()
    m._rebuild_magic()
    page = _texts(m.pages["dictionary"])
    assert "No snippets yet. Add your own" in page
    assert "No custom Magic Words yet. Add your own" in page


def test_examples_are_never_saved_data(tmp_path):
    from kyenote.settings import Settings, load_settings
    s = Settings()
    assert s.snippets == [] and s.magic_words == []  # nothing pre-seeded for new users
    path = tmp_path / "settings.json"
    saved = [{"trigger": "my email", "expansion": "me@real.com", "created": 5.0}]
    magic = [{"keyword": "formal", "instruction": "make it formal", "created": 5.0}]
    path.write_text(json.dumps({"version": 2, "snippets": saved, "magic_words": magic}), encoding="utf-8")
    loaded = load_settings(path)
    assert loaded.snippets == saved and loaded.magic_words[0]["keyword"] == "formal"


# ------------------------------------------------------------------ Sidebar: one Dictation page
def test_sidebar_has_one_dictation_page_for_dictate_voice_edit_and_smart_write(m):
    from kyenote.ui.main_window import NAV_TOP
    keys = [k for k, *_ in NAV_TOP]
    assert keys == ["home", "dictation", "read", "history", "dictionary", "clipboard"]
    assert "edit" not in m.pages and "edit" not in m.nav_buttons
    inner = m.pages["dictation"].widget()
    for name in ("voice_edit_card", "edit_caps", "edit_stats", "smart_toggle", "smart_body", "language",
                 "script_checks", "style_checks", "emoji_btn", "rule_input", "dictate_test"):
        obj = getattr(m, name)
        assert inner.isAncestorOf(obj), name
    assert m.edit_test is m.dictate_test  # one shared test field
    from PySide6.QtWidgets import QPlainTextEdit
    assert len(inner.findChildren(QPlainTextEdit)) == 1
    assert [m.try_holds[k].text() for k in ("dictate", "edit", "smart")] == [
        "Hold to talk", "Hold to say your edit", "Hold to Smart Dictate"]


def test_old_voice_edit_links_open_the_dictation_page(m):
    for key in ("edit", "voice_edit", "smart", "smart_write"):
        m.show_section("home")
        m.show_section(key)
        assert m.stack.currentWidget() is m.pages["dictation"]
        assert m.nav_buttons["dictation"].styleSheet() != m.nav_buttons["home"].styleSheet()


def test_shared_box_holds_route_to_all_three_features(c, m, monkeypatch):
    calls = []
    monkeypatch.setattr(c, "_screen_hold", lambda kind, down: calls.append((kind, down)))
    m.dictate_test.setPlainText("hey can u send it")
    selected = {}
    for kind in ("dictate", "edit", "smart"):
        m.try_holds[kind].pressed.emit()
        selected[kind] = m.dictate_test.textCursor().hasSelection()
        m.try_holds[kind].released.emit()
    assert calls == [("dictate", True), ("dictate", False), ("edit", True), ("edit", False),
                     ("smart", True), ("smart", False)]
    assert selected["edit"]  # Voice Edit selects the text first when nothing is selected


def test_voice_edit_stats_and_shortcut_change_still_update(c, m):
    m.settings.edits_applied, m.settings.edits_undone = 3, 1
    m.set_history([])
    assert "3 edits applied" in m.edit_stats.text()
    m.settings.hotkeys["edit"] = ["ctrl", "shift", "e"]
    m.refresh_hotkeys()
    assert list(m.edit_caps._keys) == ["ctrl", "shift", "e"]
