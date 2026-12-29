"""The exact spread rule in the validation code (validation.py, validation3.py).

The benchmarks call the t interval on generated totals, where the totals are the data. They count, apart from
each other: a standard error that is 0 because the spread is exactly zero; a standard error that was computed
and rounded to 0 although the spread is positive (no interval - a failure with that reason); and a spread whose
SD binary64 cannot hold or an interval that was never computed (a failure with its reason, and no zero-SE
observation). Whether an interval excludes the truth is read from its actual ends.

validation3 keeps its own calculation: exact scores from its own formulas, the variance in the pairwise form,
and a square root it certifies itself by exact midpoints. It must reach the same state as stats.t_interval on
the same clusters, the same None, and the same ends to within max(1e-12 |reference|, 1e-12).
"""
import inspect
import math
import random
import statistics
from fractions import Fraction

import pytest

import spread_reference as ref
from planspiel import stats, validation
from planspiel import validation3 as v3
from spread_reference import Checks, attempt

T = ref.TINY
MAXF = float(ref.MAX)
PREV = math.nextafter(MAXF, 0.0)
PAIRS = (("patient_weighted", "branch_weighted"), ("seed_weighted", "seed_weighted"))   # stats, validation3


def tie(k):
    """Three seeds of two values whose exact SD is (k + 1/2) of the smallest positive binary64: a midpoint."""
    return [(0.0, 2), ((2 * k + 1) * T, 2), ((4 * k + 2) * T, 2)]


def _random(seed, n):
    rng = random.Random(seed)
    return [(rng.gauss(0.2, 1.0) * b, b) for b in (rng.randint(1, 9) for _ in range(n))]


CLUSTERS = {
    "ordinary": [(1.0, 2), (-3.0, 8), (0.0, 2), (-2.0, 8), (1.0, 4)],
    "random_30": _random(1, 30),
    "random_100": _random(2, 100),
    "with_empty_seeds": [(0.0, 0), (1.0, 2), (-3.0, 8), (0.0, 0), (0.0, 2)],
    "zero": [(1.5, 3), (0.5, 1), (1.0, 2)],
    "zero_with_empty_seeds": [(0.0, 0), (1.5, 3), (0.5, 1), (1.0, 2)],
    "equal_totals": [(2.0, 2), (2.0, 2)],
    "unequal_ratios_of_equal_means": [(0.1, 1), (0.30000000000000004, 3)],
    "one_seed": [(1.0, 2)],
    "one_seed_among_empty": [(1.0, 2), (0.0, 0)],
    "sd_overflows": [(1.7e308, 1), (-1.7e308, 1)],
    "se_rounds_to_zero": [(T * (s % 2), 1) for s in range(30)],
    "sd_rounds_to_zero": [(0.0, 4)] * 29 + [(T, 4)],
    "bounds_overflow": [(1.2e308, 1), (-1.0e308, 1)],
    "near_1e-200": [((1 + s % 3) * 4e-200, 4) for s in range(30)],
    "near_1e200": [((1 + s % 3) * 4e200, 4) for s in range(30)],
    **{f"tie_{k}": tie(k) for k in range(4)},
}
TIE_SD = {0: 0.0, 1: 2 * T, 2: 2 * T, 3: 4 * T}             # ties go to the even neighbour


# ---------------------------------------------------------------- validation.py: one repetition, then the counts

def repetition(clusters, estimand="patient_weighted"):
    spec = {"estimand": estimand, "methods": ("t",)}
    return attempt(lambda: validation._intervals(clusters, spec, 0.05, 50, 0))


REPETITIONS = {            # ci is None?, the SE as recorded, the kind of zero SE, the failure reason
    "zero": (False, 0.0, "exact", None),
    "se_rounds_to_zero": (True, 0.0, "rounded", ref.SE_ZERO),
    "sd_rounds_to_zero": (True, 0.0, "rounded", ref.SD_ZERO),
    "sd_overflows": (True, None, None, ref.SD_OVERFLOW),
    "bounds_overflow": (True, "positive", None, "bounds beyond binary64"),
    "one_seed": (True, None, None, ref.FEW),
    "ordinary": (False, "positive", None, None),
}


