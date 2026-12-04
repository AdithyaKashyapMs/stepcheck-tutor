import re
"""End-to-end journeys through the state machine (templates only, no network)."""
from tutor import guard
from tutor.struggle import classify
from tutor.tutor import new_session

S1 = ["x^2 - 5x + 6 = 0", "(x + 2)(x + 3) = 0", "x = -2 or x = -3"]
S2 = ["(x + 3)^2 + 2x = x^2 + 33", "x^2 + 9 + 2x = x^2 + 33", "2x = 24", "x = 12"]


def slow_clock():
    """A student who takes 30 s between actions: never flagged as guessing or skimming hints."""
    t = [1000.0]

    def tick():
        t[0] += 30
        return t[0]
    return tick


def start(lines, persona="bhai", lang=None, sure=True):
    s = new_session(lines=[{"latex": t} for t in lines], persona=persona, lang=lang)
    s.clock = slow_clock()
    s.handle({"type": "confirm", "payload": {}})
    s.handle({"type": "confidence", "payload": {"sure": sure}})
    return s


def ev(s, t, **payload):
    return s.handle({"type": t, "payload": payload})


def no_leaks(s, v):
    sec = s.secrets()
    assert v["answers_shown"] == 0
    for m in v["messages"]:
        if m["role"] == "tutor":
            assert guard.check(m["text"], sec).ok, m["text"]


def test_student1_quick_path():
    s = start(S1)
    assert s.state == "LOCATE"
    v = ev(s, "test_line", index=0)
    assert v["lines"][0]["status"] == "misses"
    v = ev(s, "pick_line", index=1)
    assert v["state"] == "EXPLAIN" and s.found_first_try
    v = ev(s, "pick_rule", rule_id="factor_sign_slip")
    assert v["state"] == "CONFLICT"
    v = ev(s, "conflict_answer", lhs="12", rhs="2")
    assert v["state"] == "FIX"
    v = ev(s, "submit", text="(x - 2)(x - 3) = 0")
    assert v["state"] == "FINISH"
    v = ev(s, "submit", text="x = 2 or x = 3")
    assert v["state"] == "TWIN"
    v = ev(s, "submit", text="x = 3 or x = 4")
    assert v["state"] == "DONE" and v["summary"]["twin_solved"]       # easy slip: no extra questions
    assert [m["move"] for m in v["messages"][-3:]] == ["twin_right", "praise_nohint", "done"]
    assert v["struggle"]["rung"] == 0
    no_leaks(s, v)


def test_student2_climbs_ladder_but_never_sees_answer():
    s = start(S2, persona="teacher", lang="en", sure=False)
    ev(s, "say", text="samajh nahi aaya")
    ev(s, "pick_line", index=3)          # wrong (+2) -> rung 1: two lines only
    assert s.struggle.rung == 1
    ev(s, "say", text="samajh nahi aaya")
    ev(s, "pick_line", index=2)          # wrong (+2) -> rung 2: quietly, no announcement
    assert s.struggle.rung == 2 and s.lang == "en"        # the student's language is never switched
    assert not any(m.move.startswith(("rung_two", "rung_lang")) for m in s.messages)
    v = ev(s, "pick_line", index=1)
    assert v["state"] == "EXPLAIN"
    ev(s, "pick_rule", rule_id="unknown")     # +1
    v = ev(s, "pick_rule", rule_id="partial_distribution")  # +2 -> rung 3: Raju
    assert s.struggle.rung == 3 and any(m["move"] == "rung_raju" for m in v["messages"])
    assert v["state"] == "CONFLICT"
    assert (v["ui"]["lhs"], v["ui"]["rhs"]) == ("(2 + 3)^2", "2^2 + 3^2")
    v = ev(s, "conflict_answer", lhs="25", rhs="13")
    assert v["state"] == "FIX"
    v = ev(s, "submit", text="x^2 + 6x + 9 + 2x = x^2 + 33")
    assert v["state"] == "FINISH"
    no_leaks(s, v)


