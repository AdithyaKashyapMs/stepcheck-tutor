"""checker.py — the core. SymPy is the only judge of correctness.

Public API (as in the playbook):
    parse_line(text)                -> Line            (sympy Eq / Expr inside)
    first_broken_step(lines)        -> (k, error_type)
    probe_with_answer(lines, answer)-> [True/False/None per line]   (the Truth Thread)
    counterexample(rule_id, diag)   -> Counterexample  (lhs_value vs rhs_value)
    verify_fix(prev_line, new_line) -> bool

Plus `analyse(lines)`, which returns everything the tutor needs in one object.
Nothing in here calls an LLM.
"""
from __future__ import annotations

import itertools
import re
import string
from dataclasses import dataclass, field
from typing import Optional

import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

from . import config

TRANSFORMS = standard_transformations + (implicit_multiplication_application, convert_xor)
LOCAL = {c: sp.Symbol(c) for c in string.ascii_letters}
LOCAL.update(sqrt=sp.sqrt, pi=sp.pi)
TOL = 1e-9


# --------------------------------------------------------------------------------------
# 1. Normalising what the student (or the vision model) wrote
# --------------------------------------------------------------------------------------

_UNICODE = {
    "−": "-", "–": "-", "—": "-", "×": "*", "·": "*", "⋅": "*", "÷": "/",
    "²": "^2", "³": "^3", "√": "sqrt", "π": "pi", "₁": "", "₂": "", "₃": "",
    "⇒": " ", "∴": " ", "→": " ", "＝": "=", "\u00a0": " ",
}


def _replace_braced(s: str, cmd: str, nargs: int, fmt) -> str:
    """Replace LaTeX commands like \\frac{a}{b} (handles nesting)."""
    while True:
        i = s.find(cmd)
        if i < 0:
            return s
        j = i + len(cmd)
        args = []
        for _ in range(nargs):
            while j < len(s) and s[j] == " ":
                j += 1
            if j >= len(s) or s[j] != "{":
                return s.replace(cmd, "", 1)  # malformed; drop the command
            depth, k = 0, j
            while k < len(s):
                if s[k] == "{":
                    depth += 1
                elif s[k] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                k += 1
            args.append(s[j + 1:k])
            j = k + 1
        s = s[:i] + fmt(*args) + s[j:]


def normalize(raw: str) -> str:
    """LaTeX / unicode / handwriting quirks -> plain sympy-ish text. Never 'corrects' maths."""
    s = raw.strip().strip("$").strip()
    for a, b in _UNICODE.items():
        s = s.replace(a, b)
    s = re.sub(r"\\(left|right|displaystyle)", "", s)
    s = re.sub(r"\\[,;!:]|\\q?quad|~", " ", s)
    s = re.sub(r"\\text\{\s*(or|and|ya)\s*\}", r" \1 ", s)
    s = re.sub(r"\\(?:text|mathrm|mathbf)\{([^}]*)\}", r"\1", s)
    s = re.sub(r"\\(Rightarrow|implies|therefore|Longrightarrow|to)\b", " ", s)
    s = re.sub(r"\\pm\b", "±", s)
    s = _replace_braced(s, "\\dfrac", 2, lambda a, b: f"(({a})/({b}))")
    s = _replace_braced(s, "\\tfrac", 2, lambda a, b: f"(({a})/({b}))")
    s = _replace_braced(s, "\\frac", 2, lambda a, b: f"(({a})/({b}))")
    s = re.sub(r"\\sqrt\[([^\]]+)\]\{([^{}]*)\}", r"((\2)^(1/(\1)))", s)
    s = _replace_braced(s, "\\sqrt", 1, lambda a: f"sqrt({a})")
    s = re.sub(r"\\(cdot|times|ast)\b", "*", s)
    s = re.sub(r"\\div\b", "/", s)
    s = re.sub(r"\\(le|leq|ge|geq|lt|gt|ne|neq)\b", r" \\\1 ", s)
    s = re.sub(r"([a-zA-Z])_\{?\d+\}?", r"\1", s)  # x_1, x_2 -> x (roots of the same unknown)
    s = s.replace("\\\\", ";")
    s = re.sub(r"\\([a-zA-Z]+)", r"\1", s)  # \alpha -> alpha (rare)
    s = s.replace("{", "(").replace("}", ")")
    s = re.sub(r"^\s*(=>|therefore|so|hence)\s+", "", s, flags=re.I)
    s = s.replace("=>", " ")
    s = re.sub(r"\s+", " ", s).strip().rstrip(".")
    return s


def _parse_side(text: str, evaluate: bool = True):
    text = text.strip()
    if not text:
        raise ValueError("empty side")
    expr = parse_expr(text, local_dict=LOCAL, transformations=TRANSFORMS, evaluate=evaluate)
    if evaluate:
        # exact arithmetic: 2.5 -> 5/2
        expr = expr.xreplace({f: sp.Rational(str(f)) for f in expr.atoms(sp.Float)})
    return expr


# --------------------------------------------------------------------------------------
# 2. Lines
# --------------------------------------------------------------------------------------

@dataclass
class Line:
    raw: str
    kind: str                     # expr | eq | system | roots | empty | unparsed | text (words only, not checked)
    text: str = ""                # normalised text
    expr: Optional[sp.Expr] = None
    eqs: list = field(default_factory=list)   # [(lhs, rhs)] evaluated
    continuation: bool = False    # line starts with '=' (expression chain)
    chain: list = field(default_factory=list)  # expression chain pieces (simplify mode)
    error: str = ""

    @property
    def symbols(self) -> frozenset:
        out = set()
        if self.expr is not None:
            out |= self.expr.free_symbols
        for l, r in self.eqs:
            out |= l.free_symbols | r.free_symbols
        for c in self.chain:
            out |= c.free_symbols
        return frozenset(out)

    @property
    def ok(self) -> bool:
        return self.kind not in ("unparsed", "empty", "text")

    def sympy(self):
        """The line as a sympy object: Eq for one equation, Expr for an expression."""
        if self.kind == "expr":
            return self.expr
        if self.kind == "eq":
            return sp.Eq(*self.eqs[0], evaluate=False)
        return [sp.Eq(l, r, evaluate=False) for l, r in self.eqs]


_SEP = re.compile(r"\s*(?:\bor\b|\band\b|\bya\b|\bathava\b|,|;)\s*", re.I)
_OR = re.compile(r"\bor\b|\bya\b|\bathava\b", re.I)


def _expand_pm(s: str) -> list[str]:
    if "±" not in s:
        return [s]
    return [s.replace("±", "+"), s.replace("±", "-")]


# "Q2.", "Sol:", "Ans:", "Step 3:" in front of a line: labels, not maths.
_LABEL = re.compile(
    r"^\s*(?:Q(?:ue(?:stion)?)?\.?\s*\d*\s*[.):]?|Ans(?:wer)?|Sol(?:ution|n)?|Given|Step\s*\d+|Hence|Therefore|So)"
    r"\s*[.:)\-]\s*", re.I)
