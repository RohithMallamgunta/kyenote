"""Spoken emoji names. Only an explicit name such as 'fire emoji' is replaced.

Kyenote never inserts an emoji because of the topic or tone of the sentence.
"""

from __future__ import annotations

# (spoken name without the trailing word "emoji", character, group)
# The user says "<name> emoji", e.g. "fire emoji" -> 🔥
EMOJI_CATALOG: list[tuple[str, str, str]] = [
    # smileys
    ("grinning face", "😀", "Smileys"),
    ("smiling face", "🙂", "Smileys"),
    ("smile", "😄", "Smileys"),
    ("laugh", "😂", "Smileys"),
    ("tears of joy", "😂", "Smileys"),
    ("wink", "😉", "Smileys"),
    ("blush", "😊", "Smileys"),
    ("heart eyes", "😍", "Smileys"),
    ("star struck", "🤩", "Smileys"),
    ("thinking", "🤔", "Smileys"),
    ("neutral face", "😐", "Smileys"),
    ("rolling eyes", "🙄", "Smileys"),
    ("smirk", "😏", "Smileys"),
    ("sleep", "😴", "Smileys"),
    ("relieved", "😌", "Smileys"),
    ("sunglasses", "😎", "Smileys"),
    ("partying face", "🥳", "Smileys"),
    ("sad", "😢", "Smileys"),
    ("cry", "😢", "Smileys"),
    ("loud cry", "😭", "Smileys"),
    ("angry", "😠", "Smileys"),
    ("rage", "😡", "Smileys"),
    ("scream", "😱", "Smileys"),
    ("shocked", "😲", "Smileys"),
    ("wow", "😮", "Smileys"),
    ("confused", "😕", "Smileys"),
    ("worried", "😟", "Smileys"),
    ("fearful", "😨", "Smileys"),
    ("cold sweat", "😰", "Smileys"),
    ("dizzy face", "😵", "Smileys"),
    ("exploding head", "🤯", "Smileys"),
    ("mind blown", "🤯", "Smileys"),
    ("zipper mouth", "🤐", "Smileys"),
    ("shush", "🤫", "Smileys"),
    ("hug", "🤗", "Smileys"),
    ("thinking face", "🤔", "Smileys"),
    ("upside down face", "🙃", "Smileys"),
    ("slight smile", "🙂", "Smileys"),
    ("innocent", "😇", "Smileys"),
    ("halo", "😇", "Smileys"),
    ("nerd", "🤓", "Smileys"),
    ("monocle", "🧐", "Smileys"),
    ("money face", "🤑", "Smileys"),
    ("sick", "🤒", "Smileys"),
    ("nauseated", "🤢", "Smileys"),
    ("vomit", "🤮", "Smileys"),
    ("hot face", "🥵", "Smileys"),
    ("cold face", "🥶", "Smileys"),
    ("woozy", "🥴", "Smileys"),
    ("pleading", "🥺", "Smileys"),
    ("cowboy", "🤠", "Smileys"),
    ("clown", "🤡", "Smileys"),
    ("ghost", "👻", "Smileys"),
    ("skull", "💀", "Smileys"),
    ("poop", "💩", "Smileys"),
    ("robot", "🤖", "Smileys"),
    ("alien", "👽", "Smileys"),
    ("see no evil", "🙈", "Smileys"),
    ("hear no evil", "🙉", "Smileys"),
    ("speak no evil", "🙊", "Smileys"),
    # gestures / people
    ("thumbs up", "👍", "Gestures"),
    ("thumbs down", "👎", "Gestures"),
    ("ok hand", "👌", "Gestures"),
    ("peace", "✌️", "Gestures"),
    ("victory", "✌️", "Gestures"),
    ("crossed fingers", "🤞", "Gestures"),
    ("love you gesture", "🤟", "Gestures"),
    ("rock on", "🤘", "Gestures"),
    ("call me", "🤙", "Gestures"),
    ("wave", "👋", "Gestures"),
    ("clap", "👏", "Gestures"),
    ("raised hands", "🙌", "Gestures"),
    ("folded hands", "🙏", "Gestures"),
    ("pray", "🙏", "Gestures"),
    ("thank you", "🙏", "Gestures"),
    ("namaste hands", "🙏", "Gestures"),
    ("flex", "💪", "Gestures"),
    ("muscle", "💪", "Gestures"),
    ("point up", "☝️", "Gestures"),
    ("point down", "👇", "Gestures"),
    ("point left", "👈", "Gestures"),
    ("point right", "👉", "Gestures"),
    ("raised hand", "✋", "Gestures"),
    ("high five", "✋", "Gestures"),
    ("fist", "✊", "Gestures"),
    ("fist bump", "👊", "Gestures"),
    ("left fist bump", "🤛", "Gestures"),
    ("right fist bump", "🤜", "Gestures"),
    ("palms up", "🤲", "Gestures"),
    ("handshake", "🤝", "Gestures"),
    ("writing hand", "✍️", "Gestures"),
    ("selfie", "🤳", "Gestures"),
    ("nail polish", "💅", "Gestures"),
    ("eyes", "👀", "Gestures"),
    ("eye", "👁️", "Gestures"),
    ("tongue", "👅", "Gestures"),
    ("mouth", "👄", "Gestures"),
    ("brain", "🧠", "Gestures"),
    # hearts / love
    ("heart", "❤️", "Hearts"),
    ("red heart", "❤️", "Hearts"),
    ("orange heart", "🧡", "Hearts"),
    ("yellow heart", "💛", "Hearts"),
    ("green heart", "💚", "Hearts"),
    ("blue heart", "💙", "Hearts"),
    ("purple heart", "💜", "Hearts"),
    ("black heart", "🖤", "Hearts"),
    ("white heart", "🤍", "Hearts"),
    ("brown heart", "🤎", "Hearts"),
    ("sparkling heart", "💖", "Hearts"),
    ("two hearts", "💕", "Hearts"),
    ("beating heart", "💓", "Hearts"),
    ("broken heart", "💔", "Hearts"),
    ("heart exclamation", "❣️", "Hearts"),
    ("heart on fire", "❤️‍🔥", "Hearts"),
    ("kiss", "😘", "Hearts"),
    ("kiss mark", "💋", "Hearts"),
    ("love letter", "💌", "Hearts"),
    # celebration / symbols
    ("fire", "🔥", "Symbols"),
    ("hundred", "💯", "Symbols"),
    ("hundred points", "💯", "Symbols"),
    ("star", "⭐", "Symbols"),
    ("glowing star", "🌟", "Symbols"),
    ("sparkles", "✨", "Symbols"),
    ("zap", "⚡", "Symbols"),
    ("lightning", "⚡", "Symbols"),
    ("boom", "💥", "Symbols"),
    ("collision", "💥", "Symbols"),
    ("check", "✅", "Symbols"),
    ("check mark", "✅", "Symbols"),
    ("cross mark", "❌", "Symbols"),
    ("x", "❌", "Symbols"),
    ("warning", "⚠️", "Symbols"),
    ("question", "❓", "Symbols"),
    ("exclamation", "❗", "Symbols"),
    ("plus", "➕", "Symbols"),
    ("minus", "➖", "Symbols"),
    ("recycling", "♻️", "Symbols"),
    ("peace symbol", "☮️", "Symbols"),
    ("radioactive", "☢️", "Symbols"),
    ("new", "🆕", "Symbols"),
    ("ok", "🆗", "Symbols"),
    ("cool", "🆒", "Symbols"),
    ("free", "🆓", "Symbols"),
    ("prohibited", "🚫", "Symbols"),
    ("no entry", "⛔", "Symbols"),
    ("bell", "🔔", "Symbols"),
    ("mute", "🔇", "Symbols"),
    ("speech balloon", "💬", "Symbols"),
    ("thought balloon", "💭", "Symbols"),
    ("light bulb", "💡", "Symbols"),
    ("bulb", "💡", "Symbols"),
    ("lock", "🔒", "Symbols"),
    ("unlock", "🔓", "Symbols"),
    ("key", "🔑", "Symbols"),
    ("link", "🔗", "Symbols"),
    ("hourglass", "⌛", "Symbols"),
    ("alarm clock", "⏰", "Symbols"),
    ("watch", "⌚", "Symbols"),
    ("calendar", "📅", "Symbols"),
    ("pin", "📌", "Symbols"),
    ("paperclip", "📎", "Symbols"),
    ("envelope", "✉️", "Symbols"),
    ("email", "📧", "Symbols"),
    ("inbox", "📥", "Symbols"),
    ("package", "📦", "Symbols"),
    ("gift", "🎁", "Symbols"),
    ("balloon", "🎈", "Symbols"),
    ("party popper", "🎉", "Symbols"),
    ("tada", "🎉", "Symbols"),
    ("confetti", "🎊", "Symbols"),
    ("trophy", "🏆", "Symbols"),
    ("medal", "🏅", "Symbols"),
    ("first place", "🥇", "Symbols"),
    ("second place", "🥈", "Symbols"),
    ("third place", "🥉", "Symbols"),
    ("target", "🎯", "Symbols"),
    ("dice", "🎲", "Symbols"),
    ("puzzle", "🧩", "Symbols"),
    ("game die", "🎲", "Symbols"),
    ("magic wand", "🪄", "Symbols"),
    # nature / weather
    ("sun", "☀️", "Nature"),
    ("moon", "🌙", "Nature"),
    ("full moon", "🌕", "Nature"),
    ("cloud", "☁️", "Nature"),
    ("rain", "🌧️", "Nature"),
    ("snow", "❄️", "Nature"),
    ("snowflake", "❄️", "Nature"),
    ("umbrella", "☔", "Nature"),
    ("rainbow", "🌈", "Nature"),
    ("earth", "🌍", "Nature"),
    ("globe", "🌍", "Nature"),
    ("tree", "🌳", "Nature"),
    ("evergreen tree", "🌲", "Nature"),
    ("flower", "🌸", "Nature"),
    ("rose", "🌹", "Nature"),
    ("tulip", "🌷", "Nature"),
    ("sunflower", "🌻", "Nature"),
    ("leaf", "🍃", "Nature"),
    ("four leaf clover", "🍀", "Nature"),
    ("clover", "🍀", "Nature"),
    ("seedling", "🌱", "Nature"),
    ("dog", "🐶", "Nature"),
    ("cat", "🐱", "Nature"),
    ("mouse", "🐭", "Nature"),
    ("rabbit", "🐰", "Nature"),
    ("fox", "🦊", "Nature"),
    ("bear", "🐻", "Nature"),
    ("panda", "🐼", "Nature"),
    ("koala", "🐨", "Nature"),
    ("tiger", "🐯", "Nature"),
    ("lion", "🦁", "Nature"),
    ("cow", "🐮", "Nature"),
    ("pig", "🐷", "Nature"),
    ("frog", "🐸", "Nature"),
    ("monkey", "🐵", "Nature"),
    ("chicken", "🐔", "Nature"),
    ("penguin", "🐧", "Nature"),
    ("bird", "🐦", "Nature"),
    ("eagle", "🦅", "Nature"),
    ("owl", "🦉", "Nature"),
    ("bee", "🐝", "Nature"),
    ("bug", "🐛", "Nature"),
    ("butterfly", "🦋", "Nature"),
    ("unicorn", "🦄", "Nature"),
    ("dragon", "🐉", "Nature"),
    ("dragon face", "🐲", "Nature"),
    ("whale", "🐳", "Nature"),
    ("dolphin", "🐬", "Nature"),
    ("fish", "🐟", "Nature"),
    ("octopus", "🐙", "Nature"),
    ("turtle", "🐢", "Nature"),
    ("snake", "🐍", "Nature"),
    # food
    ("apple", "🍎", "Food"),
    ("green apple", "🍏", "Food"),
    ("banana", "🍌", "Food"),
    ("grapes", "🍇", "Food"),
    ("strawberry", "🍓", "Food"),
    ("watermelon", "🍉", "Food"),
    ("lemon", "🍋", "Food"),
    ("peach", "🍑", "Food"),
    ("cherries", "🍒", "Food"),
    ("mango", "🥭", "Food"),
    ("pineapple", "🍍", "Food"),
    ("coconut", "🥥", "Food"),
    ("avocado", "🥑", "Food"),
    ("carrot", "🥕", "Food"),
    ("corn", "🌽", "Food"),
    ("broccoli", "🥦", "Food"),
    ("bread", "🍞", "Food"),
    ("cheese", "🧀", "Food"),
    ("egg", "🥚", "Food"),
    ("bacon", "🥓", "Food"),
    ("hamburger", "🍔", "Food"),
    ("burger", "🍔", "Food"),
    ("fries", "🍟", "Food"),
    ("pizza", "🍕", "Food"),
    ("hot dog", "🌭", "Food"),
    ("taco", "🌮", "Food"),
    ("burrito", "🌯", "Food"),
    ("sandwich", "🥪", "Food"),
    ("spaghetti", "🍝", "Food"),
    ("ramen", "🍜", "Food"),
    ("sushi", "🍣", "Food"),
    ("bento", "🍱", "Food"),
    ("rice", "🍚", "Food"),
    ("curry", "🍛", "Food"),
    ("salad", "🥗", "Food"),
    ("popcorn", "🍿", "Food"),
    ("cookie", "🍪", "Food"),
    ("cake", "🎂", "Food"),
    ("birthday cake", "🎂", "Food"),
    ("cupcake", "🧁", "Food"),
    ("doughnut", "🍩", "Food"),
    ("donut", "🍩", "Food"),
    ("chocolate", "🍫", "Food"),
    ("candy", "🍬", "Food"),
    ("ice cream", "🍦", "Food"),
    ("coffee", "☕", "Food"),
    ("tea", "🍵", "Food"),
    ("beer", "🍺", "Food"),
    ("wine", "🍷", "Food"),
    ("cocktail", "🍸", "Food"),
    ("tropical drink", "🍹", "Food"),
    ("bottle", "🍾", "Food"),
    ("milk", "🥛", "Food"),
    ("water", "💧", "Food"),
    ("droplet", "💧", "Food"),
    # travel / objects
    ("car", "🚗", "Travel"),
    ("taxi", "🚕", "Travel"),
    ("bus", "🚌", "Travel"),
    ("train", "🚆", "Travel"),
    ("metro", "🚇", "Travel"),
    ("airplane", "✈️", "Travel"),
    ("plane", "✈️", "Travel"),
    ("rocket", "🚀", "Travel"),
    ("bicycle", "🚲", "Travel"),
    ("scooter", "🛵", "Travel"),
    ("ship", "🚢", "Travel"),
    ("boat", "⛵", "Travel"),
    ("house", "🏠", "Travel"),
    ("office", "🏢", "Travel"),
    ("hospital", "🏥", "Travel"),
    ("school", "🏫", "Travel"),
    ("bank", "🏦", "Travel"),
    ("church", "⛪", "Travel"),
    ("tent", "⛺", "Travel"),
    ("map", "🗺️", "Travel"),
    ("luggage", "🧳", "Travel"),
    ("phone", "📱", "Objects"),
    ("mobile phone", "📱", "Objects"),
    ("laptop", "💻", "Objects"),
    ("computer", "💻", "Objects"),
    ("keyboard", "⌨️", "Objects"),
    ("battery", "🔋", "Objects"),
    ("camera", "📷", "Objects"),
    ("video camera", "📹", "Objects"),
    ("tv", "📺", "Objects"),
    ("radio", "📻", "Objects"),
    ("microphone", "🎤", "Objects"),
    ("headphone", "🎧", "Objects"),
    ("speaker", "🔊", "Objects"),
    ("book", "📖", "Objects"),
    ("books", "📚", "Objects"),
    ("notebook", "📓", "Objects"),
    ("memo", "📝", "Objects"),
    ("pencil", "✏️", "Objects"),
    ("pen", "🖊️", "Objects"),
    ("briefcase", "💼", "Objects"),
    ("folder", "📁", "Objects"),
    ("chart", "📊", "Objects"),
    ("money bag", "💰", "Objects"),
    ("money", "💰", "Objects"),
    ("yen", "💴", "Objects"),
    ("dollar", "💵", "Objects"),
    ("credit card", "💳", "Objects"),
    ("gem", "💎", "Objects"),
    ("diamond", "💎", "Objects"),
    ("hammer", "🔨", "Objects"),
    ("wrench", "🔧", "Objects"),
    ("gear", "⚙️", "Objects"),
    ("magnet", "🧲", "Objects"),
    ("bomb", "💣", "Objects"),
    ("pill", "💊", "Objects"),
    ("syringe", "💉", "Objects"),
    ("soap", "🧼", "Objects"),
    ("toilet", "🚽", "Objects"),
    ("shower", "🚿", "Objects"),
    ("bed", "🛏️", "Objects"),
    ("door", "🚪", "Objects"),
    ("chair", "🪑", "Objects"),
    ("lamp", "💡", "Objects"),
    # flags / India-relevant
    ("india flag", "🇮🇳", "Flags"),
    ("indian flag", "🇮🇳", "Flags"),
    ("us flag", "🇺🇸", "Flags"),
    ("uk flag", "🇬🇧", "Flags"),
    ("white flag", "🏳️", "Flags"),
    ("black flag", "🏴", "Flags"),
    ("chequered flag", "🏁", "Flags"),
    ("triangular flag", "🚩", "Flags"),
    # sports
    ("football", "⚽", "Sports"),
    ("soccer", "⚽", "Sports"),
    ("cricket", "🏏", "Sports"),
    ("basketball", "🏀", "Sports"),
    ("tennis", "🎾", "Sports"),
    ("cricket bat", "🏏", "Sports"),
    ("running", "🏃", "Sports"),
    ("swimming", "🏊", "Sports"),
    ("yoga", "🧘", "Sports"),
    ("gym", "🏋️", "Sports"),
]


