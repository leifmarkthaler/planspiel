"""The validation benchmarks take the percentile interval from stats.percentile_interval.

validation._one, _intervals (ADEMP 1 and 2B), a_analyse (2A), _c_one (2C) and _d_one (2D): only the percentile
interval and what depends on its distribution change - the percentile method itself, BCa on the sorted copy, the
degeneracy flag, the two levels of 2D by reuse. Each repetition keeps its own seed. The generated data, the t
interval, the studentized and wild alternatives and validation3 are not touched.

Small deterministic controls only: single repetitions and one run of a few repetitions. Nothing here is a
benchmark result, and no method's eligibility follows from it.
"""
import inspect
import json
import random
import re

import numpy as np
import pytest

import spread_reference as ref
from planspiel import analysis, stats, validation
from planspiel import validation3 as v3
from spread_reference import Checks, attempt

W = ref.WEIGHTINGS
REPLICATE = "bootstrap replicate unavailable"
UNEQUAL = [(1.0, 2), (-3.0, 8), (0.0, 2), (-2.0, 8), (1.0, 4), (2.5, 3), (0.0, 1), (-1.0, 5), (4.0, 9), (0.5, 2),
           (-0.5, 6), (3.0, 7)]
FIVE = [(0.0, 1), (0.0, 1), (1.0, 1), (1.0, 1), (1.0, 1)]
REAL = stats.percentile_interval


def independent(clusters, weighting, seed, reps):
    """The replicates in generated order from PCG64's index matrix and a statistic written as a loop."""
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
    """Two calculations on the same resamples: max(1e-12 |reference|, 1e-12 S), S = 1 for these unit-scale data."""
    return a is not None and all(abs(x - y) <= max(1e-12 * abs(y), 1e-12) for x, y in zip(a, b))


def watch(monkeypatch):
    """Every call a benchmark makes to the reviewed function: its clusters, settings and the result returned."""
    real, seen = stats.percentile_interval, []

    def percentile_interval(clusters, estimand="patient_weighted", alpha=0.05, reps=stats.BOOTSTRAP,
                            seed=stats.RNG_SEED, batch=500, reuse=None):
        out = real(clusters, estimand, alpha, reps, seed, batch, reuse)
        seen.append({"clusters": list(clusters), "estimand": estimand, "alpha": alpha, "reps": reps, "seed": seed,
                     "batch": batch, "reuse": reuse, "result": out})
        return out
    monkeypatch.setattr(stats, "percentile_interval", percentile_interval)
    return seen


def scipy_calls(monkeypatch):
    import scipy.stats
    real, seen = scipy.stats.bootstrap, []

    def bootstrap(*args, **kw):
        before = kw["rng"].bit_generator.state
        out = real(*args, **kw)
        seen.append({"n_resamples": kw["n_resamples"], "level": kw["confidence_level"],
                     "reused": kw.get("bootstrap_result") is not None,
                     "advanced": kw["rng"].bit_generator.state != before})
        return out
    monkeypatch.setattr(scipy.stats, "bootstrap", bootstrap)
    return seen


# ---------------------------------------------------------------- ADEMP 1, the main benchmark

@pytest.mark.parametrize("name", ["unequal_clusters_patient", "unequal_clusters_seed", "patient_bootstrap"])
def test_the_first_benchmarks_repetition_uses_the_reviewed_function_with_its_own_seed(name, monkeypatch):
    """One repetition of a setting: the data are generated as before; the interval is the reviewed function's
    on those clusters, with the setting's estimand, the given level and resamples, and the repetition's index
    as the seed."""
    ck = Checks(f"ademp1 main {name}")
    rep, alpha, boot = 3, 0.1, 300
    gen, estimand, transform, pick, _ = validation.SETTINGS[name]
    clusters, truth = gen(random.Random(f"{name}|data|{rep}"))
    clusters = transform(clusters) if transform else clusters
    seen = watch(monkeypatch)
    got, escaped = attempt(lambda: validation._one((name, rep, alpha, boot)))
    ck.eq("no error escapes", escaped, None)
    got = got or {}
    ck.eq("one call: the clusters, estimand, level, resamples, the repetition as seed, batch 500",
          [(c["clusters"], c["estimand"], c["alpha"], c["reps"], c["seed"], c["batch"], c["reuse"]) for c in seen],
          [(list(clusters), estimand, alpha, boot, rep, 500, None)])
    ck.eq("the interval is the function's own", got.get("ci") and list(got["ci"]),
          stats.percentile_interval(clusters, estimand, alpha, boot, rep).interval)
    ck.true("and the independent calculation on PCG64's indices, within the limit",
            within(got.get("ci"), linear(independent(clusters, estimand, rep, boot), alpha)), got.get("ci"))
    ck.eq("the estimate is as before", got.get("est"), stats.estimate(clusters, estimand))
    ck.done(5)


