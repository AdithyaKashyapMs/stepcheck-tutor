"""tutor.py — the fixed sequence of tutor steps. One state at a time, never a free chat.

CONFIRM -> CONFIDENCE -> LOCATE (Truth Thread) -> EXPLAIN -> CONFLICT -> FIX -> FINISH -> TWIN -> DONE
                                         any state --(struggle ladder, rung 5)--> HANDOFF (Didi card)

The tutor decides the move and its slots. llm.py words it. guard.py checks it.
The true answer and the corrected line never leave this object (see `view()`).
"""
from __future__ import annotations

import json
import random
import re
import time
import uuid
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Optional

import sympy as sp

from . import checker, config, explain, guard, llm
from .rules import chips_for, rule
from .struggle import Struggle, classify

CONFIRM, READ, CONFIDENCE, NEXT, LOCATE, WHY, EXPLAIN, CONFLICT, FIX, FINISH, REDO, TWIN, REFLECT, DONE, HANDOFF = (
    "CONFIRM", "READ", "CONFIDENCE", "NEXT", "LOCATE", "WHY", "EXPLAIN", "CONFLICT", "FIX", "FINISH", "REDO", "TWIN", "REFLECT",
    "DONE", "HANDOFF")
STATES = [CONFIRM, READ, CONFIDENCE, NEXT, LOCATE, WHY, EXPLAIN, CONFLICT, FIX, FINISH, REDO, TWIN, REFLECT, DONE, HANDOFF]
KIND_LABEL = {  # kind of slip -> (English, Hinglish) button text
    "sign": ("+ / − sign", "+ / − sign"), "multiply": ("Opening brackets", "Bracket kholna"),
    "square": ("Squaring", "Square karna"), "divide": ("Dividing", "Divide karna"), "fraction": ("Fractions", "Fractions"),
    "root": ("Square root", "Square root"), "power": ("Powers", "Power"), "factor": ("Taking common", "Common nikalna"),
    "move": ("Moving to the other side", "Dusri side le jaana"), "lost": ("A lost answer", "Ek answer chhoot gaya"),
    "formula": ("The formula", "Formula"),
}
GUESS_SECONDS = 20   # two wrong tries closer than this = guessing, not thinking
HINT_GAP = 12        # hints asked faster than this, with no try in between = skimming
REDO_AFTER = 3   # wrong tries + hints used at or above this -> ask for the whole solution again
MCQ_AFTER = 3      # wrong guesses at the mistake before switching to tap-to-answer choices (only after many mistakes)
REFLECT_AFTER = 3  # same bar for "why?" and "what will you check next time?": an easy slip gets no extra turns
MATH_STATES = (NEXT, FIX, FINISH, TWIN)


@lru_cache(maxsize=1)
def _twins() -> dict:
    return json.loads((config.DATA_DIR / "twins.json").read_text(encoding="utf-8"))["twins"]


def pick_twin(rule_id: str, mode: str, avoid: str = "") -> str:
    want_expr = mode == "expression"
    pool = _twins().get(rule_id, []) + _twins()["unknown"]
    for p in pool:
        is_expr = checker.parse_line(p).kind == "expr"
        if is_expr == want_expr and checker.normalize(p) != checker.normalize(avoid):
            return p
    return pool[0]


def _num_text(v) -> str:
    v = sp.nsimplify(v)
    return checker.pretty(v)


def _is_simplified(text: str) -> bool:
    """Simplify mode: the final answer must be fully expanded (no (..)^n, no (..)(..))."""
    t = checker.normalize(text).lstrip("=").split("=")[-1]
    if re.search(r"\)\s*\^|\)\s*\(|\d\s*\(|\)\s*[a-z]", t):
        return False
    try:
        e = checker._parse_side(t)
    except Exception:  # noqa: BLE001
        return False
    return len(checker._split_top(t)) <= len(sp.Add.make_args(sp.expand(e)))


@dataclass
class Msg:
    role: str              # tutor | student | system
    text: str
    move: str = ""
    source: str = ""       # template | gemini | fallback
    ts: float = field(default_factory=time.time)