# Words that are maths, not prose.
_MATH_WORDS = {"sqrt", "sin", "cos", "tan", "cot", "sec", "log", "exp", "and", "athava"}


_NOTE = [
    re.compile(r"^\s*(?:Q(?:ue(?:stion)?)?|Ans(?:wer)?|Sol(?:ution|n)?|Ex(?:ample)?)\.?\s*(?:no\.?\s*)?\d*\s*[.:),]?\s*$", re.I),
    re.compile(r"^\s*(?:[A-Za-z]\s*\.\s*){2,}[A-Za-z]?\s*[.,:]?\s*$"),   # A.T.Q, / w.r.t. / i.e.
]


def _is_note(s: str) -> bool:
    """'Ans 33.', 'Q5', 'A.T.Q,' (according to the question): labels and abbreviations, not maths."""
    return any(p.match(s) for p in _NOTE)


def _is_words(s: str) -> bool:
    """True when the line is prose ('Solve by factorisation', 'roots are 3 and -2'), not maths.
    A 3+ letter run with a vowel-like letter is a word; 'xyz' or '2abc' stays maths."""
    for tok in re.findall(r"[A-Za-z]{3,}", s):
        if tok.lower() not in _MATH_WORDS and re.search(r"[eioulhdfgkjvw]", tok, re.I):
            return True
    return False


def parse_line(raw: str) -> Line:
    """Text -> Line. A line that isn't maths and has no '=' and almost no operators ('[5]', 'A.T.Q,',
    '(2 marks)') is a note on the page, not a misread step: it is skipped instead of shown as an error."""
    line = _parse_line(raw)
    if line.kind == "unparsed" and "inequalit" in (line.error or ""):
        return Line(raw=line.raw, kind="text", text=line.text)    # 'D < 0', 'x > 0 (speed)': remarks, out of scope
    if line.kind == "unparsed" and "=" not in line.text:
        body = re.sub(r"\\[a-zA-Z]+", "", line.text)
        if len(re.findall(r"(?<=[\w)\]])\s*[-+*/^]\s*(?=[\w(])", body)) < 2:
            return Line(raw=line.raw, kind="text", text=line.text)
    return line


def _parse_line(raw: str) -> Line:
    """Text (LaTeX or plain) -> Line. Mistakes are kept exactly; only notation is normalised."""
    if raw is None or not raw.strip():
        return Line(raw=raw or "", kind="empty")
    s = normalize(raw)
    stripped = _LABEL.sub("", s, count=1).strip()
    if not stripped or _is_words(stripped) or _is_note(s) or _is_note(raw):
        return Line(raw=raw, kind="text", text=s)
    s = stripped
    if re.search(r"[<>≤≥]|\\(le|ge|lt|gt|ne)", s):
        return Line(raw=raw, kind="unparsed", text=s, error="inequalities are not supported yet")
    if "?" in s:
        return Line(raw=raw, kind="unparsed", text=s, error="has a symbol that couldn't be read (?): type what you wrote")
    try:
        continuation = s.startswith("=")
        if continuation:
            s2 = s.lstrip("=").strip()
            pieces = [p for p in s2.split("=")]
            chain = [_parse_side(p) for p in pieces]
            return Line(raw=raw, kind="expr", text=s, expr=chain[-1], continuation=True, chain=chain)

        has_or = bool(_OR.search(s))
        parts = [p for p in _SEP.split(s) if p.strip()]
        expanded = []
        for p in parts:
            expanded.extend(_expand_pm(p))
        parts = expanded

        if len(parts) == 1:
            p = parts[0]
            n_eq = p.count("=")
            if n_eq == 0:
                e = _parse_side(p)
                return Line(raw=raw, kind="expr", text=s, expr=e, chain=[e])
            sides = [_parse_side(x) for x in p.split("=")]
            if n_eq == 1:
                return Line(raw=raw, kind="eq", text=s, eqs=[(sides[0], sides[1])], chain=sides)
            return Line(raw=raw, kind="system", text=s,
                        eqs=[(sides[i], sides[i + 1]) for i in range(len(sides) - 1)], chain=sides)

        # several parts: "x = 2 or x = 3", "x = 2, 3", "x = 2, y = 3", "2x+y=7, x+y=4"
        eqs, last_lhs = [], None
        for p in parts:
            if "=" in p:
                l, r = p.split("=", 1)
                lhs, rhs = _parse_side(l), _parse_side(r)
                eqs.append((lhs, rhs))
                last_lhs = lhs
            else:
                if last_lhs is None:
                    raise ValueError(f"'{p}' has no '='")
                eqs.append((last_lhs, _parse_side(p)))
        assigns = [_assignment(l, r) for l, r in eqs]
        if all(a is not None for a in assigns):
            vars_ = {a[0] for a in assigns}
            kind = "roots" if (has_or or len(vars_) == 1) else "system"
        else:
            kind = "roots" if has_or else "system"
        return Line(raw=raw, kind=kind, text=s, eqs=eqs)
    except Exception as exc:  # noqa: BLE001 — any parse failure is reported to the confirm screen
        if s.count("(") != s.count(")"):
            msg = "a bracket is missing: check it against your page"
        elif re.search(r"[-+*/^=]\s*$", s):
            msg = "the line ends early: is something missing at the end?"
        else:
            msg = "this doesn't look like complete maths: check it against your page"
        return Line(raw=raw, kind="unparsed", text=s, error=msg)


def _assignment(lhs, rhs):
    """x = 3  ->  (x, 3); else None."""
    if isinstance(lhs, sp.Symbol) and not rhs.free_symbols:
        return lhs, rhs
    if isinstance(rhs, sp.Symbol) and not lhs.free_symbols:
        return rhs, lhs
    return None


# --------------------------------------------------------------------------------------
# 3. Solution sets
# --------------------------------------------------------------------------------------

@dataclass
class SolSet:
    kind: str                       # finite | all | empty | unknown
    syms: tuple = ()
    points: list = field(default_factory=list)  # list[tuple] in syms order

    @property
    def known(self) -> bool:
        return self.kind != "unknown"

    def values(self) -> list:
        return [v for p in self.points for v in p]

    def as_dicts(self) -> list[dict]:
        return [dict(zip(self.syms, p)) for p in self.points]


UNKNOWN = SolSet("unknown")


def _num(v) -> complex:
    return complex(sp.N(v))


def _close(a, b) -> bool:
    try:
        return abs(_num(a) - _num(b)) < 1e-7
    except (TypeError, ValueError):
        return False


def _is_real(v) -> bool:
    try:
        return abs(complex(sp.N(v)).imag) < 1e-9
    except (TypeError, ValueError):
        return False


def _sorted_syms(syms) -> tuple:
    return tuple(sorted(syms, key=lambda s: s.name))


