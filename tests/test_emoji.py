from kyenote.emoji import apply_spoken_emojis, search_entries


def test_fire_emoji_is_replaced():
    assert apply_spoken_emojis("that was fire emoji") == "that was 🔥"
    assert apply_spoken_emojis("emoji fire at the end") == "🔥 at the end"


def test_context_does_not_insert_emojis():
    # A sentence about fire or hearts should stay plain words.
    text = "The fire in the hearth was warm."
    assert apply_spoken_emojis(text) == text
    text = "I love this idea."
    assert apply_spoken_emojis(text) == text


def test_search_pins_favorites():
    rows = search_entries("fire", favorites=["🔥"])
    assert rows[0][1] == "🔥"
    assert rows[0][3] is True


def test_consecutive_emojis_sit_back_to_back():
    from kyenote.emoji import apply_spoken_emojis
    assert apply_spoken_emojis("Great job fire emoji, heart emoji and rocket emoji .") == "Great job 🔥❤️🚀"  # final round: no full stop after a final emoji
    assert apply_spoken_emojis("fire emoji fire emoji") == "🔥🔥"
    # "and" before ordinary words is kept; only "and" between emojis is dropped.
    assert apply_spoken_emojis("smile emoji and then we talk") == "😄 and then we talk"
    assert apply_spoken_emojis("sand and fire emoji") == "sand and 🔥"
    # Nothing is added when no emoji was spoken.
    assert apply_spoken_emojis("fire, heart and rocket.") == "fire, heart and rocket."


def test_recogniser_left_word_after_emoji_v4():
    from kyenote.emoji import apply_spoken_emojis
    assert apply_spoken_emojis("Great job team, 🔥, ❤️ emoji, and 🚀 emoji.") == "Great job team 🔥❤️🚀"
    assert apply_spoken_emojis("I love it, heart emoji") == "I love it ❤️"
    assert apply_spoken_emojis("Price is 5, 6 and 7.") == "Price is 5, 6 and 7."


def test_recogniser_emojis_get_tidied_v4():
    from kyenote.emoji import apply_spoken_emojis
    assert apply_spoken_emojis("Great job team! 🔥, ❤️, and 🚀.") == "Great job team! 🔥❤️🚀"
    assert apply_spoken_emojis("No emojis here, ok.") == "No emojis here, ok."
