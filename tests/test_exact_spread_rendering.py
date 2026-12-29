"""How a comparison's spread between seeds is shown (stats.lines, studio/plots.py, the glossary).

Five things are told apart in a row: an interval that could not be computed (with its reason), one seed, a
contrast that is exactly the same in every seed, a bootstrap whose resamples are all equal, and an interval
whose two computed ends coincide. A property of the bootstrap is shown only beside the bootstrap interval it
describes. Every decision is made on the unrounded values; rounding is for display. A result saved by an
earlier release has no spread field and is shown exactly as before.
"""
import copy

import pytest

import spread_reference as ref
import on_request
from planspiel import explain, stats
from planspiel.studio import plots
from spread_reference import Checks


def confirmed_paired(*args, **kw):
    """stats.paired as the prespecified primary contrast of an experiment whose checks passed - what a
    comparison within the tested conditions needs to show its interval and a direction (0.5.5) - with the
    interval that is there on request beside it (`interval_computed`, on_request)."""
    return on_request.paired(*args, **{**on_request.CONFIRMED, **kw})


def confirmed_compare(rows, engine, analysis, agents, **kw):
    return on_request.compare(rows, engine, analysis, agents, **{"checks": on_request.PASSED, **kw})


def confirmed_axis(rows, engine, analysis, **kw):
    return on_request.compare_axis(rows, engine, analysis, **{"checks": on_request.PASSED, **kw})


CASES = ref.cases()
W = ref.WEIGHTINGS
ZERO_NOTE = "no variation between seeds"
COINCIDE_NOTE = "positive spread; the bounds coincide in binary64"
EVERY = "every resample equal"


def comparison(name, weighting, kind="grade", **kw):
    a, b = ref.as_two_agents(CASES[name])
    return confirmed_paired(ref.rows(a, b), ref.engine(kind), "A", "B", "y", estimand=weighting, **kw)


def row(c):
    """(the row, its interval cell, its notes) as stats.lines renders one comparison."""
    text = stats.lines({"primary": [], "exploratory": [c], "primary_by_world": [], "reference": "B"}, None)
    line = next(l for l in text if l.startswith("| A - B |"))
    cells = [x.strip() for x in line.split("|")]
    whole = COINCIDE_NOTE.replace("; ", ";\x00")                # the one note that itself contains "; "
    notes = [n.replace(";\x00", "; ") for n in cells[9].replace(COINCIDE_NOTE, whole).split("; ") if n]
    return line, cells[7], notes


def figure_agrees(ck, c, line):
    """The figure's interval text and every one of its notes are the report's own."""
    ck.true("the figure's interval text is in the row", plots.interval_text(c) in line, plots.interval_text(c))
    missing = [note for kind, note in plots.notes(c) if kind != "favours" and note not in line]
    ck.eq("every note of the figure is in the row", missing, [])


@pytest.mark.parametrize("weighting", W)
@pytest.mark.parametrize("name", [n for n in CASES if n.startswith("constant.") and "delta" in CASES[n]])
def test_a_constant_contrast_is_shown_as_no_variation_between_seeds(name, weighting):
    ck = Checks(f"{name} {weighting}")
    c = comparison(name, weighting, minimal_difference=0.1)
    line, interval, notes = row(c)
    est = round(c["difference"], 4) + 0.0
    ck.eq("the interval cell shows two equal ends", interval, f"[{est}, {est}]")
    ck.eq("one note says there is no variation between seeds", sum(1 for n in notes if ZERO_NOTE in n), 1)
    ck.eq("'every resample equal' appears only with the bootstrap interval it describes",
          [n for n in notes if EVERY in n and not n.startswith("sensitivity (percentile")], [])
    ck.eq("no note about coinciding bounds of a positive spread", [n for n in notes if COINCIDE_NOTE in n], [])
    ck.eq("the favours cell is empty", line.split("|")[8].strip(), "")
    ck.true("the seed count is indeterminate, not a number",
            any(n.startswith("seeds needed") and "indeterminate" in n for n in notes), notes)
    ck.true("the figure has the same note", any(ZERO_NOTE in t for _, t in plots.notes(c)), plots.notes(c))
    figure_agrees(ck, c, line)
    ck.done(9)


