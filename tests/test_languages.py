from kyenote.languages import default_voice_for, voice_language_tag, voices_for


def test_telugu_voices_are_telugu_only():
    voices = voices_for("te-IN", "bulbul:v4-flash")
    assert voices
    assert all(voice_language_tag(v) == "te" for v in voices)
    assert voice_language_tag(default_voice_for("te-IN")) == "te"


def test_tamil_and_hindi_defaults_match_language():
    assert voice_language_tag(default_voice_for("ta-IN")) == "ta"
    assert voice_language_tag(default_voice_for("hi-IN")) in ("hi", "enhi")
