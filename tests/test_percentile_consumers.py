"""The comparisons use stats.percentile_interval: SciPy's percentile bootstrap with NumPy's PCG64.

`stats.paired` - and through it `stats.compare`, the per-world and the axis comparisons - takes its percentile
interval (the reported one for binary outcomes, the sensitivity range beside a t interval) from the reviewed
function, at the level actually used, with the estimand, repetitions, batch and seed actually used, and records
them. Every expectation here is computed apart from the product: the ordered clusters from the data, the
resample indices from PCG64, the statistic by a loop. The earlier generator's numbers appear only as controls of
the retained earlier helpers.

What is not claimed here: the experiment's own field for the seed (tests/test_bootstrap_seed_field.py, S12 B2b); the
eligibility of a method still comes from the earlier validation records.
"""
import inspect
import json
import math
import random
import re

import numpy as np
import pytest

import spread_reference as ref
import on_request
from planspiel import analysis, stats, validation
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
GENERATOR = "numpy.random.Generator(numpy.random.PCG64)"
REPLICATE = "bootstrap replicate unavailable"
SIZES = (2, 8, 2, 8, 4, 3, 1, 5, 9, 2, 6, 7)
HUNDRED = [1.0] * 10 + [-1.0] * 2 + [0.0] * 88               # A minus the reference, seeds 1000 to 1099
ADJUSTED = 0.05 / 3


def unequal():
    """Twelve seeds 0..11 with unequal sizes: in the order of their text 0, 1, 10, 11, 2, ... - not numeric."""
    a = {s: [((s * 7 + i * 3) % 5) / 2 for i in range(n)] for s, n in enumerate(SIZES)}
    b = {s: [float((s + i) % 3) for i in range(n)] for s, n in enumerate(SIZES)}
    return a, b


def clusters_in_text_order(a, b):
    """(sum of the matched differences, count) per seed, seeds by their text - written apart from stats."""
    out = []
    for s in sorted(a, key=str):
        diffs = [x - y for x, y in zip(a[s], b[s])]
        if diffs:
            out.append((math.fsum(diffs), len(diffs)))
    return out


def independent(clusters, weighting, seed, reps):
    """The replicates in generated order from PCG64's index matrix and a statistic written as a loop."""
    d = np.array([x for x, _ in clusters], dtype=np.float64)
    n = np.array([x for _, x in clusters], dtype=np.float64)
    idx = np.random.Generator(np.random.PCG64(seed)).integers(0, len(clusters), (reps, len(clusters)))
    with np.errstate(all="ignore"):
        if weighting == "patient_weighted":
            return np.array([d[row].sum() / n[row].sum() for row in idx])
        return np.array([(d[row] / n[row]).sum() / len(row) for row in idx])


def linear(dist, alpha):
    lo, hi = np.percentile(dist, [100 * alpha / 2, 100 * (1 - alpha / 2)], method="linear")
    return [float(lo), float(hi)]


def within(a, b):
    """Two calculations on the same resamples: max(1e-12 |reference|, 1e-12 S), S = 1 for these unit-scale data."""
    return a is not None and all(abs(x - y) <= max(1e-12 * abs(y), 1e-12) for x, y in zip(a, b))


def paired(a, b, weighting, kind="truth", **kw):
    return attempt(lambda: confirmed_paired(ref.rows(a, b), ref.engine(kind), "A", "B", "y", estimand=weighting, **kw))


def percentile_of(c, kind):
    """Where a comparison carries its percentile interval: the computed interval of a binary outcome, the
    sensitivity range beside the t interval of a continuous one - as computed, whether or not the state shows it."""
    return c.get("percentile_computed")            # read where it is computed (on_request): shown or not


def spy(monkeypatch):
    import scipy.stats
    real, seen = scipy.stats.bootstrap, []

    def bootstrap(*args, **kw):
        before = kw["rng"].bit_generator.state
        out = real(*args, **kw)
        seen.append({"n_resamples": kw["n_resamples"], "level": kw["confidence_level"], "batch": kw["batch"],
                     "reused": kw.get("bootstrap_result") is not None,
                     "advanced": kw["rng"].bit_generator.state != before,
                     "seed_state": np.random.Generator(np.random.PCG64(0)).bit_generator.state == before,
                     "clusters": len(args[0][0])})
        return out
    monkeypatch.setattr(scipy.stats, "bootstrap", bootstrap)
    return seen