def _norm(name: str) -> str:
    return " ".join((name or "").casefold().replace("-", " ").replace("_", " ").split())


# Longest names first so "red heart emoji" wins over "heart emoji".
_SORTED = sorted(EMOJI_CATALOG, key=lambda item: -len(item[0]))
_BY_NAME = {}
for _name, _char, _group in EMOJI_CATALOG:
    _BY_NAME.setdefault(_norm(_name), (_char, _name, _group))


def all_entries() -> list[tuple[str, str, str]]:
    """Unique (display name, character, group). Every spoken name is listed, so the
    guide stays in sync with what “<name> emoji” actually types. First listing of a
    name wins if a name were repeated."""
    seen: set[str] = set()
    rows: list[tuple[str, str, str]] = []
    for name, char, group in EMOJI_CATALOG:
        key = _norm(name)
        if not key or key in seen:
            continue
        seen.add(key)
        rows.append((name, char, group))
    return rows


def strip_vs(char: str) -> str:
    """Drop emoji variation selectors so ❤ and ❤️ compare equal."""
    return (char or "").replace("\ufe0f", "").replace("\ufe0e", "")


def character_for(name: str) -> str | None:
    found = _BY_NAME.get(_norm(name))
    return found[0] if found else None


def apply_spoken_emojis(text: str) -> str:
    """Replace '<name> emoji' (and 'emoji <name>') with the character itself.

    The words of the name are consumed. Nothing is added unless those words
    were actually spoken.
    """
    if not text:
        return text
    import re

    result = text
    # "<name> emoji"
    for name, char, _group in _SORTED:
        pattern = re.compile(rf"(?<!\w){re.escape(name)}\s+emoji(?!\w)", re.IGNORECASE)
        result = pattern.sub(char, result)
    # "emoji <name>" as a secondary spoken form. Not after "the/an/my…": "open the emoji
    # keyboard" is talk about emojis, not a request for ⌨️.
    determiner = re.compile(r"(?:^|\W)(?:the|a|an|this|that|these|those|my|your|our|his|her|their|its)\s+$",
                            re.IGNORECASE)

    def secondary(match, char):
        if determiner.search(match.string[:match.start()]):
            return match.group(0)
        return char

    for name, char, _group in _SORTED:
        pattern = re.compile(rf"(?<!\w)emoji\s+{re.escape(name)}(?!\w)", re.IGNORECASE)
        result = pattern.sub(lambda m, c=char: secondary(m, c), result)
    # The recogniser sometimes writes the emoji itself but leaves the word: "❤️ emoji".
    e = _emoji_alternation()
    result = re.sub(rf"({e})\s*emoji(?!\w)", r"\1", result, flags=re.IGNORECASE)
    # Tidy whenever emojis are present: they only appear in a dictation because they
    # were spoken (either we converted the words or the recogniser already did).
    if result != text or re.search(e, result):
        result = tidy_emoji_runs(result)
        # An emoji is never preceded by a comma in writing: "team, 🔥❤️" -> "team 🔥❤️".
        result = re.sub(rf"(\w)\s*,\s*(?={e})", r"\1 ", result)
        result = strip_period_after_final_emoji(result)
    return result