@pytest.mark.parametrize("name", list(REPETITIONS))
def test_a_repetition_records_how_its_t_interval_came_about(name):
    no_ci, se, kind, reason = REPETITIONS[name]
    ck = Checks(name)
    res, escaped = repetition(CLUSTERS[name])
    ck.eq("no error escapes the repetition", escaped, None)
    res = res or {"ci": {}, "se": {}}
    ck.eq("the interval is missing", res["ci"].get("t", "absent") is None, no_ci)
    got = res["se"].get("t", "absent")
    if se == "positive":
        ck.true("the SE is positive", isinstance(got, float) and got > 0, got)
    else:
        ck.eq("the SE as computed", got, se)
    t = res.get("t") or {}
    ck.eq("the kind of zero SE", t.get("zero_se", "absent"), kind)
    ck.eq("the reason there is no interval", t.get("reason", "absent"), reason)
    ck.eq("the state", t.get("between_seed_spread"), ref.spread_of_totals(CLUSTERS[name], "patient_weighted")["state"])
    if name == "zero":
        ck.eq("the two ends are the estimate", res["ci"].get("t"), [res.get("est"), res.get("est")])
    else:
        ck.true("an interval that exists has two different finite ends",
                res["ci"].get("t") is None or res["ci"]["t"][0] < res["ci"]["t"][1], res["ci"].get("t"))
    ck.done(7)


def test_the_counts_keep_the_two_kinds_of_zero_se_and_the_failures_apart():
    """Six repetitions, one of each kind with an estimate of ordinary size (the summary squares the estimates). The historical column keeps its meaning (a computed SE of 0); the two
    kinds are counted beside it; an SD out of range and an interval never computed are failures with their
    reasons and add nothing to either kind. [0.5, 0.5] excludes 0 and counts as doing so."""
    ck = Checks("counts")
    part, names = [], [n for n in REPETITIONS if n != "bounds_overflow"]
    for name in names:
        res, escaped = repetition(CLUSTERS[name])
        if not ck.eq(f"{name}: no error escapes", escaped, None):
            ck.done(ck.n)
        part.append(res)
    spec = {"estimand": "patient_weighted", "methods": ("t",), "truth": 0.5, "negative": False, "seeds": 3}
    r = validation._method_rows("mixed", spec, part, len(part), 0.9)[0]
    ck.eq("t_zero_se_exact", r.get("t_zero_se_exact"), 1 / 6)
    ck.eq("t_zero_se_rounded", r.get("t_zero_se_rounded"), 2 / 6)
    ck.eq("the historical column: a computed SE of 0", r["degenerate"], 3 / 6)
    ck.eq("failures", r["failures"], 4)
    ck.eq("failure_reasons", r.get("failure_reasons"),
          {ref.SE_ZERO: 1, ref.SD_ZERO: 1, ref.SD_OVERFLOW: 1, ref.FEW: 1})
    ck.eq("zero width among the intervals that exist, from their ends", r["zero_width"], 1 / 2)
    ck.eq("exclusion of 0 from the actual ends: [0.5, 0.5] counts", r["rejection"] >= 1 / 2, True)
    ck.eq("coverage of the truth 0.5 by [0.5, 0.5]", r["coverage_unconditional"] >= 1 / 6, True)
    text = validation.ademp_report({"phase": "test", "reps": 6, "bootstrap": 50, "threshold": 0.9, "rows": [r],
                                    "alpha": 0.05, "decision": {"verdict": "-", "percentile_inadequate": [],
                                                                "alternatives": {}}})
    ck.true("the report names both kinds", "SE 0 by exact zero spread" in text and "SE rounded to 0" in text)
    ck.true("the report names the reasons of the failures", ref.SD_OVERFLOW in text and ref.SE_ZERO in text)
    ck.done(len(names) + 10)


