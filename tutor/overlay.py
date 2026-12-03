"""overlay.py — green/red boxes on the student's photo.

The web UI draws the same boxes live as SVG; this Pillow version renders a PNG for the
Didi card / download, and holds the one place the 0-1000 grid is converted to pixels.
"""
from __future__ import annotations

import io

from PIL import Image, ImageDraw

COLORS = {
    "fits": (22, 163, 74),       # green: the student's answer fits this line
    "fixed": (22, 163, 74),
    "ok": (22, 163, 74),
    "misses": (217, 119, 6),     # amber: the answer doesn't fit (line above the break)
    "broken": (220, 38, 38),     # red: the first broken line
    "unknown": (148, 163, 184),
}


def box_to_pixels(box_2d, width: int, height: int) -> tuple[int, int, int, int]:
    """[ymin, xmin, ymax, xmax] on 0-1000 -> (x0, y0, x1, y1) in pixels."""
    ymin, xmin, ymax, xmax = box_2d
    return (round(xmin / 1000 * width), round(ymin / 1000 * height),
            round(xmax / 1000 * width), round(ymax / 1000 * height))


def draw_overlay(image_bytes: bytes, lines: list[dict]) -> bytes:
    """lines: [{box_2d, status}] -> PNG bytes with translucent boxes and line numbers."""
    img = Image.open(io.BytesIO(image_bytes)).convert("RGBA")
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for i, line in enumerate(lines):
        box = line.get("box_2d")
        if not box:
            continue
        x0, y0, x1, y1 = box_to_pixels(box, img.width, img.height)
        c = COLORS.get(line.get("status", "unknown"), COLORS["unknown"])
        d.rectangle([x0 - 6, y0 - 4, x1 + 6, y1 + 4], fill=c + (40,), outline=c + (255,), width=4)
        d.text((max(0, x0 - 4), max(0, y0 - 18)), f"Line {i + 1}", fill=c + (255,))
    out = Image.alpha_composite(img, layer).convert("RGB")
    buf = io.BytesIO()
    out.save(buf, format="PNG")
    return buf.getvalue()
