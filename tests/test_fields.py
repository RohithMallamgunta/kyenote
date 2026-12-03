from kyenote.fields import EditTarget, LastPaste, choose_target, refusal


class Field:
    def __init__(self, text="", doc=False, field_id="f1", password=False):
        self._text = text
        self.is_document = doc
        self.field_id = field_id
        self.password = password
        self.elevated = False

    def text(self):
        return self._text

    def contains(self, needle):
        return needle in self._text


def test_selection_wins():
    t = choose_target(Field("hello world"), "world", None)
    assert t == EditTarget("world", "selection", "f1")


def test_last_paste_when_still_there():
    f = Field("Earlier text. Thanks Rohit for the update.")
    last = LastPaste("f1", "Thanks Rohit for the update.", 1000)
    t = choose_target(f, "", last, now=1010)
    assert t.mode == "last_paste" and t.text == "Thanks Rohit for the update."


def test_last_paste_other_field_or_stale_uses_whole_small_field():
    f = Field("short message")
    assert choose_target(f, "", LastPaste("other", "x", 0), now=1).mode == "field"
    assert choose_target(f, "", LastPaste("f1", "short", 0), now=10_000).mode == "field"


def test_documents_and_big_fields_need_a_selection():
    assert choose_target(Field("x" * 100, doc=True), "", None) is None
    assert choose_target(Field("x" * 5000), "", None) is None


def test_refusals():
    assert "password" in refusal(Field(password=True))
    assert refusal(None)
    assert refusal(Field()) == ""
