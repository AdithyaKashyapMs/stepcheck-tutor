"""SymPy checker: typed cases (no internet, no LLM). The checker is the core, so it is tested first."""
import pytest

from tutor.checker import (
    analyse, check_answer, counterexample, first_broken_step, parse_line,
    probe_with_answer, verify_fix,
)

# (name, lines, expected broken line index or None, expected error_type, expected rule_id)
CASES = [
    # --- correct solutions: must NOT be flagged (over-correction) ---
    ("linear correct", ["2x + 5 = 13", "2x = 8", "x = 4"], None, "none", None),
    ("5x = 0 so x = 0 (correct)", ["5x = 0", "x = 0"], None, "none", None),
    ("quadratic factor correct", ["x^2 - 5x + 6 = 0", "(x - 2)(x - 3) = 0", "x = 2 or x = 3"], None, "none", None),
    ("quadratic formula correct", ["x^2 - 5x + 6 = 0", "x = (5 ± 1)/2", "x = 3 or x = 2"], None, "none", None),
    ("roots written as x = 2, 3", ["x^2 - 5x + 6 = 0", "x = 2, 3"], None, "none", None),
    ("elimination correct", ["2x + y = 7, x + y = 4", "x = 3", "3 + y = 4", "y = 1"], None, "none", None),
    ("expand correct", ["(x+3)^2", "= x^2 + 6x + 9"], None, "none", None),
    ("fractions in LaTeX correct", [r"\frac{x}{2} + 3 = 7", r"\frac{x}{2} = 4", "x = 8"], None, "none", None),
    ("lost root avoided by factoring", ["x^2 = 3x", "x^2 - 3x = 0", "x(x - 3) = 0", "x = 0 or x = 3"], None, "none", None),
    ("square root both signs", ["(x - 1)^2 = 9", "x - 1 = 3 or x - 1 = -3", "x = 4 or x = -2"], None, "none", None),
    # --- planted mistakes: must be found on the right line, with the right rule ---
    ("quadratic sign slip", ["x^2 - 5x + 6 = 0", "(x + 2)(x + 3) = 0", "x = -2 or x = -3"], 1, "wrong_step", "factor_sign_slip"),
    ("(a+b)^2 = a^2 + b^2", ["(x + 3)^2 + 2x = x^2 + 33", "x^2 + 9 + 2x = x^2 + 33", "2x = 24", "x = 12"], 1, "wrong_step", "square_of_sum"),
    ("(a+b)^2 in simplify mode", ["(x+3)^2", "= x^2 + 9"], 1, "not_equivalent", "square_of_sum"),
    ("(a-b)^2 = a^2 - b^2", ["(x - 4)^2 = x^2 - 8", "x^2 - 16 = x^2 - 8"], 1, "wrong_step", "square_of_difference"),
    ("divide by x loses a root", ["x^2 = 3x", "x = 3"], 1, "lost_root", "divide_by_variable"),
    ("5x = 0 so x = -5", ["5x = 0", "x = -5"], 1, "wrong_step", "coefficient_as_term"),
    ("3x = 12 so x = 9", ["3x = 12", "x = 9"], 1, "wrong_step", "coefficient_as_term"),
    ("transpose without sign change", ["3x + 5 = 20", "3x = 25", "x = 25/3"], 1, "wrong_step", "transpose_sign"),
    ("elimination adds instead of subtracts", ["2x + y = 7, x + y = 4", "x = 11", "11 + y = 4", "y = -7"], 1, "wrong_step", "elimination_sign"),
    ("partial distribution", ["3(x + 2) = 15", "3x + 2 = 15", "3x = 13", "x = 13/3"], 1, "wrong_step", "partial_distribution"),
    ("negative distribution", ["5 - 2(x - 3) = 1", "5 - 2x - 6 = 1", "-2x = 2", "x = -1"], 1, "wrong_step", "negative_distribution"),
    ("product missing middle", ["(x + 1)(x + 2) = x^2 + 8", "x^2 + 2 = x^2 + 8"], 1, "wrong_step", "product_missing_middle"),
    ("zero product with nonzero rhs", ["(x - 2)(x - 3) = 6", "x - 2 = 6 or x - 3 = 6", "x = 8 or x = 9"], 1, "wrong_step", "zero_product_nonzero"),
    ("square root loses negative", ["(x - 1)^2 = 9", "x - 1 = 3", "x = 4"], 1, "lost_root", "sqrt_lost_negative"),
    ("fractions added top and bottom", ["x/2 + x/3 = 5", "2x/5 = 5", "x = 25/2"], 1, "wrong_step", "fraction_add"),
    ("sqrt of a sum", ["sqrt(x^2 + 16) = 5", "x + 4 = 5", "x = 1"], 1, "wrong_step", "sqrt_of_sum"),
    ("cancel across addition", ["(2x + 6)/2 = 5", "2x + 3 = 5", "x = 1"], 1, "wrong_step", "partial_cancel"),
    ("divide only one term", ["2x + 6 = 10", "x + 6 = 5", "x = -1"], 1, "wrong_step", "partial_division"),
    ("exponents multiplied", ["x^2 x^3", "= x^6"], 1, "not_equivalent", "exponent_rules"),
    ("formula divided by 2 not 2a", ["2x^2 - 6x + 4 = 0", "x = (6 ± 2)/2", "x = 4 or x = 2"], 1, "wrong_step", "formula_denominator"),
    ("error later in the chain", ["4x - 3 = 9", "4x = 12", "x = 12 - 4", "x = 8"], 2, "wrong_step", "coefficient_as_term"),
]