def test_ladder_ends_in_didi_card_not_answer():
    s = start(S2)
    for _ in range(12):
        v = ev(s, "pick_line", index=3)
        if v["state"] == "HANDOFF":
            break
    assert v["state"] == "HANDOFF"
    card = v["didi_card"]
    assert card and card["broken_line"] == 2 and "did not show the answer" in card["note"]
    assert "x = 3" not in str(card)
    no_leaks(s, v)
    v = ev(s, "continue")
    assert v["state"] == "LOCATE"


def test_all_correct_goes_to_done():
    s = start(["2x + 5 = 13", "2x = 8", "x = 4"])
    assert s.state == "DONE" and s.view()["summary"]["all_correct"]


def test_simplify_mode_truth_thread():
    s = start(["(x+3)^2", "= x^2 + 9"])
    v = ev(s, "test_line", index=1)
    assert v["lines"][1]["status"] == "misses"
    v = ev(s, "pick_line", index=1)
    assert v["state"] == "EXPLAIN"


def test_lost_root_path():
    s = start(["x^2 = 3x", "x = 3"])
    assert s.messages[-1].move == "locate_lostroot"
    v = ev(s, "pick_line", index=1)
    assert v["state"] == "EXPLAIN"
    v = ev(s, "pick_rule", rule_id="divide_by_variable")
    v = ev(s, "conflict_answer", lhs="0", rhs="0")
    assert v["state"] == "FIX"
    v = ev(s, "submit", text="x^2 - 3x = 0")
    assert v["state"] == "FINISH"
    no_leaks(s, v)


def test_unparsed_line_stays_on_confirm():
    s = new_session(lines=[{"latex": "2x + ? = 5"}, {"latex": "x = 1"}])
    v = s.handle({"type": "confirm", "payload": {}})
    assert v["state"] == "CONFIRM" and v["parse_errors"]


def test_classify():
    assert classify("pata nahi") == "confused"
    assert classify("gottilla") == "confused"
    assert classify("idk") == "confused"
    assert classify("Just tell me the answer!") == "answer_request"
    assert classify("x = 3") == "other"


def test_idle_adds_one():
    s = start(S1)
    v = ev(s, "idle")
    assert v["messages"][-1]["move"] == "freeze_q" and s.struggle.score == 0   # frozen: a sure win first
    ev(s, "idle")
    assert s.struggle.score == 1


def test_words_only_lines_dropped_on_confirm():
    from tutor.tutor import new_session as _new
    L = [r"Q2. \text{ Solve by factorisation:}", "x^2 - 5x + 6 = 0", r"\text{Sol:}", "x^2 - 3x - 2x + 6 = 0",
         "x(x - 3) + 2(x - 3) = 0", "(x - 3)(x + 2) = 0", "x = 3, x = -2"]
    s = _new(lines=[{"latex": t, "box_2d": [i * 100, 0, i * 100 + 50, 500]} for i, t in enumerate(L)],
             persona="teacher", lang="en", image_id=None, image_size=None, source="photo")
    v = s.handle({"type": "confirm", "payload": {"lines": L, "mode": "auto"}})
    assert v["state"] == "CONFIDENCE" and not v["parse_errors"]
    assert [l["text"] for l in v["lines"]][0] == "x^2 - 5x + 6 = 0"
    assert v["lines"][0]["box_2d"] == [100, 0, 150, 500]   # photo boxes follow their lines


# ---- chat-only flow: slow hints, topic first, one at a time, never the answer
def _photo_session(persona="teacher", lang="en"):
    from tutor.tutor import new_session as _new
    L = ["x^2 - 5x + 6 = 0", "x^2 - 3x - 2x + 6 = 0", "x(x - 3) + 2(x - 3) = 0", "(x - 3)(x + 2) = 0", "x = 3, x = -2"]
    s = _new(lines=[{"latex": t} for t in L], persona=persona, lang=lang, image_id=None, image_size=None, source="photo")
    s.clock = slow_clock()
    s.handle({"type": "confirm", "payload": {"lines": L}})
    s.handle({"type": "confidence", "payload": {"sure": True}})
    return s


def test_locate_asks_student_to_explain():
    v = _photo_session().view()
    assert v["ui"] == {"kind": "explain"}
    assert "mistake" in v["messages"][-1]["text"].lower()


def _say(s, text):
    return s.handle({"type": "say", "payload": {"text": text}})


