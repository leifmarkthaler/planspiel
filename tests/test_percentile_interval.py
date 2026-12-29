"""stats.percentile_interval: the percentile bootstrap over seeds on SciPy with NumPy's PCG64.

A function of its own in this step: no comparison, report or benchmark calls it yet, and the existing bootstrap
(`stats.bootstrap_distribution`, Python's generator) is what they keep using. It resamples seed totals and seed
sizes together, drops seeds without subjects before counting, evaluates the statistic on whole batches, and
returns the interval at the level asked for, the distribution as a sorted list, the two separate flags
(degenerate: every replicate equal; zero width: the two ends coincide), and its settings. The raw SciPy result
is kept only so that the same resamples can serve another confidence level without a new draw; it never goes
into what is saved. A distribution with a replicate that is not finite is not valid: no interval is taken from
the rest, however finite the two nominal quantiles look.

Every expected value is worked out here, independently: the resample indices from PCG64 directly, the statistic
written a second way, NumPy's linear percentile.
"""
import hashlib
import json
import math
import os
import random
import struct
import subprocess
import sys

import numpy as np
import pytest

import spread_reference as ref
from planspiel import stats
from spread_reference import Checks, attempt

W = ref.WEIGHTINGS
HAVE = hasattr(stats, "percentile_interval")
UNEQUAL = [(1.0, 2), (-3.0, 8), (0.0, 2), (-2.0, 8), (1.0, 4), (2.5, 3), (0.0, 1), (-1.0, 5), (4.0, 9), (0.5, 2),
           (-0.5, 6), (3.0, 7)]
FIVE = [(0.0, 1), (0.0, 1), (1.0, 1), (1.0, 1), (1.0, 1)]
HUNDRED = [(1.0, 1)] * 10 + [(-1.0, 1)] * 2 + [(0.0, 1)] * 88          # A minus base, seeds 1000 to 1099 in order
ADJUSTED = 0.05 / 3


def digest(values):
    """SHA-256 over the big-endian binary64 bytes of the values, in the given order."""
    h = hashlib.sha256()
    for v in values:
        h.update(struct.pack(">d", float(v)))
    return h.hexdigest()


def independent(clusters, weighting, seed, reps):
    """The replicates in generated order, from the resample indices PCG64 gives and a statistic written apart
    from the function's: per replicate a Python loop over its rows."""
    use = [(d, n) for d, n in clusters if n > 0]
    d = np.array([x for x, _ in use], dtype=np.float64)
    n = np.array([x for _, x in use], dtype=np.float64)
    idx = np.random.Generator(np.random.PCG64(seed)).integers(0, len(use), (reps, len(use)))
    with np.errstate(all="ignore"):
        if weighting == "patient_weighted":
            return np.array([d[row].sum() / n[row].sum() for row in idx])
        return np.array([(d[row] / n[row]).sum() / len(row) for row in idx])


def linear(dist, alpha):
    lo, hi = np.percentile(dist, [100 * alpha / 2, 100 * (1 - alpha / 2)], method="linear")
    return [float(lo), float(hi)]


def within(a, b):
    """The arithmetic limit for two calculations on the same resamples: max(1e-12 |reference|, 1e-12)."""
    return all(abs(x - y) <= max(1e-12 * abs(y), 1e-12) for x, y in zip(a, b))


def call(clusters, weighting="patient_weighted", alpha=0.05, reps=2000, seed=0, **kw):
    if not HAVE:
        return None, "stats.percentile_interval does not exist"
    return attempt(lambda: stats.percentile_interval(clusters, weighting, alpha, reps, seed, **kw))


def need(ck):
    """The one check a missing function fails; every numerical check after it has then not been made."""
    if not ck.true("stats.percentile_interval exists", HAVE):
        ck.done(ck.n)


# ---------------------------------------------------------------- controls of the expectations themselves

def test_the_expected_values_of_the_hundred_pair_case():
    """A control, true before and after, of the reference: 100 paired outcomes, difference 0.08; with the same
    2,000 resamples (PCG64 seed 0) the interval is [0.02, 0.15] at 95 % and [0.00, 0.16] at the level of three
    contrasts. The input and both orders of the distribution have fixed digests."""
    ck = Checks("reference, 100 pairs")
    dist = independent(HUNDRED, "patient_weighted", 0, 2000)
    ck.eq("the input", digest([d for d, _ in HUNDRED]), "f69d29eeb353b3107f98c7a04aeb2b6c8f35ff20fbb2d73596cc3d4b8e52d7be")
    ck.eq("the difference", sum(d for d, _ in HUNDRED) / 100, 0.08)
    ck.eq("the distribution, generated order", digest(dist), "352ee34f2c8663f53ed3884c77c7509e293bd93e9cb26736cae2b6d62e8d9082")
    ck.eq("the distribution, sorted", digest(sorted(dist)), "7f2e19876fb63730a47835e6f42624fd8972bdfe014c916c2b381b88eb620984")
    ck.eq("95 %", [round(x, 2) for x in linear(dist, 0.05)], [0.02, 0.15])
    ck.eq("98 1/3 %", [round(x, 2) + 0.0 for x in linear(dist, ADJUSTED)], [0.0, 0.16])
    ck.done(6)


@pytest.mark.parametrize("seed", [1, 0])
def test_the_expected_values_of_the_five_cluster_case(seed):
    """A control, true before and after: two clusters of 0 and three of 1. Interval [0.2, 1.0] by the percentile
    and by BCa on the sorted distribution; not degenerate - although with seed 1 the first and the last
    replicate in generated order are both 0.8, which a comparison of the two ends of an unsorted list would
    take for 'every replicate equal'."""
    ck = Checks(f"reference, five clusters, seed {seed}")
    dist = independent(FIVE, "patient_weighted", seed, 2000)
    ck.eq("percentile interval", linear(dist, 0.05), [0.2, 1.0])
    ck.eq("BCa on the sorted copy", stats.bca_interval(FIVE, "patient_weighted", 0.05, dist=sorted(float(x) for x in dist)),
          [0.2, 1.0])
    ck.eq("not every replicate is equal", (float(dist.min()), float(dist.max())), (0.0, 1.0))
    if seed == 1:
        ck.eq("the trap: first and last in generated order", (float(dist[0]), float(dist[-1])), (0.8, 0.8))
    ck.done(4 if seed == 1 else 3)


