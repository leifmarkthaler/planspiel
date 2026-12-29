"""Benchmark summaries at the edge of binary64, and the width tie-break (validation.py).

A summary row keeps its order, arithmetic and denominators. Where an operation it needs leaves binary64, or too
few estimates exist, only the summary that depends on it is unavailable: null, with a reason for that field
(`summary_reasons`), kept apart from the reasons repetitions failed (`failure_reasons`). Everything independent
stays - intervals with two finite ends still count for coverage, rejection and the width denominator. Bias and
RMSE need one estimate; the empirical SD and the bias MCSE need two; an observed SD of exactly 0 is a number.

The replacement decision of ADEMP 1 and 2B qualifies alternatives as before. One qualifier needs no width. With
several, the width tie-break is used only if every width it needs, and their sum, is available and finite;
otherwise the decision says that they qualify and that no winner can be determined, and why. A missing width
is never ranked as infinite, and list order never decides. ADEMP 2C's own rule has no width and is unchanged.

The rows of the first part come from real repetitions (validation._intervals) on values no packaged generator
produces; the decision rows are constructed inputs to the decision functions.
"""
import copy
import json
import math

import pytest

import spread_reference as ref
from planspiel import validation
from spread_reference import Checks, attempt

W = ref.WEIGHTINGS
ORDINARY = [[(1.0, 2), (-3.0, 8), (0.0, 2), (-2.0, 8), (1.0, 4)],
            [(2.0, 2), (-1.0, 8), (1.0, 2), (-4.0, 8), (0.0, 4)],
            [(0.0, 2), (-2.0, 8), (3.0, 2), (-1.0, 8), (2.0, 4)]]


def strict(result):
    return attempt(lambda: json.loads(json.dumps(result, allow_nan=False)))[1]


def summary(clusters_per_repetition, weighting, truth=0.0, methods=("t",)):
    """(row of the t method, error): real repetitions, then the shared summary."""
    spec = {"estimand": weighting, "methods": methods, "negative": False, "seeds": 2, "truth": truth}

    def run():
        part = [validation._intervals(c, spec, 0.05, 50, i) for i, c in enumerate(clusters_per_repetition)]
        return part, validation._method_rows("case", spec, part, len(part), 0.9)
    (got, escaped) = attempt(run)
    part, rows = got or ([], [])
    return part, next((r for r in rows if r["method"] == "t"), {}), escaped


def reasons(row):
    return row.get("summary_reasons") or {}


# ---------------------------------------------------------------- rows from real repetitions

@pytest.mark.parametrize("weighting", W)
def test_a_width_beyond_binary64_leaves_the_interval_counted(weighting):
    """Two seeds at +-8e306: the t interval has two finite ends about +-1.0165e308; their difference does not
    fit. The interval is valid: it covers 0, does not reject, and is in the width denominator. Only the mean
    width is unavailable."""
    ck = Checks(f"one width {weighting}")
    part, r, escaped = summary([[(8e306, 1), (-8e306, 1)]], weighting)
    ck.eq("no error escapes", escaped, None)
    ci = part[0]["ci"]["t"] if part else None
    ck.true("the interval has two finite ends", bool(ci) and all(map(math.isfinite, ci)) and not math.isfinite(ci[1] - ci[0]), ci)
    ck.eq("mean_width", r.get("mean_width", 0), None)
    ck.true("its reason names the width", "width" in reasons(r).get("mean_width", ""), reasons(r))
    ck.eq("coverage, unconditional coverage, rejection, failures", (r.get("coverage"), r.get("coverage_unconditional"),
                                                                    r.get("rejection"), r.get("failures")), (1.0, 1.0, 0.0, 0))
    ck.eq("zero_width, adequate", (r.get("zero_width"), r.get("adequate")), (0.0, True))
    ck.eq("the row is strict JSON", strict(r), None)
    ck.done(7)


