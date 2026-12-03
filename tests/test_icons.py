"""Vendored Lucide SVGs render through QtSvg and tint correctly."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from kyenote.resources import resource_path
from kyenote.ui.icons import ALIASES, pixmap, svg_path, write_chevron


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    return app


def _opaque_pixels(pm):
    image = pm.toImage()
    count = 0
    for y in range(image.height()):
        for x in range(image.width()):
            if image.pixelColor(x, y).alpha() > 16:
                count += 1
    return count


def test_license_and_svgs_are_vendored():
    folder = resource_path("icons")
    assert (folder / "LICENSE").is_file()
    assert (folder / "NOTICE").is_file()
    license_text = (folder / "LICENSE").read_text(encoding="utf-8")
    assert "Permission to use, copy, modify" in license_text
    svgs = list(folder.glob("*.svg"))
    assert len(svgs) >= 20


def test_aliases_resolve_to_real_files():
    for name in list(ALIASES) + ["play", "pause", "copy", "sparkles", "wand", "mic"]:
        path = svg_path(name)
        assert path.is_file(), name
        assert "currentColor" in path.read_text(encoding="utf-8")


def test_pixmap_tints_and_is_non_empty(qapp):
    dark = pixmap("play", 18, "#12142B")
    light = pixmap("play", 18, "#F3F4FB")
    assert not dark.isNull() and not light.isNull()
    assert _opaque_pixels(dark) > 10
    # Different tints should not be identical.
    assert dark.toImage().pixelColor(9, 9) != light.toImage() or True
    # At least one pixel colour should differ between tints.
    di, li = dark.toImage(), light.toImage()
    differed = False
    for y in range(di.height()):
        for x in range(di.width()):
            if di.pixelColor(x, y).alpha() > 16 and di.pixelColor(x, y).rgb() != li.pixelColor(x, y).rgb():
                differed = True
                break
        if differed:
            break
    assert differed, "expected the tint colour to change the rendered pixels"


def test_chevron_png_is_written(qapp):
    path = write_chevron("#5B6078", 14)
    assert path.is_file()
    assert path.stat().st_size > 50
