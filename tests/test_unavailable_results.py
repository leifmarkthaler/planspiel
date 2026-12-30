"""Exact sums in the four reductions, and results that are unavailable instead of not finite.

The cluster totals, the estimate, the descriptive means and the intervention sums add with math.fsum, in the
order they are added today (seeds by their text). A quantity that cannot be computed - a sum beyond binary64, a
difference that is not finite - is null with its reason beside it, separately for the contrast, each arm's
mean, a descriptive mean and an intervention mean; what does not depend on it stays. A bootstrap distribution
is valid only when every requested replicate was computed and is finite: no replicate is removed, replaced or
redrawn, and an interval that needs an invalid distribution is unavailable with the reason, however finite two
quantiles of the remainder would look. No newly computed result contains a number that is not finite.

Expected values are worked out here, independently: exact sums by math.fsum in text order, and counts of
failing resamples from the resample indices themselves.
"""
import copy
import json
import math
import random
import types

import pytest

import spread_reference as ref
import on_request
from planspiel import analysis, stats, validation
from planspiel.studio import plots
from spread_reference import Checks, attempt


def confirmed_paired(*args, **kw):
    """stats.paired as the prespecified primary contrast of an experiment whose checks passed - what a
    comparison within the tested conditions needs to show its interval and a direction (0.5.5) - with the
    interval that is there on request beside it (`interval_computed`, on_request)."""
    return on_request.paired(*args, **{**on_request.CONFIRMED, **kw})


def confirmed_compare(rows, engine, analysis, agents, **kw):
    return on_request.asked_compare(rows, engine, analysis, agents, **{"checks": on_request.PASSED, **kw})


def confirmed_axis(rows, engine, analysis, **kw):
    return on_request.compare_axis(rows, engine, analysis, **{"checks": on_request.PASSED, **kw})


W = ref.WEIGHTINGS
SUM_BEYOND = "an intermediate sum exceeds binary64"
NON_FINITE = "non-finite matched difference"
REPLICATE = "bootstrap replicate unavailable"
NO_ESTIMATE = "estimate unavailable"
CASES = ref.cases()
FINITE = [n for n, c in CASES.items() if ref.finite(c)]


def strict(result):
    """The result as strict JSON, or the error: no NaN, no Infinity anywhere in it."""
    return attempt(lambda: json.loads(json.dumps(result, allow_nan=False)))[1]


def reference_estimate(differences, weighting):
    """(estimate, None) or (None, reason): per seed an exact sum, seeds in the order of their text, then the
    weighting's formula with exact sums - the arithmetic the comparison is specified to use."""
    seeds = [v for _, v in sorted(differences.items(), key=lambda kv: str(kv[0])) if v]
    try:
        totals = [math.fsum(v) for v in seeds]
        if weighting == "patient_weighted":
            return math.fsum(totals) / math.fsum(len(v) for v in seeds), None
        return math.fsum(t / len(v) for t, v in zip(totals, seeds)) / len(seeds), None
    except OverflowError:
        return None, SUM_BEYOND


def paired(a, b, weighting, kind="grade", **kw):
    return attempt(lambda: confirmed_paired(ref.rows(a, b), ref.engine(kind), "A", "B", "y", estimand=weighting, **kw))


def line_of(c):
    text = stats.lines({"primary": [], "exploratory": [c], "primary_by_world": [], "reference": "B"}, None)
    return next(l for l in text if l.startswith("| A - B |"))


# ---------------------------------------------------------------- the four reductions add exactly, in today's order

def test_the_reductions_do_not_lose_what_cancels():
    """[1e15, 0.03125, -1e15] is 0.03125. A plain running sum gives 0.0."""
    ck = Checks("cancellation")
    v = [1e15, 0.03125, -1e15]
    ck.eq("clusters_of", stats.clusters_of({0: v}), [(0.03125, 3)])
    ck.eq("estimate, patient-weighted", stats.estimate([(x, 1) for x in v], "patient_weighted"), 0.03125 / 3)
    ck.eq("estimate, seed-weighted", stats.estimate([(x, 2) for x in v], "seed_weighted"), 0.03125 / 2 / 3)
    for w in W:
        r, escaped = paired({0: v, 1: v}, {0: [0.0] * 3, 1: [0.0] * 3}, w)
        ck.eq(f"the comparison {w}", (escaped, (r or {}).get("difference"), (r or {}).get("agent_mean")),
              (None, 0.03125 / 3, 0.03125 / 3))
    eng = types.ModuleType("one")
    eng.METRICS = {"y": {"kind": "grade"}}
    eng.outcome = lambda state, pid: dict(state["patients"][pid])
    (row,) = analysis.outcomes(ref.rows({0: v}, {})[:1], eng)
    ck.eq("the descriptive mean", row["mean"], round(0.03125 / 3, 3))
    ck.done(6)


@pytest.mark.parametrize("weighting", W)
@pytest.mark.parametrize("name", FINITE)
def test_the_estimate_is_the_exact_sum_in_text_order(name, weighting):
    """Every finite case: the estimate is the reference's, to the last bit, on either Python version - or it is
    null with the reason where a sum in that order leaves binary64. The spread and the seed count never depend
    on it."""
    case, ck = CASES[name], Checks(f"{name} {weighting}")
    a, b = ref.as_two_agents(case)
    d = ref.differences_of(case)
    want, why = reference_estimate(d, weighting)
    kw = {"minimal_difference": case["delta"]} if "delta" in case else {}
    r, escaped = paired(a, b, weighting, **kw)
    ck.eq("no error escapes", escaped, None)
    r = r or {}
    got = r.get("difference", "absent")
    ck.eq("difference", got.hex() if isinstance(got, float) else got, want.hex() if want is not None else None)
    ck.eq("difference_reason", r.get("difference_reason", "absent"), why)
    ck.eq("the spread does not depend on the estimate", r.get("between_seed_spread"), case["state"])
    planned = 4
    if want is None:
        planned += 4
        ck.eq("no interval, with the reason", (r.get("interval_computed", 0), r.get("interval_reason")),
              (None, NO_ESTIMATE))
        ck.eq("no direction, no preference", (r.get("direction", 0), r.get("favours", 0)), (None, None))
        ck.eq("zero_width", r.get("zero_width"), False)
        ck.eq("the whole result is strict JSON", strict(r), None)
    if "need" in case:
        planned += 1
        ck.eq("the seed count stands on its own", (r.get("sizing") or {}).get("seeds_needed", "absent"), case["need"])
    ck.done(planned)