def test_equal_resamples_are_named_beside_the_sensitivity_range_they_describe():
    """Exactly 1.5 - 1.0 in every seed: the t interval is the reported one, its ends coincide by rule, and all
    resamples are equal. That last fact belongs to the percentile sensitivity range."""
    for w in W:
        ck = Checks(f"constant.exact.equal {w}")
        # the interval is asked for where it is outside the tested conditions (0.5.5): the percentile range and
        # its note stand beside a shown interval only
        c = comparison("constant.exact.equal", w, exploratory_intervals=True)
        line, interval, notes = row(c)
        ck.eq("degenerate, zero_width", (c["degenerate"], c["zero_width"]), (True, c["ci"] is not None))
        ck.eq("between_seed_spread", c.get("between_seed_spread"), "zero")
        sens = [n for n in notes if n.startswith("sensitivity (percentile")]
        ck.true("the sensitivity note says every resample was equal", len(sens) == 1 and EVERY in sens[0], sens)
        ck.eq("no other note says so", [n for n in notes if EVERY in n and n not in sens], [])
        ck.eq("one note says there is no variation between seeds", sum(1 for n in notes if ZERO_NOTE in n), 1)
        figure_agrees(ck, c, line)
        ck.done(7)


def test_a_binary_outcome_keeps_the_note_of_its_own_bootstrap_interval():
    """For a binary outcome the reported interval is the percentile interval, so 'every resample equal' describes
    the reported interval and stays; the zero spread is named as well."""
    a = {s: [1.0, 1.0, 0.0, 0.0] for s in range(100)}
    b = {s: [0.0, 1.0, 0.0, 0.0] for s in range(100)}
    ck = Checks("binary")
    c = confirmed_paired(ref.rows(a, b), ref.engine("flag"), "A", "B", "y")
    line, interval, notes = row(c)
    ck.eq("the degenerate note of the reported interval", sum(1 for n in notes if n.startswith(
        "degenerate interval (every resample equal)")), 1)
    ck.eq("one note says there is no variation between seeds", sum(1 for n in notes if ZERO_NOTE in n), 1)
    figure_agrees(ck, c, line)
    ck.done(4)


def test_a_positive_spread_with_coincident_ends_has_its_own_note():
    seen = set()
    for w in W:
        ck = Checks(f"range.bounds_coincide_at_2^24 {w}")
        c = comparison("range.bounds_coincide_at_2^24", w)
        line, interval, notes = row(c)
        shown = c["ci"] is not None                  # within the tested conditions patient-weighted only
        ck.eq("zero_width, between_seed_spread", (c["zero_width"], c.get("between_seed_spread")), (shown, "positive"))
        ck.eq("the note of a positive spread whose ends coincide - said of a reported interval only",
              sum(1 for n in notes if COINCIDE_NOTE in n), 1 if shown else 0)
        ck.eq("never the note of a constant contrast", [n for n in notes if ZERO_NOTE in n], [])
        ck.eq("never the note of coinciding quantiles", [n for n in notes if "the quantiles coincide" in n], [])
        figure_agrees(ck, c, line)
        ck.done(6)
        seen.add(shown)
    assert seen == {True, False}                         # both a reported and a withheld interval were exercised


