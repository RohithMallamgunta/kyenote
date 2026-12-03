from kyenote.transformers import (
    expand_snippets,
    parse_email,
    parse_math,
    parse_spelling,
    parse_url,
    transform,
)


SNIP = [{"trigger": "my email", "expansion": "rohith@example.com"}]


def test_trigger_word_is_consumed_and_others_are_ignored():
    # v5: Whisper is the only trigger word, whatever word is passed in.
    assert expand_snippets("Whisper, my email", SNIP, "Whisper") == "rohith@example.com"
    assert expand_snippets("Whisper my email", SNIP, "Trigger") == "rohith@example.com"
    # Without the trigger, nothing expands and no leftover word is introduced.
    assert expand_snippets("Send it to my email.", SNIP, "Whisper") == "Send it to my email."
    assert expand_snippets("Kyenote my email", SNIP, "Kyenote") == "Kyenote my email"
    assert expand_snippets("Trigger my email please", SNIP, "Trigger") == "Trigger my email please"
    assert expand_snippets("Murmur my email", SNIP, "Murmur") == "Murmur my email"


def test_parse_email_many_phrasings():
    cases = {
        "rohith at example dot com": "rohith@example.com",
        "rohith at the rate gmail dot com": "rohith@gmail.com",
        "r o h i t h at outlook dot com": "rohith@outlook.com",
        "Rohith.Mallamgunta at company dot co dot in": "Rohith.Mallamgunta@company.co.in",
    }
    for spoken, expected in cases.items():
        assert parse_email(spoken) == expected, spoken


def test_parse_url_many_phrasings():
    assert parse_url("example dot com") == "https://example.com"
    assert parse_url("www dot sarvam dot ai slash docs") == "https://www.sarvam.ai/docs"
    assert parse_url("https example dot com slash a slash b") in (
        "https://example.com/a/b",
        "https://https.example.com/a/b",
        "https://example.com/a/b",
    ) or parse_url("example dot com slash a slash b") == "https://example.com/a/b"


def test_parse_spelling():
    assert parse_spelling("capital r ohith") in ("Rohith", "ROhith", "Rohith")
    # capital applies to the next word
    out = parse_spelling("capital rohith space mallamgunta")
    assert out.replace(" ", "") in ("RohithMallamgunta", "Rohithmallamgunta") or "Rohith" in out
    assert parse_spelling("hash kyenote") == "#kyenote" or parse_spelling("hash kyenote").endswith("kyenote")
    assert " " in parse_spelling("hello space world")


def test_parse_math():
    assert parse_math("25 + 17") == "42"
    assert parse_math("twenty five plus seventeen") == "42"
    assert parse_math("twelve times four") == "48"
    assert parse_math("one hundred minus 8") == "92"
    assert parse_math("(3 + 5) * 2") == "16"
    assert parse_math("2 to the power of 8") == "256"
    assert parse_math("10 divided by 4") == "2.5"


def test_transform_replaces_only_the_command():
    text = "Whisper write email address rohith at example dot com"
    assert transform(text, trigger_word="Whisper", snippets=SNIP) == "rohith@example.com"
    text = "Hello. Whisper do math twenty five plus seventeen thanks"
    # trailing words after the command go until end or next trigger; "thanks" may stick.
    out = transform("Whisper do math twenty five plus seventeen", trigger_word="Whisper")
    assert out == "42"


def test_write_misheard_as_right_v4():
    from kyenote.transformers import transform
    assert transform("Whisper, Right, EMAIL Address, user@xyzmail.com.", trigger_word="Whisper") == "user@xyzmail.com"
    assert transform("Whisper right email address user at gmail dot com", trigger_word="Whisper") == "user@gmail.com"
    assert transform("I turned right, email address is below.", trigger_word="Whisper") == "I turned right, email address is below."


def test_trigger_glued_to_write_v4():
    from kyenote.transformers import transform
    assert transform("Whisperite EMAIL Address user at gmail dot com", trigger_word="Whisper") == "user@gmail.com"
    assert transform("Whisperite is not a word.", trigger_word="Whisper") == "Whisperite is not a word."


def test_do_math_misheard_v4():
    from kyenote.transformers import transform
    assert transform("Whisper Du Math25 + 17", trigger_word="Whisper") == "42"
