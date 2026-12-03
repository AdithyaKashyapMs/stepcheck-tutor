"""explain.py — the student says what the mistake is, in their own words; we check it.

The student's message is read for three things (keywords first; Gemini only to *extract* them
from messy text, never to judge):
  line   which line they point at ("line 3", "3rd line", or by quoting it)
  kinds  what kind of slip ("sign", "minus", "bracket", "square", Hinglish too)
  fix    a corrected line, if they typed one (checked by SymPy)
The tutor then compares these with what SymPy found. SymPy stays the only judge.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Optional

from . import checker, config
from .guard import snippets

log = logging.getLogger("stepcheck.explain")

# kind of slip -> words a student might use (English + Hinglish)
KIND_WORDS = {
    "sign": [r"\bsign", r"\bminus\b", r"\bplus\b", r"\bnegative\b", r"\bpositive\b", r"\bulta\b", r"\bnishan",
             r"\bchinh", r"[+\-−]\s*\d*\s*(?:hona|hoga|aana|aayega|should|instead|not)", r"\bopposite\b",
             r"(?:should be|hona chahiye|instead of|not)\s*[+\-−]"],
    "square": [r"\bsquar", r"\^\s*2", r"²", r"\bvarg\b", r"\bwhole square\b", r"\bmiddle term\b", r"\b2ab\b"],
    "multiply": [r"\bbracket", r"\bmultipl", r"\bexpan", r"\bopen", r"\bdistribut", r"\bkhol", r"\bguna",
                 r"\bmiddle term\b", r"\bevery term\b", r"\bfoil\b"],
    "factor": [r"\bfactor", r"\bcommon\b", r"\bgroup"],
    "fraction": [r"\bfraction", r"\bdenominator", r"\bnumerator", r"\blcm\b", r"\bbhinn"],
    "power": [r"\bpower", r"\bexponent", r"\bindex\b", r"\bghat"],
    "root": [r"\broot", r"\bsqrt", r"√", r"±", r"\bplus\s*minus\b", r"\bboth\b", r"\btwo answers\b"],
    "divide": [r"\bdivid", r"\bdivision\b", r"\bbhaag", r"\bcancel"],
    "move": [r"\bmov", r"\bshift", r"\btranspos", r"\bother side\b", r"\bacross\b", r"\bdusri (?:taraf|side)\b",
             r"\bside (?:change|badal)"],
    "formula": [r"\bformula\b", r"\b2a\b"],
    "lost": [r"\blost\b", r"\bmissing\b", r"\bmiss", r"\bx\s*=\s*0\b", r"\bzero\b", r"\banother answer\b",
             r"\bone more\b", r"\bdoosra\b"],
}

RULE_KINDS = {
    "square_of_sum": {"square", "multiply"}, "square_of_difference": {"square", "multiply", "sign"},
    "product_missing_middle": {"multiply"}, "partial_distribution": {"multiply"},
    "negative_distribution": {"sign", "multiply"}, "sqrt_of_sum": {"root"}, "fraction_add": {"fraction"},
    "exponent_rules": {"power"}, "partial_cancel": {"divide", "fraction"}, "transpose_sign": {"sign", "move"},
    "coefficient_as_term": {"divide", "move"}, "partial_division": {"divide"},
    "factor_sign_slip": {"sign", "factor"}, "formula_denominator": {"formula", "divide"},
    "divide_by_variable": {"divide", "lost"}, "zero_product_nonzero": {"factor", "lost"},
    "sqrt_lost_negative": {"root", "sign", "lost"}, "elimination_sign": {"sign"},
}

GENERIC_KINDS = {  # step_topic() wording for steps no named rule matched
    "+ and − signs": {"sign"}, "taking something common (factorising)": {"factor"},
    "multiplying out brackets": {"multiply"}, "square roots": {"root"}, "powers and squares": {"power", "square"},
    "dividing": {"divide"}, "adding and subtracting terms": {"sign", "move"},
}

_ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
        "pehli": 1, "doosri": 2, "dusri": 2, "teesri": 3, "tisri": 3, "chauthi": 4, "paanchvi": 5}


@dataclass
class Reading:
    line: Optional[int] = None              # 1-based line number the student pointed at
    kinds: set = field(default_factory=set)  # kinds of slip they named
    fix: Optional[str] = None               # a corrected line they typed (unchecked)
    quoted_line: Optional[int] = None       # 1-based line they quoted word for word
    via: str = "keywords"


def accepted_kinds(rule_id: str, topic: str, has_sign_term: bool) -> set:
    kinds = set(RULE_KINDS.get(rule_id, set())) or set(GENERIC_KINDS.get(topic, set()))
    if has_sign_term:
        kinds.add("sign")
    return kinds or {"sign", "multiply", "move", "divide", "square", "factor"}


def read_keywords(text: str, lines: list[str]) -> Reading:
    low = text.lower().replace("−", "-")
    r = Reading()
    m = (re.search(r"\b(?:line|l|step|row)\s*(?:no\.?|number)?\s*#?\s*(\d+)", low)
         or re.search(r"\b(\d+)\s*(?:st|nd|rd|th)?\s*(?:line|step|wali line|vali line)", low))
    if m:
        r.line = int(m.group(1))
    else:
        for word, n in _ORD.items():
            if re.search(rf"\b{word}\s+(?:line|step)", low):
                r.line = n
                break
    for kind, pats in KIND_WORDS.items():
        if any(re.search(p, low) for p in pats):
            r.kinds.add(kind)
    norm_lines = [checker.normalize(t).replace(" ", "") for t in lines]
    for snip in snippets(text):
        ns = checker.normalize(snip).replace(" ", "")
        if ns in norm_lines:
            r.quoted_line = norm_lines.index(ns) + 1
        elif "=" in snip or checker.parse_line(snip).kind == "expr":
            if checker.parse_line(snip).ok and r.fix is None:
                r.fix = snip
    return r


EXTRACT_PROMPT = """A Class 10 student is describing the mistake in their own maths working.
Their lines are numbered below. Extract ONLY what the student says; do not judge or solve anything.
Lines:
{lines}
Student's message: "{msg}"
Return JSON: {{"line": <line number the student points at, or null>,
"kinds": [any of "sign","square","multiply","factor","fraction","power","root","divide","move","formula","lost"],
"fix": "<a corrected line the student wrote, exactly as written, or null>"}}"""


def read_gemini(text: str, lines: list[str]) -> Optional[Reading]:
    """Gemini only turns messy words into {line, kinds, fix}; SymPy still decides right or wrong."""
    if not config.gemini_available():
        return None
    try:
        from google.genai import types

        from .gemini import generate
        numbered = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(lines))
        resp = generate(EXTRACT_PROMPT.format(lines=numbered, msg=text.replace('"', "'")),
                        types.GenerateContentConfig(temperature=0, response_mime_type="application/json"))
        d = json.loads(resp.text or "{}")
        kinds = {k for k in (d.get("kinds") or []) if k in KIND_WORDS}
        line = d.get("line") if isinstance(d.get("line"), int) else None
        fix = d.get("fix") if isinstance(d.get("fix"), str) and d.get("fix").strip() else None
        flat = checker.normalize(text).replace(" ", "")
        if fix and checker.normalize(fix).replace(" ", "") not in flat:
            fix = None  # only a fix the student actually typed; never one the model made up
        return Reading(line=line, kinds=kinds, fix=fix, via="gemini")
    except Exception:  # noqa: BLE001 — extraction is optional; keywords still work
        log.warning("gemini extraction failed", exc_info=True)
        return None


def read(text: str, lines: list[str]) -> Reading:
    r = read_keywords(text, lines)
    if r.line is None and not r.kinds and r.fix is None and r.quoted_line is None:
        g = read_gemini(text, lines)
        if g:
            return g
    return r
