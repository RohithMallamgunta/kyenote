import datetime as dt
import time

from kyenote.clipboard_store import add_entry, load_entries, save_entries
from kyenote.credentials import MemoryCredentialStore, mask
from kyenote.history import History
from kyenote.settings import Settings, load_settings, save_settings
from kyenote.snippets import expand_snippets
from kyenote.stats import estimate_rupees, streak, time_saved_seconds


def test_settings_round_trip_and_normalise(tmp_path):
    s = Settings(language="xx", script_mode="weird", tts_pace=9, undo_seconds=1)
    s.dictionary = [{"word": "Rohith", "sounds_like": ["Rohit"]}, {"word": "Ravi", "sounds_like": ["Rohit"]}]
    s.normalised()
    assert s.language == "auto" and s.script_mode == "codemix" and s.tts_pace == 2.0 and s.undo_seconds == 3
    # a sounds_like may belong to only one entry (Dictate returns 400 otherwise)
    all_sounds = [x for e in s.dictionary for x in e.get("sounds_like", [])]
    assert len(all_sounds) == len(set(x.lower() for x in all_sounds))
    path = tmp_path / "settings.json"
    save_settings(path, s)
    loaded = load_settings(path)
    assert loaded.dictionary == s.dictionary
    assert "key" not in path.read_text().lower().replace("hotkeys", "")


def test_style_and_vocabulary():
    s = Settings(style_preset="light", style_rules="Use ₹ for amounts")
    assert s.style() == {"preset": "light", "rules": "Use ₹ for amounts"}
    s.dictionary = [{"word": "Zentrix", "sounds_like": ["Centrix"]}]
    vocab = s.vocabulary()
    assert vocab[0] == {"word": "Zentrix", "sounds_like": ["Centrix"]}
    # The chosen trigger word is sent too, so Dictate spells it and Transformers fire.
    # v5: the default trigger is Whisper ("Kyenote" is no longer a trigger word).
    assert vocab[1]["word"] == "Whisper" and "wisper" in vocab[1]["sounds_like"]
    assert Settings().style() == {"preset": "clean"}


def test_snippets():
    snips = [{"trigger": "my email", "expansion": "rohith@example.com"}]
    # The trigger word (v5: Whisper only) is required and is not written.
    assert expand_snippets("Whisper, my email", snips, "Whisper") == "rohith@example.com"
    assert expand_snippets("Trigger my email", snips, "Trigger") == "Trigger my email"
    assert expand_snippets("Send it to my email.", snips, "Whisper") == "Send it to my email."
    assert expand_snippets("Kyenote my email", snips, "Kyenote") == "Kyenote my email"
    assert expand_snippets("myemailer", snips, "Whisper") == "myemailer"


def test_clipboard_store_ttl(tmp_path):
    path = tmp_path / "clipboard.json"
    entries = add_entry([], "one", "focus_changed", now=0)
    entries = add_entry(entries, "two", "send_failed", now=100)
    save_entries(path, entries)
    assert [e.text for e in load_entries(path, now=200)] == ["two", "one"]
    assert [e.text for e in load_entries(path, now=86_450)] == ["two"]


def test_history_retention(tmp_path):
    h = History(tmp_path / "h.json")
    old = h.add("dictation", "old", now=time.time() - 90_000)
    h.add("read", "recent")
    kept = h.add("dictation", "kept", now=time.time() - 90_000)
    h.toggle_saved(kept.id)
    h.prune("24h", "24h")
    texts = [e.text for e in h.entries]
    assert "old" not in texts and "recent" in texts and "kept" in texts
    h2 = History(tmp_path / "h.json")
    assert len(h2.entries) == 2
    assert old.id not in [e.id for e in h2.entries]


def test_stats():
    today = dt.date(2026, 11, 25)
    days = ["2026-11-23", "2026-11-24", "2026-11-25"]
    assert streak(days, today) == 3
    assert streak(["2026-11-23", "2026-11-24"], today) == 2
    assert streak(["2026-11-20"], today) == 0
    assert time_saved_seconds(40, 10) == 50
    s = Settings(usage_audio_seconds=600, usage_tts_chars_v4=1000)
    assert abs(estimate_rupees(s) - (5.0 + 2.0)) < 1e-6


def test_credentials_and_mask():
    store = MemoryCredentialStore()
    store.set("  sk_abcdefghijklmnop  ")
    assert store.get() == "sk_abcdefghijklmnop"
    m = mask(store.get())
    assert "abcdefghij" not in m and m
    store.delete()
    assert store.get() is None
