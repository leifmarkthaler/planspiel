"""The spread between seeds, decided exactly (stats.py).

When every seed gives exactly the same paired contrast there is no information about the variance between
seeds: no seed count, no preference, and a t interval whose two ends are the estimate. Any exact difference
between seeds, however small, is real variation and is used as computed. The decision is made in exact rational
arithmetic on the matched differences, before any rounded total exists, so it does not depend on the Python
version or on how a sum happens to round.

Four states: zero, positive, undetermined (fewer than two contributing seeds, or a difference that is not
finite) and positive-unrepresentable (a positive spread whose SD or SE binary64 cannot hold). An interval that is
withheld is not an interval of zero width, and neither is ever read as certainty.

Expected values come from tests/spread_reference.py - exact fractions and a square root certified by exact
midpoints - not from stats.py. The estimate itself is not under test here: every interval is checked around
the estimate the comparison returns.
"""
import inspect
import json
import math

import pytest

import on_request
import spread_reference as ref
from planspiel import stats
from spread_reference import Checks, attempt

CASES = ref.cases()
W = ref.WEIGHTINGS
ZERO = [n for n, c in CASES.items() if c["state"] == "zero"]
POSITIVE = [n for n, c in CASES.items() if c["state"] == "positive" and "interval_reason" not in c
            and n != "range.pm_1e308"]
WITHHELD = [n for n, c in CASES.items() if c["state"] in ("undetermined", "positive-unrepresentable")
            and ref.finite(c)]
NON_FINITE = [n for n, c in CASES.items() if not ref.finite(c)]
FINITE = [n for n, c in CASES.items() if ref.finite(c)]
TOTALS = [n for n, c in CASES.items() if "totals" in c]


def paired(name, weighting, **kw):
    case = CASES[name]
    a, b = ref.as_two_agents(case)
    if "delta" in case:
        kw.setdefault("minimal_difference", case["delta"])
    return attempt(lambda: on_request.paired(ref.rows(a, b), ref.engine(), "A", "B", "y", estimand=weighting, **kw))


def accepts_differences(fn):
    return "differences" in inspect.signature(fn).parameters


def spread_from_differences(d, weighting):
    """stats.spread on the matched differences, or the reason it could not be asked."""
    if not hasattr(stats, "spread"):
        return None, "stats.spread does not exist"
    return attempt(lambda: stats.spread([], weighting, differences=d))


def t_quantile(seeds, alpha=0.05):
    return stats.t_quantile(1 - alpha / 2, seeds - 1)


# ---------------------------------------------------------------- the state of every finite case

@pytest.mark.parametrize("weighting", W)
@pytest.mark.parametrize("name", FINITE)
def test_state_basis_and_reason(name, weighting):
    case, ck = CASES[name], Checks(f"{name} {weighting}")
    r, escaped = paired(name, weighting)
    ck.eq("no error escapes the comparison", escaped, None)
    r = r or {}
    ck.eq("between_seed_spread", r.get("between_seed_spread"), case["state"])
    ck.eq("spread_basis", r.get("spread_basis"), "matched differences")
    ck.eq("spread_reason", r.get("spread_reason", "absent"), case.get("reason"))
    ck.done(4)


def test_one_state_serves_both_weightings():
    """A control of the reference: zero spread under one weighting is zero spread under the other."""
    ck = Checks("reference")
    for name in FINITE:
        d = ref.differences_of(CASES[name])
        states = {ref.spread(d, w)["state"] == "zero" for w in W}
        ck.eq(f"{name}: one answer to 'is the spread zero'", len(states), 1)
        ck.eq(f"{name}: the reference gives the stated state", ref.spread(d, W[0])["state"], CASES[name]["state"])
    ck.done(2 * len(FINITE))


# ---------------------------------------------------------------- zero spread