# ---------------------------------------------------------------- the function against the independent calculation

@pytest.mark.parametrize("reps", [2000, 777])
@pytest.mark.parametrize("weighting", W)
def test_the_resamples_are_pcg64s_and_the_statistic_is_the_estimand(weighting, reps):
    """Unequal seed sizes, whole and partial batches (777 = 500 + 277): the replicates, in generated order, are
    the independent ones to the last bit; the sorted copy is a Python list of floats; the interval is SciPy's own,
    within the arithmetic limit of NumPy's linear percentile and finite."""
    ck = Checks(f"indices {weighting} {reps}")
    need(ck)
    r, escaped = call(UNEQUAL, weighting, 0.05, reps, 7)
    ck.eq("no error escapes", escaped, None)
    want = independent(UNEQUAL, weighting, 7, reps)
    raw = np.asarray(r.raw.bootstrap_distribution)
    ck.eq("the replicates in generated order", digest(raw), digest(want))
    ck.eq("their number", (len(raw), r.requested, r.failed), (reps, reps, 0))
    ck.eq("the sorted copy", r.distribution_sorted, sorted(float(x) for x in want))
    ck.true("it is a list of Python floats", type(r.distribution_sorted) is list and all(type(x) is float for x in r.distribution_sorted))
    ck.eq("the interval is the raw result's, unmodified", r.interval,
          [float(r.raw.confidence_interval.low), float(r.raw.confidence_interval.high)])
    ck.true("within the limit of NumPy's linear percentile", within(r.interval, linear(want, 0.05)), (r.interval, linear(want, 0.05)))
    ck.true("finite, lower below upper", all(map(math.isfinite, r.interval)) and r.interval[0] < r.interval[1], r.interval)
    ck.eq("flags, reason", (r.degenerate, r.zero_width, r.reason), (False, False, None))
    ck.done(10)


@pytest.mark.parametrize("weighting", W)
def test_the_batch_changes_nothing(weighting):
    ck = Checks(f"batch {weighting}")
    need(ck)
    ck.eq("the default batch", stats.BATCH, 500)
    base, _ = call(UNEQUAL, weighting, 0.05, 2000, 3)
    for batch in (23, 500, 1999, 2000):
        r, escaped = call(UNEQUAL, weighting, 0.05, 2000, 3, batch=batch)
        ck.eq(f"batch {batch}: the same replicates, the same interval, the batch recorded",
              (escaped, digest(r.raw.bootstrap_distribution), r.interval, r.settings["batch"]),
              (None, digest(base.raw.bootstrap_distribution), base.interval, batch))
    ck.done(6)


def test_seeds_without_subjects_are_dropped_before_counting():
    ck = Checks("zero counts")
    need(ck)
    padded = [(0.0, 0)] + UNEQUAL[:5] + [(9.9, 0)] + UNEQUAL[5:] + [(0.0, 0)]
    a, _ = call(UNEQUAL)
    b, escaped = call(padded)
    ck.eq("no error escapes", escaped, None)
    ck.eq("the same replicates and interval", (digest(b.raw.bootstrap_distribution), b.interval),
          (digest(a.raw.bootstrap_distribution), a.interval))
    ck.eq("contributing seeds", (a.seeds, b.seeds), (12, 12))
    one, e1 = call([(1.0, 2), (0.0, 0), (0.0, 0)])
    none, e0 = call([(0.0, 0)])
    ck.eq("one contributing seed: no interval, the reason, the count",
          (e1, one.interval, one.reason, one.seeds, one.raw), (None, None, ref.FEW, 1, None))
    ck.eq("none: the same reason, count 0", (e0, none.interval, none.reason, none.seeds), (None, None, ref.FEW, 0))
    ck.eq("neither is degenerate or of zero width", (one.degenerate, one.zero_width, none.degenerate, none.zero_width),
          (False,) * 4)
    ck.done(7)


def test_the_callers_data_and_the_shared_generators_are_left_alone():
    ck = Checks("no side effects")
    need(ck)
    clusters = [tuple(c) for c in UNEQUAL]
    before = [tuple(c) for c in clusters]
    py, npy = random.getstate(), np.random.get_state()
    r, _ = call(clusters, "seed_weighted", 0.1, 500, 11)
    again, _ = call(clusters, "seed_weighted", 0.1, 500, 11)
    ck.eq("the caller's clusters", clusters, before)
    ck.eq("Python's shared generator", random.getstate(), py)
    ck.true("NumPy's shared generator", all(np.array_equal(x, y) for x, y in zip(np.random.get_state(), npy)))
    ck.eq("the same call gives the same result", (again.interval, again.distribution_sorted), (r.interval, r.distribution_sorted))
    ck.done(5)


# ---------------------------------------------------------------- the level asked for; reuse at another level