def test_an_earlier_validation_result_is_reported_as_before():
    """A control, true before and after: a saved row without the newer counts renders, with its columns."""
    row = {"setting": "s", "method": "t", "truth": 0.1, "bias": 0.0, "bias_mcse": 0.0, "empirical_se": 0.1,
           "mean_model_se": 0.1, "rmse": 0.1, "coverage": 0.95, "coverage_mcse": 0.01,
           "coverage_unconditional": 0.95, "mean_width": 0.4, "rejection": 0.2, "degenerate": 0.25,
           "zero_width": 0.0, "failures": 0, "adequate": True}
    text = validation.ademp_report({"phase": "old", "reps": 4, "bootstrap": 50, "threshold": 0.9, "rows": [row],
                                    "alpha": 0.05, "decision": {"verdict": "-", "percentile_inadequate": [],
                                                                "alternatives": {}}})
    assert "| s | t | +0.1000 |" in text and "| 0.250 | 0.000 | 0 | yes |" in text
    assert "SE rounded to 0" not in text


# ---------------------------------------------------------------- validation3: the same rule, its own arithmetic

def both(name, w, w3):
    c = CLUSTERS[name]
    if not (hasattr(stats, "spread") and hasattr(v3, "t_spread")):
        return None
    return (attempt(lambda: stats.spread(c, w)), attempt(lambda: v3.t_spread(c, w3)),
            attempt(lambda: stats.t_interval(c, w, 0.05)), attempt(lambda: v3.t_interval(c, w3, 0.05)))


@pytest.mark.parametrize("w,w3", PAIRS, ids=["ratio", "seed_mean"])
@pytest.mark.parametrize("name", list(CLUSTERS))
def test_validation3_and_stats_reach_the_same_state_and_the_same_interval(name, w, w3):
    ck = Checks(f"{name} {w}")
    want = ref.spread_of_totals(CLUSTERS[name], w)
    got = both(name, w, w3)
    if not ck.true("stats.spread and validation3.t_spread exist", got is not None):
        ck.done(ck.n)
    (s, e1), (s3, e2), (t, e3), (t3, e4) = got
    ck.eq("no error escapes either calculation", (e1, e2, e3, e4), (None, None, None, None))
    s, s3 = s or {}, s3 or {}
    ck.eq("stats: the state of the supplied totals", (s.get("between_seed_spread"), s.get("spread_basis")),
          (want["state"], "supplied totals"))
    ck.eq("validation3: the same state, exactly", s3.get("state"), want["state"])
    ck.eq("the same reason", (s.get("reason"), s3.get("reason")), (want["reason"], want["reason"]))
    ck.eq("stats: the certified SD", s.get("sd"), want["sd"])
    ck.eq("validation3: the certified SD", s3.get("sd"), want["sd"])
    ck.eq("None in both or in neither", t is None, t3 is None)
    if t is None or t3 is None:
        ck.true("no interval only where the state or the ends allow none",
                want["state"] != "positive" or name == "bounds_overflow", want["state"])
    else:
        (lo, hi), se = t
        lo3, hi3 = t3
        ck.true("the ends agree to within max(1e-12 |reference|, 1e-12)",
                all(abs(x - y) <= max(1e-12 * abs(x), 1e-12) for x, y in ((lo, lo3), (hi, hi3))), (t, t3))
    ck.done(9)


@pytest.mark.parametrize("k", range(4))
def test_a_midpoint_between_two_tiny_values_goes_to_the_even_one(k):
    """Through both calculations and the standard library: an exact SD of (k + 1/2) smallest values."""
    ck = Checks(f"tie {k}")
    d = {0: [0.0, 0.0], 1: [k * T, (k + 1) * T], 2: [2 * k * T, (2 * k + 2) * T]}
    for w in ref.WEIGHTINGS:
        u, _ = ref.exact_scores(d, w)
        ck.eq(f"{w}: the exact SD is the midpoint", ref.variance(u), (Fraction(2 * k + 1, 2) * Fraction(T)) ** 2)
        ck.eq(f"{w}: the reference", ref.rounded_sqrt(ref.variance(u))[0], TIE_SD[k])
        ck.eq(f"{w}: the standard library on exact scores", statistics.stdev(u), TIE_SD[k])
    got = both(f"tie_{k}", "seed_weighted", "seed_weighted")
    if not ck.true("stats.spread and validation3.t_spread exist", got is not None):
        ck.done(ck.n)
    (s, _), (s3, _), _, _ = got
    ck.eq("stats", (s or {}).get("sd"), TIE_SD[k])
    ck.eq("validation3", (s3 or {}).get("sd"), TIE_SD[k])
    ck.eq("the state", ((s or {}).get("between_seed_spread"), (s3 or {}).get("state")),
          ("positive-unrepresentable",) * 2 if k == 0 else ("positive",) * 2)
    ck.done(10)