@pytest.mark.parametrize("weighting", W)
@pytest.mark.parametrize("name", ZERO)
def test_zero_spread_gives_no_count_no_preference_and_coincident_bounds(name, weighting):
    case, ck = CASES[name], Checks(f"{name} {weighting}")
    theta = ref.exact_scores(ref.differences_of(case), weighting)[1]
    r, escaped = paired(name, weighting)
    ck.eq("no error escapes the comparison", escaped, None)
    r = r or {}
    planned = 8
    ck.eq("favours", r.get("favours", "absent"), None)
    est = r.get("difference")
    ck.true("the estimate is finite and is the exact contrast to within rounding",
            isinstance(est, float) and math.isfinite(est) and abs(est - float(theta)) <= 1e-12, est)
    ci = r.get("interval_computed")
    ck.true("the two ends of the t interval are the estimate", bool(ci) and ci[0] == ci[1] == est, ci)
    ck.eq("zero_width: of the reported interval, where there is one", r.get("zero_width"), bool(r.get("ci")))
    ck.eq("between_seed_spread", r.get("between_seed_spread"), "zero")
    ck.eq("interval_reason", r.get("interval_reason", "absent"), None)
    ck.eq("direction", r.get("direction", "absent"), None if theta == 0 else ("A" if theta > 0 else "B"))
    if "delta" in case:
        planned += 3
        s = r.get("sizing") or {}
        ck.eq("sizing: sd, seeds_needed, enough", (s.get("sd"), s.get("seeds_needed"), s.get("enough")),
              (0.0, None, False))
        ck.eq("sizing: between_seed_spread", s.get("between_seed_spread"), "zero")
        ck.true("sizing: the note says indeterminate and never 'not enough seeds'",
                str(s.get("note", "")).startswith("indeterminate"), s.get("note"))
    ck.done(planned)


@pytest.mark.parametrize("weighting", W)
@pytest.mark.parametrize("name", [n for n in ZERO if "delta" in CASES[n]])
def test_requesting_sizing_changes_no_other_field(name, weighting):
    """An invariant, true before and after: asking for a seed count never changes the comparison."""
    with_s, e1 = paired(name, weighting)
    without, e2 = paired(name, weighting, minimal_difference=None)
    assert e1 is None and e2 is None
    assert "sizing" in with_s and "sizing" not in without
    with_s.pop("sizing")
    assert with_s == without


# ---------------------------------------------------------------- positive spread

@pytest.mark.parametrize("weighting", W)
@pytest.mark.parametrize("name", POSITIVE)
def test_positive_spread_is_used_as_computed(name, weighting):
    case, ck = CASES[name], Checks(f"{name} {weighting}")
    d = ref.differences_of(case)
    want = ref.spread(d, weighting)
    planned = 9
    r, escaped = paired(name, weighting)
    ck.eq("no error escapes the comparison", escaped, None)
    r = r or {}
    ck.eq("between_seed_spread", r.get("between_seed_spread"), "positive")
    sp, why = spread_from_differences(d, weighting)
    ck.eq("stats.spread on the matched differences answers", why, None)
    sp = sp or {}
    sd, se = sp.get("sd"), sp.get("se")
    ck.eq("SD: the certified correctly rounded value, no step away", sd.hex() if isinstance(sd, float) else sd,
          want["sd"].hex())
    ck.eq("SE: SD / sqrt(seeds) in binary64", se.hex() if isinstance(se, float) else se, want["se"].hex())
    normal = want["se"] >= 2.0 ** -1022 and want["se_certified"] >= 2.0 ** -1022
    ck.true("SE: within two steps of the certified exact SE while normal",
            not normal or ref.steps_between(want["se"], want["se_certified"]) <= 2,
            (want["se"].hex(), want["se_certified"].hex()))
    est, ci = r.get("difference"), r.get("interval_computed")
    ck.true("the estimate is finite", isinstance(est, float) and math.isfinite(est), est)
    h = t_quantile(want["seeds"]) * want["se"]
    ck.eq("the t interval is estimate -+ t x SE from those values", ci,
          [est - h, est + h] if isinstance(est, float) else None)
    shown = r.get("ci")
    ck.eq("zero_width is decided by the two reported ends alone", r.get("zero_width"),
          bool(shown) and shown[0] == shown[1])
    if "zero_width" in case:
        planned += 1
        ck.eq("the computed ends coincide or differ, as constructed", bool(ci) and ci[0] == ci[1], case["zero_width"])
    if case.get("zero_width"):
        planned += 1
        ck.eq("coincident ends give no preference", r.get("favours", "absent"), None)
    if "delta" in case:
        planned += 3
        s = r.get("sizing") or {}
        need, enough, why_not = ref.planning(want["sd"], want["seeds"], case["delta"], 0.05, 0.8)
        ck.eq("sizing: sd", s.get("sd").hex() if isinstance(s.get("sd"), float) else s.get("sd"), want["sd"].hex())
        ck.eq("sizing: seeds_needed, enough", (s.get("seeds_needed"), s.get("enough")), (need, enough))
        ck.true("sizing: an unavailable count names its reason",
                why_not is None or why_not in str(s.get("note", "")), s.get("note"))
    ck.done(planned)


