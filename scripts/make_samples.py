"""Render the demo 'handwritten' sample pages (synthetic, for running without a Gemini key).

Each sample stores the exact transcription and the 0-1000 box of every line, so the demo mode
skips the vision call but still exercises the confirm screen, overlay and tutor.
Replace / extend with photos of real handwriting for the vision evaluation.
"""
import json
import random
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "samples"
FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Bradley Hand Bold.ttf",
    "/System/Library/Fonts/Noteworthy.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]

SAMPLES = [
    {"id": "student1_sign_slip", "title": "Quadratic: sign slip", "demo": "Student 1 (Bhai mode)",
     "lines": ["x^2 - 5x + 6 = 0", "(x + 2)(x + 3) = 0", "x = -2 or x = -3"]},
    {"id": "student2_square_of_sum", "title": "(a + b)^2 trap", "demo": "Student 2 (Teacher mode)",
     "lines": ["(x + 3)^2 + 2x = x^2 + 33", "x^2 + 9 + 2x = x^2 + 33", "2x = 24", "x = 12"]},
    {"id": "lost_root", "title": "Dividing by x", "demo": "Lost root",
     "lines": ["x^2 = 3x", "x = 3"]},
    {"id": "elimination", "title": "Elimination slip", "demo": "Pair of linear equations",
     "lines": ["2x + y = 7, x + y = 4", "x = 11", "11 + y = 4", "y = -7"]},
    {"id": "expand_trap", "title": "Simplify: (x + 3)^2 - x^2", "demo": "Simplify mode",
     "lines": ["(x + 3)^2 - x^2", "= x^2 + 9 - x^2", "= 9"]},
    {"id": "all_correct", "title": "Linear: all correct", "demo": "No over-correction",
     "lines": ["2x + 5 = 13", "2x = 8", "x = 4"]},
]

W, LINE_H, TOP, LEFT = 1000, 120, 150, 120
INK = (28, 42, 110)


def font(size):
    for f in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def tokens(text):
    """Split into (text, is_superscript) runs: x^2 -> [('x', F), ('2', T)]."""
    out, i = [], 0
    for m in re.finditer(r"\^(\([^)]*\)|\d+)", text):
        out.append((text[i:m.start()], False))
        out.append((m.group(1).strip("()"), True))
        i = m.end()
    out.append((text[i:], False))
    return [t for t in out if t[0]]


def render(sample, rng):
    n = len(sample["lines"])
    H = TOP + LINE_H * n + 140
    img = Image.new("RGB", (W, H), (252, 250, 243))
    d = ImageDraw.Draw(img)
    for y in range(TOP - 40, H, 60):
        d.line([(0, y), (W, y)], fill=(205, 222, 240), width=2)
    d.line([(90, 0), (90, H)], fill=(240, 170, 170), width=2)
    big, small = font(56), font(34)
    lines = []
    for li, text in enumerate(sample["lines"]):
        x = LEFT + rng.randint(-8, 14)
        base = TOP + li * LINE_H + rng.randint(-6, 6)
        slope = rng.uniform(-0.015, 0.015)
        x0, y0, x1, y1 = x, base, x, base
        for run, sup in tokens(text):
            f = small if sup else big
            for ch in run:
                dy = slope * (x - LEFT) + rng.uniform(-2.5, 2.5) - (26 if sup else 0)
                d.text((x, base + dy), ch, font=f, fill=INK)
                bb = d.textbbox((x, base + dy), ch, font=f)
                if ch.strip():
                    y0, y1 = min(y0, bb[1]), max(y1, bb[3])
                x = bb[2] + (2 if ch != " " else 6) + rng.uniform(-1, 1.5)
                x1 = max(x1, bb[2])
        box = [round(max(0, y0 - 8) / H * 1000), round(max(0, x0 - 10) / W * 1000),
               round(min(H, y1 + 8) / H * 1000), round(min(W, x1 + 10) / W * 1000)]
        lines.append({"id": li, "latex": text, "box_2d": box, "confidence": 0.99})
    return img, lines


def main():
    OUT.mkdir(exist_ok=True)
    rng = random.Random(42)
    index = []
    for s in SAMPLES:
        img, lines = render(s, rng)
        path = OUT / f"{s['id']}.png"
        img.save(path, optimize=True)
        index.append({"id": s["id"], "title": s["title"], "demo": s["demo"], "file": path.name,
                      "width": img.width, "height": img.height, "lines": lines, "synthetic": True})
    (OUT / "samples.json").write_text(json.dumps({"samples": index}, indent=2), encoding="utf-8")
    print("wrote", len(index), "samples to", OUT)


if __name__ == "__main__":
    main()