# ---------------------------------------------------------------- the comparison

@pytest.mark.parametrize("kind", ["truth", "grade"], ids=["percentile_reported", "percentile_as_sensitivity"])
@pytest.mark.parametrize("weighting", W)
def test_a_comparison_takes_its_percentile_interval_from_the_reviewed_function(weighting, kind, monkeypatch):
    """Unequal seeds, both weightings, the reported and the sensitivity path. The interval is SciPy's own, on
    the clusters in the order of the seeds' text, at the comparison's level, 2,000 resamples, batch 500, seed
    0; it equals the direct call bit for bit and the independent index-matrix calculation within the
    arithmetic limit. One call to SciPy per comparison; what the comparison says about it is recorded."""
    ck = Checks(f"comparison {weighting} {kind}")
    a, b = unequal()
    clusters = clusters_in_text_order(a, b)
    seen = spy(monkeypatch)
    c, escaped = paired(a, b, weighting, kind=kind, alpha=0.1)
    ck.eq("no error escapes", escaped, None)
    c = c or {}
    calls = list(seen)
    direct = stats.percentile_interval(clusters, weighting, 0.1, 2000, 0)
    dist = independent(clusters, weighting, 0, 2000)
    ck.eq("the interval of the direct call, bit for bit", percentile_of(c, kind), direct.interval)
    ck.true("the independent calculation on PCG64's indices, within the limit",
            within(percentile_of(c, kind), linear(dist, 0.1)), percentile_of(c, kind))
    ck.eq("one call to SciPy: 2,000 resamples at the comparison's level, batch 500, twelve clusters, from seed 0",
          [(s["n_resamples"], round(s["level"], 12), s["batch"], s["reused"], s["clusters"], s["seed_state"])
           for s in calls], [(2000, 0.9, 500, False, 12, True)])
    inf = c.get("inference") or {}
    ck.eq("recorded: generator, seed, repetitions, batch, level",
          (inf.get("generator"), inf.get("bootstrap_seed"), inf.get("reps"), inf.get("batch"), inf.get("alpha")),
          (GENERATOR, 0, 2000, 500, 0.1))
    ck.eq("recorded: the library versions", (inf.get("numpy"), inf.get("scipy")),
          (np.__version__, __import__("scipy").__version__))
    ck.eq("the earlier field name is not written into a new record", "rng_seed" in inf, False)
    ck.eq("resamples requested and failed", c.get("bootstrap"), {"requested": 2000, "failed": 0})
    ck.eq("degenerate by the common rule", c.get("degenerate"), float(dist.min()) == float(dist.max()))
    ck.eq("the estimate is the exact one, not the vectorised statistic's", c.get("difference"),
          stats.estimate(clusters, weighting))
    ck.eq("strict JSON, nothing of the raw result", attempt(lambda: json.dumps(c, allow_nan=False))[1], None)
    ck.done(11)


@pytest.mark.parametrize("weighting", W)
def test_the_earlier_and_the_new_calculation_side_by_side(weighting):
    """The same twelve clusters. The earlier helper (`cluster_bootstrap`, Python's generator, seed 0) is kept
    and gives what it gave; the comparison no longer reports it. The two intervals differ by Monte-Carlo
    variation only; neither is forced to match the other."""
    ck = Checks(f"side by side {weighting}")
    a, b = unequal()
    clusters = clusters_in_text_order(a, b)
    rng, old = random.Random(0), []
    for _ in range(2000):
        pick = [clusters[i] for i in rng.choices(range(12), k=12)]
        old.append(math.fsum(d for d, _ in pick) / math.fsum(n for _, n in pick) if weighting == "patient_weighted"
                   else math.fsum(d / n for d, n in pick) / 12)
    old.sort()
    earlier = [stats.quantile(old, 0.025), stats.quantile(old, 0.975)]
    ck.eq("the earlier helper is what it was", stats.cluster_bootstrap(clusters, weighting, 0.05, 2000), earlier)
    c, escaped = paired(a, b, weighting)
    new = linear(independent(clusters, weighting, 0, 2000), 0.05)
    ck.true("the comparison reports the PCG64 interval", escaped is None and within((c or {}).get("interval_computed"), new),
            escaped or (c or {}).get("interval_computed"))
    ck.true("which is not the earlier one", (c or {}).get("interval_computed") != earlier, earlier)
    ck.true("and lies near it", all(abs(x - y) < 0.2 for x, y in zip(new, earlier)), (new, earlier))
    ck.done(4)