THREE = {"overflows": {10: [1e308], 2: [1e308], 9: [-1e308]}, "fits": {10: [1e308], 2: [-1e308], 9: [1e308]}}


@pytest.mark.parametrize("weighting", W)
def test_the_order_is_todays_and_it_decides_what_fits(weighting):
    """Seeds 2, 9 and 10 are added in the order of their text: 10, 2, 9. The same three values, exact sum 1e308,
    fit in one assignment and leave binary64 on the way in the other. Numeric order would reverse the two; the
    order is not changed to escape an overflow."""
    ck = Checks(f"order {weighting}")
    zero = {s: [0.0] for s in (10, 2, 9)}
    for label, a in THREE.items():
        want, why = reference_estimate(a, weighting)
        r, escaped = paired(a, zero, weighting, minimal_difference=1e308)
        r = r or {}
        ck.eq(f"{label}: no error escapes", escaped, None)
        ck.eq(f"{label}: difference, reason", (r.get("difference", 0), r.get("difference_reason", 0)), (want, why))
        ck.eq(f"{label}: the agent's own mean follows the same sum", (r.get("agent_mean", 0),
                                                                   r.get("agent_mean_reason", 0)), (want, why))
        ck.eq(f"{label}: the reference's mean is unaffected", (r.get("reference_mean"),
                                                             r.get("reference_mean_reason", 0)), (0.0, None))
        ck.eq(f"{label}: spread, seed count", (r.get("between_seed_spread"), (r.get("sizing") or {}).get("seeds_needed")),
              ("positive", ref.planning(ref.spread(a, weighting)["sd"], 3, 1e308, 0.05, 0.8)[0]))
        ck.eq(f"{label}: strict JSON", strict(r), None)
    ck.eq("the reference: one fits, one does not", (reference_estimate(THREE["fits"], weighting)[1],
                                                   reference_estimate(THREE["overflows"], weighting)[1]),
          (None, SUM_BEYOND))
    ck.done(13)


@pytest.mark.parametrize("weighting", W)
def test_each_arm_and_the_contrast_fail_on_their_own(weighting):
    ck = Checks(f"arms {weighting}")
    ordinary_a, ordinary_b = [1.5, 1.0], [1.0, 1.0]
    # the agent's sum leaves binary64; the reference's and the contrast's do not
    r, e = paired({0: [1e308, 1e308], 1: ordinary_a}, {0: [1e308, 0.0], 1: ordinary_b}, weighting)
    r = r or {}
    want, _ = reference_estimate({0: [0.0, 1e308], 1: [0.5, 0.0]}, weighting)
    ck.eq("arm fails: no error escapes", e, None)
    ck.eq("arm fails: the agent's mean", (r.get("agent_mean", 0), r.get("agent_mean_reason")), (None, SUM_BEYOND))
    ck.eq("arm fails: the reference's mean and the contrast are there",
          (r.get("reference_mean_reason", 0), r.get("difference"), r.get("difference_reason", 0)), (None, want, None))
    ck.true("arm fails: a direction from the valid contrast", r.get("direction") == "A", r.get("direction"))
    # finite outcomes whose subtraction overflows, both signs: both arms' means are fine, the contrast is not
    r2, e2 = paired({0: [1e308, -1e308], 1: ordinary_a}, {0: [-1e308, 1e308], 1: ordinary_b}, weighting,
                    minimal_difference=0.1)
    r2 = r2 or {}
    ck.eq("contrast fails: no error escapes", e2, None)
    ck.eq("contrast fails: null with its reason", (r2.get("difference", 0), r2.get("difference_reason")), (None, NON_FINITE))
    ck.eq("contrast fails: both arms' means are there", (r2.get("agent_mean_reason", 0), r2.get("reference_mean_reason", 0),
                                                         isinstance(r2.get("agent_mean"), float)), (None, None, True))
    ck.eq("contrast fails: undetermined, nothing follows",
          (r2.get("between_seed_spread"), r2.get("interval_computed", 0), r2.get("percentile_computed", 0),
           r2.get("direction", 0), r2.get("favours", 0), (r2.get("sizing") or {}).get("seeds_needed", 0)),
          ("undetermined", None, None, None, None, None))
    ck.eq("both results are strict JSON", (strict(r), strict(r2)), (None, None))
    line = line_of(r2) if r2 else ""
    ck.true("the row says unavailable, with the reason", "unavailable" in line and NON_FINITE in line, line)
    ck.done(10)


def test_no_matched_data_one_seed_and_zero_spread_are_not_unavailable():
    """Controls of the distinction: nothing to compare is '-', one seed is '(one seed)', a constant contrast has
    its estimate and both ends on it. None of them carries a reason for a missing estimate."""
    ck = Checks("distinctions")
    none, _ = paired({0: [1.0]}, {1: [1.0]}, "patient_weighted")
    ck.eq("no matched data: difference, reason", (none["difference"], none.get("difference_reason")), (None, None))
    ck.true("no matched data: the row shows '-'", "| - | - |" in line_of(none), line_of(none))
    one, _ = paired({0: [1.2, 1.2]}, {0: [1.0, 1.0]}, "patient_weighted")
    ck.eq("one seed: the estimate, no reason", (one["difference"], one.get("difference_reason")),
          (math.fsum([1.2 - 1.0] * 2) / 2, None))
    ck.true("one seed: the row says so", "(one seed)" in line_of(one), line_of(one))
    a = {s: [1.2] * ref.five_sizes(s) for s in ref.S30}
    b = {s: [1.0] * ref.five_sizes(s) for s in ref.S30}
    for w in W:
        z, _ = paired(a, b, w)
        want, _ = reference_estimate(ref.differences_of({"a": a, "b": b}), w)
        ck.eq(f"zero spread {w}: estimate, ends, reason",
              (z["difference"], z["interval_computed"], z.get("difference_reason")), (want, [want, want], None))
    ck.done(6)


# ---------------------------------------------------------------- a distribution is valid only if every replicate is

def big_among_zeros(value, seeds=40):
    return {s: [value if s == 0 else 0.0] for s in range(seeds)}, {s: [0.0] for s in range(seeds)}


def failing_resamples(position, copies, seeds=40, reps=2000):
    """Counted from the resample indices themselves: how many of the resamples select the one large seed at least
    `copies` times. The generator and its seed are the comparison's; nothing of stats is used."""
    rng, failed = random.Random(0), 0
    for _ in range(reps):
        failed += rng.choices(range(seeds), k=seeds).count(position) >= copies
    return failed