def test_explain_right_reason():
    s = _photo_session()
    v = _say(s, "the minus sign in front of 2 is wrong")
    assert v["messages"][-2]["move"] == "explain_right" and s.state == "FIX"   # easy find: straight to the fix


def test_explain_in_hinglish():
    s = _photo_session(persona="bhai", lang="hi")
    _say(s, "teesri line mein sign galat hai")
    assert s.state == "FIX"


def test_explain_no_line_needed():
    s = _photo_session()
    _say(s, "the sign is wrong")
    assert s.state == "FIX" and s.lines[2]["status"] == "broken"   # circled red on the photo


def test_explain_wrong_reason():
    s = _photo_session()
    v = _say(s, "I squared it wrong")
    assert v["messages"][-1]["move"] == "explain_what_wrong" and s.state == "LOCATE"


def test_explain_points_at_piece_only():
    s = _photo_session()
    v = _say(s, "something is off with 2(x - 3)")
    assert v["messages"][-1]["move"] == "explain_part_only" and s.state == "LOCATE"


def test_explain_with_a_correct_fix_skips_ahead():
    s = _photo_session()
    _say(s, "it should be x(x - 3) - 2(x - 3) = 0")
    assert s.state == "FINISH" and s.lines[2]["status"] == "fixed"


def test_explain_piece_is_not_a_fix():
    s = _photo_session()
    _say(s, "2(x - 3) should be negative")
    assert s.state == "FIX"          # right spot and reason, but they still write the line themselves


def test_explain_unclear():
    s = _photo_session()
    assert _say(s, "hello")["messages"][-1]["move"] == "explain_unclear"


def test_intro_quotes_students_own_answer():
    v = _photo_session().view()
    intro = [m for m in v["messages"] if m["move"].startswith("locate_intro")]
    assert intro and "x = 3" in intro[0]["text"]      # the student's own answer is quotable, not a leak


def test_hints_go_slowly_topic_first_then_narrower():
    s = _photo_session()
    moves = []
    for _ in range(5):
        v = s.handle({"type": "hint"})
        moves.append(v["messages"][-1]["move"])
    assert moves == ["hint_topic", "hint_answer_misfit", "hint_region", "hint_pair", "hint_sign_term"]
    texts = [m["text"] for m in v["messages"] if m["move"].startswith("hint_")]
    assert "+ and − signs" in texts[0]
    assert "2(x - 3)" in texts[-1] and "x(x - 3) + 2(x - 3) = 0" in texts[-1]
    assert all(not re.search(r"\bline \d", t) for t in texts)   # no line numbers: steps are quoted
    assert all("-2(x - 3)" not in t for t in texts)  # never the corrected piece


def test_hints_run_out_then_help_ladder():
    s = _photo_session()
    for _ in range(5):
        s.handle({"type": "hint"})
    v = s.handle({"type": "hint"})
    assert any(m["move"] == "hint_none_left" for m in v["messages"])
    assert v["struggle"]["score"] > 0 or v["struggle"]["rung"] > 0


def test_hints_restart_in_the_next_step():
    s = _photo_session()
    s.handle({"type": "hint"})
    s.handle({"type": "pick_line", "payload": {"index": 2}})
    assert s.state == "FIX"
    v = s.handle({"type": "hint"})
    assert v["messages"][-1]["move"] == "hint_fix_small" and v["messages"][-1]["text"].startswith("Hint 1")


def test_confused_gives_next_hint_not_mcq():
    s = _photo_session(persona="bhai", lang="hi")
    v = s.handle({"type": "say", "payload": {"text": "samajh nahi aaya"}})
    assert v["messages"][-1]["move"] == "hint_topic" and v["ui"]["kind"] == "explain"


def test_sign_slip_topic():
    from tutor.checker import step_topic
    assert step_topic("x^2 - 3x - 2x + 6 = 0", "x(x - 3) + 2(x - 3) = 0") == ("+ and − signs", "2(x - 3)")