def test_the_hundred_pairs_at_both_levels():
    ck = Checks("100 pairs")
    need(ck)
    plain, e1 = call(HUNDRED, "patient_weighted", 0.05, 2000, 0)
    adjusted, e2 = call(HUNDRED, "patient_weighted", ADJUSTED, 2000, 0)
    ck.eq("no error escapes", (e1, e2), (None, None))
    ck.eq("95 %", [round(x, 2) for x in plain.interval], [0.02, 0.15])
    ck.eq("98 1/3 %: the level asked for, not the default", [round(x, 2) + 0.0 for x in adjusted.interval], [0.0, 0.16])
    for label, r in (("95 %", plain), ("98 1/3 %", adjusted)):
        ck.eq(f"{label}: the distribution, generated order", digest(r.raw.bootstrap_distribution),
              "352ee34f2c8663f53ed3884c77c7509e293bd93e9cb26736cae2b6d62e8d9082")
        ck.eq(f"{label}: the distribution, sorted", digest(r.distribution_sorted),
              "7f2e19876fb63730a47835e6f42624fd8972bdfe014c916c2b381b88eb620984")
    ck.eq("the two levels are recorded", (plain.settings["alpha"], adjusted.settings["alpha"]), (0.05, ADJUSTED))
    reused, e3 = call(HUNDRED, "patient_weighted", ADJUSTED, 2000, 0, reuse=plain)
    ck.eq("reused at the other level: the fresh result, bit for bit",
          (e3, reused.interval, reused.distribution_sorted == adjusted.distribution_sorted), (None, adjusted.interval, True))
    ck.done(10)


@pytest.mark.parametrize("seed", [1, 0])
def test_the_five_clusters(seed):
    ck = Checks(f"five clusters, seed {seed}")
    need(ck)
    r, escaped = call(FIVE, "patient_weighted", 0.05, 2000, seed, batch=500)
    ck.eq("no error escapes", escaped, None)
    ck.eq("the percentile interval", r.interval, [0.2, 1.0])
    ck.eq("BCa on the sorted copy", stats.bca_interval(FIVE, "patient_weighted", 0.05, dist=r.distribution_sorted), [0.2, 1.0])
    ck.eq("degenerate, zero width", (r.degenerate, r.zero_width), (False, False))
    raw = [float(x) for x in r.raw.bootstrap_distribution]
    ck.eq("the degeneracy rule is the minimum against the maximum", (stats.degenerate(raw), stats.degenerate(r.distribution_sorted),
                                                                    stats.degenerate([0.5, 0.5, 0.5]), stats.degenerate([0.5])),
          (False, False, True, True))
    if seed == 1:
        ck.eq("the trap: first and last in generated order are equal", (raw[0], raw[-1]), (0.8, 0.8))
    ck.done(7 if seed == 1 else 6)


def test_a_result_is_reused_only_for_another_level_of_the_same_resamples():
    """Reuse draws nothing: the replicates are the first call's, and the result is the fresh one at that level.
    Anything else that differs - a value, the order, the weighting, the number of resamples, the batch, the
    seed - is refused, as is an object that is not a result of this function."""
    ck = Checks("reuse")
    need(ck)
    first, _ = call(UNEQUAL, "patient_weighted", 0.05, 2000, 5)
    kept = digest(first.raw.bootstrap_distribution)
    py, npy = random.getstate(), np.random.get_state()
    reused, escaped = call(UNEQUAL, "patient_weighted", 0.01, 2000, 5, reuse=first)
    fresh, _ = call(UNEQUAL, "patient_weighted", 0.01, 2000, 5)
    ck.eq("no error escapes", escaped, None)
    ck.eq("the same replicates, none added", (digest(reused.raw.bootstrap_distribution), len(reused.raw.bootstrap_distribution),
                                             reused.requested), (kept, 2000, 2000))
    ck.eq("the first result is untouched", (digest(first.raw.bootstrap_distribution), first.settings["alpha"]), (kept, 0.05))
    ck.eq("the fresh result at that level, bit for bit", (reused.interval, reused.distribution_sorted), (fresh.interval, fresh.distribution_sorted))
    ck.eq("the level is the new one, marked as reused", (reused.settings["alpha"], reused.settings.get("reused")), (0.01, True))
    ck.true("the shared generators are untouched", random.getstate() == py and all(
        np.array_equal(x, y) for x, y in zip(np.random.get_state(), npy)))
    changed = list(UNEQUAL)
    changed[3] = (-2.0000000000000004, 8)
    others = {"a value": dict(clusters=changed), "the order": dict(clusters=UNEQUAL[::-1]),
              "the weighting": dict(weighting="seed_weighted"), "the resamples": dict(reps=1999),
              "the batch": dict(batch=250), "the seed": dict(seed=6)}
    for what, kw in others.items():
        args = {"clusters": UNEQUAL, "weighting": "patient_weighted", "alpha": 0.01, "reps": 2000, "seed": 5, **kw}
        _, refused = call(reuse=first, **args)
        ck.true(f"refused when {what} differs", bool(refused) and refused.startswith("ValueError"), refused)
    _, refused = call(UNEQUAL, "patient_weighted", 0.01, 2000, 5, reuse=first.raw)
    ck.true("refused for an object that is not a result of this function", bool(refused) and refused.split(":")[0] in (
        "TypeError", "ValueError"), refused)
    ck.done(14)


# ---------------------------------------------------------------- validity, flags and what is saved

def test_a_valid_range_with_a_width_where_every_seed_has_the_same_mean():
    """One 0.1 in a seed and three in the next, 32 seeds: the means are exactly equal, the rounded totals make
    replicates land on two neighbouring values. The function reports what it computed: a valid distribution,
    not degenerate, and whatever width the two quantiles have - compared with the independent calculation."""
    ck = Checks("zero spread")
    need(ck)
    clusters = [(math.fsum([0.1] * (1 if s % 2 == 0 else 3)), 1 if s % 2 == 0 else 3) for s in range(32)]
    found = 0
    for w in W:
        r, escaped = call(clusters, w, 0.05, 2000, 0)
        want = independent(clusters, w, 0, 2000)
        ck.eq(f"{w}: the replicates", (escaped, digest(r.raw.bootstrap_distribution)), (None, digest(want)))
        ck.eq(f"{w}: flags from the distribution and the two ends",
              (r.degenerate, r.zero_width), (float(want.min()) == float(want.max()), r.interval[0] == r.interval[1]))
        ck.true(f"{w}: the interval is NumPy's linear percentile to within the limit", within(r.interval, linear(want, 0.05)), r.interval)
        found += r.interval[0] < r.interval[1]
    ck.true("at least one weighting has a width, under zero spread", found >= 1, found)
    ck.done(8)