@pytest.mark.parametrize("kind", ["grade", "truth"], ids=["t_primary", "percentile_primary"])
@pytest.mark.parametrize("weighting", W)
def test_forty_seeds_with_two_finite_quantiles_and_failed_replicates(weighting, kind):
    """One value of 5e307 among 39 zeros: the estimate is 1.25e306. A resample that selects that seed four times
    cannot be summed. The remaining replicates would give two finite quantiles; the distribution is not valid,
    so the interval that needs it is unavailable - while the estimate, the t interval and the seed count, which
    do not need it, stay."""
    a, b = big_among_zeros(5e307)
    ck = Checks(f"40 seeds {weighting} {kind}")
    earlier = failing_resamples(0, 4)                # seed 0 is first in text order
    ck.eq("historical control, the earlier generator: 35 of 2000 resamples fail", earlier, 35)
    old = stats.bootstrap_details(stats.clusters_of({s: [x - y for x, y in zip(a[s], b[s])] for s in a}), weighting, 2000, 0)
    ck.eq("historical control: the retained earlier helper counts them", (old["failed"], old["distribution"]), (35, None))
    # the comparison draws with PCG64 since S12 B2a: the count is taken from its indices
    import numpy
    idx = numpy.random.Generator(numpy.random.PCG64(0)).integers(0, 40, (2000, 40))
    failed = int(((idx == 0).sum(axis=1) >= 4).sum())
    ck.eq("counted from PCG64's indices: 39 of 2000 resamples fail", failed, 39)
    # the interval is asked for (0.5.5): the percentile range and its note stand beside a shown interval only
    r, escaped = paired(a, b, weighting, kind=kind, minimal_difference=1e306, exploratory_intervals=True)
    ck.eq("no error escapes", escaped, None)
    r = r or {}
    ck.eq("the estimate stays", (r.get("difference"), r.get("difference_reason", 0)), (5e307 / 40, None))
    ck.eq("replicates requested and failed", r.get("bootstrap"), {"requested": 2000, "failed": failed})
    ck.eq("degenerate is not claimed of an invalid distribution", r.get("degenerate"), False)
    sp = ref.spread(ref.differences_of({"a": a, "b": b}), weighting)
    h = stats.t_quantile(0.975, 39) * sp["se"]
    if kind == "grade":
        ck.eq("the t interval stays", r.get("interval_computed"), [5e307 / 40 - h, 5e307 / 40 + h])
        ck.eq("the percentile range is unavailable, with the reason", (r.get("sensitivity_ci", 0),
                                                                     r.get("sensitivity_reason")), (None, REPLICATE))
        ck.eq("interval_reason", r.get("interval_reason", 0), None)
    else:
        ck.eq("the percentile interval is the reported method and is unavailable",
              (r.get("interval_computed", 0), r.get("ci", 0), r.get("interval_reason")), (None, None, REPLICATE))
        ck.eq("no preference, no zero width", (r.get("favours", 0), r.get("zero_width")), (None, False))
        ck.eq("the direction of the valid estimate stays", r.get("direction"), "A")
    need = ref.planning(sp["sd"], 40, 1e306, 0.05, 0.8)[0]
    ck.eq("the seed count stays", (r.get("sizing") or {}).get("seeds_needed", "absent"), need)
    ck.eq("strict JSON", strict(r), None)
    line = line_of(r) if r else ""
    ck.true("the row names the reason and the count", REPLICATE in line and f"{failed} of 2000" in line, line)
    ck.true("the figure has the same note", any(REPLICATE in t and f"{failed} of 2000" in t for _, t in plots.notes(r)))
    ck.done(14)


def test_a_few_failed_replicates_in_the_tail_are_enough():
    """4e307 among 39 zeros: only a resample with five copies fails. That is a handful of the 2000, far out in
    the upper tail, beyond both quantiles of a 95 % interval - and the interval is unavailable all the same."""
    a, b = big_among_zeros(4e307)
    ck = Checks("tail")
    failed = failing_resamples(0, 5)
    ck.true("counted from the indices: at least one and at most fifteen of 2000", 1 <= failed <= 15, failed)
    details, escaped = attempt(lambda: stats.bootstrap_details(stats.clusters_of({s: v for s, v in a.items()}),
                                                               "patient_weighted", 2000, 0))
    ck.eq("no error escapes", escaped, None)
    details = details or {}
    ck.eq("requested, failed", (details.get("requested"), details.get("failed")), (2000, failed))
    ck.eq("no distribution, the reason", (details.get("distribution", 0), details.get("reason")), (None, REPLICATE))
    ci, why = attempt(lambda: stats.cluster_bootstrap(stats.clusters_of(a), "patient_weighted"))
    ck.eq("cluster_bootstrap gives no interval and says why", (ci, why), (None, f"Unavailable: {REPLICATE}"))
    ck.eq("the per-agent interval is unavailable", analysis.seed_interval([(v[0], s) for s, v in a.items()]), None)
    ck.done(6)


def test_a_valid_distribution_is_what_it_was():
    """Controls. A valid distribution has every replicate, in sorted order, repeated values included, from the
    generator used so far; its percentile interval is the two quantiles."""
    ck = Checks("valid distribution")
    clusters = [(float(i % 3), 2) for i in range(12)]
    rng, expected = random.Random(0), []
    for _ in range(500):
        pick = [clusters[i] for i in rng.choices(range(12), k=12)]
        expected.append(math.fsum(d for d, _ in pick) / math.fsum(n for _, n in pick))
    expected.sort()
    dist = stats.bootstrap_distribution(clusters, "patient_weighted", 500, 0)
    ck.eq("every replicate, sorted, from the same generator", dist, expected)
    ck.true("repeated values are kept", len(dist) == 500 and len(set(dist)) < 500, len(set(dist)))
    ck.eq("the percentile interval", stats.cluster_bootstrap(clusters, "patient_weighted", 0.05, 500),
          [stats.quantile(expected, 0.025), stats.quantile(expected, 0.975)])
    ck.eq("fewer than two clusters: no distribution, as before", stats.bootstrap_distribution(clusters[:1]), None)
    ck.done(4)