def hundred_rows():
    seeds = range(1000, 1100)
    base = {s: [HUNDRED[i] == -1.0] for i, s in enumerate(seeds)}        # 0/1 outcomes whose difference is the contrast
    arm = {s: [HUNDRED[i] == 1.0] for i, s in enumerate(seeds)}
    out = []
    for name, vals in (("base", base), ("A", arm), ("C", base), ("D", base)):
        for s, v in vals.items():
            final = {"patients": {"p0": {"y": v[0]}}}
            out.append(ref.recorded({"method": "original", "agent": name, "ok": True, "config": {"seed": s},
                                     "start": final, "steps": []}))
    return out


def test_the_hundred_pairs_at_the_level_actually_used(monkeypatch):
    """Three contrasts in the primary family: the primary interval is at 1 - 0.05 / 3 and is [0.00, 0.16]; the
    same contrast per world, outside the family, is at 0.95 and is [0.02, 0.15] - on the same resamples (same
    data, order, seed), each from its own call at its own level. The earlier generator gave [0.01, 0.16]."""
    ck = Checks("hundred pairs")
    seen = spy(monkeypatch)
    res, escaped = attempt(lambda: confirmed_compare(hundred_rows(), ref.engine("flag"),
                                                 {"primary": "y", "compare": ["base", "A", "C", "D"]},
                                                 ["base", "A", "C", "D"]))
    ck.eq("no error escapes", escaped, None)
    res = res or {"primary": [{}], "primary_by_world": [{}]}
    first, world = res["primary"][0], res["primary_by_world"][0]
    ck.eq("the family's level", (first.get("inference") or {}).get("alpha"), ADJUSTED)
    ck.eq("the primary interval of A at the adjusted level", [round(x, 2) + 0.0 for x in first.get("interval_computed") or [9, 9]],
          [0.0, 0.16])
    ck.eq("the same contrast per world at 0.95", [round(x, 2) + 0.0 for x in world.get("interval_computed") or [9, 9]],
          [0.02, 0.15])
    a_calls = [s for s in seen if s["clusters"] == 100][:2]
    ck.eq("each from its own call at its own level, 2,000 resamples from seed 0",
          [(round(s["level"], 12), s["n_resamples"], s["reused"], s["seed_state"]) for s in a_calls],
          [(round(1 - ADJUSTED, 12), 2000, False, True), (0.95, 2000, False, True)])
    clusters = [(d, 1) for d in HUNDRED]
    ck.eq("historical control: the earlier helper at the adjusted level",
          [round(x, 2) for x in stats.cluster_bootstrap(clusters, "patient_weighted", ADJUSTED, 2000)], [0.01, 0.16])
    ck.done(6)