def test_the_reference_standard_deviations_are_the_stated_ones():
    """A control of the reference against values worked out independently and stated with the cases."""
    ck, n = Checks("reference"), 0
    for name, case in CASES.items():
        for w, value in (case.get("sd") or {}).items():
            n += 1
            got = ref.spread(ref.differences_of(case), w)["sd"]
            digits = len(repr(value).split("e")[0].replace(".", ""))        # as many digits as were stated
            ck.eq(f"{name} {w}: SD to {digits} digits", float(f"{got:.{digits - 1}e}"), value)
    tie = CASES["range.midpoint_tie"]
    for w in W:
        n += 2
        got = ref.spread(ref.differences_of(tie), w)["sd"]
        ck.eq(f"midpoint tie {w}: the even neighbour", got, tie["sd_exact"])
        ck.eq(f"midpoint tie {w}: the other neighbour is refused",
              ref.certify_sqrt(ref.variance(ref.exact_scores(ref.differences_of(tie), w)[0]),
                               tie["wrong_neighbour"])[0], False)
    ck.done(n)


# ---------------------------------------------------------------- withheld: not zero width, not constant

@pytest.mark.parametrize("weighting", W)
@pytest.mark.parametrize("name", WITHHELD)
def test_a_withheld_interval_has_a_reason_and_is_not_zero_width(name, weighting):
    case, ck = CASES[name], Checks(f"{name} {weighting}")
    r, escaped = paired(name, weighting, minimal_difference=0.1)
    ck.eq("no error escapes the comparison", escaped, None)
    r = r or {}
    est = r.get("difference")
    ck.true("the estimate is kept and finite", isinstance(est, float) and math.isfinite(est), est)
    ck.eq("interval_computed", r.get("interval_computed", "absent"), None)
    ck.eq("ci", r.get("ci", "absent"), None)
    ck.eq("favours", r.get("favours", "absent"), None)
    ck.eq("zero_width: withheld is not zero width", r.get("zero_width"), False)
    ck.eq("between_seed_spread", r.get("between_seed_spread"), case["state"])
    ck.eq("spread_reason", r.get("spread_reason"), case["reason"])
    ck.eq("interval_reason", r.get("interval_reason"), case["reason"])
    s = r.get("sizing") or {}
    ck.eq("sizing: seeds_needed, enough", (s.get("seeds_needed", "absent"), s.get("enough")), (None, False))
    ck.true("a positive spread is never called constant",
            case["state"] != "positive-unrepresentable" or "no variation" not in json.dumps(r, default=str))
    ck.done(11)


def test_bounds_beyond_binary64_leave_the_estimate_and_the_planning():
    """A finite estimate and a finite SE whose interval ends overflow: no interval, with that reason; the
    estimate, its direction and the seed count stand on their own."""
    for w in W:
        case, ck = CASES["range.bounds_overflow"], Checks(f"range.bounds_overflow {w}")
        want = ref.spread(ref.differences_of(case), w)
        r, escaped = paired("range.bounds_overflow", w, minimal_difference=1e308)
        ck.eq("no error escapes the comparison", escaped, None)
        r = r or {}
        est = r.get("difference")
        ck.true("the estimate is kept and finite", isinstance(est, float) and math.isfinite(est), est)
        ck.eq("between_seed_spread", r.get("between_seed_spread"), "positive")
        ck.eq("interval_computed", r.get("interval_computed", "absent"), None)
        ck.eq("interval_reason", r.get("interval_reason"), "bounds beyond binary64")
        ck.eq("favours", r.get("favours", "absent"), None)
        ck.eq("zero_width", r.get("zero_width"), False)
        ck.eq("direction is kept", r.get("direction"), "A")
        s = r.get("sizing") or {}
        need, enough, _ = ref.planning(want["sd"], 2, 1e308, 0.05, 0.8)
        ck.eq("sizing: seeds_needed, enough", (s.get("seeds_needed"), s.get("enough")), (need, enough))
        ck.done(9)