def test_photo_circle_shrinks_to_the_exact_piece():
    s = _photo_session()
    seen = [s.handle({"type": "hint"}) for _ in range(5)]
    focus = [v["focus"] for v in seen]
    assert focus == [[1, 2, 3, 4], [1, 2, 3, 4], [1, 2, 3], [1, 2], [2]]
    assert all(len(a) >= len(b) for a, b in zip(focus, focus[1:]))   # never grows
    a, b = seen[-1]["focus_span"]                         # the "+2(x - 3)" half of x(x - 3) + 2(x - 3) = 0
    assert 0.3 < a < 0.5 and 0.7 < b < 0.95
    v = s.handle({"type": "pick_line", "payload": {"index": 2}})
    assert v["focus"] == [] and v["focus_span"] is None


# ---- redo: after a hard fix, write the whole solution again and upload it in the chat
def _hard_fix(s):
    for _ in range(3):
        s.handle({"type": "hint"})
    _say(s, "the sign is wrong")
    s.handle({"type": "skip"})
    s.handle({"type": "submit", "payload": {"text": "x(x - 3) - 2(x - 3) = 0"}})
    return s.handle({"type": "submit", "payload": {"text": "x = 3 or x = 2"}})


def test_hard_fix_asks_for_redo():
    v = _hard_fix(_photo_session())
    assert v["state"] == "REDO" and v["ui"] == {"kind": "redo"}


def test_easy_fix_goes_straight_to_twin():
    s = _photo_session()
    _say(s, "the sign is wrong")
    _say(s, "the minus was taken out wrong")
    s.handle({"type": "submit", "payload": {"text": "x(x - 3) - 2(x - 3) = 0"}})
    assert s.handle({"type": "submit", "payload": {"text": "x = 3 or x = 2"}})["state"] == "TWIN"


def test_redo_still_wrong_goes_back_to_finding_it():
    s = _photo_session()
    _hard_fix(s)
    v = s.handle({"type": "new_attempt", "payload": {"lines": ["x^2 - 5x + 6 = 0", "(x - 2)(x + 3) = 0", "x = 2 or x = -3"]}})
    assert v["state"] == "LOCATE" and len(v["lines"]) == 3 and s.attempt_no == 2


def test_redo_all_correct_goes_to_twin():
    s = _photo_session()
    _hard_fix(s)
    v = s.handle({"type": "new_attempt", "payload": {"lines": ["x^2 - 5x + 6 = 0", "(x - 2)(x - 3) = 0", "x = 2 or x = 3"]}})
    assert v["state"] == "TWIN" and all(l["status"] == "ok" for l in v["lines"])


def test_redo_unreadable_stays():
    s = _photo_session()
    _hard_fix(s)
    v = s.handle({"type": "new_attempt", "payload": {"lines": ["x^2 - 5x + 6 = 0", "(x - 2)(x - 3 = 0"]}})
    assert v["state"] == "REDO" and v["messages"][-1]["move"] == "redo_unreadable_lines"


def test_redo_skip():
    s = _photo_session()
    _hard_fix(s)
    assert s.handle({"type": "skip_redo"})["state"] == "TWIN"


def _struggle_to_finish(s):
    """Student 1 path, but with wrong picks and hints along the way, so redo kicks in."""
    ev(s, "pick_line", index=2)          # wrong
    ev(s, "hint")
    ev(s, "pick_line", index=1)
    ev(s, "hint")
    ev(s, "pick_rule", rule_id="factor_sign_slip")
    ev(s, "conflict_answer", lhs="12", rhs="2")
    ev(s, "submit", text="(x - 2)(x - 3) = 0")
    return ev(s, "submit", text="x = 2 or x = 3")


def test_lots_of_help_asks_for_full_redo_then_correct_redo_goes_to_twin():
    s = start(S1)
    v = _struggle_to_finish(s)
    assert v["state"] == "REDO" and v["ui"]["kind"] == "redo"
    v = ev(s, "new_attempt", lines=["x^2 - 5x + 6 = 0", "(x - 2)(x - 3) = 0", "x = 2 or x = 3"])
    assert v["state"] == "TWIN"
    no_leaks(s, v)


def test_redo_with_a_new_mistake_is_checked_from_scratch():
    s = start(S1)
    _struggle_to_finish(s)
    v = ev(s, "new_attempt", lines=["x^2 - 5x + 6 = 0", "(x - 1)(x - 6) = 0", "x = 1 or x = 6"])
    assert v["state"] == "LOCATE" and s.attempt_no == 2
    no_leaks(s, v)


