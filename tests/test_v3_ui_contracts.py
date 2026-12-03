"""Source contracts for v3: every delete confirms, no dictionary test field,
Home shows three clipboard items, heatmap is daily usage.
"""

from pathlib import Path

from kyenote.transformers import expand_snippets

ROOT = Path(__file__).resolve().parent.parent
MAIN = (ROOT / "kyenote" / "ui" / "main_window.py").read_text(encoding="utf-8")


def test_dictionary_has_test_field_again():
    # v4: Rohith asked for the test field back (v3 had removed it).
    # Beta: the typed test became a dictate test (Hold to talk into the box).
    assert "self.dict_test = QPlainTextEdit()" in MAIN
    assert "_test_dictionary" in MAIN
    # The two-field spelling dialog is present.
    assert "Heard as" in MAIN
    assert "Should be" in MAIN


def test_home_clipboard_is_capped_at_three():
    assert "self.clip_entries[:3]" in MAIN or "preview = self.clip_entries[:3]" in MAIN
    assert "show_section(\"clipboard\")" in MAIN


def test_heatmap_is_daily_usage_minutes():
    assert "Daily usage" in MAIN
    assert "day_seconds" in MAIN
    assert "gesture writing" not in MAIN.lower()


def test_every_delete_handler_confirms():
    # Methods that delete user data must call confirm_delete (or confirm for uninstall).
    required = (
        "_delete_dict",
        "_delete_snip",
        "_delete_magic",
        "_confirm_clip_delete",
        "_confirm_delete_model",
        "_delete_rule",
        "_cleanup_dialog",
        "_delete_pronunciation",
    )
    for name in required:
        start = MAIN.index(f"def {name}(")
        end = MAIN.find("\n    def ", start + 1)
        body = MAIN[start:end]
        assert "confirm_delete" in body or "confirm(" in body, f"{name} is missing a confirmation"


def test_snippet_expansion_inserts_only_the_expansion():
    snippets = [{"trigger": "my email", "expansion": "user@xyzmail.com"}]
    assert expand_snippets("Whisper my email", snippets, "Whisper") == "user@xyzmail.com"
    leftover = expand_snippets("Whisper my email please", snippets, "Whisper")
    assert "Whisper" not in leftover
    assert leftover.startswith("user@xyzmail.com")
    # Without the trigger, the spoken words stay put.
    assert expand_snippets("send my email later", snippets, "Kyenote") == "send my email later"