def _solve_single(expr, x) -> SolSet:
    try:
        s = sp.solveset(expr, x, domain=sp.S.Reals)
    except Exception:  # noqa: BLE001
        return UNKNOWN
    if s is sp.S.EmptySet:
        return SolSet("empty", (x,))
    if s == sp.S.Reals:
        return SolSet("all", (x,))
    if isinstance(s, sp.FiniteSet):
        return SolSet("finite", (x,), [(v,) for v in s])
    if isinstance(s, sp.Complement) and s.args[0] == sp.S.Reals:
        return SolSet("all", (x,))  # identity except where undefined
    return UNKNOWN


def solve_line(line: Line) -> SolSet:
    """Real solution set of a line, over its own symbols (sorted by name)."""
    if line.kind not in ("eq", "system", "roots"):
        return UNKNOWN
    syms = _sorted_syms(line.symbols)
    if not syms:
        truth = all(_close(l, r) for l, r in line.eqs)
        if line.kind == "roots":
            truth = any(_close(l, r) for l, r in line.eqs)
        return SolSet("all" if truth else "empty", ())
    if line.kind == "roots":
        pts, allk = [], True
        for l, r in line.eqs:
            free = (l - r).free_symbols
            if len(free) != 1 or len(syms) != 1:
                return UNKNOWN
            ss = _solve_single(l - r, syms[0])
            if ss.kind == "finite":
                pts.extend(ss.points)
            elif ss.kind == "all":
                return SolSet("all", syms)
            elif ss.kind == "unknown":
                allk = False
        if not allk:
            return UNKNOWN
        return _dedupe(SolSet("finite" if pts else "empty", syms, pts))
    if len(syms) == 1 and line.kind == "eq":
        l, r = line.eqs[0]
        return _solve_single(l - r, syms[0])
    if len(syms) == 1:  # system in one variable: intersection
        sets = [_solve_single(l - r, syms[0]) for l, r in line.eqs]
        if any(not s.known for s in sets):
            return UNKNOWN
        pts = None
        for s in sets:
            if s.kind == "all":
                continue
            cur = s.points if s.kind == "finite" else []
            pts = cur if pts is None else [p for p in pts if any(_close(p[0], q[0]) for q in cur)]
        if pts is None:
            return SolSet("all", syms)
        return SolSet("finite" if pts else "empty", syms, pts)
    # multi-variable system
    if line.kind == "eq" or len(line.eqs) < len(syms):
        return UNKNOWN
    try:
        sol = sp.solve([l - r for l, r in line.eqs], list(syms), dict=True)
    except Exception:  # noqa: BLE001
        return UNKNOWN
    if not sol:
        return SolSet("empty", syms)
    pts = []
    for d in sol:
        if set(d.keys()) != set(syms) or any(d[s].free_symbols for s in syms):
            return UNKNOWN
        if all(_is_real(d[s]) for s in syms):
            pts.append(tuple(d[s] for s in syms))
    return SolSet("finite" if pts else "empty", syms, pts)


def _dedupe(s: SolSet) -> SolSet:
    out = []
    for p in s.points:
        if not any(all(_close(a, b) for a, b in zip(p, q)) for q in out):
            out.append(p)
    return SolSet(s.kind, s.syms, out)


def same_set(a: SolSet, b: SolSet) -> bool:
    if a.kind != b.kind:
        return False
    if a.kind != "finite":
        return True
    a, b = _dedupe(a), _dedupe(b)
    if len(a.points) != len(b.points):
        return False
    return all(any(all(_close(x, y) for x, y in zip(p, q)) for q in b.points) for p in a.points)


def _subset(a: SolSet, b: SolSet) -> bool:
    """a ⊆ b (finite sets, or empty)."""
    if a.kind == "empty":
        return True
    if a.kind != "finite" or b.kind != "finite":
        return False
    return all(any(all(_close(x, y) for x, y in zip(p, q)) for q in b.points) for p in a.points)


# --------------------------------------------------------------------------------------
# 4. Evaluating a line at a point (the Truth Thread uses this)
# --------------------------------------------------------------------------------------

def _eval_at(expr, point: dict):
    try:
        v = sp.sympify(expr).subs(point)
        v = sp.nsimplify(v) if v.is_Float else sp.simplify(v)
        if v.has(sp.zoo, sp.nan, sp.oo, -sp.oo) or v.free_symbols:
            return None
        return v
    except Exception:  # noqa: BLE001
        return None


@dataclass
class Probe:
    holds: Optional[bool]
    lhs: Optional[sp.Expr] = None
    rhs: Optional[sp.Expr] = None


def holds_at(line: Line, point: dict) -> Probe:
    """Does the line hold for this point? None when the line uses variables not in the point."""
    if line.kind not in ("eq", "system", "roots"):
        return Probe(None)
    if not line.symbols <= set(point):
        return Probe(None)
    results = []
    for l, r in line.eqs:
        lv, rv = _eval_at(l, point), _eval_at(r, point)
        ok = lv is not None and rv is not None and _close(lv, rv)
        results.append(Probe(ok, lv, rv))
    if line.kind == "roots":
        good = [p for p in results if p.holds]
        return good[0] if good else results[0]
    bad = [p for p in results if not p.holds]
    return bad[0] if bad else results[0]


# --------------------------------------------------------------------------------------
# 5. Equivalence of expressions / equations
# --------------------------------------------------------------------------------------

def _probe_points(syms, avoid=()):
    syms = _sorted_syms(syms)
    vals = [v for v in config.PROBE_VALUES]
    if not syms:
        yield {}
        return
    for combo in itertools.islice(itertools.product(vals, repeat=len(syms)), 12):
        yield dict(zip(syms, combo))


def expr_equiv(a, b) -> bool:
    """Identity check: simplify(a - b) == 0, confirmed by numeric probes."""
    try:
        d = sp.simplify(sp.expand(a - b))
    except Exception:  # noqa: BLE001
        return False
    symbolic = d == 0
    checked, agree = 0, True
    for pt in _probe_points(a.free_symbols | b.free_symbols):
        va, vb = _eval_at(a, pt), _eval_at(b, pt)
        if va is None or vb is None:
            continue
        checked += 1
        if not _close(va, vb):
            agree = False
            break
    return symbolic and agree if checked else symbolic


def _eq_proportional(e1, e2) -> bool:
    f1 = sp.expand(e1[0] - e1[1])
    f2 = sp.expand(e2[0] - e2[1])
    if f1 == 0 or f2 == 0:
        return f1 == f2
    try:
        ratio = sp.simplify(f1 / f2)
    except Exception:  # noqa: BLE001
        return False
    return not ratio.free_symbols and ratio != 0


def lines_equivalent(a: Line, b: Line) -> bool:
    """Same solutions (equations) or same value everywhere (expressions)."""
    if a.kind == "expr" and b.kind == "expr":
        return expr_equiv(a.expr, b.expr)
    if a.symbols == b.symbols:
        sa, sb = solve_line(a), solve_line(b)
        if sa.known and sb.known:
            return same_set(sa, sb)
    if len(a.eqs) == len(b.eqs) and a.eqs:
        return all(_eq_proportional(x, y) for x, y in zip(a.eqs, b.eqs))
    return False


