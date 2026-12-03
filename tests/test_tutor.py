"""End-to-end journeys through the state machine (templates only, no network)."""
from tutor import guard
from tutor.struggle import classify
from tutor.tutor import new_session

S1 = ["x^2 - 5x + 6 = 0", "(x + 2)(x + 3) = 0", "x = -2 or x = -3"]
S2 = ["(x + 3)^2 + 2x = x^2 + 33", "x^2 + 9 + 2x = x^2 + 33", "2x = 24", "x = 12"]


def start(lines, persona="bhai", lang=None, sure=True):
    s = new_session(lines=[{"latex": t} for t in lines], persona=persona, lang=lang)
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
    assert v["state"] == "DONE" and v["summary"]["twin_solved"]
    assert v["struggle"]["rung"] == 0
    no_leaks(s, v)


def test_student2_climbs_ladder_but_never_sees_answer():
    s = start(S2, persona="teacher", lang="en", sure=False)
    ev(s, "say", text="samajh nahi aaya")
    ev(s, "pick_line", index=3)          # wrong (+2) -> rung 1: two lines only
    assert s.struggle.rung == 1
    ev(s, "say", text="samajh nahi aaya")
    ev(s, "pick_line", index=2)          # wrong (+2) -> rung 2: language switch
    assert s.struggle.rung == 2 and s.lang == "hi"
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