@pytest.mark.parametrize("weighting", W)
def test_two_widths_that_fit_and_a_sum_that_does_not(weighting):
    """Two repetitions of +-7e306: each width, about 1.7789e308, fits; their sum does not. Both intervals count."""
    ck = Checks(f"sum of widths {weighting}")
    part, r, escaped = summary([[(7e306, 1), (-7e306, 1)]] * 2, weighting)
    ck.eq("no error escapes", escaped, None)
    widths = [p["ci"]["t"][1] - p["ci"]["t"][0] for p in part]
    ck.true("each width is finite, their sum is not", all(map(math.isfinite, widths)) and not math.isfinite(sum(widths)), widths)
    ck.eq("mean_width", r.get("mean_width", 0), None)
    ck.true("its reason names the sum", "sum" in reasons(r).get("mean_width", ""), reasons(r))
    ck.eq("coverage, rejection, failures, repetitions", (r.get("coverage"), r.get("rejection"), r.get("failures"),
                                                         r.get("reps")), (1.0, 0.0, 0, 2))
    ck.eq("bias, empirical SE: the estimates are both 0, an observed zero", (r.get("bias"), r.get("empirical_se"),
                                                                            reasons(r).get("empirical_se")), (0.0, 0.0, None))
    ck.eq("the row is strict JSON", strict(r), None)
    ck.done(7)


@pytest.mark.parametrize("weighting", W)
def test_model_standard_errors_that_fit_and_a_sum_that_does_not(weighting):
    """Two repetitions of +-1e308: the SE of each is about 1e308 and is recorded; the interval's ends overflow
    (a repetition failure with its own reason). The mean model SE cannot be formed - a summary reason, kept
    apart from the repetition's."""
    ck = Checks(f"model SE {weighting}")
    part, r, escaped = summary([[(1e308, 1), (-1e308, 1)]] * 2, weighting)
    ck.eq("no error escapes", escaped, None)
    ses = [p["se"]["t"] for p in part]
    ck.true("each SE is finite, their sum is not", all(map(math.isfinite, ses)) and not math.isfinite(sum(ses)), ses)
    ck.eq("mean_model_se", r.get("mean_model_se", 0), None)
    ck.true("its reason is the summary's", "sum" in reasons(r).get("mean_model_se", ""), reasons(r))
    ck.eq("the repetitions' own failures and reasons", (r.get("failures"), r.get("failure_reasons")),
          (2, {"bounds beyond binary64": 2}))
    ck.eq("mean_width: no interval exists - null without a summary reason", (r.get("mean_width", 0),
                                                                             reasons(r).get("mean_width")), (None, None))
    ck.eq("the row is strict JSON", strict(r), None)
    ck.done(7)


@pytest.mark.parametrize("weighting", W)
def test_squares_of_deviations(weighting):
    ck = Checks(f"squares {weighting}")
    # estimates +1e154 and -1e154: each squared deviation, 1e308, fits; their sum does not
    _, r, escaped = summary([[(1e154, 1), (1e154, 1)], [(-1e154, 1), (-1e154, 1)]], weighting)
    ck.eq("sum of squares: no error escapes", escaped, None)
    ck.eq("sum of squares: empirical SE, bias MCSE, RMSE", (r.get("empirical_se", 0), r.get("bias_mcse", 0), r.get("rmse", 0)),
          (None, None, None))
    ck.true("sum of squares: each has its reason, naming the sum",
            all("sum" in reasons(r).get(k, "") for k in ("empirical_se", "bias_mcse", "rmse")), reasons(r))
    ck.eq("sum of squares: the bias is there", (r.get("bias"), reasons(r).get("bias")), (0.0, None))
    ck.eq("sum of squares: coverage of 0 by [1e154, 1e154] and [-1e154, -1e154], width", (r.get("coverage"), r.get("mean_width")),
          (0.0, 0.0))
    # one estimate of 1e200 beside an ordinary one: a single square does not fit
    _, r2, escaped = summary([[(1e200, 1), (1e200, 1)], ORDINARY[0]], weighting)
    ck.eq("one square: no error escapes", escaped, None)
    ck.eq("one square: empirical SE, RMSE", (r2.get("empirical_se", 0), r2.get("rmse", 0)), (None, None))
    ck.true("one square: the reason names a square", all("square" in reasons(r2).get(k, "") for k in ("empirical_se", "rmse")),
            reasons(r2))
    ck.true("one square: the bias is a finite number", isinstance(r2.get("bias"), float) and math.isfinite(r2["bias"]), r2.get("bias"))
    ck.eq("both rows are strict JSON", (strict(r), strict(r2)), (None, None))
    ck.done(10)