@pytest.mark.parametrize("weighting", W)
def test_the_seed_actually_used_is_passed_and_recorded(weighting, monkeypatch):
    """The default is the analysis default, 0. A seed given at the statistical boundary - `paired`'s argument,
    or `bootstrap_seed` in a mapping passed to `compare` - is checked, used and recorded. It must be a
    non-negative integer, not a boolean. An experiment sets it through its
    typed analysis since S12 B2b (tests/test_bootstrap_seed_field.py); at B2a the model had no such field and
    this test said so - that one expectation is replaced, the count of checks is the same."""
    ck = Checks(f"seed {weighting}")
    a, b = unequal()
    clusters = clusters_in_text_order(a, b)
    c7, escaped = paired(a, b, weighting, bootstrap_seed=7)
    ck.eq("no error escapes", escaped, None)
    c7 = c7 or {}
    ck.eq("seed 7: the direct call's interval", c7.get("interval_computed"),
          stats.percentile_interval(clusters, weighting, 0.05, 2000, 7).interval)
    ck.eq("seed 7 is recorded", (c7.get("inference") or {}).get("bootstrap_seed"), 7)
    c0, _ = paired(a, b, weighting)
    ck.true("it is another interval than seed 0's", (c0 or {}).get("interval_computed") != c7.get("interval_computed"))
    mapping = {"estimand": weighting, "bootstrap_seed": 7}
    used, real = [], stats.percentile_interval

    def watched(*args, **kw):                 # the seed each comparison of the mapping draws with, where it is used
        found = real(*args, **kw)
        used.append((kw.get("seed", args[4] if len(args) > 4 else None), found.interval))
        return found
    monkeypatch.setattr(stats, "percentile_interval", watched)
    res, escaped = attempt(lambda: confirmed_compare(ref.rows(a, b), ref.engine("grade"), mapping, ["B", "A"]))
    monkeypatch.setattr(stats, "percentile_interval", real)
    got = ((res or {}).get("exploratory") or [{}])[0]
    ck.eq("a mapping with bootstrap_seed: used and recorded in every comparison",
          (escaped, [list(i) for s, i in used if s == 7][:1], [s for s, _ in used if s != 7],
           (got.get("inference") or {}).get("bootstrap_seed")),
          (None, [c7.get("interval_computed")], [], 7))
    res0, _ = attempt(lambda: confirmed_compare(ref.rows(a, b), ref.engine("grade"), {"estimand": weighting}, ["B", "A"]))
    ck.eq("a mapping without it: the analysis default 0",
          ((((res0 or {}).get("exploratory") or [{}])[0]).get("inference") or {}).get("bootstrap_seed"), 0)
    seen = spy(monkeypatch)
    for label, bad in (("a boolean", True), ("negative", -1), ("a float", 1.0), ("a string", "3"), ("None given", None)):
        r, refused = paired(a, b, weighting, bootstrap_seed=bad)
        ck.true(f"{label}: refused before anything is drawn",
                refused is not None and refused.startswith("ValueError") and "seed" in refused, refused or "accepted")
        r, refused = attempt(lambda: confirmed_compare(ref.rows(a, b), ref.engine("grade"),
                                                   {"estimand": weighting, "bootstrap_seed": bad}, ["B", "A"]))
        ck.true(f"{label} in a mapping: refused", refused is not None and refused.startswith("ValueError")
                and "seed" in refused, refused or "accepted")
    ck.eq("nothing reached SciPy", seen, [])
    from planspiel.experiment import Analysis
    ck.eq("the experiment model has the field (replaces the B2a expectation that it had none)",
          "bootstrap_seed" in Analysis.model_fields, True)
    ck.done(18)


@pytest.mark.parametrize("kind", ["grade", "truth"], ids=["t_primary", "percentile_primary"])
@pytest.mark.parametrize("weighting", W)
def test_failed_resamples_are_counted_from_pcg64(weighting, kind):
    """One value of 5e307 among 39 zeros, forty seeds. With PCG64 (seed 0) 39 of 2,000 resamples select that
    seed at least four times and cannot be summed; with the earlier generator it was 35. The interval that
    needs the distribution is unavailable with the count and the reason; nothing is removed or redrawn; the
    estimate, the t interval and the seed count stay."""
    ck = Checks(f"failed draws {weighting} {kind}")
    a = {s: [5e307 if s == 0 else 0.0] for s in range(40)}
    b = {s: [0.0] for s in range(40)}
    position = sorted(a, key=str).index(0)
    idx = np.random.Generator(np.random.PCG64(0)).integers(0, 40, (2000, 40))
    failed = int(((idx == position).sum(axis=1) >= 4).sum())
    ck.eq("counted from PCG64's indices", failed, 39)
    c, escaped = paired(a, b, weighting, kind=kind)
    ck.eq("no error escapes", escaped, None)
    c = c or {}
    ck.eq("requested and failed", c.get("bootstrap"), {"requested": 2000, "failed": failed})
    ck.eq("no percentile interval, with the reason",
          (percentile_of(c, kind), c.get("percentile_reason_computed") if kind == "grade" else c.get("interval_reason")),
          (None, REPLICATE))
    ck.eq("degenerate is not claimed", c.get("degenerate"), False)
    ck.eq("the estimate and the seed count stay", (c.get("difference"), c.get("seeds")), (5e307 / 40, 40))
    if kind == "grade":
        ck.true("the t interval stays", c.get("interval_computed") is not None and c.get("interval_reason") is None,
                c.get("interval_reason"))
    else:
        ck.eq("no preference, no zero width", (c.get("favours", 0), c.get("zero_width")), (None, False))
    old = stats.bootstrap_details(clusters_in_text_order(a, b), weighting, 2000)
    ck.eq("historical control: the earlier helper still counts 35", (old["failed"], old["distribution"]), (35, None))
    ck.eq("strict JSON", attempt(lambda: json.dumps(c, allow_nan=False))[1], None)
    ck.done(9)