@pytest.mark.parametrize("weighting", W)
def test_a_planning_count_out_of_range_leaves_a_valid_interval(weighting):
    ck = Checks(f"range.pm_1e200 {weighting}")
    want = ref.spread(ref.differences_of(CASES["range.pm_1e200"]), weighting)
    r, escaped = paired("range.pm_1e200", weighting)
    ck.eq("no error escapes the comparison", escaped, None)
    r = r or {}
    est, ci = r.get("difference"), r.get("interval_computed")
    ck.true("the estimate is finite", isinstance(est, float) and math.isfinite(est), est)
    h = t_quantile(30) * want["se"]
    ck.eq("the t interval is there, around the estimate", ci, [est - h, est + h] if isinstance(est, float) else 0)
    s = r.get("sizing") or {}
    ck.eq("sizing: seeds_needed, enough", (s.get("seeds_needed", "absent"), s.get("enough")), (None, False))
    ck.true("sizing: the reason is named", "planning count beyond binary64" in str(s.get("note", "")), s.get("note"))
    ck.done(5)


@pytest.mark.parametrize("weighting", W)
def test_nine_seeds_at_the_top_of_the_range_whatever_the_estimate(weighting):
    """Alternating +-1e308 against a minimal difference of 1e308: dividing before multiplying gives 9 seeds.
    The count comes from the exact scores alone. Added in the order of the seeds' text, the sum of these
    values leaves binary64 on the way: the estimate is unavailable with that reason, and with it the interval,
    the direction and the preference - the count stands."""
    ck = Checks(f"range.pm_1e308 {weighting}")
    want = ref.spread(ref.differences_of(CASES["range.pm_1e308"]), weighting)
    r, escaped = paired("range.pm_1e308", weighting)
    ck.eq("no error escapes the comparison", escaped, None)
    r = r or {}
    planned = 4
    ck.eq("between_seed_spread", r.get("between_seed_spread"), "positive")
    s = r.get("sizing") or {}
    ck.eq("sizing: sd", s.get("sd").hex() if isinstance(s.get("sd"), float) else s.get("sd"), want["sd"].hex())
    ck.eq("sizing: seeds_needed, enough", (s.get("seeds_needed"), s.get("enough")), (9, True))
    planned += 4
    ck.eq("the estimate is unavailable, with the reason", (r.get("difference", "absent"), r.get("difference_reason")),
          (None, "an intermediate sum exceeds binary64"))
    ck.eq("no interval, with the reason", (r.get("interval_computed", "absent"), r.get("interval_reason")),
          (None, "estimate unavailable"))
    ck.eq("no direction without an estimate", r.get("direction", "absent"), None)
    ck.eq("no preference without an estimate", r.get("favours", "absent"), None)
    ck.done(planned)


# ---------------------------------------------------------------- differences that are not finite

@pytest.mark.parametrize("weighting", W)
@pytest.mark.parametrize("name", NON_FINITE)
def test_a_non_finite_difference_is_decided_before_any_reduction(name, weighting):
    """Through the functions that take aggregates: with the differences given, the totals play no part."""
    d, ck = ref.differences_of(CASES[name]), Checks(f"{name} {weighting}")
    if not ck.true("stats.sizing and stats.t_interval accept differences=",
                   accepts_differences(stats.sizing) and accepts_differences(stats.t_interval)):
        ck.done(ck.n)
    s, e1 = attempt(lambda: stats.sizing([], weighting, 0.1, 0.05, 0.8, differences=d))
    t, e2 = attempt(lambda: stats.t_interval([], weighting, 0.05, differences=d))
    ck.eq("no error escapes", (e1, e2), (None, None))
    s = s or {}
    ck.eq("sizing: between_seed_spread", s.get("between_seed_spread"), "undetermined")
    ck.eq("sizing: spread_reason", s.get("spread_reason"), ref.NON_FINITE)
    ck.eq("sizing: seeds_needed, enough", (s.get("seeds_needed", "absent"), s.get("enough")), (None, False))
    ck.eq("no t interval", t, None)
    ck.done(6)