def boundary_values():
    """(what, exact variance, the correctly rounded square root or None beyond the range)."""
    eps = Fraction(1, 2 ** 300)
    m = ref.OVERFLOW_MIDPOINT
    half = (Fraction(PREV) + ref.MAX) / 2
    a = 2.0 ** -200
    b = math.nextafter(a, 1.0)
    out = []
    for k in range(4):
        mid = Fraction(2 * k + 1, 2) * Fraction(T)
        below, above = k * T, (k + 1) * T
        even = below if ref.low_bit(below) == 0 else above
        out += [(f"tie {k}: the midpoint itself", mid ** 2, even),
                (f"tie {k}: just below it", mid ** 2 * (1 - eps), below),
                (f"tie {k}: just above it", mid ** 2 * (1 + eps), above)]
    out += [("the largest finite value", ref.MAX ** 2, MAXF),
            ("the value before it", Fraction(PREV) ** 2, PREV),
            ("the midpoint between those two: the even one", half ** 2, PREV),
            ("just above that midpoint", half ** 2 * (1 + eps), MAXF),
            ("just below the overflow midpoint", m ** 2 * (1 - eps), MAXF),
            ("the overflow midpoint itself: out of range", m ** 2, None),
            ("just above the overflow midpoint", m ** 2 * (1 + eps), None),
            ("far above the range", Fraction(10) ** 700, None),
            ("a midpoint between two normal values: the even one", ((Fraction(a) + Fraction(b)) / 2) ** 2, a),
            ("zero", Fraction(0), 0.0), ("an exact square", Fraction(9, 4), 1.5), ("two", Fraction(2), math.sqrt(2))]
    return out


def test_the_reference_square_root_at_every_boundary():
    """A control of the reference: the stored low bit decides each tie, and the range ends at the midpoint
    above the largest finite value."""
    ck = Checks("reference")
    values = boundary_values()
    for what, v, want in values:
        ck.eq(what, ref.rounded_sqrt(v)[0], want)
        if want is not None:
            ck.eq(f"{what}: certified", ref.certify_sqrt(v, want)[0], True)
    ck.eq("the low bits of the first four tiny values", [ref.low_bit(k * T) for k in range(5)], [0, 1, 0, 1, 0])
    ck.eq("a decimal square root can land on the wrong neighbour of a midpoint",
          ref.certify_sqrt(values[-4][1], math.nextafter(2.0 ** -200, 1.0))[0], False)
    ck.done(len(values) + sum(1 for *_x, want in values if want is not None) + 2)


def test_validation3_certifies_its_own_square_root_at_every_boundary():
    ck = Checks("validation3.certified_sqrt")
    values = boundary_values()
    if not ck.true("validation3.certified_sqrt exists", hasattr(v3, "certified_sqrt")):
        ck.done(ck.n)
    for what, v, want in values:
        got, escaped = attempt(lambda: v3.certified_sqrt(v))
        ck.eq(what, got if escaped is None else escaped, want)
    ck.done(len(values) + 1)


def test_validation3_keeps_its_own_arithmetic():
    """Its spread and its square root use neither the standard library's variance nor the production functions
    under test; only the Student quantile is shared, as before."""
    ck = Checks("independence")
    if not ck.true("validation3.t_spread and certified_sqrt exist",
                   hasattr(v3, "t_spread") and hasattr(v3, "certified_sqrt")):
        ck.done(ck.n)
    src = "".join(inspect.getsource(f) for f in (v3.t_spread, v3.t_interval, v3.certified_sqrt))
    for banned in ("statistics.", "stdev", "stats.spread", "stats.t_interval", "stats.sizing", "stats.estimate",
                   "math.sqrt(", "** 0.5"):
        ck.eq(f"no use of {banned}", banned in src.replace("math.sqrt(k)", ""), False)
    ck.true("the pairwise form of the variance", "for j in range(i + 1" in src)
    ck.done(10)