def test_degenerate_is_the_common_rule_not_first_against_last(monkeypatch):
    """Five seeds with contrasts 0, 0, 1, 1, 1 and seed 1: the first and the last replicate in generated order
    are both 0.8 while the replicates differ. Not degenerate; the interval is [0.2, 1.0]."""
    ck = Checks("first and last")
    a = {s: [v] for s, v in enumerate((0.0, 0.0, 1.0, 1.0, 1.0))}
    b = {s: [0.0] for s in range(5)}
    raw = independent([(v[0], 1) for v in a.values()], "patient_weighted", 1, 2000)
    ck.eq("the trap: first and last replicate equal, the replicates not", (float(raw[0]), float(raw[-1]),
                                                                          float(raw.min()) == float(raw.max())),
          (0.8, 0.8, False))
    c, escaped = paired(a, b, "patient_weighted", bootstrap_seed=1, exploratory_intervals=True)
    c = c or {}
    ck.eq("not degenerate, [0.2, 1.0]", (escaped, c.get("degenerate"), c.get("interval_computed")), (None, False, [0.2, 1.0]))
    same = {s: [0.5] * (1 + s % 2) for s in range(12)}
    c, escaped = paired(same, {s: [0.0] * (1 + s % 2) for s in range(12)}, "patient_weighted")
    c = c or {}
    ck.eq("every replicate equal: degenerate, the ends coincide", (escaped, c.get("degenerate"), c.get("interval_computed")),
          (None, True, [0.5, 0.5]))
    ck.done(3)


@pytest.mark.parametrize("kind", ["grade", "truth"])
def test_what_the_function_reports_is_what_the_comparison_reports(kind, monkeypatch):
    """A control of the connection itself: a result the function could return - an end that is not finite
    after interpolation; finite ends that coincide while the replicates differ - is reported as it is. The
    function is replaced here by a stand-in that returns a labelled, constructed result."""
    ck = Checks(f"stand-in {kind}")
    a, b = unequal()
    settings = {"generator": GENERATOR, "seed": 0, "reps": 2000, "batch": 500, "alpha": 0.05,
                "estimand": "patient_weighted", "numpy": "constructed", "scipy": "constructed",
                "method": "constructed", "reused": False}

    def stand_in(**fields):
        base = {"interval": None, "linear_endpoints": None, "distribution_sorted": None, "degenerate": False,
                "zero_width": False, "reason": None, "seeds": 12, "requested": 2000, "failed": 0,
                "settings": settings, "raw": object()}
        return lambda *args, **kw: stats.PercentileResult(**{**base, **fields})

    monkeypatch.setattr(stats, "percentile_interval", stand_in(reason="quantile not finite",
                                                               distribution_sorted=[-1.0, 1.0]))
    c, escaped = paired(a, b, "patient_weighted", kind=kind)
    c = c or {}
    ck.eq("an end that is not finite: no percentile interval, the reason",
          (escaped, percentile_of(c, kind), c.get("percentile_reason_computed") if kind == "grade" else c.get("interval_reason")),
          (None, None, "quantile not finite"))
    monkeypatch.setattr(stats, "percentile_interval", stand_in(interval=[0.25, 0.25], linear_endpoints=[0.25, 0.25],
                                                               distribution_sorted=[0.0, 0.25, 0.5], zero_width=True))
    c, escaped = paired(a, b, "patient_weighted", kind=kind, exploratory_intervals=True)
    c = c or {}
    ck.eq("coincident finite ends, replicates differ: the interval, not degenerate",
          (escaped, percentile_of(c, kind), c.get("degenerate")), (None, [0.25, 0.25], False))
    if kind == "truth":
        ck.eq("zero width only if the interval is reported (the tested conditions may withhold it); no preference",
              (c.get("zero_width"), c.get("favours", 0)), (c.get("ci") == [0.25, 0.25], None))
    else:
        ck.true("the t interval is the reported one and has a width", c.get("zero_width") is False, c.get("zero_width"))
    ck.eq("strict JSON, the raw object is not in the result", attempt(lambda: json.dumps(c, allow_nan=False))[1], None)
    ck.done(4)