def test_a_failing_adjustment_withholds_only_what_depends_on_it():
    """Four one-subject seeds 1e105, -1e105, 0, 0: every replicate is finite and the percentile interval is
    valid. The BCa adjustment cubes jackknife deviations and leaves binary64: that interval alone is unavailable,
    with its own reason. A quantile that is not finite is not a bound."""
    ck = Checks("adjustment")
    clusters = [(1e105, 1), (-1e105, 1), (0.0, 1), (0.0, 1)]
    pct, e1 = attempt(lambda: stats.cluster_bootstrap(clusters, "patient_weighted"))
    ck.true("the percentile interval is valid", e1 is None and pct is not None and all(map(math.isfinite, pct)), (pct, e1))
    bca, e2 = attempt(lambda: stats.bca_interval(clusters, "patient_weighted"))
    ck.eq("the BCa interval is unavailable, with its reason", (bca, e2), (None, "Unavailable: BCa adjustment not finite"))
    spec = {"estimand": "patient_weighted", "methods": ("percentile", "bca", "t")}
    res, e3 = attempt(lambda: validation._intervals(clusters, spec, 0.05, 2000, 0))
    ck.eq("a benchmark repetition does not raise", e3, None)
    res = res or {"ci": {}, "reason": {}}
    ck.eq("the repetition: percentile valid, BCa failed with its reason, t valid",
          (res["ci"].get("percentile") == pct, res["ci"].get("bca", 0), (res.get("reason") or {}).get("bca"),
           res["ci"].get("t") is not None), (True, None, "BCa adjustment not finite", True))
    q, e4 = attempt(lambda: stats.quantile([-1e308, 1e308], 0.5))
    ck.eq("a quantile that is not finite", (q, e4), (None, "Unavailable: quantile not finite"))
    ck.eq("an ordinary quantile", stats.quantile([1, 2, 3, 4], 0.5), 2.5)
    ck.done(6)


def test_a_percentile_range_with_a_width_under_zero_spread_is_reported_as_computed():
    """32 seeds, one 0.1 in a seed and three in the next: every seed's mean is exactly the same, but the
    correctly rounded totals 0.1 and 0.30000000000000004 make resamples land on two neighbouring values, often
    enough on each for the two quantiles to differ by one step. The range is valid and has a width; it is shown;
    the t interval's ends are the estimate; the zero spread withholds the preference. (With 30 seeds the exact
    sums put nearly every resample on the same value, and there is no width to show.)

    Since S12 B2a the comparison's range is SciPy's on PCG64 resamples with a vectorised sum: whether the two
    ends differ depends on that arithmetic, so the range is compared with an independent calculation on the
    same indices and a width is required where that calculation has one (the patient-weighted ratio). The
    earlier helper, with Python's generator and exact sums, still has a width under both weightings."""
    import numpy
    a = {s: [0.1] * (1 if s % 2 == 0 else 3) for s in range(32)}
    b = {s: [0.0] * len(v) for s, v in a.items()}
    for w in W:
        ck = Checks(f"zero spread, wide range {w}")
        r, _ = paired(a, b, w)
        lo, hi = r["sensitivity_ci"]
        ck.eq("between_seed_spread", r["between_seed_spread"], "zero")
        cl = stats.clusters_of({s: [x - y for x, y in zip(a[s], b[s])] for s in a})
        d = numpy.array([x for x, _ in cl]); n = numpy.array([float(x) for _, x in cl])
        idx = numpy.random.Generator(numpy.random.PCG64(0)).integers(0, 32, (2000, 32))
        reps = numpy.array([d[i].sum() / n[i].sum() if w == "patient_weighted" else (d[i] / n[i]).sum() / 32 for i in idx])
        want = [float(x) for x in numpy.percentile(reps, [2.5, 97.5], method="linear")]
        ck.true("the range is the independent calculation on the same indices, within the limit",
                all(abs(x - y) <= 1e-12 for x, y in zip((lo, hi), want)), ((lo, hi), want))
        ck.eq("it has a width exactly where that calculation has one", lo < hi, want[0] < want[1])
        if w == "patient_weighted":
            ck.true("the patient-weighted range has a width", lo < hi, (lo, hi))
        else:
            ck.true("the seed-weighted range is reported as computed", lo <= hi, (lo, hi))
        old = stats.cluster_bootstrap(cl, w, 0.05, 2000)
        ck.true("historical control: the earlier helper's range has a width", old[0] < old[1], old)
        ck.eq("degenerate", r["degenerate"], float(reps.min()) == float(reps.max()))
        ck.eq("the t interval's ends are the estimate", r["interval_computed"], [r["difference"]] * 2)
        ck.eq("favours", r["favours"], None)
        ck.true("the row shows the range", "sensitivity (percentile): [" in line_of(r), line_of(r))
        ck.done(9)


# ---------------------------------------------------------------- descriptive means and intervention means

def outcome_engine():
    m = types.ModuleType("descriptive")
    m.METRICS = {"cost": {"kind": "count"}, "score": {"kind": "grade"}, "harm": {"kind": "flag", "safety": True}}
    m.outcome = lambda state, pid: dict(state["patients"][pid])
    return m


def outcome_rows(costs_by_seed):
    out = []
    for agent, costs in costs_by_seed.items():
        for seed, values in costs.items():
            final = {"patients": {f"p{i}": {"cost": c, "score": 2.0 + i, "harm": i == 0} for i, c in enumerate(values)}}
            out.append(ref.recorded({"method": "original", "agent": agent, "ok": True, "config": {"seed": seed},
                                     "start": final, "steps": []}))
    return out


def test_a_descriptive_mean_that_cannot_be_summed_is_unavailable_and_nothing_else():
    """Agent X has two costs of 1e308 in one seed: their sum leaves binary64. Its mean cost and the interval of
    that mean are unavailable with the reason; the counts, the extrema, its other measures and the other agent
    are untouched. No observation is dropped to obtain a number."""
    ck = Checks("descriptive")
    rows = outcome_rows({"X": {0: [1e308, 1e308], 1: [1.0, 3.0], 2: [2.0, 2.0]},
                         "Y": {0: [1.0, 2.0], 1: [1.0, 3.0], 2: [2.0, 2.0]}})
    table, escaped = attempt(lambda: analysis.outcomes(rows, outcome_engine()))
    ck.eq("no error escapes", escaped, None)
    by = {(t["agent"], t["metric"]): t for t in table or []}
    x = by.get(("X", "cost"), {})
    ck.eq("X cost: mean, reason", (x.get("mean", 0), x.get("mean_reason")), (None, SUM_BEYOND))
    ck.eq("X cost: interval, reason", (x.get("ci95_seeds", 0), x.get("ci95_reason")), (None, SUM_BEYOND))
    ck.eq("X cost: counts and extrema stay", (x.get("n"), x.get("patients"), x.get("seeds"), x.get("min"), x.get("max")),
          (6, 6, 3, 1.0, 1e308))
    ck.eq("X score: untouched", (by[("X", "score")]["mean"], by[("X", "score")].get("mean_reason")), (2.5, None))
    ck.eq("X harm: the boolean count, rate and interval are untouched",
          (by[("X", "harm")]["true"], by[("X", "harm")]["rate"], by[("X", "harm")]["ci95_seeds"]), (3, 0.5, [0.5, 0.5]))
    y = by[("Y", "cost")]
    ck.eq("Y cost: untouched", (y["mean"], y.get("mean_reason"), y["min"], y["max"]),
          (round(math.fsum([1, 2, 1, 3, 2, 2]) / 6, 3), None, 1.0, 3.0))
    ck.true("Y cost: its interval is there", bool(y["ci95_seeds"]), y["ci95_seeds"])
    ck.eq("strict JSON", strict(table), None)
    text = "\n".join(analysis.outcome_lines(table or []))
    ck.true("the report says unavailable, with the reason", f"mean unavailable ({SUM_BEYOND})" in text, text[-400:])
    ck.done(10)