# --------------------------------------------------------------------------------------
# 6. Finding the first broken step
# --------------------------------------------------------------------------------------

@dataclass
class StepVerdict:
    ok: Optional[bool]        # None = could not check
    error_type: str = "none"  # none | wrong_step | lost_root | extra_root | not_equivalent | unchecked


def _check_equation_step(a: Line, b: Line, K: SolSet) -> StepVerdict:
    sa = solve_line(a)
    sb = solve_line(b)
    if a.symbols == b.symbols and sa.known and sb.known:
        if same_set(sa, sb):
            return StepVerdict(True)
        if sb.kind == "finite" and _subset(sb, sa):
            return StepVerdict(False, "lost_root")
        if sa.kind == "finite" and _subset(sa, sb):
            return StepVerdict(False, "extra_root")
        return StepVerdict(False, "wrong_step")
    # different variables (elimination / substitution) or infinite sets:
    # every true solution of the problem must still satisfy the new line.
    if K.kind == "finite":
        for pt in K.as_dicts():
            pr = holds_at(b, {s: v for s, v in pt.items()})
            if pr.holds is False:
                return StepVerdict(False, "lost_root" if sb.kind == "finite" and len(sb.points) < len(K.points) else "wrong_step")
        if sb.kind == "finite" and set(sb.syms) <= set(K.syms):
            proj = SolSet("finite", sb.syms, [tuple(d[s] for s in sb.syms) for d in K.as_dicts()])
            if not same_set(_dedupe(proj), sb):
                return StepVerdict(False, "extra_root")
        return StepVerdict(True)
    if K.kind == "empty" and sb.kind == "finite":
        return StepVerdict(False, "extra_root")
    if len(a.eqs) == len(b.eqs) and a.eqs and all(_eq_proportional(x, y) for x, y in zip(a.eqs, b.eqs)):
        return StepVerdict(True)
    return StepVerdict(None, "unchecked")


def detect_mode(lines: list[Line]) -> str:
    first = next((l for l in lines if l.ok), None)
    if first is None:
        return "equation"
    return "expression" if first.kind == "expr" or first.continuation else "equation"


def expression_chain(lines: list[Line]) -> list[tuple[int, sp.Expr]]:
    """Simplify mode: every '=' is a step. Returns [(line_index, expr), ...] in order."""
    out = []
    for i, l in enumerate(lines):
        if not l.ok:
            continue
        pieces = l.chain or ([l.expr] if l.expr is not None else [])
        for p in pieces:
            out.append((i, p))
    return out


@dataclass
class Analysis:
    lines: list
    mode: str                         # equation | expression
    ok: bool                          # True = no broken step found
    broken_k: Optional[int]           # index of the first wrong line
    error_type: str
    true_solutions: SolSet            # K: solutions of the problem (line 0); server-side only
    student_answer: list              # [ {sym: value}, ... ] read from the student's own last lines
    unparsed: list = field(default_factory=list)
    unchecked: list = field(default_factory=list)
    diagnosis: Optional["Diagnosis"] = None

    @property
    def prev_k(self):
        return None if self.broken_k is None else self.broken_k - 1


def analyse(raw_lines: list[str], mode: str = "auto") -> Analysis:
    lines = [parse_line(t) for t in raw_lines]
    lines = [l for l in lines if l.kind not in ("empty", "text")]
    unparsed = [i for i, l in enumerate(lines) if l.kind == "unparsed"]
    m = detect_mode(lines) if mode == "auto" else mode
    if unparsed or not lines:
        return Analysis(lines, m, False, unparsed[0] if unparsed else None, "unparsed", UNKNOWN, [], unparsed)

    if m == "expression":
        chain = expression_chain(lines)
        for (ia, ea), (ib, eb) in zip(chain, chain[1:]):
            if not expr_equiv(ea, eb):
                an = Analysis(lines, m, False, ib, "not_equivalent", UNKNOWN, [])
                an.diagnosis = diagnose(an, ea, eb)
                return an
        return Analysis(lines, m, True, None, "none", UNKNOWN, [])

    K = solve_line(lines[0]) if lines[0].kind in ("eq", "system", "roots") else UNKNOWN
    answer = student_answer(lines)
    unchecked = []
    for k in range(len(lines) - 1):
        a, b = lines[k], lines[k + 1]
        if b.kind == "expr":  # an expression in the middle of an equation solve: skip but note
            unchecked.append(k + 1)
            continue
        v = _check_equation_step(a, b, K)
        if v.ok is None:
            unchecked.append(k + 1)
            continue
        if not v.ok:
            an = Analysis(lines, m, False, k + 1, v.error_type, K, answer, unchecked=unchecked)
            an.diagnosis = diagnose(an)
            return an
    return Analysis(lines, m, True, None, "none", K, answer, unchecked=unchecked)


def first_broken_step(raw_lines: list[str]) -> tuple[Optional[int], str]:
    """(k, error_type) of the first wrong line, or (None, 'none') when every step holds."""
    an = analyse(raw_lines)
    return an.broken_k, an.error_type


# --------------------------------------------------------------------------------------
# 7. The student's own answer, and the Truth Thread
# --------------------------------------------------------------------------------------

def student_answer(lines: list[Line]) -> list[dict]:
    """Read the student's final values from their own bottom-most 'x = value' lines.
    Only letters from the question count: 'a = 1, b = 5, c = 1800' for the formula is not an answer."""
    found: dict = {}
    first = next((l for l in lines if l.kind in ("eq", "roots", "system", "expr")), None)
    unknowns = set().union(*[(l - r).free_symbols for l, r in first.eqs]) if first is not None and first.eqs else None
    for line in reversed(lines):
        if line.kind not in ("eq", "roots", "system"):
            continue
        assigns = [_assignment(l, r) for l, r in line.eqs]
        if not assigns or any(a is None for a in assigns):
            continue
        if unknowns is not None and any(sym not in unknowns for sym, _ in assigns):
            continue
        per = {}
        for s, v in assigns:
            per.setdefault(s, []).append(v)
        for s, vals in per.items():
            found.setdefault(s, vals)
    if not found:
        return []
    syms = _sorted_syms(found)
    return [dict(zip(syms, combo)) for combo in itertools.product(*(found[s] for s in syms))]


def probe_with_answer(raw_lines: list[str], answer: Optional[list[dict]] = None) -> list[Optional[bool]]:
    """The Truth Thread: does the student's own answer make each line true?"""
    lines = [parse_line(t) for t in raw_lines]
    lines = [l for l in lines if l.kind not in ("empty", "text")]
    if answer is None:
        answer = student_answer(lines)
    return [thread_status(l, answer).holds for l in lines]