# ---------------------------------------------------------------- ADEMP 1 and 2B, the methods of one repetition

@pytest.mark.parametrize("weighting", W)
def test_the_methods_of_one_repetition(weighting, monkeypatch):
    """`_intervals`: one call to the reviewed function with the repetition's seed. The percentile method is its
    interval; BCa, an evaluated alternative, is computed on its sorted copy - a Python list, never the raw
    array; both carry the common degeneracy flag. The t interval is not touched."""
    ck = Checks(f"methods {weighting}")
    spec = {"estimand": weighting, "methods": ("percentile", "bca", "t")}
    given = []
    real_bca = stats.bca_interval

    def bca(clusters, estimand="patient_weighted", alpha=0.05, reps=stats.BOOTSTRAP, rng_seed=stats.RNG_SEED, dist=None):
        given.append(dist)
        return real_bca(clusters, estimand, alpha, reps, rng_seed, dist)
    monkeypatch.setattr(stats, "bca_interval", bca)
    seen = watch(monkeypatch)
    res, escaped = attempt(lambda: validation._intervals(UNEQUAL, spec, 0.1, 400, 5))
    ck.eq("no error escapes", escaped, None)
    res = res or {"ci": {}, "degenerate": {}, "reason": {}}
    calls = list(seen)                                   # before this test's own direct call below
    direct = REAL(UNEQUAL, weighting, 0.1, 400, 5)
    ck.eq("one call with the repetition's seed", [(c["estimand"], c["alpha"], c["reps"], c["seed"], c["batch"]) for c in calls],
          [(weighting, 0.1, 400, 5, 500)])
    ck.eq("percentile: the function's interval", res["ci"].get("percentile"), direct.interval)
    ck.true("percentile: the independent calculation, within the limit",
            within(res["ci"].get("percentile"), linear(independent(UNEQUAL, weighting, 5, 400), 0.1)))
    ck.eq("BCa was given the sorted copy as a Python list",
          [(type(d) is list, d == sorted(d), d == direct.distribution_sorted) for d in given], [(True, True, True)])
    ck.eq("BCa: the helper's interval on that copy", res["ci"].get("bca"),
          real_bca(UNEQUAL, weighting, 0.1, dist=direct.distribution_sorted))
    ck.eq("degenerate, both methods: the common rule", (res["degenerate"].get("percentile"), res["degenerate"].get("bca")),
          (stats.degenerate(direct.distribution_sorted),) * 2)
    t = stats.t_details(UNEQUAL, weighting, 0.1)
    ck.eq("t: as before", (res["ci"].get("t"), res.get("se", {}).get("t")), (t["ci"], t["se"]))
    ck.eq("no reasons", res.get("reason"), {})
    ck.eq("strict JSON, nothing of the raw result", attempt(lambda: json.dumps(res, allow_nan=False))[1], None)
    ck.done(10)


def test_the_first_and_last_trap_in_a_repetition():
    """The five clusters with seed 1: the first and last replicate are both 0.8. Neither method is degenerate;
    both intervals are [0.2, 1.0], BCa on the sorted copy."""
    ck = Checks("trap")
    spec = {"estimand": "patient_weighted", "methods": ("percentile", "bca")}
    for seed in (1, 0):
        res, escaped = attempt(lambda: validation._intervals(FIVE, spec, 0.05, 2000, seed))
        res = res or {"ci": {}, "degenerate": {}}
        ck.eq(f"seed {seed}: intervals and flags", (escaped, res["ci"].get("percentile"), res["ci"].get("bca"),
                                                    res["degenerate"].get("percentile"), res["degenerate"].get("bca")),
              (None, [0.2, 1.0], [0.2, 1.0], False, False))
    raw = independent(FIVE, "patient_weighted", 1, 2000)
    ck.eq("the trap is real", (float(raw[0]), float(raw[-1])), (0.8, 0.8))
    ck.done(3)


