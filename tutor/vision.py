"""vision.py — Gemini reads the photo. It transcribes; it never judges or corrects.

image bytes -> [{id, latex, box_2d, confidence}]   (box_2d = [ymin, xmin, ymax, xmax] on a 0-1000 grid)
"""
from __future__ import annotations

import io
import json
import re

from PIL import Image, ImageOps

from . import config

PROMPT = """You are reading a Class 10 student's handwritten maths working.
Transcribe EXACTLY what is written, including mistakes. Never correct anything, never solve,
never add or remove steps, never fix signs or exponents. Mark unreadable symbols with ?.
One entry per written line, top to bottom. Ignore crossed-out text and doodles.
Write maths as plain LaTeX with no \\text{} (e.g. "x = 3, x = -2", "x = 2 or x = 3").
Lines that are only words or labels (e.g. "Q2. Solve by factorisation:", "Sol:") are copied as plain words.
Return JSON only, in this exact shape:
{"lines": [{"latex": "<the line in LaTeX, as written>", "box_2d": [ymin, xmin, ymax, xmax], "confidence": 0.0-1.0}]}
box_2d is the tight box around that line on a 0-1000 grid of the image."""


class VisionUnavailable(RuntimeError):
    pass


def prepare_image(data: bytes) -> tuple[bytes, int, int]:
    """Fix phone rotation, resize the longest side to 1024 px, re-encode as JPEG."""
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((config.MAX_IMAGE_SIDE, config.MAX_IMAGE_SIDE))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue(), img.width, img.height


def _clean_box(b) -> list[int]:
    try:
        vals = [max(0, min(1000, int(round(float(v))))) for v in b][:4]
        if len(vals) == 4 and vals[2] > vals[0] and vals[3] > vals[1]:
            return vals
    except (TypeError, ValueError):
        pass
    return []


def parse_response(text: str) -> list[dict]:
    """Model text -> clean list of lines. Tolerates ```json fences and bare lists."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    data = json.loads(t)
    items = data.get("lines", []) if isinstance(data, dict) else data
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        latex = str(item.get("latex", "")).strip()
        if not latex:
            continue
        try:
            conf = float(item.get("confidence", 0.5))
        except (TypeError, ValueError):
            conf = 0.5
        out.append({"latex": latex, "box_2d": _clean_box(item.get("box_2d", [])), "confidence": round(conf, 2)})
    out.sort(key=lambda d: d["box_2d"][0] if d["box_2d"] else 0)
    for i, d in enumerate(out):
        d["id"] = i
    return out


def transcribe(jpeg_bytes: bytes) -> list[dict]:
    """Call Gemini. Raises VisionUnavailable when no key is configured."""
    if not config.gemini_available():
        raise VisionUnavailable("No GEMINI_API_KEY set: use a sample or type your lines.")
    from google.genai import types

    from tutor.gemini import generate

    resp = generate(
        [types.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg"), PROMPT],
        types.GenerateContentConfig(temperature=0, response_mime_type="application/json"),
    )
    return parse_response(resp.text or "{}")