def test_decisions_follow_the_unrounded_ends():
    """[0.2, 0.2] exactly and an interval a few 1e-10 wide around 0.2 print alike at four decimals. The first has
    zero width and no preference; the second has a width, excludes 0 and names the better agent."""
    ck = Checks("unrounded")
    same = {"a": {s: [0.2] * ref.five_sizes(s) for s in ref.S30}, "b": {s: [0.0] * ref.five_sizes(s) for s in ref.S30}}
    near = {"a": {s: [0.2 + (1e-9 if s % 2 == 0 else -1e-9)] * 4 for s in ref.S30}, "b": {s: [0.0] * 4 for s in ref.S30}}
    out = {}
    for label, data in (("same", same), ("near", near)):
        c = confirmed_paired(ref.rows(data["a"], data["b"]), ref.engine(), "A", "B", "y")
        out[label] = (c, *row(c))
    for label in out:
        c, line, interval, notes = out[label]
        ck.eq(f"{label}: tested state", c["tested"]["state"], "within")
        ck.eq(f"{label}: the interval cell", interval, "[0.2, 0.2]")
    c, line, interval, notes = out["same"]
    ck.eq("same: zero_width", c["zero_width"], True)
    ck.eq("same: favours", c["favours"], None)
    ck.eq("same: the note of a constant contrast", sum(1 for n in notes if ZERO_NOTE in n), 1)
    c, line, interval, notes = out["near"]
    ck.eq("near: zero_width", c["zero_width"], False)
    ck.true("near: the unrounded ends differ and exclude 0", 0 < c["ci"][0] < c["ci"][1], c["ci"])
    ck.eq("near: favours", c["favours"], "A")
    ck.eq("near: no note of a constant contrast or of coinciding ends",
          [n for n in notes if ZERO_NOTE in n or COINCIDE_NOTE in n or "zero-width" in n], [])
    ck.eq("near: the favours cell", line.split("|")[8].strip(), "A")
    ck.done(12)


@pytest.mark.parametrize("name", ["range.sd_overflows", "range.sd_below_half_the_smallest",
                                  "range.se_rounds_to_zero", "range.bounds_overflow"])
def test_an_interval_that_could_not_be_computed_names_its_reason_and_is_not_one_seed(name):
    case, ck = CASES[name], Checks(name)
    c, escaped = ref.attempt(lambda: comparison(name, "seed_weighted"))
    if not ck.eq("no error escapes the comparison", escaped, None):
        ck.done(ck.n)
    line, interval, notes = row(c)
    reason = case.get("interval_reason") or case["reason"]
    ck.true("more than one seed", c["seeds"] >= 2, c["seeds"])
    ck.true("the interval cell is not '(one seed)'", "(one seed)" not in line, interval)
    ck.true("the row names the reason", reason in line, line)
    ck.eq("a positive spread is never shown as a constant contrast", [n for n in notes if ZERO_NOTE in n], [])
    figure_agrees(ck, c, line)
    ck.done(7)


def test_one_seed_is_still_one_seed():
    ck = Checks("one seed")
    c = comparison("one_seed", "patient_weighted")
    line, interval, notes = row(c)
    ck.eq("the interval cell", interval, "(one seed)")
    ck.eq("no note of a constant contrast", [n for n in notes if ZERO_NOTE in n], [])
    ck.eq("between_seed_spread", c.get("between_seed_spread"), "undetermined")
    figure_agrees(ck, c, line)
    ck.done(5)


def earlier(c, **fields):
    """The comparison as an earlier release saved it: without the spread fields."""
    old = copy.deepcopy(c)
    for k in ("between_seed_spread", "spread_basis", "spread_reason", "interval_reason",
              "state", "interval_available", "percentile_computed", "percentile_reason_computed"):   # nor a state
        old.pop(k, None)
    for k in ("between_seed_spread", "spread_basis", "spread_reason"):
        (old.get("sizing") or {}).pop(k, None)
    return {**old, **fields}