@pytest.mark.parametrize("weighting", W)
def test_a_replicate_that_is_not_finite_invalidates_the_distribution(weighting):
    """One value of 5e307 among 39 zeros. A resample with four copies overflows. Both nominal quantiles of the
    raw replicates are finite - and no interval is reported: the count of failed replicates is the independent
    one, nothing is removed or redrawn, and what is saved holds no number that is not finite."""
    ck = Checks(f"invalid {weighting}")
    need(ck)
    clusters = [(5e307, 1)] + [(0.0, 1)] * 39
    want = independent(clusters, weighting, 0, 2000)
    failed = int((~np.isfinite(want)).sum())
    nominal = linear(want, 0.05)
    ck.true("the reference: some replicates fail, both nominal quantiles are finite",
            0 < failed < 100 and all(map(math.isfinite, nominal)), (failed, nominal))
    r, escaped = call(clusters, weighting, 0.05, 2000, 0)
    ck.eq("no error escapes", escaped, None)
    ck.eq("no interval, the reason", (r.interval, r.reason), (None, "bootstrap replicate unavailable"))
    ck.eq("requested and failed", (r.requested, r.failed), (2000, failed))
    ck.eq("no distribution for consumers, no flag claimed", (r.distribution_sorted, r.degenerate, r.zero_width), (None, False, False))
    ck.eq("every replicate was drawn: the raw result has all of them", len(r.raw.bootstrap_distribution), 2000)
    saved = r.record()
    ck.eq("what is saved is strict JSON", attempt(lambda: json.dumps(saved, allow_nan=False))[1], None)
    ck.eq("and says the same", (saved.get("interval", 0), saved.get("reason"), saved.get("failed"), saved.get("requested")),
          (None, "bootstrap replicate unavailable", failed, 2000))
    ck.done(9)


def test_a_total_that_is_not_finite_is_refused_before_any_resample():
    ck = Checks("non-finite input")
    need(ck)
    for bad in (float("inf"), float("nan")):
        r, escaped = call([(bad, 1), (0.0, 1), (1.0, 1)])
        ck.eq(f"{bad}: no interval, the reason, nothing drawn", (escaped, r.interval, r.reason, r.raw, r.requested, r.failed),
              (None, None, "non-finite value", None, 2000, 0))
    ck.done(3)


def test_what_is_saved_and_the_settings():
    ck = Checks("record")
    need(ck)
    import scipy
    r, _ = call(UNEQUAL, "seed_weighted", ADJUSTED, 1500, 9, batch=400)
    ck.eq("settings", r.settings, {"generator": "numpy.random.Generator(numpy.random.PCG64)", "seed": 9, "reps": 1500,
                                   "batch": 400, "alpha": ADJUSTED, "estimand": "seed_weighted", "numpy": np.__version__,
                                   "scipy": scipy.__version__, "method": "percentile bootstrap over seeds (scipy.stats.bootstrap)",
                                   "reused": False})
    saved = r.record()
    ck.eq("saved: the keys", sorted(saved), ["degenerate", "failed", "interval", "linear_endpoints", "reason", "requested",
                                            "seeds", "settings", "zero_width"])
    ck.eq("saved: strict JSON, round trip", json.loads(json.dumps(saved, allow_nan=False)), saved)
    ck.eq("saved: the interval and flags", (saved["interval"], saved["degenerate"], saved["zero_width"], saved["seeds"]),
          (r.interval, False, False, 12))
    ck.eq("an unknown weighting is refused", call(UNEQUAL, "mean")[1].split(":")[0], "ValueError")
    ck.eq("an alpha outside (0, 1) is refused", call(UNEQUAL, alpha=0.0)[1].split(":")[0], "ValueError")
    ck.done(7)


@pytest.mark.parametrize("weighting", W)
def test_the_ends_by_explicit_linear_interpolation_beside_scipys(weighting):
    """`interval` is the one SciPy computed. `linear_endpoints` are the two ends by linear interpolation between
    order statistics of the sorted copy, at alpha / 2 and 1 - alpha / 2 as given - the rule the existing
    bootstrap uses. Where an end falls on a replicate the two agree to the last bit; where it is interpolated
    they can differ in the last digits, never by more than the arithmetic limit."""
    ck = Checks(f"linear endpoints {weighting}")
    need(ck)
    for alpha in (0.05, ADJUSTED, 0.1):
        r, escaped = call(UNEQUAL, weighting, alpha, 2000, 7)
        ends = getattr(r, "linear_endpoints", "absent")
        want = [stats.quantile(r.distribution_sorted, alpha / 2), stats.quantile(r.distribution_sorted, 1 - alpha / 2)]
        ck.eq(f"alpha {alpha:.4f}: the explicit ends", (escaped, ends), (None, want))
        ck.true(f"alpha {alpha:.4f}: within the limit of SciPy's interval and of NumPy's linear percentile",
                ends != "absent" and within(ends, r.interval) and within(ends, linear(independent(UNEQUAL, weighting, 7, 2000), alpha)),
                (ends, r.interval))
        ck.eq(f"alpha {alpha:.4f}: saved beside the interval", r.record().get("linear_endpoints", "absent"), want)
    five, _ = call(FIVE, "patient_weighted", 0.05, 2000, 1)
    hundred, _ = call(HUNDRED, "patient_weighted", ADJUSTED, 2000, 0)
    ck.eq("on replicates the two are the same: five clusters", getattr(five, "linear_endpoints", "absent"), five.interval)
    ck.eq("the hundred pairs, to two decimals", [round(x, 2) + 0.0 for x in getattr(hundred, "linear_endpoints", [9, 9])], [0.0, 0.16])
    bad, _ = call([(5e307, 1)] + [(0.0, 1)] * 39, weighting)
    ck.eq("none without a valid distribution", getattr(bad, "linear_endpoints", "absent"), None)
    ck.done(13)