def test_fresh_and_earlier_records_both_render():
    """A fresh comparison names the generator and the seed in its inference block; a record written before
    this step has `rng_seed` and no generator. The report's lines are produced for both, and the earlier
    record is not rewritten."""
    ck = Checks("render")
    a, b = unequal()
    fresh, escaped = attempt(lambda: confirmed_compare(ref.rows(a, b), ref.engine("grade"), {"primary": "y"}, ["B", "A"]))
    ck.eq("no error escapes", escaped, None)
    fresh = fresh or {"primary": [{}]}
    old = json.loads(json.dumps(fresh))
    for c in old["primary"] + old["exploratory"] + old["primary_by_world"]:
        c["inference"] = {"method": "percentile bootstrap over seeds", "reps": 2000, "rng_seed": 0,
                          "alpha": c["inference"]["alpha"],
                          "quantile": "linear interpolation between order statistics (Hyndman-Fan type 7)"}
    before = json.dumps(old, sort_keys=True)
    for label, record in (("fresh", fresh), ("earlier", old)):
        text, escaped = attempt(lambda: "\n".join(stats.lines(record, {"primary": "y"})))
        ck.true(f"{label}: the lines are produced", escaped is None and bool(text) and "nan" not in (text or "").lower(),
                escaped)
    ck.eq("the earlier record is as it was", json.dumps(old, sort_keys=True), before)
    ck.eq("the fresh record names the generator", (fresh["primary"][0].get("inference") or {}).get("generator"), GENERATOR)
    ck.done(5)


# ---------------------------------------------------------------- inventory

CONSUMERS_STATS = ("paired",)


def test_the_comparison_does_not_call_the_earlier_bootstrap():
    """`paired` reaches the percentile interval only through `percentile_interval`; the earlier helpers stay
    in the module for the comparison of the two generators and as independent controls."""
    ck = Checks("inventory stats")
    for name in CONSUMERS_STATS:
        # the function that does the work: since S12 G6 the public one admits its rows and delegates to `_name`
        body = inspect.getsource(getattr(stats, "_" + name, getattr(stats, name)))
        ck.true(f"stats.{name} calls percentile_interval", "percentile_interval(" in body)
        for old in ("bootstrap_details(", "bootstrap_distribution(", "cluster_bootstrap("):
            ck.true(f"stats.{name} does not call {old[:-1]}", old not in body)
    for kept in ("bootstrap_details", "bootstrap_distribution", "cluster_bootstrap", "bca_interval"):
        ck.true(f"stats.{kept} is kept", callable(getattr(stats, kept, None)))
    ck.done(4 * len(CONSUMERS_STATS) + 4)


# ---------------------------------------------------------------- the descriptive interval of each policy

CASES = ref.cases()
FIXED, SHIFTED = "equal_means.7_of_10.63_of_90", "equal_means.shifted_reference"
DESCRIPTIVE = {"estimand": "patient_weighted", "alpha": 0.05, "reps": 2000, "bootstrap_seed": 0, "batch": 500}


def policy_clusters(by_seed, order):
    """(sum, count) per seed of one policy's own values, seeds in the named order - apart from stats."""
    keys = sorted(by_seed, key=str) if order == "lexical" else sorted(by_seed)
    return [(math.fsum(by_seed[s]), len(by_seed[s])) for s in keys if by_seed[s]]


def reference_interval(clusters, alpha=0.05, reps=2000, seed=0):
    """The index-matrix reference: PCG64(seed), the subject-weighted ratio, SciPy's level convention (the
    linear percentile at alpha / 2 and 1 - alpha / 2), rounded as the descriptive table rounds."""
    return [round(x, 4) for x in linear(independent(clusters, "patient_weighted", seed, reps), alpha)]


def table_of(case, kind="grade"):
    rows = ref.rows(case["a"], case["b"])
    table, escaped = attempt(lambda: analysis.outcomes(rows, ref.engine(kind)))
    return {t["agent"]: t for t in table or []}, escaped


def watch(monkeypatch):
    """Every call the descriptive table makes to the reviewed function: its clusters and settings."""
    real, seen = stats.percentile_interval, []

    def percentile_interval(clusters, estimand="patient_weighted", alpha=0.05, reps=stats.BOOTSTRAP,
                            seed=stats.RNG_SEED, batch=500, reuse=None):
        seen.append({"clusters": list(clusters), "estimand": estimand, "alpha": alpha, "reps": reps,
                     "bootstrap_seed": seed, "batch": batch, "reuse": reuse})
        return real(clusters, estimand, alpha, reps, seed, batch, reuse)
    monkeypatch.setattr(stats, "percentile_interval", percentile_interval)
    return seen