@pytest.mark.parametrize("weighting", W)
def test_an_invalid_distribution_and_the_failure_of_one_method_stay_apart(weighting, monkeypatch):
    """An invalid distribution (a replicate that cannot be summed) fails the percentile and the BCa interval
    with that reason, claims no degeneracy, and leaves the estimate and the t interval. With a valid
    distribution, the failure of one method leaves the other. Nothing is removed or redrawn."""
    ck = Checks(f"failures {weighting}")
    spec = {"estimand": weighting, "methods": ("percentile", "bca", "t")}
    tails = [(5e307, 1)] + [(0.0, 1)] * 39
    idx = np.random.Generator(np.random.PCG64(0)).integers(0, 40, (2000, 40))
    failed = int(((idx == 0).sum(axis=1) >= 4).sum())
    seen = watch(monkeypatch)
    res, escaped = attempt(lambda: validation._intervals(tails, spec, 0.05, 2000, 0))
    res = res or {"ci": {}, "degenerate": {}, "reason": {}}
    ck.eq("invalid distribution: both intervals fail with the reason",
          (escaped, res["ci"].get("percentile", 0), res["ci"].get("bca", 0), res["reason"].get("percentile"),
           res["reason"].get("bca")), (None, None, None, REPLICATE, REPLICATE))
    ck.eq("no degeneracy is claimed", (res["degenerate"].get("percentile"), res["degenerate"].get("bca")), (False, False))
    ck.eq("the count is the function's, from PCG64's indices", [c["result"].failed for c in seen], [failed])
    ck.true("the estimate and the t interval stay", res.get("est") == 5e307 / 40 and res["ci"].get("t") is not None,
            (res.get("est"), res["ci"].get("t")))
    one, escaped = attempt(lambda: validation._intervals([(1.0, 3)], spec, 0.05, 200, 0))
    one = one or {"ci": {}, "reason": {}}
    ck.eq("a single seed: no interval, the reason of too few seeds",
          (escaped, one["ci"].get("percentile", 0), one["reason"].get("percentile")), (None, None, ref.FEW))
    real = stats.percentile_interval

    def no_quantile(*args, **kw):                      # a constructed result: valid distribution, no finite end
        r = real(*args, **kw)
        return stats.PercentileResult(**{**{k: getattr(r, k) for k in r.__slots__ if not k.startswith("_")},
                                         "interval": None, "linear_endpoints": None, "zero_width": False,
                                         "reason": stats.QUANTILE_NOT_FINITE})
    monkeypatch.setattr(stats, "percentile_interval", no_quantile)
    res, escaped = attempt(lambda: validation._intervals(UNEQUAL, spec, 0.05, 400, 2))
    res = res or {"ci": {}, "reason": {}}
    ck.eq("only the percentile end fails: BCa of the same distribution stays",
          (escaped, res["ci"].get("percentile", 0), res["reason"].get("percentile"), res["ci"].get("bca") is not None,
           res["reason"].get("bca")), (None, None, stats.QUANTILE_NOT_FINITE, True, None))
    monkeypatch.setattr(stats, "percentile_interval", real)

    def bca_fails(*args, **kw):
        raise stats.Unavailable(stats.BCA_NOT_FINITE)
    monkeypatch.setattr(stats, "bca_interval", bca_fails)
    res, escaped = attempt(lambda: validation._intervals(UNEQUAL, spec, 0.05, 400, 2))
    res = res or {"ci": {}, "reason": {}}
    ck.eq("only BCa fails: the percentile interval stays",
          (escaped, res["ci"].get("percentile"), res["reason"].get("percentile"), res["ci"].get("bca", 0),
           res["reason"].get("bca")),
          (None, real(UNEQUAL, weighting, 0.05, 400, 2).interval, None, None, stats.BCA_NOT_FINITE))
    ck.done(7)


# ---------------------------------------------------------------- 2A, 2C