def strip_period_after_final_emoji(text: str) -> str:
    """A take that ends with emoji(s) gets no full stop after them: "😉👏." -> "😉👏".
    "!" and "?" stay (the speaker chose those)."""
    import re

    if not text:
        return text
    e = _emoji_alternation()
    return re.sub(rf"({e})[\s\u200d\ufe0f]*[.\u0964]+\s*$", r"\1", text)


def _emoji_alternation() -> str:
    import re

    global _EMOJI_RE
    if _EMOJI_RE is None:
        chars = sorted({c for _n, c, _g in _SORTED}, key=len, reverse=True)
        _EMOJI_RE = "(?:" + "|".join(re.escape(c) for c in chars) + ")"
    return _EMOJI_RE


_EMOJI_RE = None


def tidy_emoji_runs(text: str) -> str:
    """Emojis said one after another sit back to back: no commas, spaces or "and" between them.

    "fire emoji, heart emoji and rocket emoji" -> "🔥❤️🚀". Text around the run is untouched,
    except a stray space before closing punctuation ("🚀 ." -> "🚀.").
    """
    import re

    e = _emoji_alternation()
    joiner = re.compile(rf"({e})(?:[\s,;]+|[\s,;]*\b(?:and|aur|&)\b[\s,;]*)(?={e})", re.IGNORECASE)
    prev = None
    while prev != text:
        prev = text
        text = joiner.sub(r"\1", text)
    text = re.sub(rf"({e})\s+([.,!?;:])", r"\1\2", text)
    return text


def search_entries(query: str, favorites: list[str] | None = None) -> list[tuple[str, str, str, bool]]:
    """Return (name, char, group, is_favorite), favorites first, then matches."""
    q = _norm(query)
    favs = [c for c in (favorites or []) if c]
    fav_set = set(favs)
    rows = all_entries()
    if q:
        rows = [row for row in rows if q in _norm(row[0]) or q in row[1]]
    # Pin favorites (that still match) to the top, in favorite order.
    pinned = []
    rest = []
    index = {char: row for row in rows for char in (row[1],)}
    used = set()
    for char in favs:
        if char in index and char not in used:
            name, ch, group = index[char]
            pinned.append((name, ch, group, True))
            used.add(char)
    for name, char, group in rows:
        if char in used:
            continue
        rest.append((name, char, group, char in fav_set))
    return pinned + rest
