import json

import httpx

from kyenote.voice_edit import (
    EditHistory,
    VoiceEditor,
    apply_pairs,
    guard,
    is_undo_command,
    parse_plan,
)
from tests.helpers import chat_body, client_with


def test_parse_json_replace_and_rewrite():
    p = parse_plan('{"kind": "replace", "pairs": [{"find": "Rohit", "replace": "Rohith"}]}')
    assert p.kind == "replace" and p.pairs == [("Rohit", "Rohith")]
    p = parse_plan('```json\n{"kind": "rewrite", "text": "Dear team,"}\n```')
    assert p.kind == "rewrite" and p.text == "Dear team,"


def test_parse_prefix_format():
    p = parse_plan("REPLACE\nFriday => Monday")
    assert p.pairs == [("Friday", "Monday")]
    p = parse_plan("REWRITE\nHello there.")
    assert p.text == "Hello there."
    assert parse_plan("I think you should...") is None


def test_apply_pairs():
    assert apply_pairs("Meet Rohit on Friday", [("Rohit", "Rohith"), ("Friday", "Monday")]) == "Meet Rohith on Monday"
    assert apply_pairs("abc", [("x", "y")]) is None
    assert apply_pairs("hello rohit", [("Rohit", "Rohith")]) == "hello Rohith"


def test_guard_rules():
    assert guard("abc", "", "x", "rewrite") == "empty"
    assert guard("abc", "abc", "x", "rewrite") == "unchanged"
    long = "word " * 10
    assert guard(long, long * 4, "make it formal", "rewrite") == "length"
    assert guard(long, long * 4, "expand this into a paragraph", "rewrite") == ""
    assert guard("Pay 500 by 5 pm", "Pay 600 by 5 pm", "fix the grammar", "replace") == "numbers"
    assert guard("Pay 500 by 5 pm", "Pay 600 by 5 pm", "change 500 to 600", "replace") == ""
    assert guard("see https://a.com now", "see https://b.com now", "make it formal", "rewrite") == "links"


def test_undo_phrases():
    assert is_undo_command("Undo.")
    assert is_undo_command("undo that")
    assert is_undo_command("Go back!")
    assert not is_undo_command("undo the formatting and make it shorter")


def test_editor_replace_flow_uses_json_schema():
    seen = []

    def handler(request):
        body = json.loads(request.content)
        seen.append(body)
        return httpx.Response(200, json=chat_body(json.dumps({"kind": "replace", "pairs": [{"find": "Rohit", "replace": "Rohith"}]})))

    out = VoiceEditor(client_with(handler)).edit("Thanks Rohit, see you Friday.", "spell Rohit with an h")
    assert out.ok and out.after == "Thanks Rohith, see you Friday."
    assert seen[0]["response_format"]["type"] == "json_schema"
    assert seen[0]["reasoning_effort"] is None


def test_editor_retries_with_prefix_format():
    replies = iter(["not json at all", "REWRITE\nDear team, please send the report by tomorrow."])

    def handler(request):
        return httpx.Response(200, json=chat_body(next(replies)))

    out = VoiceEditor(client_with(handler)).edit("hey send report tmrw", "make it more formal")
    assert out.ok and out.kind == "rewrite" and out.after.startswith("Dear team")


def test_editor_blocks_changed_numbers():
    def handler(request):
        return httpx.Response(200, json=chat_body(json.dumps({"kind": "rewrite", "text": "Please pay ₹600 by 6 pm."})))

    out = VoiceEditor(client_with(handler)).edit("pay 500 by 5 pm", "make it polite")
    assert not out.ok and out.reason == "numbers"


def test_editor_keeps_outer_whitespace():
    def handler(request):
        return httpx.Response(200, json=chat_body(json.dumps({"kind": "rewrite", "text": "Hello."})))

    out = VoiceEditor(client_with(handler)).edit(" hi ", "make it formal")
    assert out.after == " Hello. "


def test_edit_history_ttl():
    h = EditHistory(ttl=600)
    h.push("f", "a", "b", now=0)
    assert h.last(now=10).after == "b"
    assert h.last(now=700) is None