def test_redo_can_be_skipped():
    s = start(S1)
    _struggle_to_finish(s)
    assert ev(s, "skip_redo")["state"] == "TWIN"


def test_quick_fix_skips_redo():
    s = start(S1)
    ev(s, "pick_line", index=1)
    ev(s, "pick_rule", rule_id="factor_sign_slip")
    ev(s, "conflict_answer", lhs="12", rhs="2")
    ev(s, "submit", text="(x - 2)(x - 3) = 0")
    assert ev(s, "submit", text="x = 2 or x = 3")["state"] == "TWIN"


# ---- the stuck student: guesser, freezer, hint-masher; "why?" after the aha; a rule to keep
def _fast(s):
    """A student firing actions 2 s apart."""
    t = [1000.0]

    def tick():
        t[0] += 2
        return t[0]
    s.clock = tick
    return s


def test_guesser_is_slowed_down_with_one_small_task():
    s = _fast(_photo_session())
    _say(s, "I squared it wrong")
    before = s.struggle.score
    v = _say(s, "the fraction is wrong")
    assert v["messages"][-1]["move"] == "slow_down" and "x = -2" in v["messages"][-1]["text"]
    assert s.struggle.score == before                 # the second quick guess is not punished
    v = _say(s, "20")                                 # (-2)^2 + 10 + 6 = 20, not 0: their answer doesn't fit
    assert v["messages"][-1]["move"] == "micro_right" and s.state == "LOCATE"
    _say(s, "multiplication wrong")
    assert sum(m.move == "slow_down" for m in s.messages) == 1   # said once per step, not nagging


def test_slow_guesser_is_not_flagged():
    s = _photo_session()
    _say(s, "I squared it wrong")
    v = _say(s, "the fraction is wrong")
    assert "slow_down" not in [m["move"] for m in v["messages"]]


def test_freezer_gets_a_sure_win_and_wrong_answer_is_gentle():
    s = _photo_session()
    v = s.handle({"type": "idle"})
    assert v["messages"][-1]["move"] == "freeze_q" and "(−2) × (−3)" in v["messages"][-1]["text"]
    v = _say(s, "-6")
    assert v["messages"][-1]["move"] == "micro_wrong" and "6" in v["messages"][-1]["text"]
    assert s.state == "LOCATE" and s.struggle.score == 0


def test_hint_masher_is_asked_to_try_first():
    s = _fast(_photo_session())
    s.handle({"type": "hint"})
    v = s.handle({"type": "hint"})
    assert v["messages"][-1]["move"] == "hint_try_first" and s.hints_used["LOCATE"] == 1
    _say(s, "I squared it wrong")                     # one real try unlocks the next hint
    v = s.handle({"type": "hint"})
    assert v["messages"][-1]["move"] == "hint_answer_misfit"


def _struggled(s):
    for _ in range(3):
        s.handle({"type": "hint"})
    return s


def test_why_asked_only_after_a_struggle():
    s = _struggled(_photo_session())
    v = _say(s, "the sign is wrong")
    assert s.state == "WHY" and v["ui"] == {"kind": "why"}
    _say(s, "because minus times minus is plus")
    assert s.state == "FIX"


def test_why_too_short_asks_once_more_then_moves_on():
    s = _struggled(_photo_session())
    _say(s, "the sign is wrong")
    v = _say(s, "just wrong")
    assert v["messages"][-1]["move"] == "why_more" and s.state == "WHY"
    _say(s, "ok")
    assert s.state == "FIX"


def test_why_can_be_skipped():
    s = _struggled(_photo_session())
    _say(s, "the sign is wrong")
    assert s.handle({"type": "skip"})["state"] == "FIX"


def _solve_twin(s, v):
    import sympy as sp
    from tutor.checker import parse_line
    lhs, rhs = parse_line(v["ui"]["problem"]).eqs[0]
    roots = sp.solve(sp.Eq(lhs, rhs))
    return s.handle({"type": "submit", "payload": {"text": " or ".join(f"x = {r}" for r in roots)}})


