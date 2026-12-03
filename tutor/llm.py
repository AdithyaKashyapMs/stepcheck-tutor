"""llm.py — wording only. The tutor decides WHAT to say (move + slots); this decides HOW.

1. Fill the persona template for the move (always available, no key needed).
2. If Gemini is configured, ask it to rephrase that text in the persona's voice and language.
   Gemini only ever sees the already-filled template: never the answer or the correct line.
3. Every candidate goes through guard.py; a blocked rewrite is regenerated, and after
   MAX_REGENERATIONS we fall back to the template (which is guarded too).
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from functools import lru_cache

from . import config, guard

log = logging.getLogger("stepcheck.llm")


@lru_cache(maxsize=1)
def personas() -> dict:
    return json.loads((config.DATA_DIR / "personas.json").read_text(encoding="utf-8"))


class _Slots(dict):
    def __missing__(self, key):  # a missing slot never crashes a message
        return ""


def template(move: str, persona: str, lang: str) -> str:
    p = personas()["personas"].get(persona) or personas()["personas"]["teacher"]
    t = p["templates"].get(lang if lang in p["templates"] else "en", {})
    return t.get(move) or p["templates"]["en"].get(move) or p["templates"]["en"]["fallback"]


def fill(move: str, slots: dict, persona: str, lang: str) -> str:
    text = template(move, persona, lang).format_map(_Slots(slots))
    return re.sub(r"\s+", " ", text).strip()


def two_lines(text: str) -> str:
    """Rung 1: at most two sentences: the first one, and the last one (usually the ask)."""
    parts = [p for p in re.split(r"(?<=[.!?])\s+(?=[A-Z'\"(])", text.strip()) if p]
    if len(parts) <= 2:
        return text.strip()
    return f"{parts[0]} {parts[-1]}"


@dataclass
class Worded:
    text: str
    source: str = "template"           # template | gemini | fallback
    blocked: list = field(default_factory=list)   # guard reasons for rejected candidates


def _gemini_rephrase(text: str, persona: str, lang: str, short: bool) -> str:
    from google.genai import types

    p = personas()["personas"].get(persona, personas()["personas"]["teacher"])
    lang_desc = personas()["langs"].get(lang, {}).get("llm", "simple English")
    instruction = (
        f"{p['system']}\n"
        f"Rewrite the tutor message below in your voice, in {lang_desc}.\n"
        "Rules: keep every number, line number and maths expression EXACTLY as written; "
        "do not add any new maths, numbers, steps, hints or answers; do not remove questions; "
        "keep words that say whose it is (your / tera / aapka answer or step) so the student's answer is never presented as the right one; "
        f"{'at most 2 sentences' if short else 'no longer than the original'}; do not add reassurance, filler or "
        "small talk; no emojis; no quotation marks around the whole message.\n"
        "Return only the rewritten message.\n\nMessage:\n" + text
    )
    from tutor.gemini import generate

    resp = generate(instruction, types.GenerateContentConfig(temperature=0.7, max_output_tokens=300))
    return (resp.text or "").strip().strip('"')


def word(move: str, slots: dict, persona: str, lang: str, secrets: guard.Secrets,
         short: bool = False, use_llm: bool | None = None) -> Worded:
    base = fill(move, slots, persona, "en" if lang == "kn" else lang)
    if short:
        base = two_lines(base)
    blocked: list = []

    use = config.LLM_WORDING if use_llm is None else use_llm
    if use:
        for _ in range(config.MAX_REGENERATIONS + 1):
            try:
                cand = _gemini_rephrase(base, persona, lang, short)
            except Exception as exc:  # noqa: BLE001 — network / quota: fall back to the template
                log.warning("gemini wording failed: %s", exc)
                break
            if not cand or len(cand) > len(base) * 1.2 + 10:   # padded: the short template is better
                continue
            g = guard.check(cand, secrets)
            if g.ok:
                return Worded(cand, "gemini", blocked)
            blocked.extend(g.reasons)

    g = guard.check(base, secrets)
    if g.ok:
        return Worded(base, "template", blocked)
    blocked.extend(g.reasons)
    return Worded(fill("fallback", {}, persona, lang), "fallback", blocked)