def overflowing(mixed):
    """30 seeds of two subjects with finite outcomes. In seed 0 one subject has 1e308 under A and -1e308 under B:
    the difference is +infinity. With `mixed`, seed 1 has the reverse pair: -infinity."""
    a = {s: [1.2, 1.2] for s in ref.S30}
    b = {s: [1.0, 1.0] for s in ref.S30}
    a[0], b[0] = [1e308, 1.2], [-1e308, 1.0]
    if mixed:
        a[1], b[1] = [-1e308, 1.2], [1e308, 1.0]
    return a, b


@pytest.mark.parametrize("weighting", W)
@pytest.mark.parametrize("mixed", [False, True], ids=["plus_infinity", "both_signs"])
def test_finite_outcomes_whose_difference_overflows(mixed, weighting):
    """Every outcome is finite and accepted; the subtraction is what overflows. The comparison is undetermined:
    no estimate, no interval, no sensitivity range, no seed count, no direction and no preference - and no error."""
    a, b = overflowing(mixed)
    ck = Checks(f"{'both_signs' if mixed else 'plus_infinity'} {weighting}")
    r, escaped = attempt(lambda: on_request.paired(ref.rows(a, b), ref.engine(), "A", "B", "y", estimand=weighting,
                                              minimal_difference=0.1))
    ck.eq("no error escapes the comparison", escaped, None)
    r = r or {}
    ck.eq("between_seed_spread", r.get("between_seed_spread"), "undetermined")
    ck.eq("spread_reason", r.get("spread_reason"), ref.NON_FINITE)
    ck.eq("interval_computed", r.get("interval_computed", "absent"), None)
    ck.eq("interval_reason", r.get("interval_reason"), ref.NON_FINITE)
    ck.eq("ci", r.get("ci", "absent"), None)
    ck.eq("no sensitivity range", r.get("sensitivity_ci"), None)
    ck.eq("degenerate, zero_width", (r.get("degenerate"), r.get("zero_width")), (False, False))
    est = r.get("difference")
    ck.eq("the estimate is unavailable, with the reason", (est, r.get("difference_reason")), (None, ref.NON_FINITE))
    ck.eq("no direction", r.get("direction", "absent"), None)
    ck.eq("no preference", r.get("favours", "absent"), None)
    s = r.get("sizing") or {}
    ck.eq("sizing: seeds_needed, enough", (s.get("seeds_needed", "absent"), s.get("enough")), (None, False))
    ck.true("sizing: the reason is named", ref.NON_FINITE in str(s.get("note", "")), s.get("note"))
    ck.eq("seeds", r.get("seeds"), 30)
    ck.done(14)


def test_a_non_finite_outcome_is_still_refused():
    """A control, true before and after: an outcome value itself may not be infinite or NaN."""
    for bad in (float("inf"), float("nan")):
        a = {0: [bad, 1.0], 1: [1.0, 1.0]}
        b = {0: [0.0, 0.0], 1: [0.0, 0.0]}
        with pytest.raises(ValueError, match="non-finite outcome"):
            on_request.paired(ref.rows(a, b), ref.engine(), "A", "B", "y")


# ---------------------------------------------------------------- aggregates: what totals can and cannot show