# ---------------------------------------------------------------- what this step does not change

def test_the_earlier_bootstrap_helper_is_as_it_was():
    """The earlier helper is kept as it was: Python's generator with seed 0 and exact sums. Until S12 B2a this
    test also asserted that no comparison used the new function; the comparisons now do (see
    test_percentile_consumers.py), and a fresh comparison names PCG64 and its seed."""
    rng, expected, clusters = random.Random(0), [], UNEQUAL
    for _ in range(300):
        pick = [clusters[i] for i in rng.choices(range(12), k=12)]
        expected.append(math.fsum(d for d, _ in pick) / math.fsum(n for _, n in pick))
    assert stats.bootstrap_distribution(clusters, "patient_weighted", 300, 0) == sorted(expected)
    a = {s: [1.0 + 0.1 * (s % 5)] * 4 for s in range(30)}
    c = stats.paired(ref.rows(a, {s: [1.0] * 4 for s in range(30)}), ref.engine(), "A", "B", "y")
    assert c["inference"]["bootstrap_seed"] == 0 and "PCG64" in c["inference"]["generator"]
    assert "rng_seed" not in c["inference"]


def test_importing_the_statistics_does_not_import_numpy_or_scipy():
    """A control, true before and after: the two libraries are loaded when the function is called, not when the
    module is imported - the comparison, the report and the kernel start without them."""
    code = "import sys; import planspiel.stats; print(sorted(m for m in ('numpy', 'scipy') if m in sys.modules))"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip()
    assert out == "[]", out


def test_the_two_libraries_are_declared_with_their_floors():
    import tomllib
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    with open(os.path.join(root, "pyproject.toml"), "rb") as f:
        deps = tomllib.load(f)["project"]["dependencies"]
    ck = Checks("declared")
    ck.true("numpy>=1.26.4", "numpy>=1.26.4" in deps, deps)
    ck.true("scipy>=1.17.1", "scipy>=1.17.1" in deps, deps)
    ck.done(2)


# ---------------------------------------------------------------- reuse reads the resamples that were drawn

def _spied(monkeypatch):
    """Every call that reaches scipy.stats.bootstrap, with the generator's state before and after it."""
    import scipy.stats
    real, seen = scipy.stats.bootstrap, []

    def bootstrap(*args, **kw):
        before = kw["rng"].bit_generator.state
        out = real(*args, **kw)
        seen.append({"n_resamples": kw["n_resamples"], "reused": kw.get("bootstrap_result") is not None,
                     "state_unchanged": kw["rng"].bit_generator.state == before})
        return out
    monkeypatch.setattr(scipy.stats, "bootstrap", bootstrap)
    return seen


def changes():
    """What a caller can do to the public raw result between two calls, each by the public return value only."""
    def recentre(r):
        r.raw.bootstrap_distribution -= float(np.mean(r.raw.bootstrap_distribution))

    def sort(r):
        r.raw.bootstrap_distribution.sort()

    def shorten(r):
        r.raw.bootstrap_distribution = r.raw.bootstrap_distribution[:1]

    def nudge(r):                                    # same length, every value finite, one of them moved
        r.raw.bootstrap_distribution[0] += 0.2

    def exchange(r):
        r.raw = stats.percentile_interval([(7.0, 1)] * 5, r.settings["estimand"], 0.05, 30, 3).raw

    def exchange_same_length(r):
        r.raw = stats.percentile_interval([(7.0, 1)] * 5, r.settings["estimand"], 0.05, 2000, 3).raw
    return {"recentred in place": recentre, "sorted in place": sort, "shortened to one value": shorten,
            "one value moved, same length": nudge, "exchanged for another result": exchange,
            "exchanged for another result of the same length": exchange_same_length}


@pytest.mark.parametrize("weighting", W)
def test_reuse_refuses_a_raw_result_that_is_no_longer_the_one_it_drew(weighting):
    """The raw SciPy result is public and can be changed. Reuse reads exactly the replicates the first call
    drew, in their order and number - or refuses, before computing anything, with an error that says so. It
    never reports an interval from changed values as 'the same resamples'."""
    ck = Checks(f"changed raw {weighting}")
    need(ck)
    fresh, _ = call(FIVE, weighting, 0.01, 2000, 0)
    for what, change in changes().items():
        first, _ = call(FIVE, weighting, 0.05, 2000, 0)
        change(first)
        r, refused = call(FIVE, weighting, 0.01, 2000, 0, reuse=first)
        ck.true(f"{what}: refused, saying that the earlier result was changed",
                refused is not None and refused.startswith("ValueError") and "changed" in refused,
                refused or (r.interval, r.requested, r.failed))
    first, _ = call(FIVE, weighting, 0.05, 2000, 0)
    first.distribution_sorted[:] = [9.0] * len(first.distribution_sorted)          # the caller's own copy
    first.interval[0] = -5.0
    r, escaped = call(FIVE, weighting, 0.01, 2000, 0, reuse=first)
    ck.eq("a change to the sorted copy or the interval list alone has no effect",
          (escaped, r.interval, r.distribution_sorted == fresh.distribution_sorted, r.requested, r.failed),
          (None, fresh.interval, True, 2000, 0))
    ck.done(8)