@pytest.mark.parametrize("weighting", W)
def test_too_few_estimates_and_an_observed_zero(weighting):
    ck = Checks(f"few estimates {weighting}")
    failing = [(1e308, 1), (1e308, 1), (0.0, 1), (0.0, 1)]
    _, none, e0 = summary([failing, failing], weighting)
    _, one, e1 = summary([ORDINARY[0], failing], weighting, truth=0.0)
    _, same, e2 = summary([ORDINARY[0], ORDINARY[0]], weighting)
    ck.eq("no error escapes", (e0, e1, e2), (None, None, None))
    ck.eq("no estimate: bias, RMSE, empirical SE, bias MCSE", tuple(none.get(k, 0) for k in ("bias", "rmse", "empirical_se", "bias_mcse")),
          (None,) * 4)
    ck.eq("no estimate: the reasons", (reasons(none).get("bias"), reasons(none).get("rmse"), reasons(none).get("empirical_se"),
                                       reasons(none).get("bias_mcse")),
          ("no estimate available", "no estimate available", "fewer than two estimates", "fewer than two estimates"))
    ck.true("one estimate: bias and RMSE are numbers", all(isinstance(one.get(k), float) for k in ("bias", "rmse")), one.get("bias"))
    ck.eq("one estimate: no empirical SE and no bias MCSE, with the reason",
          (one.get("empirical_se", 0), one.get("bias_mcse", 0), reasons(one).get("empirical_se"), reasons(one).get("bias_mcse")),
          (None, None, "fewer than two estimates", "fewer than two estimates"))
    ck.eq("one estimate: the unavailable estimate is counted", (one.get("estimate_failures"), one.get("reps")), (1, 2))
    ck.eq("two equal estimates: an observed SD of exactly 0, no reason",
          (same.get("empirical_se"), same.get("bias_mcse"), reasons(same)), (0.0, 0.0, {}))
    ck.eq("strict JSON", (strict(none), strict(one), strict(same)), (None, None, None))
    ck.done(8)


def earlier_row(name, spec, part, reps, threshold, m):
    """The summary as it has always been computed, written out here."""
    ests = [r["est"] for r in part]
    mean = sum(ests) / reps
    emp = (sum((e - mean) ** 2 for e in ests) / (reps - 1)) ** 0.5
    truth = spec["truth"]
    cis = [r["ci"][m] for r in part]
    ok = [c for c in cis if c]
    cover = sum(1 for lo, hi in ok if lo <= truth <= hi) / len(ok)
    ses = [r["se"][m] for r in part if r["se"].get(m) is not None]
    return {"bias": mean - truth, "bias_mcse": emp / math.sqrt(reps), "empirical_se": emp,
            "mean_model_se": sum(ses) / len(ses) if ses else None,
            "rmse": math.sqrt(sum((e - truth) ** 2 for e in ests) / reps), "coverage": cover,
            "coverage_mcse": math.sqrt(cover * (1 - cover) / len(ok)),
            "coverage_unconditional": sum(1 for c in cis if c and c[0] <= truth <= c[1]) / len(cis),
            "mean_width": sum(hi - lo for lo, hi in ok) / len(ok),
            "rejection": sum(1 for lo, hi in ok if lo > 0 or hi < 0) / len(ok),
            "zero_width": sum(1 for lo, hi in ok if lo == hi) / len(ok), "failures": len(cis) - len(ok)}


@pytest.mark.parametrize("weighting", W)
def test_an_ordinary_summary_is_what_it_always_was(weighting):
    """A control, true before and after: three ordinary repetitions, three methods - every number to the last bit
    by the earlier formulas, and no summary reason."""
    ck = Checks(f"ordinary {weighting}")
    spec = {"estimand": weighting, "methods": ("percentile", "bca", "t"), "negative": False, "seeds": 5, "truth": -0.1}
    part = [validation._intervals(c, spec, 0.05, 200, i) for i, c in enumerate(ORDINARY)]
    rows = validation._method_rows("ordinary", spec, part, 3, 0.9)
    for r in rows:
        want = earlier_row("ordinary", spec, part, 3, 0.9, r["method"])
        ck.eq(f"{r['method']}: every summary", {k: r[k] for k in want}, want)
        ck.eq(f"{r['method']}: no summary reason", "summary_reasons" in r, False)
    ck.eq("strict JSON", strict(rows), None)
    ck.done(7)