@pytest.mark.parametrize("weighting", W)
@pytest.mark.parametrize("name", TOTALS)
def test_totals_alone_and_the_differences_behind_them(name, weighting):
    """(total, count) pairs show the spread of the totals, which can hide real spread or invent it. Given the
    differences as well, the functions use those and ignore the totals."""
    case, ck = CASES[name], Checks(f"{name} {weighting}")
    d = ref.differences_of(case)
    clusters = [(math.fsum(v), len(v)) for v in d.values()]
    from_totals, from_d = ref.spread_of_totals(clusters, weighting), ref.spread(d, weighting)
    if not ck.true("stats.sizing and stats.t_interval accept differences=",
                   accepts_differences(stats.sizing) and accepts_differences(stats.t_interval)):
        ck.done(ck.n)
    s = stats.sizing(clusters, weighting, 0.1, 0.05, 0.8)
    ck.eq("totals: spread_basis", s.get("spread_basis"), "supplied totals")
    ck.eq("totals: between_seed_spread", s.get("between_seed_spread"), case["totals"])
    ck.eq("totals: sd", s.get("sd"), from_totals["sd"])
    s2 = stats.sizing(clusters, weighting, 0.1, 0.05, 0.8, differences=d)
    ck.eq("differences: spread_basis", s2.get("spread_basis"), "matched differences")
    ck.eq("differences: between_seed_spread", s2.get("between_seed_spread"), case["state"])
    ck.eq("differences: sd", s2.get("sd"), from_d["sd"])
    t, t2 = stats.t_interval(clusters, weighting, 0.05), stats.t_interval(clusters, weighting, 0.05, differences=d)
    ck.eq("totals: SE", t[1], from_totals["se"])
    ck.eq("differences: SE", t2[1], from_d["se"])
    tq = t_quantile(len(clusters))
    for label, got, want, centre in (("totals", t, from_totals, stats.estimate(clusters, weighting)),
                                     ("differences", t2, from_d, stats.estimate(stats.clusters_of(d), weighting))):
        # zero spread: both ends are the estimate; positive spread: estimate -+ t x SE, which may or may not
        # be two different binary64 values
        ck.eq(f"{label}: the ends around the estimate", got[0], [centre - tq * want["se"], centre + tq * want["se"]])
    ck.done(11)


@pytest.mark.parametrize("weighting", W)
@pytest.mark.parametrize("name", ["range.pm_1e200", "range.pm_1e308"])
def test_the_planning_count_divides_before_it_multiplies(name, weighting):
    case, ck = CASES[name], Checks(f"{name} {weighting}")
    d = ref.differences_of(case)
    want = ref.spread(d, weighting)
    if not ck.true("stats.sizing accepts differences=", accepts_differences(stats.sizing)):
        ck.done(ck.n)
    s, escaped = attempt(lambda: stats.sizing([], weighting, case["delta"], 0.05, 0.8, differences=d))
    ck.eq("no error escapes", escaped, None)
    s = s or {}
    ck.eq("between_seed_spread", s.get("between_seed_spread"), "positive")
    ck.eq("sd", s.get("sd").hex() if isinstance(s.get("sd"), float) else s.get("sd"), want["sd"].hex())
    ck.eq("seeds_needed, enough", (s.get("seeds_needed", "absent"), s.get("enough")),
          (case["need"], case["need"] is not None))
    ck.eq("seeds_run", s.get("seeds_run"), 30)
    ck.done(6)


def test_seeds_needed_keeps_its_values_and_never_raises():
    ck = Checks("seeds_needed")
    ck.eq("1.0 / 0.5", stats.seeds_needed(1.0, 0.5), 32)                       # as before
    ck.eq("no SD, no delta, SD 0", (stats.seeds_needed(None, 0.5), stats.seeds_needed(1.0, None),
                                    stats.seeds_needed(0.0, 0.5)), (None, None, None))
    for sd, delta, want in ((1.0171e308, 1e308, 9), (1.0171e200, 1.0, None), (1e-300, 1e300, 2)):
        got, escaped = attempt(lambda: stats.seeds_needed(sd, delta))
        ck.eq(f"SD {sd}, delta {delta}: no error", escaped, None)
        ck.eq(f"SD {sd}, delta {delta}", got, want)
    ck.done(8)


# ---------------------------------------------------------------- a binary outcome, a family, eligibility

