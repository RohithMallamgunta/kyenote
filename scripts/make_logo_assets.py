"""Builds the logo variants in assets/logo from the final white logo.

Run: python scripts/make_logo_assets.py [path-to-kyenote-logo-final.png]
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "logo"
INK = (0x12, 0x14, 0x2B)
MIDNIGHT = (0x0E, 0x12, 0x30)


def recolour(img: Image.Image, rgb) -> Image.Image:
    arr = np.array(img.convert("RGBA"))
    arr[:, :, 0], arr[:, :, 1], arr[:, :, 2] = rgb
    return Image.fromarray(arr)


def mark_box(img: Image.Image):
    alpha = np.array(img)[:, :, 3] > 20
    cols = alpha.any(axis=0)
    x0 = int(np.argmax(cols))
    x = x0
    while x < len(cols) and cols[x]:
        x += 1
    rows = alpha[:, x0:x].any(axis=1)
    y0 = int(np.argmax(rows))
    y1 = len(rows) - int(np.argmax(rows[::-1]))
    return x0, y0, x, y1


def square(img: Image.Image, pad: float = 0.08) -> Image.Image:
    w, h = img.size
    side = int(max(w, h) * (1 + 2 * pad))
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(img, ((side - w) // 2, (side - h) // 2), img)
    return canvas


def tile(mark_white: Image.Image, size: int) -> Image.Image:
    scale = 4
    big = size * scale
    t = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(t)
    d.rounded_rectangle([0, 0, big - 1, big - 1], radius=int(big * 0.22), fill=MIDNIGHT + (255,))
    inner = int(big * 0.66)
    m = mark_white.copy()
    ratio = inner / max(m.size)
    m = m.resize((max(1, int(m.width * ratio)), max(1, int(m.height * ratio))), Image.LANCZOS)
    t.paste(m, ((big - m.width) // 2, (big - m.height) // 2), m)
    return t.resize((size, size), Image.LANCZOS)


def main() -> None:
    src_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/workspace/kyenote-logo/kyenote-logo-final.png")
    OUT.mkdir(parents=True, exist_ok=True)
    src = Image.open(src_path).convert("RGBA")
    full = src.crop(src.getbbox())
    full.save(OUT / "kyenote-logo-white.png")
    recolour(full, INK).save(OUT / "kyenote-logo-ink.png")
    x0, y0, x1, y1 = mark_box(src)
    mark = src.crop((x0, y0, x1, y1))
    sq = square(mark)
    sq.save(OUT / "kyenote-mark-white.png")
    recolour(sq, INK).save(OUT / "kyenote-mark-ink.png")
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    tiles = [tile(mark, s) for s in sizes]
    tiles[-1].save(OUT / "kyenote-icon-256.png")
    tile(mark, 512).save(OUT / "kyenote-icon-512.png")
    tiles[-1].save(OUT / "kyenote.ico", sizes=[(s, s) for s in sizes], append_images=tiles[:-1])
    print("wrote", sorted(p.name for p in OUT.iterdir()))


if __name__ == "__main__":
    main()