def test_validation3_counts_per_row():
    """A row of ADEMP 3 counts the same kinds for its t interval, from what each repetition recorded."""
    ck = Checks("validation3 rows")
    if not ck.true("validation3.t_spread exists", hasattr(v3, "t_spread")):
        ck.done(ck.n)
    part = []
    for name in ("zero", "se_rounds_to_zero", "sd_overflows", "ordinary", "one_seed"):
        c = CLUSTERS[name]
        part.append({"est": v3.estimate(c, "branch_weighted"),
                     "ci": {"percentile": (0.0, 1.0), "t": v3.t_interval(c, "branch_weighted", 0.05)},
                     "t_spread": v3.t_spread(c, "branch_weighted")})
    rows = v3._rows("s", {"dgm": "S"}, "branch_weighted", 0.5, part, len(part), 0.9, 0.1)
    r = next(x for x in rows if x["method"] == "t")
    ck.eq("t_zero_se_exact", r.get("t_zero_se_exact"), 1)
    ck.eq("t_zero_se_rounded", r.get("t_zero_se_rounded"), 1)
    ck.eq("failures", r["failures"], 3)
    ck.eq("t_failure_reasons", r.get("t_failure_reasons"), {ref.SE_ZERO: 1, ref.SD_OVERFLOW: 1, ref.FEW: 1})
    ck.eq("zero width from the actual ends", r["zero_width"], 1)
    ck.true("the percentile row has no such counts",
            "t_zero_se_exact" not in next(x for x in rows if x["method"] == "percentile"))
    ck.done(7)


# ---------------------------------------------------------------- a summary with a failure for its bounds

@pytest.mark.parametrize("estimand", ref.WEIGHTINGS)
def test_a_summary_counts_an_interval_whose_ends_overflow(estimand):
    """A control, true before and after. Two seeds at +1e308 and -1e308: the estimate is 0, the SD and SE are
    finite, and estimate -+ t x SE is beyond binary64 - no interval, with that reason. Beside one ordinary
    repetition the summary is finite: one failure with its reason, and the denominators say so (coverage among
    the intervals that exist 1.0, among all repetitions 0.5).

    A repetition whose *estimate* is very large is another matter and is not in this summary: the summary
    squares the estimates' deviations (bias, empirical SE, RMSE), which overflows on its own, whatever the
    interval did. That arithmetic is the summary's, it predates the spread rule, and no benchmark generator
    produces such estimates; such a repetition is not dropped anywhere - it is simply not summarised here."""
    ck = Checks(f"balanced extremes {estimand}")
    spec = {"estimand": estimand, "methods": ("t",), "negative": False, "seeds": 2}
    extreme, e1 = attempt(lambda: validation._intervals([(1e308, 1), (-1e308, 1)], spec, 0.05, 50, 0))
    ordinary, e2 = attempt(lambda: validation._intervals(CLUSTERS["ordinary"], spec, 0.05, 50, 1))
    ck.eq("no error escapes either repetition", (e1, e2), (None, None))
    ck.eq("the extreme repetition: estimate, interval, reason",
          (extreme["est"], extreme["ci"]["t"], extreme["t"]["reason"], extreme["t"]["zero_se"]),
          (0.0, None, "bounds beyond binary64", None))
    ck.true("its SE is finite and positive", 0 < extreme["se"]["t"] < float("inf"), extreme["se"]["t"])
    rows, e3 = attempt(lambda: validation._method_rows("balanced", {**spec, "truth": ordinary["est"]},
                                                       [extreme, ordinary], 2, 0.9))
    ck.eq("the summary is computed", e3, None)
    r = (rows or [{}])[0]
    ck.eq("failures, their reasons", (r.get("failures"), r.get("failure_reasons")), (1, {"bounds beyond binary64": 1}))
    ck.eq("coverage among the intervals that exist, among all repetitions, repetitions",
          (r.get("coverage"), r.get("coverage_unconditional"), r.get("reps")), (1.0, 0.5, 2))
    ck.eq("no zero SE of either kind", (r.get("t_zero_se_exact"), r.get("t_zero_se_rounded"), r.get("degenerate")),
          (0.0, 0.0, 0.0))
    ck.true("bias and empirical SE are finite", all(math.isfinite(r.get(k, float("nan")))
                                                    for k in ("bias", "empirical_se", "rmse")))
    ck.done(8)