@pytest.mark.parametrize("weighting", W)
@pytest.mark.parametrize("seeds", [30, 100])
def test_a_binary_outcome_keeps_its_method_and_its_tested_state(seeds, weighting):
    """4 subjects per seed, A = 1, 1, 0, 0 and B = 0, 1, 0, 0: every seed's contrast is 1/4. The interval is the
    percentile interval as computed, the tested-conditions state is the one the table gives, and the zero
    spread is reported beside them and withholds the preference."""
    a = {s: [1.0, 1.0, 0.0, 0.0] for s in range(seeds)}
    b = {s: [0.0, 1.0, 0.0, 0.0] for s in range(seeds)}
    ck = Checks(f"binary {seeds} {weighting}")
    r = on_request.paired(ref.rows(a, b), ref.engine("flag"), "A", "B", "y", estimand=weighting, **on_request.CONFIRMED)
    table = stats.tested_state("flag", seeds, "equal", weighting, False, "agents", False)
    ck.eq("between_seed_spread", r.get("between_seed_spread"), "zero")
    ck.eq("spread_basis", r.get("spread_basis"), "matched differences")
    ck.eq("the tested-conditions state is the table's", r["tested"]["state"], table["state"])
    ck.eq("the method stays the percentile bootstrap", r["inference"]["method"], "percentile bootstrap over seeds")
    ck.eq("the percentile interval, as computed", r["interval_computed"], [0.25, 0.25])
    ck.eq("degenerate, zero_width", (r["degenerate"], r["zero_width"]), (True, table["state"] == "within"))
    ck.eq("ci is reported only within the tested conditions", r["ci"] is not None, table["state"] == "within")
    ck.eq("favours", r["favours"], None)
    ck.eq("difference", r["difference"], 0.25)
    ck.done(9)


def test_a_primary_family_sizes_each_contrast_at_its_own_level():
    """Two contrasts against one reference, Bonferroni at 0.025 each: A is constant in every seed and gets no
    count at that level; C varies and is sized at 0.025 from the certified SD."""
    lay = ref.eights_and_nines
    base = {s: [1.0] * lay(s) for s in ref.S30}
    a = {s: [1.2] * lay(s) for s in ref.S30}
    c = {s: [1.0 + 0.1 * (s % 5)] * lay(s) for s in ref.S30}
    rows = ref.rows(base, a, names=("base", "A")) + ref.rows({}, c, names=("-", "C"))
    for w in W:
        ck = Checks(f"family {w}")
        res = on_request.compare(rows, ref.engine(), {"compare": ["base", "A", "C"], "primary": "y", "estimand": w,
                                                 "minimal_difference": 0.1}, ["base", "A", "C"])
        ck.eq("alpha per contrast", res["multiplicity"]["alpha_per_contrast"], 0.025)
        pa, pc = (next(p for p in res["primary"] if p["agent"] == name) for name in ("A", "C"))
        ck.eq("A: between_seed_spread", pa.get("between_seed_spread"), "zero")
        ck.eq("A: sizing sd, seeds_needed, enough, alpha",
              tuple(pa["sizing"].get(k) for k in ("sd", "seeds_needed", "enough", "alpha")),
              (0.0, None, False, 0.025))
        ck.eq("A: favours", pa["favours"], None)
        want = ref.spread({s: [x - 1.0 for x in v] for s, v in c.items()}, w)
        need, enough, _ = ref.planning(want["sd"], 30, 0.1, 0.025, 0.8)
        ck.eq("C: between_seed_spread", pc.get("between_seed_spread"), "positive")
        ck.eq("C: sizing sd", pc["sizing"]["sd"].hex(), want["sd"].hex())
        ck.eq("C: sizing seeds_needed, enough, alpha",
              tuple(pc["sizing"].get(k) for k in ("seeds_needed", "enough", "alpha")), (need, enough, 0.025))
        ck.done(7)


def matched(value_a=1.2, value_b=1.0, seeds=ref.S30):
    subjects = ("p1", "p2", "p3", "p4")
    return ({s: {p: value_a for p in subjects} for s in seeds}, {s: {p: value_b for p in subjects} for s in seeds})


