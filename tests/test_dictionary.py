from kyenote.dictionary import apply_corrections, migrate_entry, new_entry, vocabulary, word_diffs


def test_spelling_pair_and_word_apply():
    entries = [
        new_entry("spelling", misspelling="btw", correction="by the way"),
        new_entry("word", word="Rohith", sounds_like=["Rohit"]),
        new_entry("word", word="Kyenote", sounds_like=["Kion day"]),
    ]
    text, n = apply_corrections("btw, Rohit will demo Kion day tomorrow.", entries)
    assert "by the way" in text
    assert "Rohith" in text
    assert "Kyenote" in text
    assert n >= 3
    vocab = vocabulary(entries)
    words = {v["word"] for v in vocab}
    assert {"by the way", "Rohith", "Kyenote"} <= words or {"Rohith", "Kyenote"} <= words
    # sounds_like unique across entries
    sounds = [s for v in vocab for s in v.get("sounds_like", [])]
    assert len(sounds) == len({s.casefold() for s in sounds})


def test_word_diffs_detect_manual_correction():
    diffs = word_diffs("Thanks Rohit, see you Friday.", "Thanks Rohith, see you Friday.")
    assert ("Rohit", "Rohith") in diffs


def test_migrate_legacy_dictionary():
    e = migrate_entry({"word": "Rohith", "sounds_like": ["Rohit"]})
    assert e["kind"] == "word" and e["word"] == "Rohith"
    e = migrate_entry({"from": "btw", "to": "by the way", "kind": "spelling"})
    assert e["kind"] == "spelling"


def _assert_valid_sarvam_vocab(vocab: list[dict]) -> None:
    """Sarvam Dictate limits: ≤1000 entries, word and each form ≤64 chars, ≤5 sounds_like,
    each form belongs to only one word (case-insensitive)."""
    from kyenote.dictionary import VOCAB_MAX_ENTRIES, VOCAB_MAX_SOUNDS, VOCAB_MAX_WORD_LEN

    assert len(vocab) <= VOCAB_MAX_ENTRIES
    seen_words, seen_sounds = set(), set()
    for item in vocab:
        word = item["word"]
        assert 1 <= len(word) <= VOCAB_MAX_WORD_LEN
        assert word.casefold() not in seen_words
        seen_words.add(word.casefold())
        sounds = item.get("sounds_like") or []
        assert len(sounds) <= VOCAB_MAX_SOUNDS
        for form in sounds:
            assert 1 <= len(form) <= VOCAB_MAX_WORD_LEN
            assert form.casefold() != word.casefold()
            assert form.casefold() not in seen_sounds
            seen_sounds.add(form.casefold())


def test_fresh_install_vocabulary_is_within_sarvam_limits():
    """Rohith's first-run 400: empty dictionary, default Kyenote trigger used to send 6 aliases."""
    from kyenote.dictionary import VOCAB_MAX_SOUNDS
    from kyenote.settings import Settings
    from kyenote.transformers import trigger_aliases

    leftover = [a for a in trigger_aliases("Whisper") if a.casefold() != "whisper"]
    assert leftover  # v5: Whisper's spellings (fewer than the old Murmur list)

    vocab = Settings().vocabulary()
    _assert_valid_sarvam_vocab(vocab)
    assert vocab[0]["word"] == "Whisper"  # v5 default trigger
    assert 1 <= len(vocab[0]["sounds_like"]) <= VOCAB_MAX_SOUNDS
    # Setup collects a first name, but that name is not sent as vocabulary.
    named = Settings(first_name="Rohith", onboarding_complete=True)
    _assert_valid_sarvam_vocab(named.vocabulary())
    assert all(item["word"] != "Rohith" for item in named.vocabulary())


