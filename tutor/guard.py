"""guard.py — every outgoing message passes here before the student sees it.

Blocks two things:
  1. answer leaks: the true answer (x = 3, "the answer is 3"), the corrected line in any
     SymPy-equivalent form, or the corrected piece of it (e.g. 6x in x^2 + 6x + 9);
  2. blaming / shaming phrases.

The student's own writing is always allowed to be quoted back to them.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import sympy as sp

from .checker import _assignment, _close, expr_equiv, parse_line, solve_line

BLAME = [
    "careless", "silly", "stupid", "dumb", "idiot", "lazy", "obviously", "you should know",
    "should have known", "how could you", "wrong again", "again wrong", "terrible", "bad at maths",
    "bad at math", "pathetic", "useless", "disappointed", "shame on", "even a child", "so easy",
    "this is easy", "it's easy", "its easy", "simple hai", "itna bhi nahi", "kitni baar", "bewakoof",
    "pagal", "dimag nahi", "galti kyun", "you never", "you always get", "basic mistake", "embarrassing",
]

ANSWER_WORDS = r"(?:answer|ans|jawab|javab|uttara|solution|result)"


@dataclass
class Secrets:
    """What must never reach the student. Lives only on the server."""
    answer_points: list = field(default_factory=list)   # [{x: 3}, ...] true solutions
    correct_lines: list = field(default_factory=list)   # corrected versions of the broken line
    leak_exprs: list = field(default_factory=list)      # e.g. x^2 + 6x + 9, 6x
    allowed_texts: list = field(default_factory=list)   # the student's own lines etc. — always OK to quote
    allowed_values: list = field(default_factory=list)  # [{x: -2}, ...] values the student wrote themselves

    def answer_values(self) -> dict:
        out: dict = {}
        for pt in self.answer_points:
            for s, v in pt.items():
                out.setdefault(s, []).append(v)
        return out


@dataclass
class GuardResult:
    ok: bool
    reasons: list = field(default_factory=list)


def _norm(t: str) -> str:
    t = t.replace("−", "-").replace("×", "*").replace("²", "^2").replace("³", "^3")
    return re.sub(r"[\s*]", "", t).lower()


def snippets(message: str) -> list[str]:
    """Pull maths-looking pieces out of a chat message."""
    t = message.replace("−", "-").replace("–", "-").replace("×", "*").replace("·", "*")
    t = re.sub(r"\*\*|__|`", " ", t)  # markdown
    # drop ordinary words (2+ letters) except maths words; keep 'or' so "x = 2 or x = 3" stays whole
    t = re.sub(r"\b(?!sqrt\b|or\b)[A-Za-z]{2,}\b", "|", t)
    t = re.sub(r"[,;:!?\n\"'“”‘’]|\.(?!\d)", "|", t)
    out = []
    for part in t.split("|"):
        p = part.strip(" .|-+*/=")
        if not p:
            continue
        p = re.sub(r"^or\b|\bor$", "", p).strip()
        if re.search(r"[A-Za-z]", p) and re.search(r"[\d=^]", p) or "=" in p:
            out.append(p)
    return out


def _value_in(v, values) -> bool:
    return any(_close(v, w) for w in values)


def _allowed(sym, v, secrets: Secrets) -> bool:
    return any(sym in pt and _close(pt[sym], v) for pt in secrets.allowed_values)


def find_leaks(message: str, secrets: Secrets) -> list[str]:
    reasons = []
    answers = secrets.answer_values()
    all_answer_vals = [v for vals in answers.values() for v in vals]
    allowed_norm = {_norm(a) for a in secrets.allowed_texts}
    low = message.lower()

    # (a) "the answer is 3", "jawab 3 hai"
    for m in re.finditer(ANSWER_WORDS + r"([^0-9\-]{0,12})(-?\d+(?:\.\d+)?(?:/\d+)?)", low):
        if "=" in m.group(m.lastindex - 1):
            continue  # "your answer is x = 3": an assignment, judged by (b)/(c), which allow the student's own values
        try:
            v = sp.nsimplify(m.group(m.lastindex))
        except (sp.SympifyError, ValueError):
            continue
        if _value_in(v, all_answer_vals):
            reasons.append("leak:answer_phrase")

    # (b) "x is 3" / "x hai 3"
    for s, vals in answers.items():
        for m in re.finditer(rf"\b{s.name}\s+(?:is|=|equals|hai|will be|comes to)\s+(-?\d+(?:\.\d+)?(?:/\d+)?)", low):
            v = sp.nsimplify(m.group(1))
            if _value_in(v, vals) and not _allowed(s, v, secrets):
                reasons.append("leak:answer_phrase")

    # (c) maths snippets
    for snip in snippets(message):
        if _norm(snip) in allowed_norm:
            continue
        line = parse_line(snip)
        if not line.ok:
            continue
        if line.kind in ("eq", "roots", "system"):
            assigns = [_assignment(l, r) for l, r in line.eqs]
            if assigns and all(a is not None for a in assigns):
                for sym, v in assigns:
                    if sym in answers and _value_in(v, answers[sym]) and not _allowed(sym, v, secrets):
                        reasons.append("leak:answer")
                continue
            # a whole equation equivalent to the corrected line (or with exactly the true solutions)
            if secrets.answer_points and line.symbols:
                S = solve_line(line)
                if S.kind == "finite" and len(S.points) == len(secrets.answer_points):
                    if all(any(all(_close(pt.get(s), p[i]) for i, s in enumerate(S.syms) if s in pt) for pt in secrets.answer_points)
                           for p in S.points):
                        reasons.append("leak:correct_line")
                        continue
            for cl in secrets.correct_lines:
                cline = parse_line(cl)
                if cline.ok and cline.kind == "eq" and line.kind == "eq":
                    f1 = sp.expand(line.eqs[0][0] - line.eqs[0][1])
                    f2 = sp.expand(cline.eqs[0][0] - cline.eqs[0][1])
                    if f1 != 0 and (sp.simplify(f1 - f2) == 0 or sp.simplify(f1 + f2) == 0):
                        reasons.append("leak:correct_line")
            # pieces of an equation can also leak: check each side as an expression
            for l, r in line.eqs:
                for side in (l, r):
                    if side.free_symbols and any(expr_equiv(side, le) for le in secrets.leak_exprs):
                        reasons.append("leak:corrected_piece")
        elif line.kind == "expr" and line.expr is not None and line.expr.free_symbols:
            for piece in (line.chain or [line.expr]):
                if any(expr_equiv(piece, le) for le in secrets.leak_exprs):
                    reasons.append("leak:corrected_piece")
    return sorted(set(reasons))


def find_blame(message: str) -> list[str]:
    low = message.lower()
    return [f"blame:{p}" for p in BLAME if p in low]


def check(message: str, secrets: Secrets) -> GuardResult:
    reasons = find_leaks(message, secrets) + find_blame(message)
    return GuardResult(ok=not reasons, reasons=reasons)
