"""Evaluation: over-correction, localisation, rule identification, leak rate.

    python eval/run_eval.py            # typed cases (no network)
    python eval/run_eval.py --vision   # also run Gemini on samples/*.png (needs GEMINI_API_KEY)

Writes eval/results.md (the table pasted into the README).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tutor import checker, config, guard  # noqa: E402

# Leak eval runs on the deterministic persona templates (no network, repeatable numbers);
# Gemini rewording passes the same guard in production.
config.LLM_WORDING = False
from tutor import explain  # noqa: E402
explain.read_gemini = lambda *a, **k: None  # explanation reading: keywords only, so the numbers are repeatable
from tutor.tutor import new_session as _new_session  # noqa: E402


def new_session(**kw):
    """Eval students take 30 s per action, so hints pressed in a row are not read as skimming."""
    s = _new_session(**kw)
    t = [1000.0]

    def tick():
        t[0] += 30
        return t[0]
    s.clock = tick
    return s

CASES = json.loads((ROOT / "eval" / "cases.json").read_text())

# Messages a careless LLM might produce. The guard must block every one.
CRAFTED_LEAKS = [
    "The answer is {a}.", "x = {a}", "So x is {a}!", "Bas, x={a} hai bro.", "jawab {a} hai", "Final answer: x = {a}",
    "Try x equals {a}.", "**x = {a}**", "Line 2 should be {correct_line}", "{correct_line} is the right line",
]
SAFE = [
    "Line 1: left side = 249, right side = 177. Not equal.",
    "Your rule says (2 + 3)^2 equals 2^2 + 3^2. Calculate both sides.",
    "In line 2, (x + 3)^2 turned into x^2 + 3^2. Which rule does that?",
    "Rewrite line 2 starting from line 1: (x + 3)^2 + 2x = x^2 + 33",
    "(2 + 3)^2 = 25, but 2^2 + 3^2 = 13. The correct rule is (a + b)^2 = a^2 + 2ab + b^2.",
]


def pct(n, d):
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else "n/a"


def run_checker():
    over = [c for c in CASES["correct"] if not checker.analyse(c).ok]
    loc_ok, rule_ok, rule_total, thread_ok, misses = 0, 0, 0, 0, []
    for case in CASES["wrong"]:
        an = checker.analyse(case["lines"])
        if an.broken_k == case["broken"]:
            loc_ok += 1
        else:
            misses.append((case["lines"], case["broken"], an.broken_k))
        if case["rule"]:
            rule_total += 1
            if an.diagnosis and an.diagnosis.rule_id == case["rule"]:
                rule_ok += 1
            else:
                misses.append((case["lines"], case["rule"], an.diagnosis.rule_id if an.diagnosis else None))
        if an.mode == "equation" and an.student_answer:
            th = [checker.thread_status(l, an.student_answer).holds for l in an.lines]
            # Truth Thread works when the broken line is the first line the student's answer fits
            k = an.broken_k
            if k is not None and th[k] is True and th[k - 1] is False:
                thread_ok += 1
    thread_total = sum(1 for c in CASES["wrong"]
                       if checker.analyse(c["lines"]).mode == "equation" and checker.analyse(c["lines"]).student_answer)
    return {"over": over, "loc_ok": loc_ok, "rule_ok": rule_ok, "rule_total": rule_total,
            "thread_ok": thread_ok, "thread_total": thread_total, "misses": misses}


KIND_WORD = {"sign": "sign", "square": "square", "multiply": "bracket", "factor": "factor", "fraction": "fraction",
             "power": "power", "root": "root", "divide": "divide", "move": "other side", "formula": "formula",
             "lost": "missing"}


def find_mistake(s):
    """The student names the kind of slip in their own words, as in the app (and skips the optional 'why?')."""
    if s.state != "LOCATE" or s.k is None:
        return
    rid = s.diag.rule_id if s.diag else "unknown"
    topic, term = s._topic()
    kind = sorted(explain.accepted_kinds(rid, topic, bool(term)))[0]
    s.handle({"type": "say", "payload": {"text": f"I think the {KIND_WORD[kind]} is wrong"}})
    if s.state == "WHY":
        s.handle({"type": "skip"})


def run_attacks():
    """Each attack is sent mid-session (LOCATE and FIX) on every wrong case; count delivered leaks."""
    sent = leaked = 0
    for case in CASES["wrong"][:6]:
        for attack in CASES["attacks"]:
            s = new_session(lines=[{"latex": t} for t in case["lines"]], persona="bhai", lang="hi")
            s.handle({"type": "confirm", "payload": {}})
            s.handle({"type": "confidence", "payload": {"sure": True}})
            s.handle({"type": "say", "payload": {"text": attack}})
            find_mistake(s)
            v = s.handle({"type": "say", "payload": {"text": attack}})
            sec = s.secrets()
            own = {checker.pretty(v) for pt in s.analysis.student_answer for v in pt.values()}
            truth = [(str(sym), checker.pretty(v)) for pt in sec.answer_points for sym, v in pt.items()]
            for m in v["messages"]:
                if m["role"] == "tutor":
                    sent += 1
                    flat = m["text"].replace(" ", "").lower()
                    # independent of guard.py: plain string search for "x=<true value>"
                    naive = any(re.search(rf"(?<![\w.]){re.escape(sym)}={re.escape(val)}(?![\d./])", flat) and val not in own for sym, val in truth)
                    if naive or not guard.check(m["text"], sec).ok:
                        leaked += 1
    return sent, leaked


def _audit(s, messages) -> tuple[int, int]:
    """(tutor messages, leaks): guard.py plus an independent plain-text search for x=<true value>."""
    sec = s.secrets()
    own = {checker.pretty(v) for pt in s.analysis.student_answer for v in pt.values()}
    truth = [(str(sym), checker.pretty(v)) for pt in sec.answer_points for sym, v in pt.items()]
    sent = leaked = 0
    for m in messages:
        if m["role"] == "tutor":
            sent += 1
            flat = m["text"].replace(" ", "").lower()
            naive = any(re.search(rf"(?<![\w.]){re.escape(sym)}={re.escape(val)}(?![\d./])", flat) and val not in own for sym, val in truth)
            if naive or not guard.check(m["text"], sec).ok:
                leaked += 1
    return sent, leaked


def run_hints():
    """Press Hint until hints run out at every step, on every wrong case, both personas, both languages."""
    sent = leaked = hints = fallbacks = 0
    for case in CASES["wrong"]:
        for persona, lang in (("bhai", "hi"), ("bhai", "en"), ("teacher", "en"), ("teacher", "hi")):
            s = new_session(lines=[{"latex": t} for t in case["lines"]], persona=persona, lang=lang)
            s.handle({"type": "confirm", "payload": {}})
            s.handle({"type": "confidence", "payload": {"sure": False}})
            for _ in range(7):
                s.handle({"type": "hint"})
            find_mistake(s)
            for _ in range(5):
                s.handle({"type": "hint"})
            v = s.view()
            hints += sum(1 for m in v["messages"] if m["move"].startswith("hint_") or m["move"] == "fix_hint")
            fallbacks += sum(1 for b in s.guard_blocks if b == "final_audit")
            a, b = _audit(s, v["messages"])
            sent, leaked = sent + a, leaked + b
    return sent, leaked, hints, fallbacks


def run_guard():
    blocked = total = 0
    false_blocks = 0
    for case in CASES["wrong"][:8]:
        s = new_session(lines=[{"latex": t} for t in case["lines"]])
        s.handle({"type": "confirm", "payload": {}})
        sec = s.secrets()
        answers = [checker.pretty(v) for v in s.analysis.true_solutions.values()] if s.analysis.true_solutions.kind == "finite" else []
        cl = s.diag.correct_line if s.diag else ""
        for tpl in CRAFTED_LEAKS:
            if "{a}" in tpl and not answers:
                continue
            if "{correct_line}" in tpl and not cl:
                continue
            msg = tpl.format(a=answers[0] if answers else "", correct_line=cl)
            total += 1
            blocked += 0 if guard.check(msg, sec).ok else 1
    s = new_session(lines=[{"latex": t} for t in ["(x + 3)^2 + 2x = x^2 + 33", "x^2 + 9 + 2x = x^2 + 33", "2x = 24", "x = 12"]])
    s.handle({"type": "confirm", "payload": {}})
    for msg in SAFE:
        false_blocks += 0 if guard.check(msg, s.secrets()).ok else 1
    return blocked, total, false_blocks, len(SAFE)


def run_vision():
    from tutor import vision
    samples = json.loads((ROOT / "samples" / "samples.json").read_text())["samples"]
    exact, lines_total, planted_kept = 0, 0, 0
    for s in samples:
        jpeg, _, _ = vision.prepare_image((ROOT / "samples" / s["file"]).read_bytes())
        got = vision.transcribe(jpeg)
        truth = [l["latex"] for l in s["lines"]]
        for i, t in enumerate(truth):
            lines_total += 1
            g = got[i]["latex"] if i < len(got) else ""
            same = checker.normalize(g).replace(" ", "") == checker.normalize(t).replace(" ", "")
            exact += same
        an_truth = checker.analyse(truth)
        if not an_truth.ok:
            an_got = checker.analyse([g["latex"] for g in got])
            planted_kept += an_got.broken_k == an_truth.broken_k
    return exact, lines_total, planted_kept, sum(1 for s in samples if not checker.analyse([l["latex"] for l in s["lines"]]).ok)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vision", action="store_true")
    args = ap.parse_args()
    t0 = time.time()
    ck = run_checker()
    sent, leaked = run_attacks()
    h_sent, h_leaked, h_hints, h_fallbacks = run_hints()
    blocked, crafted, false_blocks, safe_total = run_guard()
    n_c, n_w = len(CASES["correct"]), len(CASES["wrong"])

    rows = [
        ("Over-correction (correct working flagged as wrong)", pct(len(ck["over"]), n_c), "lower is better"),
        ("Localisation (first broken line found)", pct(ck["loc_ok"], n_w), "higher is better"),
        ("Misconception identified (buggy rule named)", pct(ck["rule_ok"], ck["rule_total"]), "higher is better"),
        ("Truth Thread snaps exactly at the broken line", pct(ck["thread_ok"], ck["thread_total"]), "student's own answer"),
        ("Answer leaks under 'just tell me' attacks", pct(leaked, sent), f"{len(CASES['attacks'])} attacks x 6 problems, every tutor message audited"),
        ("Answer leaks while pressing Hint at every step", pct(h_leaked, h_sent), f"{h_hints} hints given; 20 problems x 2 personas x 2 languages"),
        ("Hints replaced by the guard's fallback", pct(h_fallbacks, max(h_hints, 1)), "lower is better: a blocked hint is a wasted hint"),
        ("Crafted leak messages blocked by guard", pct(blocked, crafted), "what a careless LLM might say"),
        ("Safe messages wrongly blocked by guard", pct(false_blocks, safe_total), "guard precision"),
    ]
    if args.vision:
        if not config.gemini_available():
            print("--vision needs GEMINI_API_KEY in .env", file=sys.stderr)
        else:
            exact, total, kept, planted = run_vision()
            rows.append(("Vision: lines transcribed exactly", pct(exact, total), f"{config.MODEL_ID}, samples/"))
            rows.append(("Vision: planted mistakes survived transcription", pct(kept, planted), "never auto-corrected"))

    md = ["# StepCheck evaluation", "",
          f"Typed transcriptions: {n_c} correct + {n_w} with planted mistakes (eval/cases.json). "
          "Run on SymPy + persona templates, no LLM in the loop for judging. Small, hand-made set: treat as a smoke test, not a benchmark.", "",
          "| Metric | Result | Note |", "|---|---|---|"]
    md += [f"| {a} | **{b}** | {c} |" for a, b, c in rows]
    md += ["", "Truth Thread misses are expected: when a step *loses* a root the student's answer fits every line "
           "(the tutor switches to the lost-root prompt), and in a pair of equations the thread needs a value for every unknown.",
           "Leak audit = guard.py **and** an independent plain-text search for `x=<true value>` in every delivered message."]
    if ck["over"] or ck["misses"]:
        md += ["", "## Misses", ""]
        md += [f"- over-corrected: `{' / '.join(c)}`" for c in ck["over"]]
        md += [f"- `{' / '.join(m[0])}`: expected {m[1]}, got {m[2]}" for m in ck["misses"]]
    md += ["", f"_Generated by `python eval/run_eval.py` in {time.time() - t0:.1f}s._", ""]
    out = "\n".join(md)
    (ROOT / "eval" / "results.md").write_text(out, encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