def test_reflect_after_a_struggle_keeps_the_students_rule():
    s = _struggled(_photo_session())
    _say(s, "the sign is wrong")
    s.handle({"type": "skip"})
    s.handle({"type": "submit", "payload": {"text": "x(x - 3) - 2(x - 3) = 0"}})
    s.handle({"type": "submit", "payload": {"text": "x = 3 or x = 2"}})
    v = _solve_twin(s, s.handle({"type": "skip_redo"}))
    assert v["ui"] == {"kind": "reflect"} and any(m["move"].startswith("praise_") for m in v["messages"])
    v = _say(s, "check signs when I factorise")
    assert v["state"] == "DONE" and v["summary"]["takeaway"] == "check signs when I factorise"


def test_reflect_skip():
    s = _struggled(_photo_session())
    _say(s, "the sign is wrong")
    s.handle({"type": "skip"})
    s.handle({"type": "submit", "payload": {"text": "x(x - 3) - 2(x - 3) = 0"}})
    s.handle({"type": "submit", "payload": {"text": "x = 3 or x = 2"}})
    _solve_twin(s, s.handle({"type": "skip_redo"}))
    v = s.handle({"type": "skip"})
    assert v["state"] == "DONE" and v["summary"]["takeaway"] is None
    no_leaks(s, v)


# ---- MCQs: a confused student taps instead of typing (recognising beats recalling)
def _mcq(s, oid):
    return s.handle({"type": "mcq", "payload": {"id": oid}})


WRONG = ["I squared it wrong", "the fraction is wrong", "dividing is wrong"]


def _many_mistakes(s, say=None, wrong=WRONG):
    say = say or (lambda t: _say(s, t))
    for t in wrong:
        v = say(t)
    return v


def test_mcq_sign_slip_kind_then_piece_then_sign():
    s = _photo_session()
    v = _many_mistakes(s)
    assert v["ui"]["question"] == "What is the mistake about?" and len(v["ui"]["options"]) == 4
    v = _mcq(s, "multiply")                               # wrong: greyed out, ask again
    assert v["messages"][-1]["move"] == "mcq_wrong" and [o["off"] for o in v["ui"]["options"] if o["id"] == "multiply"] == [True]
    v = _mcq(s, "sign")
    assert v["ui"]["line"] == "x(x - 3) + 2(x - 3) = 0" and "2(x - 3)" in [o["id"] for o in v["ui"]["options"]]
    v = _mcq(s, "2(x - 3)")
    assert v["ui"]["line"] == "x(x - 3) __ 2(x - 3) = 0" and [o["id"] for o in v["ui"]["options"]] == ["+", "−"]
    v = _mcq(s, "−")
    assert s.state == "FINISH" and s.lines[2]["status"] == "fixed"   # SymPy checked the line they built
    no_leaks(s, v)


def test_mcq_only_after_many_mistakes():
    s = _photo_session()
    _say(s, "I squared it wrong")
    v = _say(s, "the fraction is wrong")
    assert v["ui"]["kind"] == "explain"                  # 2 mistakes: still typing
    v = _say(s, "dividing is wrong")
    assert v["ui"]["kind"] == "mcq" and any(m["move"] == "mcq_start" for m in v["messages"])


def test_mcq_kind_only_goes_on_to_counterexample():
    s = start(S2)
    v = _many_mistakes(s, lambda t: ev(s, "say", text=t), ["the sign is wrong", "the fraction is wrong", "dividing is wrong"])
    assert "square" in [o["id"] for o in v["ui"]["options"]]
    v = ev(s, "mcq", id="square")
    assert v["state"] == "CONFLICT"
    no_leaks(s, v)


def test_mcq_options_never_show_the_fix():
    s = _photo_session()
    v = _many_mistakes(s)
    sec = s.secrets()
    for oid in ["sign", "2(x - 3)"]:
        for o in v["ui"]["options"]:
            assert guard.check(o["label"], sec).ok, o
        v = _mcq(s, oid)
    assert all(guard.check(o["label"], sec).ok for o in v["ui"]["options"])


