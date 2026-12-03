import importlib
import pkgutil
import sys

import pytest

import kyenote
from kyenote.ocr import group_lines, read_area, vision_blocks


def test_group_lines_into_paragraphs():
    lines = [("Title", (10, 10, 100, 20)), ("line one", (10, 40, 200, 18)), ("line two", (10, 60, 190, 18)),
             ("Far below", (10, 200, 150, 18))]
    blocks = group_lines(lines)
    assert [b["text"] for b in blocks] == ["Title line one line two", "Far below"]


def test_vision_blocks_to_pixels():
    out = vision_blocks([{"text": "A", "bbox_norm": [0.1, 0.2, 0.5, 0.4], "order": 1}], 200, 100)
    assert out == [{"text": "A", "box": (20, 20, 80, 20)}]


@pytest.mark.skipif(sys.platform == "win32", reason="checks the non-Windows fallback")
def test_read_area_falls_back_to_vision_off_windows(monkeypatch):
    from kyenote.sarvam.client import VisionResult

    class FakeClient:
        def vision_parse(self, png, language="en-IN"):
            return VisionResult("Hello", [{"text": "Hello", "bbox_norm": [0, 0, 1, 1], "order": 1}])

    result = read_area(b"\x00" * 16, 2, 2, b"png", "windows", FakeClient())
    assert result.engine == "vision" and result.text == "Hello" and result.note


def test_every_module_imports():
    """Windows-only modules must import on any OS (their Windows calls are lazy)."""
    names = [m.name for m in pkgutil.walk_packages(kyenote.__path__, "kyenote.")]
    assert "kyenote.win.uia" in names and "kyenote.app" in names
    for name in names:
        importlib.import_module(name)