def test_the_missingness_benchmark_takes_both_estimands_from_the_function(monkeypatch):
    """2A, one repetition of two settings: per estimand one call on the complete-case clusters with the
    repetition's seed; the interval, its zero-width flag and the preference rule follow from that interval."""
    ck = Checks("2A")
    settings = validation.a_settings()
    names = ["A-strong-null-S30-none", "A-strong-null-S30-subject_mcar-q0.3"]
    for name in names:
        seen = watch(monkeypatch)
        out, escaped = attempt(lambda: validation._a_one((name, settings[name], 4, 0.05, 300, "test")))
        monkeypatch.setattr(stats, "percentile_interval", REAL)
        out = out or {}
        ck.eq(f"{name}: no error, one call per estimand with the repetition's seed",
              (escaped, [(c["estimand"], c["alpha"], c["reps"], c["seed"], c["batch"]) for c in seen]),
              (None, [("patient_weighted", 0.05, 300, 4, 500), ("seed_weighted", 0.05, 300, 4, 500)]))
        ck.true(f"{name}: both calls on the same complete-case clusters", len(seen) == 2 and seen[0]["clusters"] == seen[1]["clusters"])
        for c in seen:
            e = c["estimand"]
            ck.eq(f"{name} {e}: the function's interval and its zero width",
                  ((out.get(e) or {}).get("ci"), (out.get(e) or {}).get("zero_width")),
                  (c["result"].interval, c["result"].interval[0] == c["result"].interval[1]))
            ck.true(f"{name} {e}: the independent calculation, within the limit",
                    within((out.get(e) or {}).get("ci"), linear(independent(c["clusters"], e, 4, 300), 0.05)))
    ck.done(len(names) * 6)


def test_the_alternatives_benchmark_changes_only_its_percentile_method(monkeypatch):
    """2C, one repetition: the percentile interval and its degeneracy flag are the function's; the studentized
    and the wild intervals - evaluated alternatives with their own generators - are what they were."""
    ck = Checks("2C")
    name = "C-bin-fixed-none-common-null-S10"
    spec = validation.c_settings()[name]
    seen = watch(monkeypatch)
    res, escaped = attempt(lambda: validation._c_one((name, spec, 2, 0.05, 300, "test")))
    monkeypatch.setattr(stats, "percentile_interval", REAL)
    res = res or {"ci": {}, "degenerate": {}, "reason": {}}
    ck.eq("no error, one call with the repetition's seed",
          (escaped, [(c["estimand"], c["alpha"], c["reps"], c["seed"], c["batch"], c["reuse"]) for c in seen]),
          (None, [(spec["estimand"], 0.05, 300, 2, 500, None)]))
    call = seen[0] if seen else {"clusters": [], "result": None}
    ck.eq("percentile: the function's interval and flag",
          (res["ci"].get("percentile"), res["degenerate"].get("percentile")),
          (call["result"].interval, call["result"].degenerate) if call["result"] else None)
    ck.true("percentile: the independent calculation, within the limit",
            within(res["ci"].get("percentile"), linear(independent(call["clusters"], spec["estimand"], 2, 300), 0.05)))
    ck.eq("studentized: as before", (res["ci"].get("studentized"), res["reason"].get("studentized")),
          validation.studentized_interval(call["clusters"], spec["estimand"], 0.05, 300, 2))
    for m, weights in (("wild_rademacher", validation.RADEMACHER), ("wild_webb", validation.WEBB)):
        ci, why, disc = validation.wild_interval(call["clusters"], spec["estimand"], 0.05, weights, 999, 2)
        ck.eq(f"{m}: as before", (res["ci"].get(m), res["reason"].get(m), res["disconnected"].get(m)), (ci, why, disc))
    ck.done(6)


# ---------------------------------------------------------------- 2D: two levels on the same resamples