def thread_status(line: Line, answer: list[dict]) -> Probe:
    """A line is green when every one of the student's answers satisfies it."""
    if not answer:
        return Probe(None)
    probes = [holds_at(line, pt) for pt in answer]
    if any(p.holds is None for p in probes):
        return Probe(None)
    bad = [p for p in probes if not p.holds]
    return bad[0] if bad else probes[0]


def expression_probe(lines: list[Line], x_value=None, avoid=()) -> tuple[dict, list[Optional[bool]], list]:
    """Simplify mode Truth Thread: put one number in every line; lines should all give the same value."""
    syms = _sorted_syms(set().union(*(l.symbols for l in lines)))
    candidates = [x_value] if x_value is not None else [2, 3, 1, 4, 5]
    for v in candidates:
        if v in avoid:
            continue
        pt = {s: v for s in syms}
        vals = []
        for l in lines:
            piece = (l.chain or [l.expr])[-1]
            vals.append(_eval_at(piece, pt))
        if vals and vals[0] is not None:
            return pt, [None if x is None else _close(x, vals[0]) for x in vals], vals
    return {}, [None] * len(lines), [None] * len(lines)


# --------------------------------------------------------------------------------------
# 8. Diagnosing WHICH buggy rule was used (misconceptions.json describes them)
# --------------------------------------------------------------------------------------

@dataclass
class Diagnosis:
    rule_id: str
    node_text: str = ""        # what the student started from, as written (e.g. "(x + 3)^2")
    buggy_text: str = ""       # what their rule turned it into (e.g. "x^2 + 3^2")
    correct_expr: Optional[sp.Expr] = None   # what the node really equals (server-side only)
    missing_expr: Optional[sp.Expr] = None   # correct - buggy (e.g. 6x), server-side only
    correct_line: str = ""     # a correct version of the broken line, if derivable (server-side only)
    kind: str = "node"         # node | equation


def pretty(e) -> str:
    """sympy -> how a student would write it: x^2 + 6x + 9."""
    s = sp.sstr(e)
    s = s.replace("**", "^")
    s = re.sub(r"(\d)\*([a-zA-Z(])", r"\1\2", s)
    s = re.sub(r"([a-zA-Z)])\*([a-zA-Z(])", r"\1\2", s)
    return s.replace("*", "×")


def _wrap(e) -> str:
    t = pretty(e)
    return t if (e.is_Symbol or (e.is_Number and e >= 0)) else f"({t})"


def _groups(s: str):
    """Balanced (...) groups: yields (start, end_inclusive)."""
    stack = []
    for i, ch in enumerate(s):
        if ch == "(":
            stack.append(i)
        elif ch == ")" and stack:
            yield stack.pop(), i


def _split_top(inner: str) -> list[str]:
    """Split 'x - 3 + 2y' at top-level + / - into signed term texts, in the order written."""
    out, depth, cur = [], 0, ""
    for i, ch in enumerate(inner):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        prev = inner[:i].rstrip()[-1:] if inner[:i].strip() else ""
        if ch in "+-" and depth == 0 and prev and prev not in "^*/(+-":
            if cur.strip():
                out.append(cur.strip())
            cur = ch
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return [t.replace(" ", "") for t in out]


def _terms(inner: str):
    """Signed sympy terms in the order the student wrote them."""
    return [_parse_side(t) for t in _split_top(inner)]


def _join(terms) -> str:
    out = ""
    for i, t in enumerate(terms):
        neg = t.could_extract_minus_sign()
        body = pretty(-t if neg else t)
        out += (" - " if neg else " + ") + body if i else ("-" + body if neg else body)
    return out


def _side_candidates(text: str):
    """String-level buggy rewrites of one side. Yields (rule_id, new_text, node_text, buggy_text, correct_expr)."""
    for a, b in _groups(text):
        inner = text[a + 1:b]
        try:
            terms = _terms(inner)
        except Exception:  # noqa: BLE001
            continue
        node = text[a:b + 1]
        after = text[b + 1:]
        before = text[:a]
        # (a + b)^2  -> a^2 + b^2         (square of a sum / difference)
        m = re.match(r"\s*\^\s*\(?\s*2\s*\)?", after)
        if m and len(terms) >= 2:
            full = node + after[:m.end()]
            correct = sp.expand(_parse_side(inner) ** 2)
            buggy_pos = " + ".join(f"{_wrap(-t if t.could_extract_minus_sign() else t)}^2" for t in terms)
            yield ("square_of_sum", text[:a] + f"({buggy_pos})" + after[m.end():], full, buggy_pos, correct)
            if any(t.could_extract_minus_sign() for t in terms):
                signed = ""
                for i, t in enumerate(terms):
                    neg = t.could_extract_minus_sign()
                    piece = f"{_wrap(-t if neg else t)}^2"
                    signed += (" - " if neg else (" + " if i else "")) + piece
                signed = signed.lstrip(" +")
                if signed.startswith("- "):
                    signed = "-" + signed[2:]
                yield ("square_of_difference", text[:a] + f"({signed})" + after[m.end():], full, signed, correct)
            continue
        # sqrt(a + b) -> sqrt(a) + sqrt(b)
        if before.rstrip().endswith("sqrt") and len(terms) >= 2:
            start = before.rstrip().rfind("sqrt")
            roots = [sp.powdenest(sp.sqrt(t), force=True) for t in terms]
            buggy = _join(roots)
            yield ("sqrt_of_sum", text[:start] + f"({buggy})" + after, text[start:b + 1], buggy,
                   sp.sqrt(_parse_side(inner)))
            continue
        # (a + b)(c + d) -> ac + bd       (product of binomials missing the middle terms)
        m2 = re.match(r"\s*\*?\s*\(", after)
        if m2 and len(terms) == 2:
            for c, d in _groups(text):
                if c == b + 1 + m2.end() - 1:
                    try:
                        t2 = _terms(text[c + 1:d])
                    except Exception:  # noqa: BLE001
                        break
                    if len(t2) == 2:
                        buggy = _join([sp.expand(terms[0] * t2[0]), sp.expand(terms[1] * t2[1])])
                        correct = sp.expand(_parse_side(inner) * _parse_side(text[c + 1:d]))
                        yield ("product_missing_middle", text[:a] + f"({buggy})" + text[d + 1:],
                               text[a:d + 1], buggy, correct)
                    break
        # k(a + b) -> ka + b   and   -k(a + b) -> -ka + |k|b
        mk = re.search(r"([+-]?)\s*(\d*\.?\d*)\s*\*?\s*$", before)
        if mk and (mk.group(1) or mk.group(2)) and len(terms) >= 2 and not re.match(r"\s*[\^(]", after):
            sign = -1 if mk.group(1) == "-" else 1
            k = sp.Rational(mk.group(2)) if mk.group(2) else sp.Integer(1)
            k = sign * k
            if k == 1:
                continue
            prefix = text[:mk.start()]
            joiner = " + " if prefix.strip() else ""
            node_full = re.sub(r"^([+-])\s*", r"\1", text[mk.start():b + 1].strip())
            correct = sp.expand(k * _parse_side(inner))
            partial = _join([sp.expand(k * terms[0])] + terms[1:])
            yield ("partial_distribution", prefix + joiner + f"({partial})" + after, node_full, partial, correct)
            if k < 0:
                neg = _join([sp.expand(k * terms[0])] + [sp.expand(abs(k) * t) for t in terms[1:]])
                yield ("negative_distribution", prefix + joiner + f"({neg})" + after, node_full, neg, correct)


