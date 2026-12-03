"""Windows.Media.Ocr (the OCR built into Windows 10/11), via pywinrt. Windows only.

It uses the OCR languages installed with the user's Windows display languages.
If it isn't available or returns nothing (for example Tamil text with no Tamil
OCR pack), Kyenote falls back to Sarvam Vision.
"""

from __future__ import annotations

import asyncio
import logging
import sys

log = logging.getLogger("kyenote.ocr")


class OcrUnavailable(Exception):
    pass


def available_languages() -> list[str]:
    if sys.platform != "win32":
        return []
    try:
        from winrt.windows.media.ocr import OcrEngine

        return [lang.language_tag for lang in OcrEngine.available_recognizer_languages]
    except Exception:
        return []


def recognize_bgra(data: bytes, width: int, height: int) -> list[tuple[str, tuple[int, int, int, int]]]:
    """OCR a BGRA8 image into lines with pixel boxes (x, y, w, h).

    Raises OcrUnavailable if Windows OCR can't run here."""
    if sys.platform != "win32":
        raise OcrUnavailable("Windows OCR needs Windows")
    try:
        from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.media.ocr import OcrEngine
    except Exception as exc:
        raise OcrUnavailable(f"Windows OCR components missing ({type(exc).__name__})") from exc

    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        raise OcrUnavailable("No Windows OCR language is installed")
    limit = int(OcrEngine.max_image_dimension or 2600)
    if width > limit or height > limit:
        raise OcrUnavailable("Area is larger than Windows OCR allows")

    async def run() -> list[tuple[str, tuple[int, int, int, int]]]:
        from winrt.windows.storage.streams import DataWriter

        writer = DataWriter()
        writer.write_bytes(bytes(data))
        buffer = writer.detach_buffer()
        bitmap = SoftwareBitmap.create_copy_from_buffer(
            buffer, BitmapPixelFormat.BGRA8, width, height, BitmapAlphaMode.PREMULTIPLIED
        )
        result = await engine.recognize_async(bitmap)
        lines = []
        for line in result.lines:
            xs, ys, xe, ye = [], [], [], []
            for word in line.words:
                r = word.bounding_rect
                xs.append(r.x)
                ys.append(r.y)
                xe.append(r.x + r.width)
                ye.append(r.y + r.height)
            box = (int(min(xs)), int(min(ys)), int(max(xe) - min(xs)), int(max(ye) - min(ys))) if xs else (0, 0, width, height)
            lines.append((line.text, box))
        return lines

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(run())
    finally:
        loop.close()