def test_a_descriptive_interval_fails_on_its_own_when_only_resamples_do():
    """Two costs of 8e307 in different seeds among ten zeros: their sum fits, so the mean is there. A resample
    that takes those two seeds three times in all does not fit. The mean stays; its interval is unavailable for
    the replicates."""
    ck = Checks("descriptive interval")
    costs = {s: [8e307 if s < 2 else 0.0] for s in range(12)}
    table, escaped = attempt(lambda: analysis.outcomes(outcome_rows({"X": costs}), outcome_engine()))
    ck.eq("no error escapes", escaped, None)
    x = {(t["agent"], t["metric"]): t for t in table or []}.get(("X", "cost"), {})
    ck.eq("the mean stays", (x.get("mean"), x.get("mean_reason")), (round(math.fsum([8e307, 8e307]) / 12, 3), None))
    ck.eq("its interval is unavailable for the replicates", (x.get("ci95_seeds", 0), x.get("ci95_reason")),
          (None, REPLICATE))
    ck.eq("strict JSON", strict(table), None)
    ck.done(4)


def intervention_engine(kind="grade"):
    m = types.ModuleType("intervened")
    m.METRICS = {"y": {"kind": kind}}
    m.outcome = lambda state, pid: dict(state["patients"][pid])
    return m


def intervention_pair(agent, before, after):
    """One applied single-decision intervention on p1 at decision 1: the original world's final outcomes
    `before` and the branch's `after`, {subject: value}."""
    action = {"treat": True}
    record = {"decided": ["p1"], "agents": {"p1": {"kind": "forced", "action": action}},
              "proposed_actions": {"p1": action}, "applied_actions": {"p1": action},
              "decision": 1, "engine": ref.producer()}        # identified: a pair's members are admitted (S12 G6)
    def world(values):
        return {"id": f"{agent}-1", "ok": True, "agent": agent, "config": {"seed": 1},
                "steps": [{"record": record, "state": {"patients": {k: {"y": v} for k, v in values.items()}}}]}
    return {"intervention": True, "original": world(before), "branch": world(after), "k": 0, "action": action,
            "decider": None}


def test_an_intervention_mean_that_cannot_be_formed_is_unavailable_group_by_group():
    """Recipients, peers and system are separate sums. A recipient whose difference is not finite (finite
    outcomes, -1e308 to 1e308) leaves the recipients' and the system's mean unavailable with that reason and the
    peers' mean alone; three peers whose finite differences of 8e307 sum beyond binary64 leave the recipients' mean alone. Counts stay.
    A group without any comparable value has no mean and no reason."""
    ck = Checks("interventions")
    eng = intervention_engine()
    g1, e1 = attempt(lambda: analysis.intervention_effects(
        [intervention_pair("a", {"p1": -1e308, "p2": 1.0, "p3": 2.0}, {"p1": 1e308, "p2": 1.5, "p3": 2.0})], eng, "y"))
    g2, e2 = attempt(lambda: analysis.intervention_effects(
        [intervention_pair("a", {"p1": 1.0, "p2": -4e307, "p3": -4e307, "p4": -4e307},
                           {"p1": 3.0, "p2": 4e307, "p3": 4e307, "p4": 4e307})], eng, "y"))
    g3, e3 = attempt(lambda: analysis.intervention_effects(
        [intervention_pair("a", {"p1": 1.0, "p2": 1.0}, {"p1": 4.0, "p2": 1.5})], eng, "y"))
    g4, _ = attempt(lambda: analysis.intervention_effects(
        [intervention_pair("a", {"p1": "low"}, {"p1": "high"})], intervention_engine("category"), "y"))
    ck.eq("no error escapes", (e1, e2, e3), (None, None, None))
    def part(g, name):
        c = (g or [{}])[0].get(name, {})
        return c.get("mean_difference", "absent"), c.get("mean_difference_reason"), c.get("subjects"), c.get("changed")
    ck.eq("non-finite difference: recipients", part(g1, "recipients"), (None, NON_FINITE, 1, 1))
    ck.eq("non-finite difference: peers are untouched", part(g1, "peers"), (0.25, None, 2, 1))
    ck.eq("non-finite difference: system", part(g1, "system"), (None, NON_FINITE, 3, 2))
    ck.eq("sum beyond binary64: recipients are untouched", part(g2, "recipients"), (2.0, None, 1, 1))
    ck.eq("sum beyond binary64: peers", part(g2, "peers"), (None, SUM_BEYOND, 3, 3))
    ck.eq("ordinary: as before", (part(g3, "recipients"), part(g3, "peers"), part(g3, "system")),
          ((3.0, None, 1, 1), (0.5, None, 1, 1), (1.75, None, 2, 2)))
    ck.eq("nothing comparable: no mean and no reason", part(g4, "recipients"), (None, None, 1, 1))
    ck.eq("strict JSON", (strict(g1), strict(g2)), (None, None))
    cell = attempt(lambda: analysis.mean_text((g1 or [{}])[0].get("recipients", {})))
    ck.eq("the report says unavailable, with the reason", cell, (f"unavailable ({NON_FINITE})", None))
    ck.done(10)


# ---------------------------------------------------------------- adjusted comparisons, figures, saved results