def test_a_result_saved_by_an_earlier_release_is_shown_as_before():
    """A control, true before and after: a saved comparison without the spread fields keeps the earlier notes
    and the earlier interval cell, whatever its flags say."""
    ck = Checks("earlier results")
    base = comparison("varying.0.2_pm_1e-9", "patient_weighted")
    old = earlier(base, degenerate=True, zero_width=True)
    line, interval, notes = row(old)
    ck.eq("degenerate", [n for n in notes if "resample" in n or "zero-width" in n],
          ["degenerate interval (every resample equal) - not demonstrated certainty"])
    figure_agrees(ck, old, line)
    old = earlier(base, degenerate=False, zero_width=True)
    line, interval, notes = row(old)
    ck.eq("zero width", [n for n in notes if "resample" in n],
          ["zero-width interval (resamples differ, the quantiles coincide) - not demonstrated certainty"])
    figure_agrees(ck, old, line)
    old = earlier(base, ci=None, interval_computed=None)
    line, interval, notes = row(old)
    ck.eq("no computed interval", interval, "(one seed)")
    figure_agrees(ck, old, line)
    ck.eq("no note of the newer kinds", [n for n in notes if ZERO_NOTE in n or COINCIDE_NOTE in n], [])
    ck.done(10)


def test_the_glossary_names_the_three_notions():
    title, body, _links = explain.TEXTS["degenerate"] if hasattr(explain, "TEXTS") else _entry("degenerate")
    ck = Checks("glossary")
    ck.true("every resample equal", "every resample" in body, body)
    ck.true("coinciding ends", "coincide" in body, body)
    ck.true("zero spread between seeds", "same contrast in every seed" in body, body)
    ck.true("not certainty", "not certainty" in body, body)
    ck.done(4)


def _entry(key):
    """The glossary entry, wherever the module keeps its table."""
    for value in vars(explain).values():
        if isinstance(value, dict) and key in value and isinstance(value[key], tuple):
            return value[key]
    raise AssertionError(f"no glossary entry {key!r}")


# ---------------------------------------------------------------- which explanations a report needs

def _keys(*comparisons):
    from planspiel import analysis
    return analysis.educational_keys({"comparisons": {"exploratory": list(comparisons)}, "worlds": 1})


def test_a_zero_spread_brings_its_explanation_into_the_report():
    """The entry that explains degenerate and zero-width intervals also explains 'no variation between seeds'.
    A comparison with zero spread needs it even when its interval is not reported and neither other flag is
    set."""
    ck = Checks("explanations")
    a = {s: [1.2] * ref.five_sizes(s) for s in ref.S30}
    b = {s: [1.0] * ref.five_sizes(s) for s in ref.S30}
    c = confirmed_paired(ref.rows(a, b, ok={("A", 29): False}), ref.engine(), "A", "B", "y")
    ck.eq("zero spread, no reported interval", (c.get("between_seed_spread"), c["ci"]), ("zero", None))
    ck.eq("neither other flag is set", (c["degenerate"], c["zero_width"]), (False, False))
    ck.true("the explanation is included", "degenerate" in _keys(c), _keys(c))
    minimal = {"between_seed_spread": "zero", "ci": None, "degenerate": False, "zero_width": False}
    ck.true("also for the bare fields", "degenerate" in _keys(minimal), _keys(minimal))
    ck.done(4)


def test_the_explanation_is_not_added_where_it_was_not_needed():
    """Controls, true before and after: an ordinary positive spread does not bring the entry in; a result saved
    by an earlier release is read by its two flags, as before."""
    ck = Checks("explanations, controls")
    c = comparison("varying.0.2_pm_1e-9", "patient_weighted")
    ck.eq("positive spread: state and flags", (c.get("between_seed_spread", "positive"), c["degenerate"],
                                               c["zero_width"]), ("positive", False, False))
    ck.true("positive spread: not included", "degenerate" not in _keys(c), _keys(c))
    old = earlier(c)
    ck.true("an earlier result without flags: not included", "degenerate" not in _keys(old), _keys(old))
    ck.true("an earlier degenerate result: included", "degenerate" in _keys(earlier(c, degenerate=True)))
    ck.true("an earlier zero-width result: included", "degenerate" in _keys(earlier(c, zero_width=True)))
    for state in ("undetermined", "positive-unrepresentable"):
        ck.true(f"{state}: not included by the state alone",
                "degenerate" not in _keys({"between_seed_spread": state, "ci": None}))
    ck.done(7)