def test_summary_reasons_and_repetition_failures_are_separate():
    """One repetition without an interval (one seed) and one with a width beyond binary64: `failure_reasons`
    counts the first, `summary_reasons` explains the mean width - also after a caller adds its own failure counts,
    as ADEMP 2C does."""
    ck = Checks("separate reasons")
    _, r, escaped = summary([[(1.0, 2)], [(8e306, 1), (-8e306, 1)]], "patient_weighted")
    ck.eq("no error escapes", escaped, None)
    ck.eq("the repetition's failure", (r.get("failures"), r.get("failure_reasons")), (1, {ref.FEW: 1}))
    ck.eq("the summary's reason", list(reasons(r)), ["mean_width"])
    composed = {**r, "failure_reasons": {"se 0": 3}, "disconnected": 0.0}       # what run_ademp2c writes over it
    ck.eq("it survives a caller's own failure counts", (composed.get("summary_reasons"), composed["failure_reasons"]),
          (r.get("summary_reasons"), {"se 0": 3}))
    ck.done(4)


# ---------------------------------------------------------------- the width tie-break (constructed decision rows)

def decision_rows(widths, adequate=None, seeds=30, coverage=None, settings=("s1", "s2")):
    """Rows for the replacement decision: the percentile is inadequate in every setting; `adequate` says which
    alternatives are adequate there (default: both); `widths` is {method: [mean width per setting]}."""
    adequate = adequate or {"bca": True, "t": True}
    rows = []
    for i, s in enumerate(settings):
        for m in ("percentile", "bca", "t"):
            ok = False if m == "percentile" else adequate[m]
            rows.append({"setting": s, "method": m, "negative_control": False, "seeds": seeds, "adequate": ok,
                         "coverage": (coverage or {}).get(m, 0.95 if ok else 0.80),
                         "mean_width": (widths.get(m) or [None] * len(settings))[i]})
    return rows


def b_rows(rows, kind="continuous"):
    """The same rows with the fields ADEMP 2B's decision reads."""
    return [{**r, "outcome_kind": kind, "group": kind, "shape": "x", "clusters": "equal", "estimand": "patient_weighted",
             "rho": 0.1, "var": 1.0, "effect": "shift", "rejection": 0.5} for r in rows]


def both(rows):
    """(verdict of ADEMP 1's decision, verdict of ADEMP 2B's replacement for the kind, errors)."""
    one, e1 = attempt(lambda: validation.decide(copy.deepcopy(rows)))
    two, e2 = attempt(lambda: validation.decide_2b(b_rows(rows), 100))
    DECIDED[:] = [one or {}, ((two or {}).get("replacement") or {}).get("continuous", {})]     # the two decisions
    return (one or {}).get("verdict"), ((two or {}).get("replacement") or {}).get("continuous", {}).get("verdict"), (e1, e2)


DECIDED = [{}, {}]            # the decisions of the last call of both(): ADEMP 1, and 2B's replacement for the kind