def test_a_primary_family_keeps_the_contrast_that_is_available():
    """Two primary contrasts against one reference: A's sum leaves binary64, C is ordinary. A is unavailable with
    its reason and no preference; C is reported as ever, at the family's level; the whole result is strict JSON."""
    base = {s: [0.0] for s in (10, 2, 9)}
    rows = ref.rows(base, THREE["overflows"], names=("base", "A")) + ref.rows({}, {10: [1.0], 2: [2.0], 9: [4.0]},
                                                                             names=("-", "C"))
    ck = Checks("family")
    res, escaped = attempt(lambda: confirmed_compare(rows, ref.engine(), {"compare": ["base", "A", "C"], "primary": "y",
                                                                      "minimal_difference": 0.5}, ["base", "A", "C"]))
    ck.eq("no error escapes", escaped, None)
    res = res or {"primary": [], "multiplicity": {}}
    by = {p["agent"]: p for p in res["primary"]}
    a, c = by.get("A", {}), by.get("C", {})
    ck.eq("A: unavailable with its reason, no preference",
          (a.get("difference", 0), a.get("difference_reason"), a.get("favours", 0)), (None, SUM_BEYOND, None))
    ck.eq("C: its estimate at the family's level", (c.get("difference"), c.get("inference", {}).get("alpha")),
          (math.fsum([1.0, 2.0, 4.0]) / 3, 0.025))
    ck.true("C: its seed count is there", isinstance((c.get("sizing") or {}).get("seeds_needed"), int))
    ck.eq("the whole result is strict JSON", strict(res), None)
    text = "\n".join(stats.lines(res, {"primary": "y"})) if res["primary"] else ""
    ck.true("the report renders both rows", "unavailable" in text and "| C - base |" in text, text[-300:])
    ck.done(6)


def test_a_figure_leaves_an_unavailable_estimate_off_its_scale():
    ck = Checks("figure")
    zero = {s: [0.0] for s in (10, 2, 9)}
    bad, _ = paired(THREE["overflows"], zero, "patient_weighted")
    good, _ = paired({10: [1.0], 2: [2.0], 9: [4.0]}, zero, "patient_weighted")
    bad, good = bad or {}, {**(good or {}), "agent": "G"}
    fig, escaped = attempt(lambda: plots.forest([bad, good]))
    ck.eq("no error escapes", escaped, None)
    fig = fig or {"rows": [], "ticks": [], "table": []}
    ck.eq("only the available estimate is drawn", [r["label"] for r in fig["rows"]], ["G - B"])
    ck.true("the scale is the available estimate's", all(abs(float(t["label"])) < 100 for t in fig["ticks"]), fig["ticks"])
    row = next((t for t in fig["table"] if t["label"] == "A - B"), {})
    ck.eq("the table row: unavailable, not drawn", (row.get("value"), row.get("drawn")), ("unavailable", False))
    ck.true("the table row gives the reason, not 'no complete pair'",
            any(SUM_BEYOND in t for _, t in row.get("notes", [])) and not any("no complete pair" in t for _, t in row.get("notes", [])),
            row.get("notes"))
    ck.eq("the figure's interval text is the report's", plots.interval_text(bad) in line_of(bad), True)
    ck.eq("every note of the figure is in the report's row",
          [t for k, t in plots.notes(bad) if k != "favours" and t not in line_of(bad)], [])
    ck.done(7)


def test_a_saved_result_with_a_number_that_is_not_finite_is_shown_as_it_was():
    """A control, true before and after: a result saved earlier may hold inf or nan as its estimate. It is not
    recomputed and not relabelled; it renders as that release rendered it."""
    ck = Checks("saved")
    c, _ = paired({s: [1.0 + s] for s in range(12)}, {s: [0.0] for s in range(12)}, "patient_weighted")
    old = copy.deepcopy(c)
    for k in ("difference_reason", "agent_mean_reason", "reference_mean_reason", "sensitivity_reason", "bootstrap",
              "between_seed_spread", "spread_basis", "spread_reason", "interval_reason",
              "state", "interval_available", "percentile_computed", "percentile_reason_computed"):   # not saved then
        old.pop(k, None)
    old.update(difference=float("inf"), ci=None, interval_computed=None, direction=None, favours=None)
    line = line_of(old)
    ck.true("the estimate as saved", "| +inf |" in line, line)
    ck.true("nothing about 'unavailable'", "unavailable" not in line, line)
    ck.eq("the interval cell as before", [x.strip() for x in line.split("|")][7], "(one seed)")
    ck.eq("the figure's table shows what was saved", plots.table_rows([old])[0]["value"], "+inf")
    ck.done(4)


# ---------------------------------------------------------------- the benchmark's repetitions and denominators

def test_a_benchmark_summary_counts_unavailable_estimates_and_intervals_in_the_repetitions():
    """Three repetitions with small fixed inputs: an ordinary one that covers the truth, an ordinary one that does
    not, and one whose estimate cannot be summed. The failed one stays in the count of repetitions with its
    reason; it adds nothing to coverage or to exclusion of 0; coverage among the intervals that exist and mean
    width use those two only; no zero standard error is inferred from the missing interval."""
    ck = Checks("benchmark")
    spec = {"estimand": "patient_weighted", "methods": ("percentile", "t"), "negative": False, "seeds": 4}
    covers = [(1.0, 2), (-3.0, 8), (0.0, 2), (-2.0, 8), (1.0, 4)]
    misses = [(8.0, 2), (30.0, 8), (9.0, 2), (33.0, 8), (15.0, 4)]
    failing = [(1e308, 1), (1e308, 1), (0.0, 1), (0.0, 1)]
    parts = []
    for i, cl in enumerate((covers, misses, failing)):
        res, escaped = attempt(lambda: validation._intervals(cl, spec, 0.05, 200, i))
        ck.eq(f"repetition {i}: no error escapes", escaped, None)
        parts.append(res or {"est": None, "ci": {}, "se": {}, "degenerate": {}})
    f = parts[2]
    ck.eq("the failed repetition: estimate, reason", (f.get("est", 0), f.get("est_reason")), (None, SUM_BEYOND))
    ck.eq("the failed repetition: no interval by either method, with reasons",
          (f["ci"].get("percentile", 0), f["ci"].get("t", 0), sorted((f.get("reason") or {}).items())),
          (None, None, [("percentile", REPLICATE), ("t", NO_ESTIMATE)]))
    ck.eq("the failed repetition: no zero SE claimed", (f["degenerate"].get("percentile"), f["degenerate"].get("t"),
                                                       (f.get("t") or {}).get("zero_se", 0)), (False, False, None))
    truth = validation.stats.estimate(covers, "patient_weighted")
    rows, escaped = attempt(lambda: validation._method_rows("mixed", {**spec, "truth": truth}, parts, 3, 0.9))
    ck.eq("the summary is computed", escaped, None)
    by = {r["method"]: r for r in rows or []}
    for m in ("percentile", "t"):
        r = by.get(m, {})
        ck.eq(f"{m}: repetitions, failures, unavailable estimates", (r.get("reps"), r.get("failures"),
                                                                    r.get("estimate_failures")), (3, 1, 1))
        ck.eq(f"{m}: coverage among existing intervals 1/2, among all repetitions 1/3",
              (r.get("coverage"), r.get("coverage_unconditional")), (0.5, 1 / 3))
        ck.eq(f"{m}: the failure's reason", (r.get("failure_reasons") or {}).get(REPLICATE if m == "percentile" else NO_ESTIMATE), 1)
        ck.eq(f"{m}: degenerate share", r.get("degenerate"), 0.0)
    ck.eq("the rows are strict JSON", strict(rows), None)
    ck.done(16)