def test_typing_still_works_during_mcq():
    s = _photo_session()
    _many_mistakes(s)
    _say(s, "the sign is wrong")
    assert s.state == "WHY" and s.mcq is None          # found it by typing; after a struggle, "why?" comes next


# ---- unfinished working: right so far, but no answer yet -> one next step at a time
def test_unfinished_but_correct_is_not_called_done():
    s = start(["2x + 5 = 13", "2x = 8"], persona="teacher", lang="en")
    v = s.view()
    assert v["state"] == "NEXT" and v["messages"][-1]["move"] == "next_ask"
    assert v["ui"]["kind"] == "math" and v["ui"]["from_line"] == "2x = 8"


def test_next_step_hints_goal_then_method_never_the_line():
    s = start(["2x + 5 = 13", "2x = 8"], persona="teacher", lang="en")
    v1, v2 = ev(s, "hint"), ev(s, "hint")
    assert v1["messages"][-1]["move"] == "next_goal" and "x alone" in v1["messages"][-1]["text"]
    assert v2["messages"][-1]["move"] == "next_method" and "divide" in v2["messages"][-1]["text"]
    no_leaks(s, v2)


def test_next_steps_checked_until_the_answer():
    s = start(["x^2 - 5x + 6 = 0", "x^2 - 3x - 2x + 6 = 0"])
    v = ev(s, "submit", text="x(x - 3) + 2(x - 3) = 0")
    assert v["messages"][-1]["move"] == "next_wrong" and len(v["lines"]) == 2
    v = ev(s, "submit", text="x(x - 3) - 2(x - 3) = 0")
    assert v["messages"][-1]["move"] == "next_right" and len(v["lines"]) == 3 and s.hints_used.get("NEXT") is None
    ev(s, "submit", text="(x - 3)(x - 2) = 0")
    v = ev(s, "submit", text="x = 3 or x = 2")
    assert v["state"] == "DONE" and any(m["move"] == "next_done" for m in v["messages"])


def test_only_the_question_starts_step_by_step():
    s = start(["x^2 - 5x + 6 = 0"], persona="teacher", lang="en")
    assert s.state == "NEXT" and s.messages[-1].move == "next_start"
    v = ev(s, "hint")
    v = ev(s, "hint")
    assert "multiply to 6 and add up to -5" in v["messages"][-1]["text"]


# ---- a step the photo reader couldn't read: asked about in the chat, never a check screen
def _photo_with_bad_line():
    from tutor.tutor import new_session as _new
    L = ["x^2 - 5x + 6 = 0", "(x + 2)(x + 3 = 0", "x = -2 or x = -3"]
    s = _new(lines=[{"latex": t, "box_2d": [100 * i + 100, 0, 100 * i + 150, 500]} for i, t in enumerate(L)],
             persona="teacher", lang="en", source="photo")
    return s, s.handle({"type": "confirm", "payload": {"lines": L}})


def test_unreadable_photo_line_is_asked_in_chat_and_circled():
    s, v = _photo_with_bad_line()
    assert v["state"] == "READ" and not v["parse_errors"] and v["focus"] == [1]
    assert v["messages"][-1]["move"] == "read_unclear" and "(x + 2)(x + 3 = 0" in v["messages"][-1]["text"]
    v = _say(s, "(x + 2)(x + 3 = 0")
    assert v["messages"][-1]["move"] == "read_still" and "bracket" in v["messages"][-1]["text"]
    v = s.handle({"type": "submit", "payload": {"text": "(x + 2)(x + 3) = 0"}})
    assert v["state"] == "CONFIDENCE" and v["lines"][1]["text"] == "(x + 2)(x + 3) = 0" and v["focus"] == []
    no_leaks(s, v)


def test_unreadable_photo_line_can_be_skipped():
    s, v = _photo_with_bad_line()
    v = s.handle({"type": "skip"})
    assert v["state"] == "CONFIDENCE" and len(v["lines"]) == 2


def test_typed_input_still_shows_errors_on_its_own_screen():
    s = new_session(lines=[{"latex": t} for t in ["x^2 - 5x + 6 = 0", "(x + 2)(x + 3 = 0"]])
    v = s.handle({"type": "confirm", "payload": {}})
    assert v["state"] == "CONFIRM" and v["parse_errors"]