@pytest.mark.parametrize("name", [FIXED, SHIFTED], ids=["fixed_baseline", "shifted_baseline"])
def test_each_policys_interval_against_the_independent_index_reference(name, monkeypatch):
    """7 of 10 and 63 of 90 against a fixed and against a shifted reference: the contrast is 7/10 in every
    seed, so its spread between seeds is zero. Each policy's own interval is the reviewed function's on that
    policy's own clusters - in the order production passes them, which is measured here and is the order of
    the seeds' text - with the table's own settings (subject-weighted, 95 %, 2,000 resamples, seed 0, batch
    500), and equals the independent index-matrix reference. The numeric order is run as a separate control."""
    ck = Checks(f"per policy {name}")
    case = CASES[name]
    seen = watch(monkeypatch)
    table, escaped = table_of(case)
    ck.eq("no error escapes", escaped, None)
    calls = list(seen)
    ck.eq("one call per policy, with the table's own settings",
          [{k: c[k] for k in DESCRIPTIVE} for c in calls], [DESCRIPTIVE, DESCRIPTIVE])
    ck.eq("no reuse", [c["reuse"] for c in calls], [None, None])
    for agent, arm, call in (("A", "a", calls[0] if calls else {}), ("B", "b", calls[1] if len(calls) > 1 else {})):
        lexical, numeric = policy_clusters(case[arm], "lexical"), policy_clusters(case[arm], "numeric")
        ck.eq(f"{agent}: the order production passes is the order of the seeds' text", call.get("clusters"), lexical)
        got = (table.get(agent) or {}).get("ci95_seeds")
        ck.eq(f"{agent}: the independent reference in that order", got, reference_interval(lexical))
        control = stats.percentile_interval(numeric, "patient_weighted", 0.05, 2000, 0)
        ck.eq(f"{agent}: numeric order, a separate control, against its own reference",
              [round(x, 4) for x in control.interval], reference_interval(numeric))
    if name == FIXED:
        ck.eq("fixed baseline: A is [0.7, 0.7] and B is [0, 0] with any generator",
              (table["A"]["ci95_seeds"], table["B"]["ci95_seeds"]), ([0.7, 0.7], [0.0, 0.0]))
    else:
        ck.true("shifted baseline: both intervals have a width, B's is A's lowered by 0.7",
                table["A"]["ci95_seeds"][0] < table["A"]["ci95_seeds"][1]
                and [round(x - 0.7, 4) for x in table["A"]["ci95_seeds"]] == table["B"]["ci95_seeds"],
                (table["A"]["ci95_seeds"], table["B"]["ci95_seeds"]))
    old = [[round(x, 4) for x in stats.cluster_bootstrap(policy_clusters(case[arm], "lexical"), "patient_weighted",
                                                           0.05, 2000)] for arm in ("a", "b")]
    ck.eq("historical control: the earlier helper's endpoints, which are not expectations of this step", old,
          [[0.7, 0.7], [0.0, 0.0]] if name == FIXED else [[1.3385, 2.0601], [0.6385, 1.3601]])
    ck.done(11)


def test_a_policys_interval_never_uses_the_spread_of_a_contrast(monkeypatch):
    """The invariant of K5 as E5 states it: there is no switch. Policy A's interval is the same to the last
    bit whether its contrast with B has zero spread (B shifted with A) or a positive one (B varied on its own):
    the per-policy routine receives A's own values only. The routine's source does not touch the spread."""
    ck = Checks("invariant")
    case = CASES[SHIFTED]
    zero, _ = table_of(case)
    varied = {"a": case["a"], "b": {s: [float(s % 5)] * len(v) for s, v in case["b"].items()}}
    positive, _ = table_of(varied)
    c_zero = confirmed_paired(ref.rows(case["a"], case["b"]), ref.engine(), "A", "B", "y")
    c_pos = confirmed_paired(ref.rows(varied["a"], varied["b"]), ref.engine(), "A", "B", "y")
    ck.eq("the two contrasts: zero spread and positive spread", (c_zero["between_seed_spread"], c_pos["between_seed_spread"]),
          ("zero", "positive"))
    ck.eq("A's interval is the same under both", zero["A"]["ci95_seeds"], positive["A"]["ci95_seeds"])
    ck.true("and it has a width", zero["A"]["ci95_seeds"][0] < zero["A"]["ci95_seeds"][1], zero["A"]["ci95_seeds"])
    body = inspect.getsource(analysis.outcomes) + inspect.getsource(analysis.seed_interval_details)
    for word in ("spread(", "t_details(", "t_interval(", "between_seed_spread", "favours"):
        ck.true(f"the per-policy routine does not use {word}", word not in body)
    for old in ("cluster_bootstrap(", "bootstrap_distribution(", "bootstrap_details("):
        ck.true(f"nor the earlier {old[:-1]}", old not in body)
    ck.true("it calls the reviewed function", "percentile_interval(" in body)
    ck.done(12)