@pytest.mark.parametrize("name,lines,k,etype,rule", CASES, ids=[c[0] for c in CASES])
def test_first_broken_step(name, lines, k, etype, rule):
    an = analyse(lines)
    assert an.broken_k == k, f"{name}: expected line {k}, got {an.broken_k}"
    assert an.error_type == etype
    if rule:
        assert an.diagnosis.rule_id == rule
    assert first_broken_step(lines) == (k, etype)


def test_case_count():
    assert len(CASES) >= 20


def test_parse_keeps_mistakes_verbatim():
    # the parser must never "fix" the student's maths
    line = parse_line("(x + 2)(x + 3) = 0")
    assert line.kind == "eq"
    assert str(line.eqs[0][0]) == "(x + 2)*(x + 3)"


@pytest.mark.parametrize("text,kind", [
    ("x = 2 or x = 3", "roots"), ("x = 2, 3", "roots"), ("x = 2, y = 3", "system"),
    ("2x + y = 7; x + y = 4", "system"), ("(x+3)^2", "expr"), ("= x^2 + 9", "expr"),
    (r"x = \frac{5 \pm 1}{2}", "roots"), ("x² − 5x + 6 = 0", "eq"), ("x < 3", "text"),
    ("2x + ? = 5", "unparsed"),
])
def test_parse_kinds(text, kind):
    assert parse_line(text).kind == kind


def test_truth_thread_sign_slip():
    # student's own answer x = -2, -3 works in lines 2 and 3 but not in line 1
    assert probe_with_answer(["x^2 - 5x + 6 = 0", "(x + 2)(x + 3) = 0", "x = -2 or x = -3"]) == [False, True, True]


def test_truth_thread_square_of_sum():
    lines = ["(x + 3)^2 + 2x = x^2 + 33", "x^2 + 9 + 2x = x^2 + 33", "2x = 24", "x = 12"]
    assert probe_with_answer(lines) == [False, True, True, True]


def test_counterexample_from_students_own_rule():
    an = analyse(["(x+3)^2", "= x^2 + 9"])
    ce = counterexample(an.diagnosis.rule_id, an.diagnosis)
    assert (ce.lhs_text, ce.rhs_text) == ("(2+3)^2", "2^2 + 3^2")
    assert (int(ce.lhs_value), int(ce.rhs_value)) == (25, 13)


def test_counterexample_avoids_true_answer():
    an = analyse(["(x + 3)^2 + 2x = x^2 + 33", "x^2 + 9 + 2x = x^2 + 33", "2x = 24", "x = 12"])
    ce = counterexample(an.diagnosis.rule_id, an.diagnosis, avoid_values=[2])
    assert 2 not in ce.probe.values()
    assert ce.differs


def test_generic_counterexample_matches_playbook():
    ce = counterexample("square_of_sum")
    assert (int(ce.lhs_value), int(ce.rhs_value)) == (9, 5)