@pytest.mark.parametrize("weighting", W)
def test_reuse_cannot_turn_an_invalid_distribution_into_an_interval(weighting):
    """One total of 5e307 among 39 zeros, unit sizes, 2,000 resamples, seed 0. The number of index rows that take
    the first seed at least four times is counted from PCG64's indices. The first call and an untouched reuse
    have no interval, with that count and the reason. Overwriting the infinities in the public array with
    zeros and reusing must not produce an interval."""
    ck = Checks(f"invalid stays invalid {weighting}")
    need(ck)
    clusters = [(5e307, 1)] + [(0.0, 1)] * 39
    idx = np.random.Generator(np.random.PCG64(0)).integers(0, 40, (2000, 40))
    failed = int(((idx == 0).sum(axis=1) >= 4).sum())
    ck.eq("counted from the indices", failed, 39)
    first, _ = call(clusters, weighting, 0.05, 2000, 0)
    ck.eq("the first call: no interval, the count, the reason", (first.interval, first.failed, first.reason),
          (None, failed, "bootstrap replicate unavailable"))
    intact, escaped = call(clusters, weighting, 0.01, 2000, 0, reuse=first)
    ck.eq("untouched reuse: the same", (escaped, intact.interval, intact.failed, intact.requested, intact.reason),
          (None, None, failed, 2000, "bootstrap replicate unavailable"))
    raw = first.raw.bootstrap_distribution
    raw[~np.isfinite(raw)] = 0.0
    r, refused = call(clusters, weighting, 0.01, 2000, 0, reuse=first)
    ck.true("infinities overwritten in place: refused, no interval",
            refused is not None and refused.startswith("ValueError") and "changed" in refused,
            refused or (r.interval, r.failed))
    ck.eq("the first result's own record is what it was", (first.failed, first.reason, first.interval),
          (failed, "bootstrap replicate unavailable", None))
    ck.done(6)


@pytest.mark.parametrize("weighting", W)
def test_untouched_reuse_reaches_scipy_with_no_new_resample(weighting, monkeypatch):
    """Unchanged reuse is SciPy's own: one call with zero new resamples on the earlier distribution, the
    generator's state the same before and after, and the result of a fresh call at that level - also for the
    adjusted level of the hundred pairs and for BCa on the sorted copy."""
    ck = Checks(f"zero draws {weighting}")
    need(ck)
    seen = _spied(monkeypatch)
    first, _ = call(UNEQUAL, weighting, 0.05, 2000, 5)
    kept = digest(first.raw.bootstrap_distribution)
    reused, escaped = call(UNEQUAL, weighting, ADJUSTED, 2000, 5, reuse=first)
    ck.eq("no error escapes", escaped, None)
    ck.eq("two calls reached SciPy: 2,000 resamples, then none on the earlier result",
          [(s["n_resamples"], s["reused"]) for s in seen], [(2000, False), (0, True)])
    ck.eq("the generator of the reuse call was not advanced", seen[-1]["state_unchanged"], True)
    fresh, _ = call(UNEQUAL, weighting, ADJUSTED, 2000, 5)
    ck.eq("the fresh result at that level, bit for bit", (reused.interval, reused.linear_endpoints, reused.distribution_sorted),
          (fresh.interval, fresh.linear_endpoints, fresh.distribution_sorted))
    ck.eq("the first result's raw replicates are untouched, and the reused result holds the same",
          (digest(first.raw.bootstrap_distribution), digest(reused.raw.bootstrap_distribution)), (kept, kept))
    again, e2 = call(UNEQUAL, weighting, 0.2, 2000, 5, reuse=reused)
    ck.eq("a reused result can itself be reused", (e2, again.requested, digest(again.raw.bootstrap_distribution)), (None, 2000, kept))
    ck.eq("what is saved is strict JSON", attempt(lambda: json.dumps(reused.record(), allow_nan=False))[1], None)
    hundred, _ = call(HUNDRED, "patient_weighted", 0.05, 2000, 0)
    adjusted, _ = call(HUNDRED, "patient_weighted", ADJUSTED, 2000, 0, reuse=hundred)
    ck.eq("the hundred pairs at the adjusted level, by reuse", [round(x, 2) + 0.0 for x in adjusted.interval], [0.0, 0.16])
    five, _ = call(FIVE, "patient_weighted", 0.1, 2000, 1)
    five95, _ = call(FIVE, "patient_weighted", 0.05, 2000, 1, reuse=five)
    ck.eq("the five clusters by reuse: percentile and BCa on the sorted copy",
          (five95.interval, stats.bca_interval(FIVE, "patient_weighted", 0.05, dist=five95.distribution_sorted)),
          ([0.2, 1.0], [0.2, 1.0]))
    ck.done(10)


# ---------------------------------------------------------------- a cluster's size is a count of subjects

def three(n):
    return [(1.0, 1), (101.0, n), (2.0, 1)]


SIZES_REFUSED = {"negative": -1, "a boolean": True, "fractional": 1.5, "fractional, below one": 0.5,
                 "a negative float": -2.0, "a string": "3", "nothing": None, "an integer beyond exact floats": 2 ** 60,
                 "an integer beyond binary64": 10 ** 400}
SIZES_NOT_FINITE = {"NaN": float("nan"), "plus infinity": float("inf"), "minus infinity": float("-inf")}