def test_the_descriptive_helper_keeps_its_own_defaults_and_respects_what_it_is_given(monkeypatch):
    """`seed_interval` is the subject-weighted mean's interval at 95 % with 2,000 resamples and seed 0 unless
    told otherwise; given repetitions and a level, it uses them. It is never given a comparison's estimand,
    adjusted level or seed. The table's settings are available once, beside the table."""
    ck = Checks("helper")
    case = CASES[SHIFTED]
    values = [(v, s) for s, vals in case["a"].items() for v in vals]
    lexical = policy_clusters(case["a"], "lexical")
    ck.eq("defaults", analysis.seed_interval(values), reference_interval(lexical))
    ck.eq("given 500 resamples at 90 %", analysis.seed_interval(values, 500, 0.1), reference_interval(lexical, 0.1, 500))
    ck.eq("fewer than two seeds: no interval, no reason", analysis.seed_interval_details([(1.0, 0), (2.0, 0)]), (None, None))
    seen = watch(monkeypatch)
    rows = ref.rows(case["a"], case["b"])
    res, escaped = attempt(lambda: confirmed_compare(rows, ref.engine(), {"estimand": "seed_weighted", "alpha": 0.01,
                                                                      "bootstrap_seed": 7, "bootstrap": 400}, ["B", "A"]))
    comparison_calls = len(seen)
    table, _ = attempt(lambda: analysis.outcomes(rows, ref.engine()))
    ck.eq("the comparison used its own settings", (escaped, [(c["estimand"], c["alpha"], c["reps"], c["bootstrap_seed"])
                                                             for c in seen[:comparison_calls]]),
          (None, [("seed_weighted", 0.01, 400, 7)]))
    ck.eq("the table used its own", [{k: c[k] for k in DESCRIPTIVE} for c in seen[comparison_calls:]],
          [DESCRIPTIVE, DESCRIPTIVE])
    got, escaped = attempt(lambda: analysis.outcomes_with_settings(rows, ref.engine()))
    table2, settings = got or (None, {})
    ck.eq("the table is the same list", (escaped, table2), (None, table))
    ck.eq("its settings, once", {k: settings.get(k) for k in ("generator", *DESCRIPTIVE, "numpy", "scipy")},
          {"generator": GENERATOR, **DESCRIPTIVE, "numpy": np.__version__, "scipy": __import__("scipy").__version__})
    ck.eq("strict JSON", attempt(lambda: json.dumps([table2, settings], allow_nan=False))[1], None)
    ck.done(8)


def test_a_confirmatory_comparison_reports_the_percentile_interval_it_computed_unasked():
    """One hundred seeds of a binary outcome, the prespecified primary of an experiment whose checks passed, and
    no interval asked for: the interval is the primary one - not marked exploratory - and it is the interval of
    the reviewed function on the same clusters at the same level."""
    rows = hundred_rows()
    res = stats.compare(rows, ref.engine("flag"), {"compare": ["base", "A"], "primary": "y", "bootstrap": 2000},
                        ["base", "A"], checks=on_request.passed(rows, ref.engine("flag")))
    (c,) = res["primary"]
    assert c["state"]["state"] == "confirmatory" and c["state"]["shows"]["interval"] == "primary"
    assert "exploratory" not in c and c["tested"]["state"] == "within"
    direct = stats.percentile_interval([(v, 1) for v in HUNDRED], "patient_weighted", 0.05, 2000, 0)
    assert c["ci"] == list(direct.interval)
    plain = stats.compare(rows, ref.engine("flag"), {"compare": ["base", "A"], "primary": "y", "bootstrap": 2000},
                          ["base", "A"])["primary"][0]
    assert plain["ci"] is None and plain["difference"] == c["difference"]