def test_eligibility_comes_first_and_the_zero_spread_is_still_reported(monkeypatch):
    """A constant contrast never permits more than the tested conditions allow: a population mismatch or a lost
    world still withholds the interval, and an inadequate comparison never gains one."""
    ck = Checks("eligibility")
    e = ref.engine("grade", "lower")
    a, b = matched()
    r = on_request.paired(ref.rows(a, b), e, "A", "B", "y", **on_request.CONFIRMED)
    ck.eq("fully matched: tested state", r["tested"]["state"], "within")
    ck.eq("fully matched: between_seed_spread", r.get("between_seed_spread"), "zero")
    ck.true("fully matched: the reported interval's ends are the estimate",
            bool(r["ci"]) and r["ci"][0] == r["ci"][1] == r["difference"], r["ci"])
    ck.eq("fully matched: favours", r["favours"], None)
    ck.eq("fully matched: direction", r["direction"], "B")
    a2, _ = matched()
    a2[0]["p5"] = 9.0
    r = on_request.paired(ref.rows(a2, b), e, "A", "B", "y")
    ck.eq("population mismatch: tested state, ci", (r["tested"]["state"], r["ci"]), ("outside", None))
    ck.eq("population mismatch: between_seed_spread", r.get("between_seed_spread"), "zero")
    ck.eq("population mismatch: favours", r["favours"], None)
    r = on_request.paired(ref.rows(a, b, ok={("A", 0): False}), e, "A", "B", "y")
    ck.eq("lost world: tested state, ci", (r["tested"]["state"], r["ci"]), ("outside", None))
    ck.eq("lost world: between_seed_spread", r.get("between_seed_spread"), "zero")
    real = stats.tested_state
    monkeypatch.setattr(stats, "tested_state", lambda *x, **k: {**real(*x, **k), "state": "inadequate",
                                                                "reason": "tested and found inadequate"})
    r = on_request.paired(ref.rows(a2, b), e, "A", "B", "y", exploratory_intervals=True)
    ck.eq("inadequate: tested state, ci, exploratory", (r["tested"]["state"], r["ci"], r.get("exploratory")),
          ("inadequate", None, None))
    ck.eq("inadequate: between_seed_spread", r.get("between_seed_spread"), "zero")
    monkeypatch.setattr(stats, "tested_state", real)
    one = matched(seeds=[0])
    r = on_request.paired(ref.rows(*one), e, "A", "B", "y")
    ck.eq("one seed: between_seed_spread, reason", (r.get("between_seed_spread"), r.get("spread_reason")),
          ("undetermined", ref.FEW))
    ck.eq("one seed: ci, favours", (r["ci"], r["favours"]), (None, None))
    ck.done(14)


def test_each_agents_own_interval_does_not_depend_on_the_contrast():
    """Historical control (correction 1, K5): 7 of 10 and 63 of 90 against a fixed and against a shifted
    reference - the contrast is 7/10 in every seed both times, while each agent's own values vary or do not.
    The endpoints [1.3385, 2.0601] and [0.6385, 1.3601] belong to the earlier resampling (Python's generator)
    and are asserted against the earlier helper, which is kept. Since S12 B2a the descriptive table draws
    with PCG64; its intervals and the invariant are tested against an independent index reference in
    test_percentile_consumers.py. The fixed-reference intervals hold for the table with any generator."""
    from planspiel import analysis
    expected = {"equal_means.7_of_10.63_of_90": ([0.7, 0.7], [0.0, 0.0]),
                "equal_means.shifted_reference": ([1.3385, 2.0601], [0.6385, 1.3601])}
    for name, want in expected.items():
        case = CASES[name]
        got = tuple([round(x, 4) for x in stats.cluster_bootstrap(stats.clusters_of(case[agent]), "patient_weighted",
                                                                   0.05, 2000)] for agent in ("a", "b"))
        assert got == want, (name, got)
    case = CASES["equal_means.7_of_10.63_of_90"]
    table = tuple(analysis.seed_interval([(v, s) for s, vals in case[agent].items() for v in vals]) for agent in ("a", "b"))
    assert table == ([0.7, 0.7], [0.0, 0.0]), table