# ---------------------------------------------------------------- a figure's scale for whatever finite values remain

def cost_engine():
    m = types.ModuleType("costs")
    m.METRICS = {"cost": {"kind": "grade", "better": "lower"}}
    m.outcome = lambda state, pid: {"cost": state["patients"][pid]}
    return m


def cost_table(by_agent):
    rows = [ref.recorded({"config": {"seed": 0}, "method": "original", "agent": agent, "ok": True, "steps": [],
                          "start": {"patients": {str(i): x for i, x in enumerate(values)}}})
            for agent, values in by_agent.items()]
    return analysis.outcomes(rows, cost_engine())


def drawable(plot):
    """Every coordinate and tick of a figure is a finite number and the figure is strict JSON."""
    numbers = [r["cx"] for r in plot["rows"]] + [t["x"] for t in plot["ticks"]] + [
        x for r in plot["rows"] if r.get("line") for x in r["line"]] + ([plot["zero"]] if "zero" in plot else [])
    return all(isinstance(x, (int, float)) and math.isfinite(x) for x in numbers) and strict(plot) is None


OUTCOME_AXES = {
    "ordinary": ({"A": [4.0, 2.0], "B": [3.0, 5.0]}, 2),
    "one large value under every agent": ({"A": [1e30], "B": [1e30]}, 2),
    "both signs at the top of the range": ({"A": [-1e308], "B": [1e308]}, 2),
    "one mean unavailable, the other 5e307": ({"A": [1e308, 1e308], "B": [1e308, 0.0]}, 1),
    "the largest value alone": ({"A": [1.7976931348623157e308]}, 1),
    "the smallest positive value alone": ({"A": [5e-324]}, 1),
}


@pytest.mark.parametrize("name", list(OUTCOME_AXES))
def test_the_outcome_figure_draws_every_finite_mean_that_remains(name):
    """Whatever finite means are left - one where the other agent's is unavailable, values too large for +-1 to
    widen the range, both ends of binary64 - the figure has a scale, every available mean is on it, and the
    table keeps every row with its counts and values."""
    by_agent, points = OUTCOME_AXES[name]
    ck = Checks(name)
    table = cost_table(by_agent)
    out, escaped = attempt(lambda: plots.outcomes({"outcomes": table}))
    ck.eq("no error escapes", escaped, None)
    group = (out or [{}])[0]
    plot = group.get("plot") or {"rows": [], "ticks": []}
    ck.eq("every available mean is drawn", len(plot["rows"]), points)
    ck.true("every coordinate and tick is finite, the figure strict JSON", bool(plot["rows"]) and drawable(plot), plot)
    ck.true("the points lie on the drawing area", all(0 <= r["cx"] <= plots.WIDTH for r in plot["rows"]),
            [r["cx"] for r in plot["rows"]])
    ck.eq("the table keeps every agent's row", [t["agent"] for t in group.get("rows", [])], list(by_agent))
    ck.eq("with its counts", [(t["n"], t["patients"]) for t in group.get("rows", [])],
          [(len(v), len(v)) for v in by_agent.values()])
    ck.done(6)


def test_an_ordinary_outcome_figure_is_drawn_as_before():
    """A control, true before and after: positions and ticks of an ordinary figure, to the last bit."""
    ck = Checks("ordinary axis")
    (group,) = plots.outcomes({"outcomes": cost_table({"A": [4.0, 2.0], "B": [3.0, 5.0], "C": [10.0, 30.0]})})
    lo, hi = 3.0 - 17.0 * 0.08, 20.0 + 17.0 * 0.08
    lw = group["plot"]["label_w"]
    x = lambda v: lw + (v - lo) / (hi - lo) * (plots.WIDTH - lw - plots.PAD)    # noqa: E731
    ck.eq("positions", [r["cx"] for r in group["plot"]["rows"]], [x(3.0), x(4.0), x(20.0)])
    ck.eq("ticks", [t["label"] for t in group["plot"]["ticks"]], ["5", "10", "15", "20"])
    (same,) = plots.outcomes({"outcomes": cost_table({"A": [2.0, 2.0], "B": [2.0, 2.0]})})
    ck.eq("one common value: the range is widened by 1 on each side", [r["cx"] for r in same["plot"]["rows"]],
          [same["plot"]["label_w"] + 0.5 * (plots.WIDTH - same["plot"]["label_w"] - plots.PAD)] * 2)
    ck.done(3)


FOREST_AXES = {"ordinary": [3.0], "the largest value": [1.7976931348623157e308], "both signs": [-1e308, 1e308],
               "the smallest positive value": [5e-324], "a large and a small one": [1e300, 1e-300]}


@pytest.mark.parametrize("name", list(FOREST_AXES))
def test_the_comparison_figure_draws_every_finite_estimate_and_leaves_the_unavailable_one_off(name):
    values, ck = FOREST_AXES[name], Checks(name)
    rows = [{"agent": str(i), "reference": "R", "difference": v} for i, v in enumerate(values)]
    rows.append({"agent": "null", "reference": "R", "difference": None, "difference_reason": SUM_BEYOND})
    fig, escaped = attempt(lambda: plots.forest(rows))
    ck.eq("no error escapes", escaped, None)
    fig = fig or {"rows": [], "ticks": [], "table": []}
    ck.eq("every finite estimate is drawn, the unavailable one is not", [r["label"] for r in fig["rows"]],
          [f"{i} - R" for i in range(len(values))])
    ck.true("every coordinate and tick is finite, the figure strict JSON", bool(fig["rows"]) and drawable(fig), fig.get("ticks"))
    ck.true("the points and the zero line lie on the drawing area",
            all(0 <= x <= plots.WIDTH for x in [r["cx"] for r in fig["rows"]] + [fig.get("zero", -1)]))
    ck.eq("the table lists all, the unavailable one as such",
          [(t["label"], t["drawn"]) for t in fig["table"]][-1:], [("null - R", False)])
    ck.done(5)