def _tree_candidates(side):
    """Tree-level buggy rewrites on an unevaluated side. Yields (rule_id, new_side, node, buggy)."""
    for node in sp.preorder_traversal(side):
        if isinstance(node, sp.Add):
            fr = [t for t in node.args if sp.fraction(t)[1] != 1]
            if len(fr) >= 2:
                (n1, d1), (n2, d2) = sp.fraction(fr[0]), sp.fraction(fr[1])
                buggy = (n1 + n2) / (d1 + d2)
                rest = [t for t in node.args if t not in fr[:2]]
                yield ("fraction_add", side.xreplace({node: sp.Add(buggy, *rest)}), node, buggy)
        if isinstance(node, sp.Mul):
            pows = [a for a in node.args if isinstance(a, sp.Pow) or a.is_Symbol]
            for p, q in itertools.combinations(pows, 2):
                bp, ep = p.as_base_exp()
                bq, eq = q.as_base_exp()
                if bp == bq and bp.free_symbols:
                    buggy = bp ** (ep * eq)
                    others = [a for a in node.args if a not in (p, q)]
                    yield ("exponent_rules", side.xreplace({node: sp.Mul(buggy, *others)}), sp.Mul(p, q, evaluate=False), buggy)
            num, den = sp.fraction(node)
            if den != 1 and isinstance(num, sp.Add):
                parts = num.args
                for i, t in enumerate(parts):
                    q = sp.cancel(t / den)
                    if sp.fraction(q)[1] == 1:
                        buggy = sp.Add(q, *[u for j, u in enumerate(parts) if j != i])
                        yield ("partial_cancel", side.xreplace({node: buggy}), node, buggy)
        if isinstance(node, sp.Pow) and isinstance(node.base, sp.Pow) and node.base.base.free_symbols:
            buggy = node.base.base ** (node.base.exp + node.exp)
            yield ("exponent_rules", side.xreplace({node: buggy}), node, buggy)


def _cand_line(lhs, rhs) -> Line:
    return Line(raw="", kind="eq", eqs=[(sp.sympify(lhs), sp.sympify(rhs))])


def _roots_line(sym, values) -> Line:
    return Line(raw="", kind="roots", eqs=[(sym, v) for v in values])