@pytest.mark.parametrize("weighting", W)
def test_a_size_is_checked_before_anything_is_dropped_or_reused(weighting):
    """(1, 1), (101, n), (2, 1). The size n is a number of subjects: a non-negative whole number. Zero is an
    empty seed and is dropped; a positive whole number contributes - as an int, a NumPy integer, or a float
    whose value is exactly a whole number; anything else is refused before a single resample, and a size that
    is not finite gives no interval by the same route as a total that is not finite. It never becomes a
    missing seed or a valid interval."""
    ck = Checks(f"sizes {weighting}")
    need(ck)
    valid, _ = call(three(4), weighting)
    without, _ = call([(1.0, 1), (2.0, 1)], weighting)
    seen = {}
    for label, n in (("zero", 0), ("zero as a float", 0.0)):
        r, escaped = call(three(n), weighting)
        ck.eq(f"{label}: an empty seed, dropped - the result of the other two", (escaped, r.seeds, r.interval,
                                                                               digest(r.raw.bootstrap_distribution)),
              (None, 2, without.interval, digest(without.raw.bootstrap_distribution)))
    for label, n in (("an int", 4), ("a NumPy integer", np.int64(4)), ("a whole-number float", 4.0)):
        r, escaped = call(three(n), weighting)
        ck.eq(f"{label}: contributes as 4 subjects", (escaped, r.seeds, r.interval, digest(r.raw.bootstrap_distribution)),
              (None, 3, valid.interval, digest(valid.raw.bootstrap_distribution)))
    r, escaped = call([(0.0, 3), (101.0, 4), (2.0, 1)], weighting)
    ck.eq("a positive size with total zero contributes", (escaped, r.seeds), (None, 3))
    r, escaped = call([(1.0, 1), (float("nan"), 0), (2.0, 1)], weighting)
    ck.eq("the unused total of an empty seed stays unused", (escaped, r.seeds, r.interval), (None, 2, without.interval))
    for label, n in SIZES_REFUSED.items():
        r, refused = call(three(n), weighting)
        seen[label] = refused
        ck.true(f"{label}: refused, naming the size", refused is not None and refused.startswith("ValueError") and "size" in refused,
                refused or (r.seeds, r.interval))
    for label, n in SIZES_NOT_FINITE.items():
        r, escaped = call(three(n), weighting)
        ck.eq(f"{label}: no interval, the non-finite reason, nothing drawn",
              (escaped, r.interval, r.reason, r.raw, r.failed), (None, None, "non-finite value", None, 0))
    for label, n in (("NaN", float("nan")), ("negative", -1), ("fractional", 1.5)):
        r, refused = call(three(n), weighting, 0.01, reuse=valid)
        ck.true(f"{label} beside a valid earlier result: never an interval",
                (refused is not None and refused.startswith("ValueError")) or (r is not None and r.interval is None and r.raw is None),
                refused or r.interval)
    ck.true("no traceback from a large integer: a ValueError, not an OverflowError",
            all("OverflowError" not in (v or "") for v in seen.values()), seen)
    ck.done(1 + 2 + 3 + 2 + len(SIZES_REFUSED) + len(SIZES_NOT_FINITE) + 3 + 1)


def test_well_formed_data_missing_data_and_a_single_seed_stay_apart():
    """Controls, true before and after: the three ordinary situations and their records."""
    ck = Checks("ordinary")
    need(ck)
    well, _ = call(UNEQUAL)
    single, _ = call([(1.0, 3)])
    empty, _ = call([])
    ck.eq("well-formed: an interval, no reason", (well.interval is not None, well.reason, well.seeds), (True, None, 12))
    ck.eq("a single seed", (single.interval, single.reason, single.seeds), (None, ref.FEW, 1))
    ck.eq("no data", (empty.interval, empty.reason, empty.seeds), (None, ref.FEW, 0))
    ck.done(4)


@pytest.mark.parametrize("weighting", W)
def test_a_size_is_one_of_the_supported_types_before_any_conversion(weighting):
    """The supported types of a size are int, a NumPy integer, and a float (Python's or NumPy's) whose value
    is exactly a whole number. The type is decided before any conversion: a Fraction or a Decimal is refused
    outright, whatever its value - a tiny Fraction must not round to an empty seed, a Fraction just above one
    must not count as one subject. The upper limit is 2**53, the end of the range in which binary64 holds
    every consecutive whole number; the refusal says that, and does not claim that a larger power of two
    cannot be represented."""
    from decimal import Decimal
    from fractions import Fraction
    ck = Checks(f"size types {weighting}")
    need(ck)
    valid, _ = call(three(4), weighting)
    for label, n in (("numpy.int32", np.int32(4)), ("numpy.uint8", np.uint8(4)), ("numpy.float64", np.float64(4.0)),
                     ("numpy.float32", np.float32(4.0))):
        r, escaped = call(three(n), weighting)
        ck.eq(f"{label}: 4 subjects", (escaped, r.seeds, r.interval), (None, 3, valid.interval))
    refused_types = {"a tiny Fraction": Fraction(1, 10 ** 330), "a tiny negative Fraction": Fraction(-1, 10 ** 330),
                     "a Fraction just above one": Fraction(2 ** 54 + 1, 2 ** 54), "a whole Fraction": Fraction(4, 1),
                     "a whole Decimal": Decimal("4"), "a NumPy boolean": np.bool_(True), "a complex number": 4 + 0j,
                     "a one-element array": np.array([4])}
    for label, n in refused_types.items():
        r, refused = call(three(n), weighting)
        ck.true(f"{label}: refused by its type, naming the size",
                refused is not None and refused.startswith("ValueError") and "size" in refused and type(n).__name__ in refused,
                refused or (r.seeds, r.interval))
    for label, n in (("2**53", 2 ** 53), ("2**53 as a float", float(2 ** 53))):
        r, escaped = call(three(n), weighting)
        ck.eq(f"{label}: the limit itself is a size", (escaped, r.seeds, r.interval is not None), (None, 3, True))
    for label, n in (("2**53 + 1", 2 ** 53 + 1), ("2**54", 2 ** 54), ("2**54 as a float", float(2 ** 54)),
                     ("numpy.uint64 above the limit", np.uint64(2 ** 60))):
        r, refused = call(three(n), weighting)
        ck.true(f"{label}: refused as above the limit of consecutive whole numbers, with no claim about exactness",
                refused is not None and refused.startswith("ValueError") and "2**53" in refused
                and "consecutive" in refused and "exact" not in refused, refused or (r.seeds, r.interval))
    ck.done(1 + 4 + len(refused_types) + 2 + 4)


# ---------------------------------------------------------------- only real counts; reuse reported as it happened