def test_an_ordinary_comparison_figure_is_drawn_as_before():
    """A control, true before and after."""
    ck = Checks("ordinary forest")
    rows = [{"agent": "a", "reference": "R", "difference": 3.0, "ci": [1.0, 6.0]},
            {"agent": "b", "reference": "R", "difference": -1.0}]
    fig = plots.forest(rows)
    lo, hi = -1.0 - 7.0 * 0.08, 6.0 + 7.0 * 0.08
    lw = fig["label_w"]
    x = lambda v: lw + (v - lo) / (hi - lo) * (plots.WIDTH - lw - plots.PAD)    # noqa: E731
    ck.eq("positions, interval, zero", ([r["cx"] for r in fig["rows"]], fig["rows"][0]["line"], fig["zero"]),
          ([x(3.0), x(-1.0)], (x(1.0), x(6.0)), x(0.0)))
    ck.eq("ticks", [t["label"] for t in fig["ticks"]], ["0", "2", "4", "6"])
    ck.done(2)


@pytest.mark.parametrize("where", ["first", "inside", "last"])
def test_a_value_that_is_not_finite_is_refused_wherever_it_stands(where):
    """min() and max() skip or keep a NaN depending on where it stands. A recorded value that is not finite is an
    analysis error (0.5.5, external reply) - the same in every position, naming the metric, the subject and the
    value; no table is returned, so nothing is read as missing. A table of finite values is untouched."""
    values = {"first": [math.nan, 3.0, 4.0], "inside": [3.0, math.nan, 4.0], "last": [3.0, 4.0, math.nan]}[where]
    position = {"first": 0, "inside": 1, "last": 2}[where]
    ck = Checks(f"NaN {where}")
    table, escaped = attempt(lambda: cost_table({"A": values, "B": [1.0, 2.0]}))
    ck.eq("no table is returned", table, None)
    ck.true("the error names the metric, the subject and the value",
            escaped is not None and "OutcomeDomainError" in escaped and f"subject {position}" in escaped
            and "non-finite outcome value nan" in escaped, escaped)
    table, escaped = attempt(lambda: cost_table({"A": [3.0, 4.0], "B": [1.0, 2.0]}))
    a, b = (table or [{}, {}])[:2]
    ck.eq("finite values: no error", escaped, None)
    ck.eq("finite values: the row as ever", (a.get("mean"), a.get("min"), a.get("max"), a.get("extrema_reason")),
          (3.5, 3.0, 4.0, None))
    ck.eq("the other agent is untouched", (b.get("mean"), b.get("min"), b.get("max"), b.get("extrema_reason")),
          (1.5, 1.0, 2.0, None))
    ck.eq("strict JSON", strict(table), None)
    out, escaped = attempt(lambda: plots.outcomes({"outcomes": table or []}))
    plot = ((out or [{}])[0].get("plot")) or {"rows": [], "ticks": []}
    ck.eq("the figure draws both agents", (escaped, [r["label"] for r in plot["rows"]]), (None, ["A", "B"]))
    ck.done(7)


@pytest.mark.parametrize("k", range(1, 10))
def test_a_figure_at_the_bottom_of_the_range_keeps_its_point_and_table(k):
    """One finite estimate of k smallest positive values beside an unavailable one, and the same as a single
    descriptive mean. The span is too small for a tick step to exist: the ticks that cannot be computed are left
    out, the point is drawn at a finite position, and the table keeps both rows."""
    q, ck = 5e-324, Checks(f"{k} smallest values")
    rows = [{"agent": "a", "reference": "R", "difference": k * q},
            {"agent": "null", "reference": "R", "difference": None, "difference_reason": SUM_BEYOND}]
    fig, escaped = attempt(lambda: plots.forest(rows))
    ck.eq("comparisons: no error escapes", escaped, None)
    fig = fig or {"rows": [], "ticks": [], "table": []}
    ck.eq("comparisons: the point is drawn", [r["label"] for r in fig["rows"]], ["a - R"])
    ck.true("comparisons: finite positions and ticks, strict JSON", bool(fig["rows"]) and drawable(fig), fig.get("ticks"))
    ck.eq("comparisons: the table keeps both rows", [(t["label"], t["drawn"]) for t in fig["table"]],
          [("a - R", True), ("null - R", False)])
    out, escaped = attempt(lambda: plots.outcomes({"outcomes": [
        {"agent": "A", "metric": "cost", "kind": "grade", "n": 1, "patients": 1, "seeds": 1, "mean": k * q,
         "ci95_seeds": None, "min": k * q, "max": k * q},
        {"agent": "B", "metric": "cost", "kind": "grade", "n": 1, "patients": 1, "seeds": 1, "mean": 0.0,
         "ci95_seeds": None, "min": 0.0, "max": 0.0}]}))
    ck.eq("outcomes: no error escapes", escaped, None)
    plot = ((out or [{}])[0].get("plot")) or {"rows": [], "ticks": []}
    ck.true("outcomes: both points drawn at finite positions", len(plot["rows"]) == 2 and drawable(plot), plot.get("ticks"))
    ck.done(6)


def test_a_confirmatory_comparison_with_an_unavailable_percentile_range_keeps_its_t_interval_unasked():
    """Thirty equal seeds of a continuous outcome, the prespecified primary of an experiment whose checks passed,
    no interval asked for: the t interval is the primary one, not marked exploratory, and the percentile range
    stands beside it with its own reason when it cannot be formed."""
    a = {s: [1.0 + (s % 5) / 10, 2.0] for s in range(30)}
    b = {s: [1.0, 1.0] for s in range(30)}
    rows, engine = ref.rows(a, b), ref.engine("grade")
    c = stats.paired(rows, engine, "A", "B", "y", primary=True, checks=on_request.passed(rows, engine))
    assert c["state"]["state"] == "confirmatory" and c["state"]["shows"]["interval"] == "primary"
    assert "exploratory" not in c and c["tested"]["method"] == "t"
    assert c["ci"][0] < c["difference"] < c["ci"][1] and c["sensitivity_ci"] is not None
    watched = on_request.paired(ref.rows(a, b), ref.engine("grade"), "A", "B", "y", **on_request.CONFIRMED)
    assert watched["interval_computed"] == c["ci"] and watched["percentile_computed"] == c["sensitivity_ci"]
    plain = stats.paired(ref.rows(a, b), ref.engine("grade"), "A", "B", "y")
    assert plain["ci"] is None and "sensitivity_ci" not in plain and plain["difference"] == c["difference"]