def diagnose(an: Analysis, prev_expr=None, bad_expr=None) -> Diagnosis:
    """Which misconception turns line k-1 into line k? Tries every known buggy rule."""
    k = an.broken_k
    A, B = an.lines[k - 1], an.lines[k]

    # ---------- simplify mode: expression -> expression ----------
    if an.mode == "expression":
        src = A.text.lstrip("=").split("=")[-1] if A.continuation or "=" in A.text else A.text
        for rule, new_text, node_t, buggy_t, correct in _side_candidates(src):
            try:
                cand = _parse_side(new_text)
            except Exception:  # noqa: BLE001
                continue
            if not expr_equiv(cand, prev_expr) and expr_equiv(cand, bad_expr):
                return Diagnosis(rule, node_t, buggy_t, correct, sp.expand(correct - _parse_side(buggy_t)),
                                 correct_line=pretty(sp.expand(prev_expr)))
        try:
            useq = _parse_side(src, evaluate=False)
            for rule, new_side, node, buggy in _tree_candidates(useq):
                if not expr_equiv(new_side, prev_expr) and expr_equiv(new_side, bad_expr):
                    return Diagnosis(rule, pretty(node), pretty(buggy), sp.simplify(node), None,
                                     correct_line=pretty(sp.simplify(prev_expr)))
        except Exception:  # noqa: BLE001
            pass
        return Diagnosis("unknown", correct_line=pretty(sp.expand(prev_expr)))

    # ---------- equation mode ----------
    sB = solve_line(B)

    def matches(cand: Line) -> bool:
        try:
            if sB.kind in ("empty", "all") and cand.eqs and B.eqs and len(cand.eqs) == len(B.eqs) == 1:
                fc = sp.expand(cand.eqs[0][0] - cand.eqs[0][1])
                fb = sp.expand(B.eqs[0][0] - B.eqs[0][1])
                return sp.simplify(fc - fb) == 0 or sp.simplify(fc + fb) == 0
            return lines_equivalent(cand, B) and not lines_equivalent(cand, A)
        except Exception:  # noqa: BLE001
            return False

    # (1) string rewrites of either side (square of sum, distribution, product, sqrt)
    if A.kind == "eq" and "=" in A.text:
        lt, rt = A.text.split("=", 1)
        for side_idx, side_text in enumerate((lt, rt)):
            for rule, new_text, node_t, buggy_t, correct in _side_candidates(side_text):
                try:
                    new_side = _parse_side(new_text)
                except Exception:  # noqa: BLE001
                    continue
                cand = _cand_line(new_side, A.eqs[0][1]) if side_idx == 0 else _cand_line(A.eqs[0][0], new_side)
                if matches(cand):
                    try:
                        missing = sp.expand(correct - _parse_side(buggy_t))
                    except Exception:  # noqa: BLE001
                        missing = None
                    side_new = new_text.replace(f"({buggy_t})", f"({pretty(correct)})")
                    corr_text = f"{side_new} = {rt}" if side_idx == 0 else f"{lt} = {side_new}"
                    return Diagnosis(rule, node_t.strip(), buggy_t, correct, missing,
                                     re.sub(r"\s+", " ", corr_text).strip())
        # (2) tree rewrites (fractions, exponents, cancelling)
        try:
            ul, ur = _parse_side(lt, evaluate=False), _parse_side(rt, evaluate=False)
            for side_idx, us in enumerate((ul, ur)):
                for rule, new_side, node, buggy in _tree_candidates(us):
                    cand = _cand_line(new_side, A.eqs[0][1]) if side_idx == 0 else _cand_line(A.eqs[0][0], new_side)
                    if matches(cand):
                        return Diagnosis(rule, pretty(node), pretty(buggy), sp.simplify(node),
                                         sp.simplify(node - buggy))
        except Exception:  # noqa: BLE001
            pass

    # (3) whole-equation rules
    if A.kind == "eq":
        lhs, rhs = A.eqs[0]
        f = sp.expand(lhs - rhs)
        syms = list(f.free_symbols)
        if len(syms) == 1:
            x = syms[0]
            poly = sp.Poly(f, x) if f.is_polynomial(x) else None
            deg = poly.degree() if poly is not None else None
            if deg == 2:
                if matches(_cand_line(f.subs(x, -x), 0)):
                    return Diagnosis("factor_sign_slip", pretty(lhs), "", kind="equation",
                                     correct_line=f"{pretty(sp.factor(f))} = 0")
                a_, b_, c_ = poly.all_coeffs()
                D = b_ ** 2 - 4 * a_ * c_
                if D >= 0:
                    for den in (2, a_):
                        r = [(-b_ + sp.sqrt(D)) / den, (-b_ - sp.sqrt(D)) / den]
                        if den != 2 * a_ and matches(_roots_line(x, r)):
                            return Diagnosis("formula_denominator", "", "", kind="equation")
                    if matches(_roots_line(x, [(b_ + sp.sqrt(D)) / (2 * a_), (b_ - sp.sqrt(D)) / (2 * a_)])):
                        return Diagnosis("factor_sign_slip", pretty(lhs), "", kind="equation")
            # transposing a term without changing its sign
            for t in sp.Add.make_args(lhs):
                if matches(_cand_line(lhs - t, rhs + t)):
                    return Diagnosis("transpose_sign", pretty(t), "", kind="equation")
            for t in sp.Add.make_args(rhs):
                if t != 0 and matches(_cand_line(lhs + t, rhs - t)):
                    return Diagnosis("transpose_sign", pretty(t), "", kind="equation")
            b_assign = B.kind in ("eq", "roots") and all(_assignment(l, r) for l, r in B.eqs)
            if deg == 1 and b_assign:
                p, c = poly.all_coeffs()
                for v in {-c - p, -c * p, (p / -c) if c != 0 else None, -c + p, -p}:
                    if v is not None and matches(_roots_line(x, [v])):
                        return Diagnosis("coefficient_as_term", pretty(p), pretty(v), kind="equation")
            if deg == 1:
                # dividing only one term
                for t in sp.Add.make_args(lhs):
                    co = t.as_coeff_Mul()[0]
                    if t.has(x) and abs(co) > 1:
                        rest = lhs - t
                        for cand in (_cand_line(t / co + rest, rhs / co), _cand_line(lhs / co, rhs),
                                     _cand_line(t / co + rest / co, rhs)):
                            if matches(cand):
                                return Diagnosis("partial_division", pretty(co), "", kind="equation")
            # dividing both sides by the unknown
            K = an.true_solutions
            if K.kind == "finite" and any(_close(v, 0) for v in K.values()):
                if matches(_cand_line(sp.cancel(lhs / x), sp.cancel(rhs / x))) or (
                        solve_line(B).kind == "finite" and _subset(solve_line(B), K)
                        and not any(_close(v, 0) for v in solve_line(B).values())):
                    return Diagnosis("divide_by_variable", pretty(x), "", kind="equation")
            # (a)(b) = c, c != 0  ->  a = c or b = c
            if isinstance(lhs, sp.Mul) and not rhs.free_symbols and rhs != 0:
                facs = [fa for fa in lhs.args if fa.free_symbols]
                if len(facs) >= 2:
                    cand = Line(raw="", kind="roots", eqs=[(fa, rhs) for fa in facs])
                    if matches(cand):
                        return Diagnosis("zero_product_nonzero", pretty(rhs), "", kind="equation")
            # (x + a)^2 = c  ->  only the positive square root
            if isinstance(lhs, sp.Pow) and lhs.exp == 2 and K.kind == "finite":
                pos = [v for v in K.values() if _num(v).real >= 0]
                if pos and matches(_roots_line(x, pos)):
                    return Diagnosis("sqrt_lost_negative", "", "", kind="equation")
                sb = solve_line(B)
                if sb.kind == "finite" and len(sb.points) < len(K.points):
                    return Diagnosis("sqrt_lost_negative", "", "", kind="equation")

    # elimination: subtracting the left sides but adding the right sides (or vice versa)
    if A.kind == "system" and len(A.eqs) == 2:
        (l1, r1), (l2, r2) = A.eqs
        for cand in (_cand_line(l1 - l2, r1 + r2), _cand_line(l1 + l2, r1 - r2),
                     _cand_line(l2 - l1, r2 + r1), _cand_line(l2 + l1, r2 - r1)):
            cand_syms = cand.symbols
            if B.eqs and (B.symbols <= cand_syms or cand_syms <= B.symbols):
                sc, sb = solve_line(cand), solve_line(B)
                same = sc.known and sb.known and cand_syms == B.symbols and same_set(sc, sb)
                if same or _eq_proportional(cand.eqs[0], B.eqs[0]):
                    return Diagnosis("elimination_sign", "", "", kind="equation")

    # lost roots without a recognisable rule are almost always "divided by the unknown"
    if an.error_type == "lost_root":
        return Diagnosis("divide_by_variable" if any(_close(v, 0) for v in an.true_solutions.values())
                         else "unknown", kind="equation")
    return Diagnosis("unknown", kind="equation")


# --------------------------------------------------------------------------------------
# 9. Counterexamples, built from the student's own rule and checked by SymPy
# --------------------------------------------------------------------------------------

@dataclass
class Counterexample:
    lhs_text: str        # e.g. "(2 + 3)^2"
    rhs_text: str        # e.g. "2^2 + 3^2"
    lhs_value: sp.Expr   # 25
    rhs_value: sp.Expr   # 13
    probe: dict = field(default_factory=dict)

    @property
    def differs(self) -> bool:
        return not _close(self.lhs_value, self.rhs_value)


def _plug(text: str, point: dict) -> str:
    """Write the numbers into the student's own text: 5x with x=2 -> 5×2."""
    out = text
    for s, v in point.items():
        val = str(v) if (v >= 0 and sp.sympify(v).is_Integer) else f"({v})"
        out = re.sub(rf"(?<=[\d)]){s.name}\b", f"×{val}", out)
        out = re.sub(rf"(?<![A-Za-z]){s.name}(?![A-Za-z])", val, out)
    return out.replace("*", "×")


def _generic(rule_id: str) -> dict:
    from .rules import RULES  # local import: rules.py reads data/misconceptions.json
    rule = RULES.get(rule_id) or RULES["square_of_sum"]
    return rule["counterexample"]


def _value(text: str):
    return sp.nsimplify(_parse_side(text.replace("×", "*")))