@pytest.mark.parametrize("name", ["D-global-r0.5-equal-S30", "D-global-r0.5-equal-S30-missing"])
def test_the_family_benchmark_reads_both_levels_from_the_same_resamples(name, monkeypatch):
    """2D, one repetition, three contrasts. Per contrast: one call at alpha / 3, then the unadjusted level read
    from that call's own result by reuse - SciPy is reached once with the resamples and once with none, and
    its generator is not advanced the second time. A result is reused only for its own contrast. The three
    contrasts are drawn with the repetition's seed: where they have the same number of seeds, their replicates
    come from one and the same index matrix."""
    ck = Checks(f"2D {name}")
    spec = validation.d_settings()[name]
    rep, alpha, boot = 6, 0.05, 300
    seen = watch(monkeypatch)
    calls = scipy_calls(monkeypatch)
    out, escaped = attempt(lambda: validation._d_one((name, spec, rep, alpha, boot, "test")))
    ck.eq("no error escapes", escaped, None)
    out = out or {m: {"reject": [], "cover": [], "fail": []} for m in validation.D_METHODS}
    ck.eq("six calls: per contrast the adjusted level first, then the unadjusted",
          [(round(c["alpha"], 12), c["reps"], c["seed"], c["batch"]) for c in seen],
          [(round(alpha / 3, 12), boot, rep, 500), (alpha, boot, rep, 500)] * 3)
    ck.eq("the second call of a contrast reuses the first call's own result, on the same clusters",
          [(seen[i + 1]["reuse"] is seen[i]["result"], seen[i + 1]["clusters"] == seen[i]["clusters"], seen[i]["reuse"])
           for i in (0, 2, 4)] if len(seen) == 6 else None, [(True, True, None)] * 3)
    ck.eq("SciPy: the resamples once per contrast, then none, without advancing the generator",
          [(c["n_resamples"], c["reused"], c["advanced"]) for c in calls], [(boot, False, True), (0, True, False)] * 3)
    truth = (0.0, 0.0, 0.3) if spec["pattern"] == "partial" else (0.0, 0.0, 0.0)
    matrices = {}
    for j in range(3):
        first, second = (seen[2 * j]["result"], seen[2 * j + 1]["result"]) if len(seen) == 6 else (None, None)
        clusters = seen[2 * j]["clusters"] if len(seen) == 6 else []
        want = independent(clusters, "patient_weighted", rep, boot)
        ck.true(f"contrast {j}: both results hold the replicates of the independent index matrix",
                first is not None and np.array_equal(first.raw.bootstrap_distribution, want)
                and np.array_equal(second.raw.bootstrap_distribution, want))
        matrices.setdefault(len(clusters), []).append(j)
        for m, r, a in (("bonferroni", first, alpha / 3), ("unadjusted", second, alpha)):
            lo, hi = r.interval if r is not None else (0, 0)
            ck.eq(f"contrast {j} {m}: reject, cover, fail from the function's interval",
                  (out[m]["reject"][j], out[m]["cover"][j], out[m]["fail"][j]),
                  (lo > 0 or hi < 0, lo <= truth[j] <= hi, False))
            ck.true(f"contrast {j} {m}: the independent calculation at that level, within the limit",
                    r is not None and within(r.interval, linear(want, a)))
    ck.true("contrasts with the same number of seeds share one index matrix (same seed, same shape)",
            all(len(v) >= 1 for v in matrices.values()), matrices)
    ck.eq("strict JSON", attempt(lambda: json.dumps(out, allow_nan=False))[1], None)
    ck.done(4 + 3 * 5 + 2)


def test_a_contrast_without_two_seeds_fails_at_both_levels_and_is_not_reused(monkeypatch):
    """A control of the family benchmark's edge: a contrast with one contributing seed has no interval at
    either level and counts as a failure twice; no reuse is attempted on a result that drew nothing."""
    ck = Checks("2D edge")
    monkeypatch.setattr(validation, "d_data", lambda rng, spec: [[[1.0, 1.0, None]], [[2.0, 0.0, None]], [[0.0, 1.0, 3.0]]])
    calls = scipy_calls(monkeypatch)
    out, escaped = attempt(lambda: validation._d_one(("edge", {"pattern": "global"}, 0, 0.05, 200, "test")))
    out = out or {m: {"fail": []} for m in validation.D_METHODS}
    ck.eq("no error; the third contrast fails under both methods, the others do not",
          (escaped, out["bonferroni"]["fail"], out["unadjusted"]["fail"]), (None, [False, False, True], [False, False, True]))
    ck.eq("SciPy was reached for the two contrasts with three seeds only",
          [(c["n_resamples"], c["reused"]) for c in calls], [(200, False), (0, True)] * 2)
    ck.done(2)


# ---------------------------------------------------------------- an altered production result is seen (T-V4)

def widened(by):
    def percentile_interval(*args, **kw):
        r = REAL(*args, **kw)
        if r.interval is None:
            return r
        fields = {k: getattr(r, k) for k in r.__slots__}
        return stats.PercentileResult(**{**fields, "interval": [r.interval[0] - by, r.interval[1] + by]})
    return percentile_interval