DECISIONS = {
    # name: (widths, adequate, expected winner or None for "no winner", expected fragment of the verdict)
    "neither qualifies": ({"bca": [1.0, 1.0], "t": [0.5, 0.5]}, {"bca": False, "t": False}, "stays", "the percentile interval stays the default"),
    "one qualifies": ({"bca": [1.0, 1.0], "t": [0.5, 0.5]}, {"bca": False, "t": True}, "t", "t qualifies to replace"),
    "one qualifies, its width missing": ({"bca": [1.0, 1.0], "t": [None, None]}, {"bca": False, "t": True}, "t", "t qualifies to replace"),
    "one qualifies, the other has no width": ({"bca": [None, None], "t": [0.5, 0.5]}, {"bca": False, "t": True}, "t", "t qualifies to replace"),
    "both qualify, t narrower": ({"bca": [1.0, 1.0], "t": [0.5, 0.5]}, None, "t", "t qualifies to replace"),
    "both qualify, bca narrower": ({"bca": [0.5, 0.5], "t": [1.0, 1.0]}, None, "bca", "bca qualifies to replace"),
    "both qualify, a genuine tie": ({"bca": [0.5, 1.0], "t": [1.0, 0.5]}, None, "bca", "bca qualifies to replace"),
    "both qualify, both sums overflow, bca wider": ({"bca": [1.3e308, 1.3e308], "t": [1.0e308, 1.0e308]}, None, None, "the sum"),
    "both qualify, both sums overflow, t wider": ({"bca": [1.0e308, 1.0e308], "t": [1.3e308, 1.3e308]}, None, None, "the sum"),
    "both qualify, one sum overflows": ({"bca": [1.3e308, 1.3e308], "t": [0.5, 0.5]}, None, None, "bca"),
    "both qualify, one width null": ({"bca": [1.0, None], "t": [0.5, 0.5]}, None, None, "s2"),
    "both qualify, a supplied infinity": ({"bca": [1.0, float("inf")], "t": [0.5, 0.5]}, None, None, "s2"),
    "both qualify, a supplied NaN": ({"bca": [1.0, 1.0], "t": [float("nan"), 0.5]}, None, None, "s1"),
}


@pytest.mark.parametrize("name", list(DECISIONS))
def test_the_replacement_decision_in_ademp_1_and_2b(name):
    widths, adequate, winner, fragment = DECISIONS[name]
    ck = Checks(name)
    v1, v2, errors = both(decision_rows(widths, adequate))
    ck.eq("no error escapes either decision", errors, (None, None))
    ck.eq("ADEMP 2B reaches the same verdict", v2, v1)
    v1 = v1 or ""
    ck.true("the verdict", fragment in v1, v1)
    if winner is None:
        ck.true("both alternatives are named as qualifying, and no winner is determined",
                "bca" in v1 and "t" in v1 and "qualify" in v1 and "no winner can be determined" in v1, v1)
        ck.true("no method is said to replace the percentile interval", "qualifies to replace" not in v1, v1)
        planned = 6
    else:
        planned = 5
        ck.true("a determined verdict says nothing of 'no winner'", "no winner" not in v1, v1)
    ck.eq("the undetermined entry is there exactly when no winner is determined, in ADEMP 1 and in 2B",
          [bool(d.get("undetermined")) for d in DECIDED], [winner is None] * 2)
    ck.done(planned)


def test_settings_below_30_seeds_and_negative_controls_take_no_part():
    """Excluded rows with missing, infinite or NaN widths change nothing: the decision is the one of the
    settings it assesses."""
    ck = Checks("excluded")
    base = decision_rows({"bca": [1.0, 1.0], "t": [0.5, 0.5]})
    small = decision_rows({"bca": [None, float("inf")], "t": [float("nan"), None]}, seeds=10, settings=("x1", "x2"))
    negative = [{**r, "negative_control": True, "setting": "nc"} for r in decision_rows({"bca": [None], "t": [None]}, settings=("nc",))]
    v, v2, errors = both(base + small + negative)
    ck.eq("no error escapes", errors, (None, None))
    ck.eq("the verdict is that of the assessed settings", (v, v2), ("t qualifies to replace the percentile interval",) * 2)
    only_small, _, e = both(small)
    ck.eq("only excluded settings: as before", (only_small, e[0]), ("the percentile interval stays the default (adequate everywhere, "
                                                                    "S >= 30)", None))
    ck.done(3)


def test_the_undetermined_decision_is_recorded_as_such():
    ck = Checks("undetermined record")
    d, escaped = attempt(lambda: validation.decide(decision_rows({"bca": [1.3e308, 1.3e308], "t": [1.0, None]})))
    ck.eq("no error escapes", escaped, None)
    d = d or {}
    ck.eq("both qualify", [a for a, v in (d.get("alternatives") or {}).items() if v["qualifies"]], ["bca", "t"])
    und = d.get("undetermined") or []
    ck.true("bca: the sum over the settings", any("bca" in u and "sum" in u for u in und), und)
    ck.true("t: the setting whose width is missing", any(u.startswith("t") and "s2" in u for u in und), und)
    ck.eq("the decision is strict JSON", strict(d), None)
    ordinary = validation.decide(decision_rows({"bca": [1.0, 1.0], "t": [0.5, 0.5]}))
    ck.eq("a determined decision has no such entry", "undetermined" in ordinary, False)
    ck.done(6)