def counterexample(rule_id: str, diag: Optional[Diagnosis] = None, avoid_values=(),
                   student_lines: Optional[list[Line]] = None) -> Counterexample:
    """Counterexample built from the student's own rule; SymPy computes both sides.

    avoid_values: numbers that must not appear as the probe (the true answers)."""
    avoid = [sp.nsimplify(v) for v in avoid_values]
    if diag is not None and diag.kind == "node" and diag.node_text and diag.buggy_text:
        try:
            node_e, bug_e = _parse_side(diag.node_text), _parse_side(diag.buggy_text)
            syms = _sorted_syms(node_e.free_symbols | bug_e.free_symbols)
            for need_whole in (True, False):  # prefer numbers a student can work out by hand
                for v in (2, 1, 3, 4, 5, -1):
                    if any(_close(v, a) for a in avoid):
                        continue
                    pt = {s: sp.Integer(v) for s in syms}
                    lv, rv = _eval_at(node_e, pt), _eval_at(bug_e, pt)
                    if lv is None or rv is None or _close(lv, rv):
                        continue
                    if need_whole and not (lv.is_Integer and rv.is_Integer):
                        continue
                    return Counterexample(_plug(diag.node_text, pt), _plug(diag.buggy_text, pt), lv, rv, pt)
        except Exception:  # noqa: BLE001
            pass
    g = _generic(rule_id)
    return Counterexample(g["lhs"], g["rhs"], _value(g["lhs"]), _value(g["rhs"]))


# --------------------------------------------------------------------------------------
# 10. Checking the student's fix and final answers
# --------------------------------------------------------------------------------------

def verify_fix(prev_line: str, new_line: str, problem_line: Optional[str] = None) -> bool:
    """Is new_line a correct next step after prev_line? (Same solutions / same value.)"""
    a, b = parse_line(prev_line), parse_line(new_line)
    if not (a.ok and b.ok):
        return False
    if a.kind == "expr" or a.continuation:
        pa = (a.chain or [a.expr])[-1]
        pb = (b.chain or [b.expr])[0] if b.kind == "expr" else None
        if pb is None and b.kind == "eq":  # "(x+3)^2 = x^2 + 6x + 9" written as a claim
            return expr_equiv(b.eqs[0][0], b.eqs[0][1]) and expr_equiv(pa, b.eqs[0][1])
        return pb is not None and all(expr_equiv(pa, c) for c in (b.chain or [b.expr]))
    K = solve_line(parse_line(problem_line)) if problem_line else solve_line(a)
    return bool(_check_equation_step(a, b, K).ok)


def check_answer(problem: str, answer: str) -> bool:
    """Does the student's final answer match SymPy's solution of the problem?"""
    p, a = parse_line(problem), parse_line(answer)
    if not (p.ok and a.ok):
        return False
    if p.kind == "expr":  # simplify problem: answer is an equivalent expression (or 'expr = ...')
        target = (a.chain or [a.expr])[-1] if a.kind == "expr" else a.eqs[-1][1]
        return expr_equiv(p.expr, target)
    K = solve_line(p)
    if a.kind == "expr":
        if len(K.syms) == 1 and not a.expr.free_symbols and K.kind == "finite" and len(K.points) == 1:
            return _close(K.points[0][0], a.expr)
        return False
    S = solve_line(a)
    if set(S.syms) == set(K.syms) and S.known and K.known:
        # reorder S to K's symbol order
        if S.syms != K.syms and S.kind == "finite":
            idx = [S.syms.index(s) for s in K.syms]
            S = SolSet(S.kind, K.syms, [tuple(p_[i] for i in idx) for p_ in S.points])
        return same_set(S, K)
    return False


def solutions_text(problem: str) -> list[str]:
    """Server-side only (guard + eval). Never sent to the student."""
    K = solve_line(parse_line(problem))
    return [pretty(v) for v in K.values()]


# --------------------------------------------------------------------------------------
# Hints: what kind of slip was it? (used for slow, topic-first hints; never reveals the fix)
# --------------------------------------------------------------------------------------

def _pretty_term(t: str) -> str:
    """'+2(x-3)' -> '2(x - 3)' for a hint ('the sign in front of 2(x - 3)')."""
    body = t.lstrip("+-").strip()
    return re.sub(r"\s*([+\-=])\s*", r" \1 ", body).replace("( ", "(").strip()


def sign_slip(a_text: str, b_text: str) -> Optional[str]:
    """If flipping ONE sign in line B makes A -> B a valid step, return that term as the student wrote it."""
    a, b = parse_line(a_text), parse_line(b_text)
    if not (a.ok and b.ok) or b.kind not in ("eq", "expr"):
        return None
    def _diff(line):
        return sp.expand(line.eqs[0][0] - line.eqs[0][1]) if line.kind == "eq" else sp.expand(line.expr)

    sides = (b.text.lstrip("=").split("=") if b.kind == "eq" else [b.text.lstrip("=")])
    loose = None
    for si, side in enumerate(sides):
        terms = _split_top(side.strip())
        for ti, term in enumerate(terms):
            flipped = ("-" + term[1:] if term[0] == "+" else "+" + term[1:]) if term[0] in "+-" else "-" + term
            new_side = "".join(terms[:ti] + [flipped] + terms[ti + 1:]).lstrip("+")
            new_sides = list(sides)
            new_sides[si] = new_side
            try:
                cand = parse_line(" = ".join(new_sides))
                if not (cand.ok and lines_equivalent(a, cand)):
                    continue
                if a.kind == cand.kind and sp.expand(_diff(a) - _diff(cand)) == 0:
                    return _pretty_term(term)          # exactly the line before: best match
                loose = loose or _pretty_term(term)   # same answers only
            except Exception:  # noqa: BLE001
                continue
    return loose


# rule id -> what the slip is "about", in words a Class 10 student knows
RULE_TOPIC = {
    "square_of_sum": "squaring a bracket", "square_of_difference": "squaring a bracket",
    "product_missing_middle": "multiplying two brackets", "partial_distribution": "multiplying into a bracket",
    "negative_distribution": "+ and − signs when opening a bracket", "sqrt_of_sum": "square roots",
    "fraction_add": "adding fractions", "exponent_rules": "powers", "partial_cancel": "cancelling in a fraction",
    "transpose_sign": "+ and − signs when moving a term across =", "coefficient_as_term": "the number in front of x",
    "partial_division": "dividing", "factor_sign_slip": "+ and − signs in the brackets",
    "formula_denominator": "the quadratic formula", "divide_by_variable": "dividing by x",
    "zero_product_nonzero": "splitting brackets into two answers", "sqrt_lost_negative": "square roots",
    "elimination_sign": "+ and − signs when subtracting two equations",
}


def step_topic(a_text: str, b_text: str, rule_id: str = "unknown") -> tuple[str, Optional[str]]:
    """(topic in plain words, the term to look at or None) for the step A -> B."""
    term = sign_slip(a_text, b_text)
    if rule_id in RULE_TOPIC:
        return RULE_TOPIC[rule_id], term
    if term:
        return "+ and − signs", term
    a, b = normalize(a_text), normalize(b_text)
    if b.count("(") > a.count("("):
        return "taking something common (factorising)", None
    if b.count("(") < a.count("("):
        return "multiplying out brackets", None
    if "sqrt" in a + b:
        return "square roots", None
    if "^" in a and a.count("^") != b.count("^"):
        return "powers and squares", None
    if "/" in b and "/" not in a:
        return "dividing", None
    return "adding and subtracting terms", None