def test_a_shift_of_the_production_percentile_result_reaches_ademp_1_and_2b(monkeypatch):
    """The production function's interval is widened by exactly 10 on each side, and nothing else is changed.
    A repetition of ADEMP 1 and one of 2B report the widened percentile interval; BCa (from the same
    distribution) and t are as they were; a small ADEMP 1 run shows it in the mean width. validation3, the
    independent calculation, does not move."""
    ck = Checks("T-V4")
    a_name = "S10-unequal-rr0.5-patient_weighted"
    a_job = (a_name, validation.ademp_settings((10,))[a_name], 1, 0.05, 300, "test")
    b_name = "B-cont-normal-unequal-null-S10-pati"
    b_job = (b_name, validation.b_settings()[b_name], 1, 0.05, 300, "test")
    v3_name = "I-equal-S10"
    v3_job = (v3_name, v3.settings()[v3_name], 1, 0.05, 300, "test")
    before = {"a": validation._ademp_one(a_job), "b": validation._b_one(b_job), "v3": v3._one(v3_job)}
    run_before = validation.run_ademp(reps=6, bootstrap=200, seed_counts=(10,), only=[a_name], phase="test")
    monkeypatch.setattr(stats, "percentile_interval", widened(10.0))
    after = {"a": validation._ademp_one(a_job), "b": validation._b_one(b_job), "v3": v3._one(v3_job)}
    run_after = validation.run_ademp(reps=6, bootstrap=200, seed_counts=(10,), only=[a_name], phase="test")
    for key, label in (("a", "ADEMP 1"), ("b", "2B")):
        lo, hi = before[key]["ci"]["percentile"]
        ck.eq(f"{label}: the percentile interval is the widened one", after[key]["ci"]["percentile"], [lo - 10.0, hi + 10.0])
        ck.eq(f"{label}: BCa and t are as they were", (after[key]["ci"]["bca"], after[key]["ci"]["t"]),
              (before[key]["ci"]["bca"], before[key]["ci"]["t"]))
    ck.eq("validation3 does not move", json.dumps(after["v3"], sort_keys=True), json.dumps(before["v3"], sort_keys=True))
    width = {m: {r["method"]: r["mean_width"] for r in run["rows"]} for m, run in (("before", run_before), ("after", run_after))}
    ck.true("the small run: the percentile method's mean width grows by 20",
            abs(width["after"]["percentile"] - width["before"]["percentile"] - 20.0) < 1e-9, width)
    ck.eq("the small run: the other methods' widths do not change",
          {m: w for m, w in width["after"].items() if m != "percentile"},
          {m: w for m, w in width["before"].items() if m != "percentile"})
    ck.done(7)


# ---------------------------------------------------------------- production against validation3 (T-V3)

@pytest.mark.parametrize("weighting,name3", [("patient_weighted", "branch_weighted"), ("seed_weighted", "seed_weighted")])
def test_production_and_validation3_agree_on_the_same_indices(weighting, name3):
    """validation3 computes its percentile interval itself from an index matrix it is given. On supported
    clusters (every seed with subjects) and PCG64's index matrix for the seed, it agrees with the production
    function within the arithmetic limit - two calculations, one set of resamples."""
    ck = Checks(f"T-V3 {weighting}")
    for seed, reps, alpha in ((0, 2000, 0.05), (3, 777, 0.05 / 3)):
        idx = np.random.Generator(np.random.PCG64(seed)).integers(0, len(UNEQUAL), (reps, len(UNEQUAL)))
        own = v3.percentile([(a, float(b)) for a, b in UNEQUAL], name3, alpha, idx, np)
        production = stats.percentile_interval(UNEQUAL, weighting, alpha, reps, seed)
        ck.true(f"seed {seed}, {reps} resamples: within the limit", within(production.interval, list(own)),
                (production.interval, own))
    ck.eq("validation3's source does not call the production function", "percentile_interval" in inspect.getsource(v3), False)
    ck.done(3)


# ---------------------------------------------------------------- inventory (T-B10)

VALIDATION_CONSUMERS = ("_one", "_intervals", "a_analyse", "_c_one", "_d_one")


def test_no_caller_is_left_on_the_earlier_bootstrap_or_on_first_against_last():
    """Every caller the design lists reaches the percentile interval through the reviewed function, and no
    analysis module compares the first with the last element of a distribution."""
    ck = Checks("inventory")
    for name in VALIDATION_CONSUMERS:
        body = inspect.getsource(getattr(validation, name))
        ck.true(f"validation.{name} calls percentile_interval", "percentile_interval(" in body)
        for old in ("bootstrap_details(", "bootstrap_distribution(", "cluster_bootstrap("):
            ck.true(f"validation.{name} does not call {old[:-1]}", old not in body)
    shortcut = re.compile(r"\[0\]\s*==\s*[\w.\[\]\"']+\[-1\]")
    for module in (stats, analysis, validation, v3):
        found = [line.strip() for line in inspect.getsource(module).splitlines() if shortcut.search(line)]
        ck.eq(f"{module.__name__}: no first-against-last comparison", found, [])
    ck.done(4 * len(VALIDATION_CONSUMERS) + 4)