def durations():
    import datetime
    return {"zero nanoseconds": np.timedelta64(0, "ns"), "one nanosecond": np.timedelta64(1, "ns"),
            "four nanoseconds": np.timedelta64(4, "ns"), "minus one nanosecond": np.timedelta64(-1, "ns"),
            "half a second": np.timedelta64(500, "ms"), "one day": np.timedelta64(1, "D"),
            "one month": np.timedelta64(1, "M"), "four years": np.timedelta64(4, "Y"),
            "not a time": np.timedelta64("NaT", "ns"), "a date": np.datetime64("2026-12-22"),
            "a Python duration": datetime.timedelta(days=4)}


@pytest.mark.parametrize("weighting", W)
def test_a_duration_or_a_date_is_not_a_count(weighting, monkeypatch):
    """A NumPy duration is an instance of numpy.integer, but it is a time difference, not a number of subjects.
    With (1, 1), (101, n), (2, 1): every duration and date is refused as an invalid type of size with
    ValueError - before a seed is dropped, before reuse is considered and before anything is drawn. A zero
    duration is not an empty seed; a duration of four is not four subjects, also not beside a result drawn
    with the integer 4."""
    ck = Checks(f"durations {weighting}")
    need(ck)
    valid, _ = call(three(4), weighting)
    stripped, _ = call([(1.0, 1), (2.0, 1)], weighting)
    seen = _spied(monkeypatch)
    cases = durations()
    for label, n in cases.items():
        r, refused = call(three(n), weighting)
        ck.true(f"{label}: refused as a type of size, by ValueError",
                refused is not None and refused.startswith("ValueError") and "size" in refused and type(n).__name__ in refused,
                refused or (r.seeds, r.interval))
    r, refused = call(three(np.timedelta64(4, "ns")), weighting, 0.01, reuse=valid)
    ck.true("four nanoseconds beside a result drawn with the integer 4: refused for the size",
            refused is not None and refused.startswith("ValueError") and "size" in refused, refused or (r.seeds, r.interval))
    r, refused = call(three(np.timedelta64(0, "ns")), weighting, 0.01, reuse=stripped)
    ck.true("zero nanoseconds beside a result of the other two seeds: refused for the size",
            refused is not None and refused.startswith("ValueError") and "size" in refused, refused or (r.seeds, r.interval))
    ck.eq("nothing reached SciPy", seen, [])
    for label, n in (("numpy.int64", np.int64(4)), ("numpy.uint16", np.uint16(4)), ("numpy.float64", np.float64(4.0)),
                     ("int", 4), ("float", 4.0)):
        r, escaped = call(three(n), weighting)
        ck.eq(f"{label}: still 4 subjects", (escaped, r.seeds, r.interval), (None, 3, valid.interval))
    ck.done(1 + len(cases) + 3 + 5)


@pytest.mark.parametrize("weighting", W)
def test_reuse_is_recorded_only_where_it_happened(weighting, monkeypatch):
    """A size that is not finite cannot match an earlier draw. Without `reuse` the call keeps its route: no
    interval, the reason, no raw result, reused false. With anything given as `reuse` - a valid earlier
    result, the result of the data without that seed, another result, a boolean, a string - the call is
    refused with ValueError; it does not return a record that says resamples were reused. SciPy is not
    called. A valid reuse is still recorded as one and reads the original replicates, failed ones included."""
    ck = Checks(f"reuse flag {weighting}")
    need(ck)
    valid, _ = call(three(4), weighting)
    stripped, _ = call([(1.0, 1), (2.0, 1)], weighting)
    other, _ = call(FIVE, weighting)
    seen = _spied(monkeypatch)
    for label, n in SIZES_NOT_FINITE.items():
        r, escaped = call(three(n), weighting)
        ck.eq(f"{label}, no reuse: the non-finite route, reused false",
              (escaped, r.interval, r.reason, r.raw, r.settings["reused"], r.record()["settings"]["reused"]),
              (None, None, "non-finite value", None, False, False))
        for what, given in (("the valid result", valid), ("the result without that seed", stripped),
                            ("another result", other), ("a boolean", True), ("a string", "earlier")):
            r, refused = call(three(n), weighting, 0.01, reuse=given)
            ck.true(f"{label}, reuse given as {what}: refused, naming reuse and the size",
                    refused is not None and refused.startswith("ValueError") and "reuse" in refused and "size" in refused,
                    refused or r.record())
    ck.eq("nothing reached SciPy", seen, [])
    again, escaped = call(three(4), weighting, 0.01, reuse=valid)
    ck.eq("a valid reuse: recorded as one, the original replicates, no new resample",
          (escaped, again.settings["reused"], digest(again.raw.bootstrap_distribution), [(s["n_resamples"], s["reused"]) for s in seen]),
          (None, True, digest(valid.raw.bootstrap_distribution), [(0, True)]))
    ck.eq("a fresh call is recorded as not reused", valid.settings["reused"], False)
    tails = [(5e307, 1)] + [(0.0, 1)] * 39
    first, _ = call(tails, weighting)
    kept, escaped = call(tails, weighting, 0.01, reuse=first)
    ck.eq("a valid reuse of an invalid distribution keeps its failed draws",
          (escaped, kept.interval, kept.failed, kept.reason, kept.settings["reused"]),
          (None, None, 39, "bootstrap replicate unavailable", True))
    first.settings["reused"] = "edited"                       # a presentation field of the caller's copy
    first.reason = "edited"
    kept2, escaped = call(tails, weighting, 0.2, reuse=first)
    ck.eq("a change to presentation fields of the earlier result does not refuse reuse, and does not carry over",
          (escaped, kept2.failed, kept2.reason, kept2.settings["reused"]), (None, 39, "bootstrap replicate unavailable", True))
    ck.done(1 + len(SIZES_NOT_FINITE) * 6 + 5)