# ---------------------------------------------------------------- the benchmark's copy of the preference rule

def _worlds(discordant):
    """Binary worlds for the missing-data benchmark: per seed `size` subjects (x, y0, y1), of whom `k` have
    y0 = 0, y1 = 1 and the rest y0 = y1 = 0. Integer totals, as the benchmark's generator gives."""
    return [[(0, 0, 1 if i < k else 0) for i in range(size)] for k, size in discordant]


def _complete(data, boot=200):
    mask = {"lost": [(False, False)] * len(data), "missing": [[(False, False)] * len(w) for w in data]}
    return validation.a_analyse(data, mask, 0.05, boot, 0)


EQUAL_MEANS = _worlds([(7, 10) if s % 2 == 0 else (14, 20) for s in range(30)])      # 7/10 in every seed
VARYING = _worlds([(5 + s % 4, 10) for s in range(30)])


def test_the_benchmarks_preference_keeps_its_results_on_real_data():
    """Controls, true before and after. Varying seeds: an interval with a width that excludes 0 - a preference
    under both estimands. Equal means from unequal counts: integer totals with one common ratio give the same
    value in every resample, so the interval has no width and there is no preference, as before."""
    ck = Checks("real data")
    vary, same = _complete(VARYING), _complete(EQUAL_MEANS)
    for e in ref.WEIGHTINGS:
        ck.eq(f"varying {e}: a preference", (vary[e]["favours"], vary[e]["zero_width"]), (True, False))
        ck.true(f"varying {e}: the interval excludes 0", vary[e]["ci"][0] > 0, vary[e]["ci"])
        ck.eq(f"equal means {e}: no width, no preference",
              (same[e]["ci"][0] == same[e]["ci"][1], same[e]["zero_width"], same[e]["favours"]), (True, True, False))
    ck.done(6)


def test_the_benchmarks_preference_needs_a_positive_spread(monkeypatch):
    """INJECTED, NOT A RESULT OF THE GENERATOR: the resampling is replaced by a made-up distribution with a width
    that excludes 0, to exercise the guard. On a contrast that is exactly the same in every seed there is no
    preference, whatever the interval; the interval itself, its width and its exclusion of 0 are recorded as
    computed. On varying seeds the same injected interval still gives a preference."""
    injected = sorted([0.69] * 100 + [0.71] * 100)
    # the benchmark reads its interval from stats.percentile_interval since S12 B2a (before: from
    # stats.bootstrap_distribution): the made-up distribution is injected there, as a constructed result
    made_up = lambda *a, **k: stats.PercentileResult(
        interval=[0.69, 0.71], linear_endpoints=[0.69, 0.71], distribution_sorted=list(injected), degenerate=False,
        zero_width=False, reason=None, seeds=30, requested=len(injected), failed=0, settings={"constructed": True})
    monkeypatch.setattr(stats, "percentile_interval", made_up)
    ck = Checks("injected interval")
    same, vary = _complete(EQUAL_MEANS), _complete(VARYING)
    for e in ref.WEIGHTINGS:
        ck.eq(f"constant contrast {e}: the interval as computed", (same[e]["ci"], same[e]["zero_width"]),
              ([0.69, 0.71], False))
        ck.eq(f"constant contrast {e}: no preference", same[e]["favours"], False)
        ck.eq(f"varying seeds {e}: a preference", (vary[e]["ci"], vary[e]["favours"]), ([0.69, 0.71], True))
        ck.true(f"the estimate is untouched {e}", abs(same[e]["est"] - 0.7) < 1e-12, same[e]["est"])
    ck.done(8)