def test_vocabulary_caps_sounds_like_at_five_and_dedupes():
    from kyenote.dictionary import new_entry, vocabulary

    ten = [f"alt{i}" for i in range(10)]
    entries = [new_entry("word", word="Taxoryn", sounds_like=ten)]
    # new_entry itself caps so the saved entry never holds 6+
    assert entries[0]["sounds_like"] == ten[:5]

    # A raw saved entry with 10 forms (and case duplicates) is trimmed when building the request.
    raw = [{"word": "Velqora", "sounds_like": [
        "Belkora", "belkora", "VELQORA", "Belkora Fiber", "Velcora", "Welkora",
        "Velkora", "Belqora", "extra", "another",
    ]}]
    vocab = vocabulary(raw)
    _assert_valid_sarvam_vocab(vocab)
    assert vocab[0]["word"] == "Velqora"
    assert vocab[0]["sounds_like"] == ["Belkora", "Belkora Fiber", "Velcora", "Welkora", "Velkora"]


def test_spelling_entry_merging_misspelling_and_sounds_stays_at_five():
    from kyenote.dictionary import migrate_entry, new_entry, vocabulary

    extras = ["form1", "form2", "form3", "form4", "form5"]
    entry = new_entry("spelling", misspelling="teh", correction="the", sounds_like=extras)
    assert entry["word"] == "the"
    assert entry["misspelling"] == "teh"
    assert entry["sounds_like"] == ["teh", "form1", "form2", "form3", "form4"]
    _assert_valid_sarvam_vocab(vocabulary([entry]))

    migrated = migrate_entry({
        "kind": "spelling", "word": "the", "misspelling": "teh",
        "correction": "the", "sounds_like": extras,
    })
    assert migrated["word"] == "the"
    assert migrated["sounds_like"] == ["teh", "form1", "form2", "form3", "form4"]


def test_load_settings_trims_sounds_like_without_dropping_the_word(tmp_path):
    import json
    from kyenote.settings import load_settings

    path = tmp_path / "settings.json"
    path.write_text(json.dumps({
        "dictionary": [{
            "kind": "word",
            "word": "Rohith",
            "sounds_like": ["Rohit", "Ro hith", "Rohithh", "Rohat", "Rohithh", "Rooth", "Rohith"],
        }],
    }), encoding="utf-8")
    loaded = load_settings(path)
    entry = next(e for e in loaded.dictionary if e["word"] == "Rohith")
    assert entry["sounds_like"] == ["Rohit", "Ro hith", "Rohithh", "Rohat", "Rooth"]
    _assert_valid_sarvam_vocab(loaded.vocabulary())


def test_vocabulary_other_sarvam_limits():
    from kyenote.dictionary import VOCAB_MAX_ENTRIES, VOCAB_MAX_WORD_LEN, vocabulary
    from kyenote.settings import Settings

    long = "W" * 80
    vocab = vocabulary([{"word": long, "sounds_like": ["S" * 80, "short"]}])
    _assert_valid_sarvam_vocab(vocab)
    assert vocab[0]["word"] == "W" * VOCAB_MAX_WORD_LEN
    assert vocab[0]["sounds_like"][0] == "S" * VOCAB_MAX_WORD_LEN

    many = [{"word": f"Term{i}"} for i in range(VOCAB_MAX_ENTRIES + 50)]
    s = Settings(dictionary=many)
    built = s.vocabulary()
    _assert_valid_sarvam_vocab(built)
    assert len(built) == VOCAB_MAX_ENTRIES
    assert built[-1]["word"] == "Whisper"  # trigger still fits, dictionary was capped at 999


def test_sounds_like_limit_message_for_dictionary_ui():
    from kyenote.dictionary import SOUNDS_LIKE_LIMIT_MESSAGE, sounds_like_too_many

    assert not sounds_like_too_many(["a", "b", "c", "d", "e"])
    assert sounds_like_too_many(["a", "b", "c", "d", "e", "f"])
    assert not sounds_like_too_many(["a", "A", "a ", "b", "c", "d", "e"])  # five unique
    assert "up to 5" in SOUNDS_LIKE_LIMIT_MESSAGE.lower()
    # The add/edit dialogs must use the validator, not silently save a sixth form.
    from pathlib import Path
    src = Path("kyenote/ui/main_window.py").read_text(encoding="utf-8")
    assert src.count("validate=self._sounds_like_problem") >= 2