def test_ademp_2c_keeps_its_own_rule():
    """A control, true before and after: 2C's decision has no width; rows with missing or infinite widths give
    the verdict of rows with ordinary ones."""
    def rows(width):
        out = []
        for s in ("s1", "s2"):
            for m, ok in (("percentile", False), ("studentized", True), ("wild_rademacher", True), ("wild_webb", False)):
                out.append({"setting": s, "method": m, "seeds": 30, "outcome_kind": "continuous", "adequate": ok,
                            "coverage": 0.95 if ok else 0.8, "mean_width": width})
        return out
    verdicts = [validation.decide_2c(rows(w))["verdict"] for w in (1.0, None, float("inf"))]
    assert verdicts[0] == verdicts[1] == verdicts[2] and "studentized, wild_rademacher would qualify" in verdicts[0]


# ---------------------------------------------------------------- reports

def report_row(setting, method, **over):
    row = {"setting": setting, "method": method, "negative_control": False, "truth": 0.1, "bias": 0.0, "bias_mcse": 0.0,
           "empirical_se": 0.1, "mean_model_se": 0.1, "rmse": 0.1, "coverage": 0.95, "coverage_mcse": 0.01,
           "coverage_unconditional": 0.95, "mean_width": 0.4, "rejection": 0.2, "degenerate": 0.25, "zero_width": 0.0,
           "failures": 0, "adequate": True, "failure_reasons": {}, "disconnected": 0.0}
    return {**row, **over}


def result(rows, module):
    base = {"phase": "test", "reps": 2, "bootstrap": 50, "threshold": 0.9, "rows": rows, "alpha": 0.05}
    if module == "1":
        return {**base, "decision": {"verdict": "-", "percentile_inadequate": [], "alternatives": {}}}
    if module == "2b":
        return {**base, "decision": {"verdict": "-", "percentile_inadequate": [], "replacement": {},
                                     "negative_control_detected": True, "type1_outside_band": [], "type1_band": 0.04}}
    return {**base, "decision": {"replacement": {}, "small_seeds": None, "verdict": "-"}}


REPORTS = {"1": validation.ademp_report, "2b": validation.ademp2b_report, "2c": validation.ademp2c_report}


@pytest.mark.parametrize("module", list(REPORTS))
def test_a_report_names_setting_method_field_and_reason_beside_the_table(module):
    ck = Checks(f"report {module}")
    missing = report_row("wide", "t", mean_width=None, summary_reasons={"mean_width": "the sum of the widths exceeds binary64"})
    valid = report_row("plain", "t")
    text, escaped = attempt(lambda: REPORTS[module](result([missing, valid], module)))
    ck.eq("the report renders", escaped, None)
    text = text or ""
    line = next((l for l in text.splitlines() if l.startswith("| wide")), "")
    ck.true("the table keeps a dash in the cell and the valid coverage beside it", "| - |" in line and "0.9500" in line, line)
    ck.true("the valid row beside it is complete", "0.4000" in next((l for l in text.splitlines() if l.startswith("| plain")), ""))
    ck.true("setting, method, field and reason are stated with the table",
            any(all(t in l for t in ("wide", "t", "mean_width", "the sum of the widths exceeds binary64")) for l in text.splitlines()
                if not l.startswith("|")), text[-700:])
    plain, _ = attempt(lambda: REPORTS[module](result([valid], module)))
    ck.eq("a report without an unavailable summary says nothing of the kind", "Unavailable summaries" in (plain or ""), False)
    ck.done(5)


@pytest.mark.parametrize("module", list(REPORTS))
def test_a_result_saved_earlier_is_reported_as_before(module):
    """A control, true before and after: rows without the newer keys, with the nulls and numbers they hold."""
    old = report_row("s", "t", mean_width=None, coverage=None, coverage_mcse=None, rejection=None)
    before = copy.deepcopy(old)
    text = REPORTS[module](result([old], module))
    assert old == before                                             # a saved row is read, never changed
    assert "Unavailable summaries" not in text and "| s" in text
