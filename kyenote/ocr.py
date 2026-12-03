"""Reading a dragged screen area: Windows OCR by default, Sarvam Vision optional.

Both return blocks (paragraph-sized pieces of text with a pixel box inside the
area) so read-aloud can outline each block as it is spoken. If Windows OCR is
missing, fails, or finds nothing (for example Tamil text without a Tamil OCR
language pack), Kyenote falls back to Sarvam Vision automatically.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from kyenote.sarvam.client import SarvamClient
from kyenote.sarvam.errors import SarvamError

log = logging.getLogger("kyenote.ocr")


@dataclass
class AreaText:
    text: str
    blocks: list[dict] = field(default_factory=list)  # {"text", "box": (x, y, w, h)} in area pixels
    engine: str = "windows"
    note: str = ""


def group_lines(lines: list[tuple[str, tuple[int, int, int, int]]]) -> list[dict]:
    """Joins OCR lines into paragraph blocks: a vertical gap bigger than ~1 line height starts a new one."""
    blocks: list[dict] = []
    current: dict | None = None
    for text, (x, y, w, h) in lines:
        text = text.strip()
        if not text:
            continue
        if current is not None:
            cx, cy, cw, ch = current["box"]
            gap = y - (cy + ch)
            if gap <= max(6, int(h * 0.9)) and x < cx + cw + h * 4:
                nx, ny = min(cx, x), min(cy, y)
                current["box"] = (nx, ny, max(cx + cw, x + w) - nx, max(cy + ch, y + h) - ny)
                current["text"] += " " + text
                current["lines"] += 1
                continue
            blocks.append(current)
        current = {"text": text, "box": (x, y, w, h), "lines": 1}
    if current is not None:
        blocks.append(current)
    for b in blocks:
        b.pop("lines", None)
    return blocks


def vision_blocks(raw_blocks: list[dict], width: int, height: int) -> list[dict]:
    out = []
    for block in sorted(raw_blocks, key=lambda b: b.get("order", 0)):
        text = (block.get("text") or "").strip()
        if not text:
            continue
        box = block.get("bbox_norm") or [0, 0, 1, 1]
        try:
            x1, y1, x2, y2 = (float(v) for v in box[:4])
        except (TypeError, ValueError):
            x1, y1, x2, y2 = 0.0, 0.0, 1.0, 1.0
        out.append({"text": text, "box": (int(x1 * width), int(y1 * height), int((x2 - x1) * width), int((y2 - y1) * height))})
    return out


def read_area(bgra: bytes, width: int, height: int, png: bytes, engine: str, client: SarvamClient | None,
              language: str = "en-IN") -> AreaText:
    note = ""
    if engine == "windows":
        try:
            from kyenote.win import ocr as winocr

            lines = winocr.recognize_bgra(bgra, width, height)
            blocks = group_lines(lines)
            text = "\n".join(b["text"] for b in blocks).strip()
            if text:
                return AreaText(text, blocks, "windows")
            note = "Windows OCR found no text; used Sarvam Vision."
        except Exception as exc:  # OcrUnavailable, missing winrt, etc.
            log.info("Windows OCR unavailable: %s", exc)
            note = "Windows OCR isn't available here; used Sarvam Vision."
    if client is None:
        raise SarvamError("auth", "Add your Sarvam key first (Settings → Account).", None, "no_key")
    vision_lang = language if language and language != "auto" else "en-IN"
    if vision_lang == "od-IN":
        vision_lang = "or-IN"
    result = client.vision_parse(png, language=vision_lang)
    blocks = vision_blocks(result.blocks, width, height)
    text = "\n".join(b["text"] for b in blocks).strip() or result.text.strip()
    if not blocks and text:
        blocks = [{"text": text, "box": (0, 0, width, height)}]
    return AreaText(text, blocks, "vision", note)