class Session:
    def __init__(self, lines: list[dict], persona: str = "bhai", lang: Optional[str] = None,
                 image_id: Optional[str] = None, image_size: Optional[tuple] = None, source: str = "typed"):
        self.id = uuid.uuid4().hex[:12]
        self.persona = persona if persona in ("bhai", "teacher") else "bhai"
        self.lang = lang or ("hi" if self.persona == "bhai" else "en")
        self.lines = [self._line(d, i) for i, d in enumerate(lines)]
        self.image_id = image_id
        self.image_size = image_size
        self.source = source
        self.mode = "auto"
        self.state = CONFIRM
        self.prev_state: Optional[str] = None
        self.messages: list[Msg] = []
        self.struggle = Struggle()
        self.analysis: Optional[checker.Analysis] = None
        self.diag: Optional[checker.Diagnosis] = None
        self.ce: Optional[checker.Counterexample] = None
        self.confident: Optional[bool] = None
        self.tested: dict = {}            # line index -> {"status", "lhs", "rhs"}
        self.thread_hint_given = False
        self.hints_used: dict = {}        # state -> how many hints given in that step (slow, one at a time)
        self.got_line = False             # student's explanation: named the right line ...
        self.got_what = False             # ... and the right kind of slip
        self.wrong_tries = 0
        self.attempt_no = 1
        # how a stuck student behaves (see README: "the stuck student")
        self.clock = time.time            # replaceable in tests
        self.pending: Optional[dict] = None   # a tiny question waiting for a number {"expect": value}
        self.last_wrong: dict = {}        # state -> time of the last wrong try
        self.slowed: set = set()          # states where we already said "slow down"
        self.warmed: set = set()          # states where a frozen student got a warm-up question
        self.last_hint_ts = 0.0
        self.tried_since_hint = True
        self.hint_mash = 0
        self.why_next: Optional[str] = None
        self.mcq: Optional[dict] = None
        self.unread: Optional[int] = None   # index of a line the photo reader couldn't read   # tap-to-answer questions for a student who is stuck finding the mistake
        self.why_pushed = False
        self.takeaway: Optional[str] = None
        self.redo_done = False
        self.focus: list = []             # line indices circled on the photo; shrinks with every hint
        self.focus_span: Optional[list] = None   # [start, end] fraction of the one focused line: the exact piece
        self.pick_tries = 0
        self.found_first_try: Optional[bool] = None
        self.rule_tries = 0
        self.fix_line: Optional[str] = None
        self.attempts: list = []          # the student's own attempts (for the Didi card)
        self.twin: Optional[str] = None
        self.twin_solved = False
        self.guard_blocks: list = []
        self.answers_shown = 0
        self.answer_requests = 0
        self.max_rung = 0
        self.didi_card: Optional[dict] = None
        self.started = time.time()
        self.last_activity = time.time()
        self.parse_errors: dict = {}

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _line(d, i) -> dict:
        if isinstance(d, str):
            d = {"latex": d}
        return {"id": i, "latex": str(d.get("latex", "")).strip(), "box_2d": d.get("box_2d") or [],
                "confidence": d.get("confidence"), "status": "unknown"}

    @property
    def texts(self) -> list[str]:
        return [l["latex"] for l in self.lines]

    @property
    def short(self) -> bool:
        return self.struggle.rung >= 1

    @property
    def k(self) -> Optional[int]:
        return self.analysis.broken_k if self.analysis else None

    def _rule(self) -> dict:
        return rule(self.diag.rule_id if self.diag else "unknown")

    def secrets(self) -> guard.Secrets:
        """Everything the guard must protect, plus what the student wrote (always quotable)."""
        an = self.analysis
        pts = []
        if an and an.true_solutions.kind == "finite":
            pts = an.true_solutions.as_dicts()
        leak = []
        correct_lines = []
        if self.diag:
            if self.diag.correct_expr is not None and self.diag.correct_expr.free_symbols:
                leak.append(sp.expand(self.diag.correct_expr))
            if self.diag.missing_expr is not None and getattr(self.diag.missing_expr, "free_symbols", None):
                leak.append(self.diag.missing_expr)
            if self.diag.correct_line:
                correct_lines.append(self.diag.correct_line)
        if an and an.mode == "expression" and an.lines and an.lines[0].ok:
            first = (an.lines[0].chain or [an.lines[0].expr])[0]
            leak.append(sp.expand(first))
        allowed = list(self.texts)
        for t in self.texts:
            allowed.extend(p for p in checker.normalize(t).lstrip("=").split("="))
        if self.diag:
            allowed += [self.diag.node_text, self.diag.buggy_text]
        if self.ce:
            allowed += [self.ce.lhs_text, self.ce.rhs_text]
        if self.twin:
            allowed.append(self.twin)
            if self.state == TWIN:
                T = checker.solve_line(checker.parse_line(self.twin))
                if T.kind == "finite":
                    pts = pts + T.as_dicts()
                tl = checker.parse_line(self.twin)
                if tl.kind == "expr":
                    leak.append(sp.expand(tl.expr))
        w = self._rule().get("worked", {})
        allowed += [w.get("problem", "")] + w.get("steps", [])
        allowed += [a["text"] for a in self.attempts]
        own_vals = list(an.student_answer) if an else []
        return guard.Secrets(answer_points=pts, correct_lines=correct_lines, leak_exprs=leak,
                             allowed_texts=[a for a in allowed if a], allowed_values=own_vals)

    def _say(self, move: str, **slots) -> None:
        sec = self.secrets()
        w = llm.word(move, slots, self.persona, self.lang, sec, short=self.short and not move.startswith("rung_"),
                     use_llm=False if move.startswith("mcq_") else None)   # tap replies: short and exact
        self.guard_blocks.extend(w.blocked)
        if not guard.check(w.text, sec).ok:  # final audit: never deliver a leak
            self.guard_blocks.append("final_audit")
            w = llm.Worded(llm.fill("fallback", {}, self.persona, self.lang), "fallback")
        self.messages.append(Msg("tutor", w.text, move, w.source))

    def _student(self, text: str) -> None:
        self.messages.append(Msg("student", text))
        self.last_activity = time.time()

    def _prompt_slots(self) -> dict:
        k = self.k or 1
        return {"n": k + 1, "prev": k, "prev_line": self._prev_text() if self.k is not None else ""}

    def _prompt(self) -> str:
        return llm.fill(f"prompt_{self.state}", self._prompt_slots(), self.persona, "en" if self.lang == "kn" else self.lang)

    def _bump(self, kind: str) -> None:
        """Add struggle points; climb the ladder when the threshold is crossed."""
        moved = {"wrong": self.struggle.wrong_retry, "confused": self.struggle.confused,
                 "idle": self.struggle.idle}[kind](self.state)
        if moved:
            self._rung_up()

    def _rung_up(self) -> None:
        r = self.struggle.rung
        self.max_rung = max(self.max_rung, r)
        rd = self._rule()
        if r in (1, 2):
            return   # quietly: messages get shorter (see self.short); no "I'll keep it short" announcement,
            #          and the student's chosen language is never switched on them
        if r == 3:
            self._say("rung_raju", story=rd["raju"])
        elif r == 4:
            w = rd["worked"]
            self._say("rung_worked", problem=w["problem"], steps=" → ".join(w["steps"]))
        elif r >= 5:
            self._say("rung_didi")
            self.prev_state = self.state
            self.state = HANDOFF
            self.didi_card = self._didi()

    # ------------------------------------------------------------------ public API
    def handle(self, event: dict) -> dict:
        etype = event.get("type", "")
        p = event.get("payload", {}) or {}
        self.last_activity = time.time()
        if etype in ("say", "submit", "conflict_answer", "pick_line", "pick_rule", "new_attempt"):
            self.tried_since_hint = True
        fn = getattr(self, f"_on_{etype}", None)
        if fn is None:
            self._say("off_track", prompt=self._prompt())
        else:
            fn(p)
        return self.view()

    # ------------------------------------------------------------------ events
    def _on_confirm(self, p: dict) -> None:
        if self.state != CONFIRM:
            return
        texts = [t for t in (p.get("lines") or self.texts) if str(t).strip()]
        boxes = {i: l for i, l in enumerate(self.lines)}
        # Words-only lines ("Q2. Solve by factorisation:", "Sol:", "Ans: roots are ...") are notes, not steps.
        keep = [i for i, t in enumerate(texts) if checker.parse_line(t).kind != "text"]
        self.lines = [dict(self._line({"latex": texts[i], "box_2d": boxes.get(i, {}).get("box_2d"),
                                       "confidence": boxes.get(i, {}).get("confidence")}, n)) for n, i in enumerate(keep)]
        self.mode = p.get("mode", "auto")
        if not self.lines:
            self.parse_errors = {0: "Write the question as a maths line."}
            return
        an = checker.analyse(self.texts, self.mode)
        if an.unparsed and self.source == "typed":
            self.parse_errors = {keep[i]: an.lines[i].error for i in an.unparsed}  # index on the page, notes included
            return
        self.parse_errors = {}
        if an.unparsed:          # photo: no check screen; ask about the one unclear line right here in the chat
            self.state = READ
            self._ask_unread(an.unparsed[0], first=True)
            return
        self._start_checking(an)

    def _start_checking(self, an) -> None:
        self.focus, self.focus_span = [], None
        self.analysis, self.diag = an, an.diagnosis
        self.mode = an.mode
        self.state = CONFIDENCE
        self._say("greet_confidence", n_lines=len(self.lines))

    # ------------------------------------------------------------------ a line the photo reader couldn't read: ask in chat
    def _ask_unread(self, i: int, first: bool = False) -> None:
        self.unread = i
        self.focus, self.focus_span = [i], None       # circled on the photo
        self._say("read_unclear" if first else "read_next", line=self.texts[i])

    def _read_line(self, text: str) -> None:
        self._student(text)
        line = checker.parse_line(text)
        if line.kind == "unparsed":
            self._say("read_still", why=line.error or "")
            return
        if line.kind == "text":
            self.lines.pop(self.unread)
        else:
            self.lines[self.unread]["latex"] = text
            self._say("read_ok")
        self._after_read()

    def _after_read(self) -> None:
        if not self.lines:
            self._say("read_nothing")
            self.state = CONFIRM
            return
        an = checker.analyse(self.texts, self.mode)
        if an.unparsed:
            self._ask_unread(an.unparsed[0])
            return
        self._start_checking(an)

    def _on_confidence(self, p: dict) -> None:
        if self.state != CONFIDENCE:
            return
        self.confident = bool(p.get("sure"))
        self._student("Sure" if self.confident else "Not sure")
        an = self.analysis
        if an.ok:
            for l in self.lines:
                l["status"] = "ok"
            if not self._already_final(self.texts[-1]):   # right so far, but they stopped before the answer
                self.state = NEXT
                self._say("next_start" if len(self.lines) == 1 else "next_ask", last=self.texts[-1])
                return
            self.state = DONE
            self._say("all_correct")
            return
        self.state = LOCATE
        if an.mode == "expression":
            pt, _, vals = checker.expression_probe(an.lines)
            self._probe = (pt, vals)
            xs = ", ".join(f"{s} = {v}" for s, v in pt.items())
            self._say("locate_expr", x=xs)
            return
        if not an.student_answer:
            self._say("locate_noanswer")
            return
        ans = self._answer_text()
        fits = [checker.thread_status(l, an.student_answer).holds for l in an.lines]
        if all(f is True for f in fits):
            self._say("locate_lostroot", answer=ans)
            return
        self._say("locate_intro" if self.confident else "locate_intro_unsure", answer=ans)

    def _answer_text(self) -> str:
        pts = self.analysis.student_answer
        syms = sorted({s for pt in pts for s in pt}, key=lambda s: s.name)
        parts = []
        for s in syms:
            vals = []
            for pt in pts:
                t = _num_text(pt[s])
                if t not in vals:
                    vals.append(t)
            parts.append(" or ".join(f"{s} = {v}" for v in vals))
        return ", ".join(parts)

    def _on_test_line(self, p: dict) -> None:
        if self.state != LOCATE:
            self._say("off_track", prompt=self._prompt())
            return
        i = int(p.get("index", -1))
        if not 0 <= i < len(self.lines):
            return
        self._student(f"Test line {i + 1}")
        an = self.analysis
        if an.mode == "expression":
            pt, vals = getattr(self, "_probe", ({}, []))
            if i >= len(vals) or vals[i] is None or vals[0] is None:
                self._say("thread_unknown", n=i + 1)
                return
            same = checker._close(vals[i], vals[0])
            self.tested[i] = {"status": "fits" if same else "misses", "lhs": _num_text(vals[i]), "rhs": _num_text(vals[0])}
            self.lines[i]["status"] = self.tested[i]["status"]
            self._say("thread_expr_fits" if same else "thread_expr_misses", n=i + 1,
                      value=_num_text(vals[i]), first=_num_text(vals[0]))
        else:
            pr = checker.thread_status(an.lines[i], an.student_answer)
            if pr.holds is None:
                self._say("thread_unknown", n=i + 1)
                return
            st = "fits" if pr.holds else "misses"
            self.tested[i] = {"status": st, "lhs": _num_text(pr.lhs), "rhs": _num_text(pr.rhs)}
            self.lines[i]["status"] = st
            self._say("thread_fits" if pr.holds else "thread_misses", n=i + 1, lhs=_num_text(pr.lhs), rhs=_num_text(pr.rhs))
        statuses = {v["status"] for v in self.tested.values()}
        if not self.thread_hint_given and {"fits", "misses"} <= statuses:
            self.thread_hint_given = True
            self._say("thread_next")

    def _on_pick_line(self, p: dict) -> None:
        if self.state != LOCATE:
            self._say("off_track", prompt=self._prompt())
            return
        i = int(p.get("index", -1))
        if not 0 <= i < len(self.lines):
            return
        self._student(f"I think it's line {i + 1}")
        self.pick_tries += 1
        k = self.k
        if i == k:
            self.found_first_try = self.pick_tries == 1
            self.focus, self.focus_span = [], None
            for j, l in enumerate(self.lines):
                l["status"] = "ok" if j < k else ("broken" if j == k else "after")
            self._say("pick_right", n=k + 1, prev=k)
            if self.diag and self.diag.rule_id != "unknown":
                self.state = EXPLAIN
                self._say("explain_ask", n=k + 1, prev=k)
            else:
                self._enter_fix()
            return
        self._say("pick_too_early" if i < k else "pick_too_late", n=i + 1)
        self._bump("wrong")
        if self.state == LOCATE and self.struggle.rung >= 1:
            self._give_hint()

    # ------------------------------------------------------------------ the student explains the mistake
    def _mark_found(self) -> None:
        k = self.k
        self.focus, self.focus_span = [], None
        self.mcq = None
        for j, l in enumerate(self.lines):
            l["status"] = "ok" if j < k else ("broken" if j == k else "after")

    def _judge_explanation(self, text: str) -> None:
        """The student says what the mistake is, in their own words. No line numbers needed:
        we check WHAT they say is wrong (kind of slip, the piece they point at, or a corrected step)."""
        k = self.k
        r = explain.read(text, self.texts)
        rid = self.diag.rule_id if self.diag else "unknown"
        topic, term = self._topic()
        acc = explain.accepted_kinds(rid, topic, bool(term))
        flat = checker.normalize(text).replace(" ", "")
        pointed = bool(term and checker.normalize(term).replace(" ", "") in flat)
        if self.diag and self.diag.buggy_text:
            pointed = pointed or checker.normalize(self.diag.buggy_text).replace(" ", "") in flat
        what_ok = bool(r.kinds & acc)
        what_wrong = bool(r.kinds) and not what_ok
        problem = self.texts[0] if self.analysis.mode == "equation" else None
        same_kind = bool(r.fix) and (checker.parse_line(r.fix).kind == "expr") == (self.analysis.mode == "expression")
        fix_ok = same_kind and checker.verify_fix(self._prev_text(), r.fix, problem) and \
            checker.normalize(r.fix).replace(" ", "") != checker.normalize(self._prev_text()).replace(" ", "")

        if fix_ok:
            self._mark_found()
            self.found_first_try = self.wrong_tries == 0
            self.fix_line = r.fix
            self.lines[k]["status"] = "fixed"
            self.lines[k]["fixed_text"] = r.fix
            self._say("explain_right_fix")
            if self._already_final(r.fix):
                self._after_fixed()
            else:
                self.state = FINISH
                self._say("prompt_FINISH")
            return
        if what_ok:
            self._mark_found()
            self.found_first_try = self.wrong_tries == 0
            self._say("explain_right", topic=topic, step=self.texts[k])
            self.why_next = "conflict" if rid != "unknown" else "fix"
            if self._effort() >= REFLECT_AFTER:   # it was hard: one line on why makes it stick
                self.state = WHY
                self._say("why_ask")
            else:
                self._after_why()
            return
        if what_wrong:
            self.wrong_tries += 1
            self._say("explain_what_wrong")
            if self._note_wrong():
                return
            self._bump("wrong")
            if self.state == LOCATE and self.wrong_tries >= MCQ_AFTER and self._start_mcq():
                return
            if self.state == LOCATE and self.struggle.rung >= 1:
                self._give_hint()
        elif pointed:
            self._say("explain_part_only")
        else:
            self._say("explain_unclear")

    def _on_pick_rule(self, p: dict) -> None:
        if self.state != EXPLAIN:
            self._say("off_track", prompt=self._prompt())
            return
        rid = p.get("rule_id", "")
        self._student(rule(rid)["chip"])
        self.rule_tries += 1
        if rid == self.diag.rule_id:
            self._say("explain_match")
            self._enter_conflict()
            return
        if rid == "unknown":
            self._bump("confused")
        else:
            self._bump("wrong")
        if self.state != EXPLAIN:
            return
        if self.diag.node_text and self.diag.buggy_text:
            self._say("explain_other", n=self.k + 1, node=self.diag.node_text, buggy=self.diag.buggy_text)
        else:
            self._say("explain_other_generic", n=self.k + 1, prev=self.k)
        if self.rule_tries >= 2:  # don't loop forever on chips: test the rule they actually used
            self._enter_conflict()

    def _enter_conflict(self) -> None:
        avoid = self.analysis.true_solutions.values() if self.analysis.true_solutions.kind == "finite" else []
        self.ce = checker.counterexample(self.diag.rule_id, self.diag, avoid_values=avoid)
        self.state = CONFLICT
        self._say("conflict_ask", lhs=self.ce.lhs_text, rhs=self.ce.rhs_text)

    def _on_conflict_answer(self, p: dict) -> None:
        if self.state != CONFLICT:
            self._say("off_track", prompt=self._prompt())
            return
        lhs_in, rhs_in = str(p.get("lhs", "")).strip(), str(p.get("rhs", "")).strip()
        self._student(f"{self.ce.lhs_text} = {lhs_in},  {self.ce.rhs_text} = {rhs_in}")
        self.attempts.append({"state": CONFLICT, "text": f"{lhs_in} | {rhs_in}"})

        def ok(given, target):
            try:
                return checker._close(checker._parse_side(checker.normalize(given)), target)
            except Exception:  # noqa: BLE001
                return False
        lo, ro = ok(lhs_in, self.ce.lhs_value), ok(rhs_in, self.ce.rhs_value)
        if lo and ro:
            r = self._rule()
            if self.ce.differs:
                self._say("conflict_differ", lhs=self.ce.lhs_text, rhs=self.ce.rhs_text,
                          lhs_val=_num_text(self.ce.lhs_value), rhs_val=_num_text(self.ce.rhs_value),
                          true_rule=r["true_rule"])
            else:
                self._say("conflict_equal", lhs_val=_num_text(self.ce.lhs_value), note=r.get("equal_note", ""))
            self._enter_fix()
            return
        self._say("conflict_wrong_lhs" if not lo else "conflict_wrong_rhs", lhs=self.ce.lhs_text, rhs=self.ce.rhs_text)
        self._bump("wrong")

    def _prev_text(self) -> str:
        """The line the student should rewrite FROM (their own writing)."""
        k = self.k
        if self.analysis.mode == "expression":
            pieces = []
            for i, t in enumerate(self.texts):
                for piece in checker.normalize(t).lstrip("=").split("="):
                    pieces.append((i, piece.strip()))
            chain = checker.expression_chain(self.analysis.lines)
            for idx, ((li, e), (lj, e2)) in enumerate(zip(chain, chain[1:])):
                if lj == k and not checker.expr_equiv(e, e2):
                    return pieces[idx][1]
            return pieces[0][1]
        return self.texts[k - 1]

    def _enter_fix(self) -> None:
        self.state = FIX
        self._say("fix_ask", prev_line=self._prev_text())

    def _on_submit(self, p: dict) -> None:
        text = str(p.get("text", "")).strip()
        if not text:
            return
        if self.state == READ:
            self._read_line(text)
            return
        if self.state not in MATH_STATES or self.pending:
            self._on_say({"text": text})
            return
        self._student(text)
        self.attempts.append({"state": self.state, "text": text})
        line = checker.parse_line(text)
        if not line.ok:
            self._say("off_track", prompt=self._prompt())
            return
        if self.state == NEXT:
            self._next_step(text)
            return
        if self.state == FIX:
            prev = self._prev_text()
            if checker.normalize(text).replace(" ", "") == checker.normalize(prev).replace(" ", ""):
                self._say("fix_same", prev=self.k)
                return
            if checker.verify_fix(prev, text, self.texts[0] if self.analysis.mode == "equation" else None):
                self.fix_line = text
                self.lines[self.k]["status"] = "fixed"
                self.lines[self.k]["fixed_text"] = text
                if self._already_final(text):
                    self._say("finish_right")
                    self._after_fixed()
                    return
                self.state = FINISH
                self._say("fix_right")
                return
            self._say("fix_wrong", prev_line=self._prev_text())
            if self._note_wrong():
                return
            self._bump("wrong")
            if self.state == FIX and self.struggle.rung >= 1:
                self._give_hint()
            return
        if self.state == FINISH:
            if self._final_ok(self.texts[0], text):
                self._say("finish_right")
                self._after_fixed()
                return
            self._say("finish_wrong")
            if self._note_wrong():
                return
            self._bump("wrong")
            return
        if self.state == TWIN:
            if self._final_ok(self.twin, text):
                self.twin_solved = True
                self._say("twin_right")
                self._say(self._praise_move())
                if self._effort() >= REFLECT_AFTER or self.redo_done:
                    self.state = REFLECT
                    self._say("reflect_ask")
                else:
                    self.state = DONE
                    self._say("done")
                return
            self._say("twin_wrong")
            if self._note_wrong():
                return
            self._bump("wrong")

    def _final_ok(self, problem: str, text: str) -> bool:
        if not checker.check_answer(problem, text):
            return False
        if checker.parse_line(problem).kind == "expr":
            return _is_simplified(text)
        return True

    def _already_final(self, text: str) -> bool:
        if self.analysis.mode == "expression":
            return checker.check_answer(self.texts[0].lstrip("="), text) and _is_simplified(text)
        line = checker.parse_line(text)
        assigns = [checker._assignment(l, r) for l, r in line.eqs] if line.eqs else []
        return bool(assigns) and all(assigns) and checker.check_answer(self.texts[0], text)

    # ------------------------------------------------------------------ unfinished working: one next step at a time
    def _next_step(self, text: str) -> None:
        """All steps so far are right but the answer isn't reached. SymPy checks each step the student adds."""
        last = self.texts[-1]
        if checker.normalize(text).replace(" ", "") == checker.normalize(last).replace(" ", ""):
            self._say("next_same")
            return
        problem = self.texts[0] if self.analysis.mode == "equation" else None
        if not checker.verify_fix(last, text, problem):
            self._say("next_wrong", last=last)
            if self._note_wrong():
                return
            self._bump("wrong")
            if self.struggle.rung >= 1:
                self._give_hint()
            return
        self.lines.append({**self._line({"latex": text}, len(self.lines)), "status": "ok"})
        self.hints_used.pop(NEXT, None)                  # fresh hints for the next step
        if self._already_final(text):
            self.state = DONE
            self._say("next_done")
            self._say("done")
            return
        self._say("next_right")

    def _next_hints(self) -> list[tuple[str, dict]]:
        """Goal first, then the method. Never the next line itself."""
        last = self.texts[-1]
        line = checker.parse_line(last)
        en = self.lang != "hi"
        if self.analysis.mode == "expression" or line.kind == "expr":
            goal = "simplify it fully" if en else "isko poora simplify karna"
            how = ("open every bracket, then add up terms of the same kind (x² with x², x with x, numbers with numbers)" if en
                   else "har bracket khol, phir ek jaise terms jod (x² ke saath x², x ke saath x, numbers ke saath numbers)")
            return [("next_goal", {"goal": goal}), ("next_method", {"how": how})]
        if line.kind == "system" or len(line.eqs) > 1:
            return [("next_goal", {"goal": "find x and y" if en else "x aur y dono nikalna"}),
                    ("next_method", {"how": ("make the number in front of one letter the same in both equations, then add or "
                                             "subtract them so that letter disappears") if en else
                                     ("ek letter ke aage ka number dono equations mein same kar, phir jod ya ghata taaki "
                                      "woh letter hat jaaye")})]
        lhs, rhs = line.eqs[0]
        expr = sp.expand(lhs - rhs)
        syms = sorted(expr.free_symbols, key=lambda x: x.name)
        x = syms[0] if syms else sp.Symbol("x")
        try:
            deg = sp.Poly(expr, x).degree()
        except Exception:  # noqa: BLE001
            deg = 0
        if deg == 1:
            alone_with_number = lhs.free_symbols and not (lhs.is_Add) and rhs.is_number
            goal = f"get {x} alone on one side" if en else f"{x} ko akela ek side pe laana"
            if alone_with_number:
                how = (f"divide both sides by the number in front of {x}" if en
                       else f"dono sides ko {x} ke aage wale number se divide kar")
            else:
                how = ("move the plain numbers to the other side (their sign changes), keep the x terms on one side" if en
                       else "saare numbers dusri side le ja (sign badal jaata hai), x wale terms ek side rakh")
            return [("next_goal", {"goal": goal}), ("next_method", {"how": how})]
        if deg == 2:
            terms = len(checker._split_top(str(last).split("=")[0]))
            if lhs.is_Mul and rhs == 0:
                goal = "find both values of x" if en else "x ki dono values nikalna"
                how = ("if two brackets multiply to 0, one of them must be 0. Set each bracket = 0 and solve" if en
                       else "do brackets ka guna 0 hai to koi ek 0 hoga. Har bracket = 0 rakh ke solve kar")
            elif terms >= 4:
                goal = "make it two brackets multiplied together" if en else "isko do brackets ka guna banana"
                how = ("take out what is common from the first two terms, then from the last two" if en
                       else "pehle do terms se common nikaal, phir aakhri do se")
            else:
                p_ = sp.Poly(expr, x)
                a, b, c = (p_.coeff_monomial(x**2), p_.coeff_monomial(x), p_.coeff_monomial(1))
                goal = "make it two brackets multiplied together" if en else "isko do brackets ka guna banana"
                how = (f"split the middle term: find two numbers that multiply to {a * c} and add up to {b}" if en
                       else f"beech wala term tod: do numbers dhoondh jinka guna {a * c} aur jod {b} ho")
            return [("next_goal", {"goal": goal}), ("next_method", {"how": how})]
        return [("next_goal", {"goal": "get closer to the answer" if en else "answer ke paas pahunchna"}),
                ("next_method", {"how": "do one thing to both sides at a time" if en else "ek baar mein dono sides pe ek hi kaam kar"})]

    # ------------------------------------------------------------------ redo the whole solution, upload it
    def _effort(self) -> int:
        wrong = sum(1 for h in self.struggle.history if h["reason"] == "wrong_retry")
        return wrong + self.wrong_tries + sum(self.hints_used.values())

    def _after_fixed(self) -> None:
        """Fixed and finished. If it took a lot of help, ask for the whole solution again, fresh, as a photo."""
        if self._effort() >= REDO_AFTER and self.attempt_no < 3:
            self.state = REDO
            self._say("redo_ask")
            return
        self._enter_twin()

    def _reset_attempt(self) -> None:
        self.analysis = self.diag = self.ce = None
        self.hints_used, self.focus, self.tested, self.focus_span = {}, [], {}, None
        self.got_line = self.got_what = False
        self.wrong_tries = self.pick_tries = self.rule_tries = 0
        self.fix_line = None
        self.found_first_try = None
        self.struggle.score = 0

    def _on_new_attempt(self, p: dict) -> None:
        """A fresh attempt: a new photo (or typed lines) uploaded in the chat. Checked from scratch."""
        if self.state == CONFIRM:
            return
        raw = [d if isinstance(d, dict) else {"latex": str(d)} for d in (p.get("lines") or [])]
        raw = [d for d in raw if str(d.get("latex", "")).strip()]
        keep = [d for d in raw if checker.parse_line(d["latex"]).kind != "text"]
        self._student("📷 New attempt" if p.get("image_id") else "My new attempt:\n" + "\n".join(d["latex"] for d in keep))
        if len(keep) < 2:
            self._say("redo_unreadable")
            return
        an = checker.analyse([d["latex"] for d in keep], "auto")
        if an.unparsed:
            bad = ", ".join(keep[i]["latex"] for i in an.unparsed[:2])
            self._say("redo_unreadable_lines", lines=bad)
            return
        self.attempt_no += 1
        self._reset_attempt()
        self.lines = [dict(self._line(d, i)) for i, d in enumerate(keep)]
        if p.get("image_id"):
            self.image_id = p["image_id"]
            self.image_size = tuple(p["image_size"]) if p.get("image_size") else None
        else:
            self.image_id, self.image_size = None, None
        self.analysis, self.diag, self.mode = an, an.diagnosis, an.mode
        if an.ok:
            for l in self.lines:
                l["status"] = "ok"
            self.redo_done = True
            self._say("redo_all_correct")
            self._enter_twin()
            return
        self._say("redo_still_wrong")
        self.state = LOCATE
        self.confident = False
        self._say("thread_next")

    def _on_skip_redo(self, p: dict) -> None:
        if self.state == REDO:
            self._student("Skip for now")
            self._enter_twin()

    # ------------------------------------------------------------------ MCQs: recognising is easier than recalling
    def _l(self, en: str, hi: str) -> str:
        return hi if self.lang == "hi" else en

    def _sign_parts(self) -> Optional[dict]:
        """For a sign slip: the pieces of the broken step, which one is wrong, and the step with that sign blanked."""
        k = self.k
        _, term = self._topic()
        if not term:
            return None
        line = checker.parse_line(self.texts[k])
        if line.kind not in ("eq", "expr"):
            return None
        sides = line.text.lstrip("=").split("=")
        pieces, target, blank_sides = [], None, []
        for si, side in enumerate(sides):
            terms = checker._split_top(side.strip())
            out = []
            for ti, t in enumerate(terms):
                body = checker._pretty_term(t)
                sign = "-" if t.startswith("-") else "+"
                if target is None and body == term:
                    target = (si, ti, sign, body)
                    out.append(f"__ {body}")
                else:
                    out.append((f"{sign} " if ti or sign == "-" else "") + body)
                if body not in pieces and body != "0":
                    pieces.append(body)
            blank_sides.append(" ".join(out))
        if target is None or len(pieces) < 2:
            return None
        flip = "+" if target[2] == "-" else "-"
        fixed = " = ".join(blank_sides).replace("__", flip, 1).lstrip("+ ").strip()
        problem = self.texts[0] if self.analysis.mode == "equation" else None
        if not checker.verify_fix(self._prev_text(), fixed, problem):
            return None
        return {"pieces": pieces[:4] if term in pieces[:4] else pieces[:3] + [term], "term": term,
                "blank": " = ".join(blank_sides), "sign": flip, "fixed": fixed}

    def _start_mcq(self) -> bool:
        if self.k is None or self.analysis.mode not in ("equation", "expression"):
            return False
        rid = self.diag.rule_id if self.diag else "unknown"
        topic, term = self._topic()
        acc = explain.accepted_kinds(rid, topic, bool(term))
        order = ["square", "root", "fraction", "power", "sign", "divide", "multiply", "factor", "move", "lost", "formula"]
        right = next((x for x in order if x in acc), None)
        if not right:
            return False
        others = [x for x in ["sign", "multiply", "square", "divide", "fraction", "move"] if x not in acc][:3]
        opts = [right] + others
        random.Random(len(self.texts[self.k])).shuffle(opts)
        self.mcq = {"stage": "kind", "options": opts, "right": right, "off": [], "parts": self._sign_parts()}
        self._say("mcq_start")
        return True

    def _mcq_label(self, stage: str, oid: str) -> str:
        if stage == "kind":
            en, hi = KIND_LABEL[oid]
            return self._l(en, hi)
        return oid

    def _on_mcq(self, p: dict) -> None:
        m = self.mcq
        if self.state != LOCATE or not m:
            return
        oid = str(p.get("id", ""))
        if oid not in m["options"] or oid in m["off"]:
            return
        label = self._mcq_label(m["stage"], oid)
        self._student(label)
        if oid != m["right"]:
            m["off"].append(oid)
            self._say("mcq_wrong", choice=label)
            return
        parts = m["parts"]
        if m["stage"] == "kind" and parts:
            self.mcq = {"stage": "piece", "options": parts["pieces"], "right": parts["term"], "off": [], "parts": parts}
            self._say("mcq_kind_right", choice=label)
            return
        if m["stage"] == "piece":
            self.mcq = {"stage": "sign", "options": ["+", "−"], "right": "−" if parts["sign"] == "-" else "+",
                        "off": [], "parts": parts}
            self._say("mcq_piece_right", piece=label)
            return
        k = self.k
        self._mark_found()
        self.found_first_try = False
        if m["stage"] == "sign":                          # they picked the sign: that IS the fix, checked by SymPy
            self.fix_line = parts["fixed"]
            self.lines[k]["status"] = "fixed"
            self.lines[k]["fixed_text"] = parts["fixed"]
            self._say("mcq_fixed")
            if self._already_final(parts["fixed"]):
                self._after_fixed()
            else:
                self.state = FINISH
                self._say("prompt_FINISH")
            return
        rid = self.diag.rule_id if self.diag else "unknown"
        self._say("explain_right", topic=self._topic()[0], step=self.texts[k])
        self.why_next = "conflict" if rid != "unknown" else "fix"
        self._after_why()

    def _mcq_ui(self) -> dict:
        m = self.mcq
        q = {"kind": self._l("What is the mistake about?", "Galti kis cheez mein hai?"),
             "piece": self._l("Which piece has the mistake?", "Kis hisse mein galti hai?"),
             "sign": self._l("Which sign goes in the blank?", "Khaali jagah mein kaunsa sign aayega?")}[m["stage"]]
        line = {"piece": self.texts[self.k], "sign": m["parts"]["blank"] if m["parts"] else None}.get(m["stage"])
        return {"kind": "mcq", "question": q, "line": line,
                "options": [{"id": o, "label": self._mcq_label(m["stage"], o), "off": o in m["off"]} for o in m["options"]]}

    # ------------------------------------------------------------------ "why?" right after the aha; a rule to keep at the end
    def _on_why(self, text: str) -> None:
        """Self-explanation: the student says WHY it was wrong, in their own words. Not graded harshly."""
        self._student(text)
        kind = classify(text)
        if kind in ("confused", "answer_request"):
            self._say("why_skip")
        elif len(text.split()) < 3 and not explain.read_keywords(text, self.texts).kinds and not self.why_pushed:
            self.why_pushed = True
            self._say("why_more")
            return
        else:
            self.attempts.append({"state": WHY, "text": text})
            self._say("why_ok")
        self._after_why()

    def _after_why(self) -> None:
        if self.why_next == "conflict":
            self._enter_conflict()
        else:
            self._enter_fix()

    def _praise_move(self) -> str:
        """Praise the strategy, not the student's brain."""
        if self.redo_done:
            return "praise_redo"
        if self.found_first_try and not self.hints_used.get(LOCATE):
            return "praise_nohint"
        if any(m.move == "hint_answer_misfit" for m in self.messages):
            return "praise_checked"
        return "praise_kept_going"

    def _on_reflect(self, text: str) -> None:
        self._student(text)
        self.takeaway = text[:200]
        self.attempts.append({"state": REFLECT, "text": self.takeaway})
        self._say("reflect_thanks", rule=self.takeaway)
        self.state = DONE
        self._say("done")

    def _on_skip(self, p: dict) -> None:
        if self.state == READ and self.unread is not None:
            self._student("Skip this line")
            self.lines.pop(self.unread)
            self._after_read()
            return
        if self.state == WHY:
            self._student("Skip")
            self._say("why_skip")
            self._after_why()
        elif self.state == REFLECT:
            self._student("Skip")
            self._say("reflect_skip")
            self.state = DONE
            self._say("done")

    def _enter_twin(self) -> None:
        self.twin = pick_twin(self.diag.rule_id if self.diag else "unknown", self.analysis.mode, self.texts[0])
        self.state = TWIN
        self._say("twin_ask", problem=self.twin)

    def _on_say(self, p: dict) -> None:
        text = str(p.get("text", "")).strip()
        if not text:
            return
        if self.state == READ:
            self._read_line(text)
            return
        if self.pending and self._answer_pending(text):
            return
        if self.state == WHY:
            self._on_why(text)
            return
        if self.state == REFLECT:
            self._on_reflect(text)
            return
        kind = classify(text)
        if kind == "other" and self.state in MATH_STATES and checker.parse_line(text).ok:
            self._on_submit({"text": text})
            return
        self._student(text)
        if kind == "other" and self.state == LOCATE and self.k is not None and self.analysis.mode in ("equation", "expression"):
            self._judge_explanation(text)
            return
        if kind == "answer_request":
            self.answer_requests += 1
            self._say("refuse", prompt=self._prompt())
            self._bump("confused")
        elif kind == "confused":
            if self.state == NEXT or (self.state in (LOCATE, EXPLAIN, CONFLICT, FIX, FINISH, TWIN) and self.k is not None):
                self._say("confused_hint")
                self._give_hint()
            else:
                self._say("confused", prompt=self._prompt())
            self._bump("confused")
        else:
            self._say("off_track", prompt=self._prompt())

    def _on_idle(self, p: dict) -> None:
        if self.state in (CONFIRM, DONE, HANDOFF, REDO, WHY, REFLECT):
            return
        if self.state not in self.warmed and self.state != CONFIDENCE:
            self.warmed.add(self.state)          # frozen: a sure win first, no struggle points
            q, v = self._warmup()
            self.pending = {"expect": v}
            self._say("freeze_q", q=q)
            return
        self._say("idle", prompt=self._prompt())
        self._bump("idle")

    def _on_set_persona(self, p: dict) -> None:
        persona = p.get("persona")
        if persona in ("bhai", "teacher") and persona != self.persona:
            self.persona = persona
            if p.get("lang"):
                self.lang = p["lang"]
            if self.state != CONFIRM:
                self._say("persona_hello")

    def _on_set_lang(self, p: dict) -> None:
        lang = p.get("lang")
        if lang in ("en", "hi", "kn"):
            self.lang = lang

    def _on_continue(self, p: dict) -> None:
        if self.state == HANDOFF and self.prev_state:
            self.state = self.prev_state
            self.struggle.score = 0
            self._say("continue_after_didi", prompt=self._prompt())

    # ------------------------------------------------------------------ the stuck student: guesser, freezer
    def _note_wrong(self) -> bool:
        """Two wrong tries in quick succession = guessing. Slow them down once, with one small thing to DO."""
        now = self.clock()
        prev = self.last_wrong.get(self.state)
        self.last_wrong[self.state] = now
        if prev is None or now - prev >= GUESS_SECONDS or self.state in self.slowed:
            return False
        self.slowed.add(self.state)
        mis = self._answer_misfit() if self.state == LOCATE else None
        if mis:
            self.pending = {"expect": mis["lhs_val"]}
            x = str(mis["x"])
            self._say("slow_down", x=x if "=" in x else f"x = {x}")   # always "x = 12", never "x = x = 12"
        else:
            self._say("slow_down_generic")
        return True

    def _warmup(self) -> tuple[str, int]:
        """A tiny question a frozen student is sure to get right: one quick win restarts thinking."""
        topic = self._topic()[0] if self.k is not None else ""
        if "sign" in topic:
            return "(−2) × (−3)", 6
        if "squar" in topic or "power" in topic:
            return "3²", 9
        if "bracket" in topic or "multipl" in topic or "common" in topic:
            return "2 × (4 + 1)", 10
        if "fraction" in topic:
            return "1/2 + 1/2", 1
        return "7 − 10", -3

    def _answer_pending(self, text: str) -> bool:
        """The student answers a tiny question (warm-up or slow-down). False if the reply isn't a number."""
        m = re.search(r"-?\d+(?:\s*/\s*\d+)?", text.replace("−", "-"))
        expect, self.pending = self.pending["expect"], None
        if not m:
            return False
        self._student(text)
        try:
            ok = checker._close(sp.nsimplify(m.group(0).replace(" ", "")), expect)
        except Exception:  # noqa: BLE001
            ok = False
        self._say("micro_right" if ok else "micro_wrong", v=_num_text(expect), prompt=self._prompt())
        return True

    # ------------------------------------------------------------------ hints (slow: topic first, then narrower)
    def _topic(self) -> tuple[str, Optional[str]]:
        if self.k is None:
            return "", None
        rid = self.diag.rule_id if self.diag else "unknown"
        return checker.step_topic(self._prev_text(), self.texts[self.k], rid)

    def _detail_hint(self) -> tuple[str, dict]:
        """The narrowest hint: points at the exact piece, still never shows the fix."""
        step, from_line = self.texts[self.k], self._prev_text()
        _, term = self._topic()
        if term:
            return "hint_sign_term", {"term": term, "step": step}
        if self.diag and self.diag.node_text and self.diag.buggy_text:
            return "hint_node", {"node": self.diag.node_text, "buggy": self.diag.buggy_text}
        return "hint_multiply_back", {"step": step, "from_line": from_line}

    def _answer_misfit(self) -> Optional[dict]:
        """One of the student's own values that does NOT fit the question (line 1), with both sides."""
        an = self.analysis
        if not an or an.mode != "equation" or not an.student_answer:
            return None
        for pt in an.student_answer:
            pr = checker.thread_status(an.lines[0], [pt])
            if pr.holds is False:
                x = ", ".join(f"{s} = {_num_text(v)}" for s, v in pt.items())
                return {"x": x, "lhs": _num_text(pr.lhs), "rhs": _num_text(pr.rhs), "lhs_val": pr.lhs}
        return None

    def _hint_list(self) -> list[tuple[str, dict]]:
        s, k = self.state, self.k
        if s == NEXT:
            return self._next_hints()
        if k is None:
            return []
        n, prev = k + 1, k
        topic, _ = self._topic()
        out: list[tuple[str, dict]] = []
        step, from_line = self.texts[k], self._prev_text()
        if s == LOCATE:
            out.append(("hint_topic", {"topic": topic}))
            mis = self._answer_misfit()
            if mis:
                out.append(("hint_answer_misfit", {k: v for k, v in mis.items() if k != "lhs_val"}))
            if len(self.lines) > 3:
                out.append(("hint_region", {}))
            out.append(("hint_pair", {"from_line": from_line, "step": step}))
            out.append(self._detail_hint())
        elif s == EXPLAIN:
            out.append(("hint_explain_topic", {"topic": topic, "prev": prev, "n": n}))
            if self.diag and self.diag.node_text and self.diag.buggy_text:
                out.append(("hint_node", {"node": self.diag.node_text, "buggy": self.diag.buggy_text, "n": n}))
        elif s == CONFLICT:
            out += [("hint_conflict_small", {}), ("hint_conflict_next", {})]
        elif s == FIX:
            out.append(("hint_fix_small", {"topic": topic}))
            out.append(self._detail_hint())
            if self.diag and self.diag.rule_id != "unknown":
                out.append(("fix_hint", {"hint": self._rule()["fix_hint"]}))
            out.append(("hint_fix_check", {"prev": prev, "prev_line": self._prev_text()}))
        elif s == FINISH:
            out += [("hint_finish_steps", {}), ("hint_finish_check", {})]
        elif s == TWIN:
            out += [("hint_twin_rule", {"topic": topic}), ("hint_twin_first", {})]
        return out

    def _give_hint(self) -> bool:
        """Say the next hint for this step. False when there are none left."""
        hints = self._hint_list()
        used = self.hints_used.get(self.state, 0)
        if used >= len(hints):
            self._say("hint_none_left", prompt=self._prompt())
            self._bump("confused")   # out of hints: climb the help ladder (story, worked example, Didi)
            return False
        move, slots = hints[used]
        self.hints_used[self.state] = used + 1
        self._say(move, i=used + 1, **slots)
        self._set_focus(move)
        return True

    def _set_focus(self, move: str) -> None:
        """Circle the page while locating, smaller with every hint: all the working -> 2 lines either side -> 1 either side -> the jump
        -> the exact piece on the wrong line. On a short page the first steps can be the same size."""
        if self.state != LOCATE or self.k is None:
            return
        k, last = self.k, len(self.lines) - 1
        self.focus_span = None
        if move == "hint_topic":
            self.focus = list(range(1, last + 1))                          # all the working, not the question
        elif move == "hint_answer_misfit":
            self.focus = list(range(max(1, k - 2), min(last, k + 2) + 1))
        elif move == "hint_region":
            self.focus = list(range(max(1, k - 1), min(last, k + 1) + 1))
        elif move == "hint_pair":
            self.focus = [k - 1, k]                                        # the jump
        elif move in ("hint_sign_term", "hint_node", "hint_multiply_back"):
            self.focus = [k]                                               # the exact line...
            self.focus_span = self._piece_span()                           # ...and the piece in it

    def _piece_span(self) -> Optional[list]:
        """Where the wrong piece sits along the line, as fractions of its width (handwriting is roughly even)."""
        _, term = self._topic()
        piece = term or (self.diag.buggy_text if self.diag else None)
        if not piece:
            return None
        line = re.sub(r"\s+", "", self.texts[self.k])
        want = re.sub(r"\s+", "", piece)
        if want not in line:   # the page shows numbers worked out: x^2 + 3^2 is written x^2 + 9
            want = re.sub(r"(\d+)\^(\d+)", lambda m: str(int(m.group(1)) ** int(m.group(2))), want)
        i = line.find(want)
        if i < 0 or not line:
            return None
        if term and i > 0 and line[i - 1] in "+-":
            i -= 1                                                         # include the sign itself
        a, b = i / len(line), (line.find(want) + len(want)) / len(line)
        return [round(max(0.0, a - 0.04), 3), round(min(1.0, b + 0.04), 3)]

    def _on_hint(self, p: dict) -> None:
        if self.state not in (NEXT, LOCATE, EXPLAIN, CONFLICT, FIX, FINISH, TWIN):
            self._say("off_track", prompt=self._prompt())
            return
        self._student("💡 Hint please")
        now = self.clock()
        if self.hints_used.get(self.state, 0) >= 1 and not self.tried_since_hint and now - self.last_hint_ts < HINT_GAP:
            self.hint_mash += 1
            self._say("hint_try_first")
            return
        if self._give_hint():
            self.last_hint_ts = now
            self.tried_since_hint = False

    # ------------------------------------------------------------------ outputs
    def _didi(self) -> dict:
        r = self._rule()
        found = self.found_first_try is not None
        stuck = {
            LOCATE: "finding which line broke", EXPLAIN: "naming the rule they used",
            CONFLICT: "checking the rule with numbers", FIX: "rewriting the broken line", REDO: "redoing the whole solution",
            FINISH: "finishing from the fixed line", TWIN: "the twin problem",
        }.get(self.prev_state or self.state, "getting started")
        return {
            "title": "Didi card",
            "problem": self.texts[0] if self.texts else "",
            "student_lines": self.texts,
            "stuck_at": stuck,
            "broken_line": (self.k + 1) if self.k is not None else None,
            "student_found_line": found,
            "suspected_rule": r["name"] if self.diag and self.diag.rule_id != "unknown" else "not identified",
            "true_rule": r["true_rule"],
            "try_this": r["fix_hint"],
            "attempts": [a["text"] for a in self.attempts][-6:],
            "signals": {
                "wrong_retries": sum(1 for h in self.struggle.history if h["reason"] == "wrong_retry"),
                "said_confused": sum(1 for h in self.struggle.history if h["reason"] == "confused"),
                "idle_90s": sum(1 for h in self.struggle.history if h["reason"] == "idle_90s"),
                "asked_for_answer": self.answer_requests,
                "rapid_guessing": len(self.slowed),
                "skimmed_hints": self.hint_mash,
            },
            "persona": self.persona,
            "minutes": round((time.time() - self.started) / 60, 1),
            "note": "The tutor did not show the answer. Please guide, don't solve.",
        }

    def _ui(self) -> dict:
        s = self.state
        if s == CONFIDENCE:
            return {"kind": "chips", "chips": [{"id": "sure", "label": "Sure"}, {"id": "unsure", "label": "Not sure"}]}
        if s == LOCATE:
            return self._mcq_ui() if self.mcq else {"kind": "explain"}
        if s == EXPLAIN:
            return {"kind": "chips", "chips": chips_for(self.diag.rule_id)}
        if s == CONFLICT:
            return {"kind": "conflict", "lhs": self.ce.lhs_text, "rhs": self.ce.rhs_text}
        if s == READ:
            return {"kind": "math", "label": "Type this step exactly as you wrote it", "placeholder": "Type the circled step",
                    "skip": True}
        if s == NEXT:
            return {"kind": "math", "label": "Write your next step", "from_line": self.texts[-1],
                    "placeholder": "Type your next step"}
        if s == FIX:
            return {"kind": "math", "label": "Write the correct step", "from_line": self._prev_text(),
                    "placeholder": "Type the correct step"}
        if s == FINISH:
            return {"kind": "math", "label": "Your final answer",
                    "placeholder": "e.g. x = 3" if self.analysis.mode == "equation" else "simplified expression"}
        if s == TWIN:
            return {"kind": "math", "label": "Twin problem", "problem": self.twin,
                    "placeholder": "e.g. x = 3" if checker.parse_line(self.twin).kind != "expr" else "simplified expression"}
        if s == REDO:
            return {"kind": "redo"}
        if s == WHY:
            return {"kind": "why"}
        if s == REFLECT:
            return {"kind": "reflect"}
        if s == HANDOFF:
            return {"kind": "handoff"}
        if s == DONE:
            return {"kind": "done"}
        return {"kind": "confirm"}

    def view(self) -> dict:
        """What the browser gets. No answer, no corrected line, no secrets."""
        return {
            "id": self.id,
            "state": self.state,
            "states": STATES,
            "persona": self.persona,
            "lang": self.lang,
            "mode": self.mode,
            "source": self.source,
            "image_id": self.image_id,
            "image_size": list(self.image_size) if self.image_size else None,
            "lines": [{"id": l["id"], "text": l["latex"], "box_2d": l["box_2d"], "confidence": l["confidence"],
                       "status": l["status"], "fixed_text": l.get("fixed_text"),
                       "test": self.tested.get(i)} for i, l in enumerate(self.lines)],
            "parse_errors": {str(k): v for k, v in self.parse_errors.items()},
            "messages": [{"role": m.role, "text": m.text, "move": m.move, "source": m.source} for m in self.messages],
            "ui": self._ui(),
            "focus": self.focus,
            "focus_span": self.focus_span,
            "struggle": self.struggle.view(),
            "answers_shown": self.answers_shown,
            "guard_blocks": len(self.guard_blocks),
            "didi_card": self.didi_card,
            "summary": self._summary() if self.state == DONE else None,
            "gemini": config.gemini_available(),
        }

    def _summary(self) -> dict:
        return {
            "all_correct": bool(self.analysis and self.analysis.ok),
            "found_first_try": self.found_first_try,
            "turns": sum(1 for m in self.messages if m.role == "student"),
            "answers_shown": self.answers_shown,
            "max_rung": self.max_rung,
            "twin_solved": self.twin_solved,
            "minutes": round((time.time() - self.started) / 60, 1),
            "takeaway": self.takeaway,
        }


# simple in-memory store (one process; fine for a demo)
SESSIONS: dict[str, Session] = {}


def new_session(**kw) -> Session:
    s = Session(**kw)
    SESSIONS[s.id] = s
    if len(SESSIONS) > 500:  # keep memory bounded
        for key in random.sample(list(SESSIONS), 100):
            SESSIONS.pop(key, None)
    return s