@pytest.mark.parametrize("prev,new,ok", [
    ("(x + 3)^2 + 2x = x^2 + 33", "x^2 + 6x + 9 + 2x = x^2 + 33", True),
    ("(x + 3)^2 + 2x = x^2 + 33", "x^2 + 9 + 2x = x^2 + 33", False),
    ("x^2 - 5x + 6 = 0", "(x - 2)(x - 3) = 0", True),
    ("x^2 - 5x + 6 = 0", "(x + 2)(x + 3) = 0", False),
    ("x^2 = 3x", "x = 3", False),
    ("x^2 = 3x", "x(x - 3) = 0", True),
    ("(x+3)^2", "= x^2 + 6x + 9", True),
    ("(x+3)^2", "= x^2 + 9", False),
])
def test_verify_fix(prev, new, ok):
    assert verify_fix(prev, new) is ok


@pytest.mark.parametrize("problem,answer,ok", [
    ("x^2 - 7x + 12 = 0", "x = 3 or x = 4", True),
    ("x^2 - 7x + 12 = 0", "x = 3", False),
    ("x^2 - 7x + 12 = 0", "x = 4, 3", True),
    ("2x + y = 7, x + y = 4", "x = 3, y = 1", True),
    ("2x + y = 7, x + y = 4", "y = 1, x = 3", True),
    ("(y + 4)^2", "y^2 + 8y + 16", True),
    ("3x + 4 = 19", "5", True),
])
def test_check_answer(problem, answer, ok):
    assert check_answer(problem, answer) is ok


# ---- words-only lines from real photos ("Q2. Solve ...", "Sol:", "Ans: ...") are notes, not errors



@pytest.mark.parametrize("t", [r"Q2. \text{ Solve by factorisation:}", r"\text{Sol:}", "Solution:",
                                r"\text{Ans: roots are } 3 \text{ and } -2", "pata nahi"])
def test_words_only_line_is_text(t):
    assert parse_line(t).kind == "text"


@pytest.mark.parametrize("t,kind", [("Ans: x = 3", "eq"), ("Q1. 2x + 3 = 11", "eq"), ("Step 2: 2x = 8", "eq"),
                                     ("xyz + 2 = 5", "eq"), ("sqrt(x) = 3", "eq"), (r"x = 3 \text{ , } x = -2", "roots")])
def test_labels_stripped_maths_kept(t, kind):
    assert parse_line(t).kind == kind


def test_photo_with_notes_finds_real_mistake():
    lines = [r"Q2. \text{ Solve by factorisation:}", "x^2 - 5x + 6 = 0", r"\text{Sol:}", "x^2 - 3x - 2x + 6 = 0",
             "x(x - 3) + 2(x - 3) = 0", "(x - 3)(x + 2) = 0", "x = 3, x = -2", r"\text{Ans: roots are } 3 \text{ and } -2"]
    an = analyse(lines)
    assert not an.unparsed and an.broken_k == 2   # 3rd maths line: +2(x - 3) should be -2(x - 3)


@pytest.mark.parametrize("t", ["Ans 33.", "A.T.Q,", "Q5", "Sol.", "i.e.", "w.r.t.", "[5]", "(2 marks)", "A. T. Q.",
                               r"\text{A. T. Q.}", "D < 0", r"\text{Ans } 33."])
def test_labels_and_abbreviations_are_notes(t):
    assert parse_line(t).kind == "text"


def test_word_problem_page_with_formula_coefficients():
    # real photo: train word problem; the slip is the sign of 1800 when moving it across
    lines = ["Ans 33.", "Let speed of train be x km/h", "A.T.Q,", r"\frac{360}{x} - \frac{360}{x+5} = 1",
             r"\frac{360(x+5) - 360x}{x(x+5)} = 1", "360x + 1800 - 360x = x(x+5)", "1800 = x^2 + 5x",
             "x^2 + 5x + 1800 = 0", "a = 1, b = 5, c = 1800", "D = b^2 - 4ac", "= 25 - 7200", "= -7175",
             "Since D < 0, no real roots."]
    maths = [t for t in lines if parse_line(t).kind != "text"]
    an = analyse(maths)
    assert not an.unparsed and maths[an.broken_k] == "x^2 + 5x + 1800 = 0"
    assert an.student_answer == []      # a, b, c for the formula are not the student's answer


@pytest.mark.parametrize("t", ["(x + 3^2", "x^2 - 5x +", "(x - 2)(x - 3 = 0", "2x + ? = 5"])
def test_real_misreads_still_flagged(t):
    assert parse_line(t).kind == "unparsed"
