"""ADEMP 2 modules C and D (docs/validation/ademp2.md): the studentized and
wild cluster bootstrap as specified (against direct computation and known
cases), the multiplicity generator and family, the decisions and reports."""

import math
import random
import statistics

import pytest

from planspiel import report, stats, validation as v


def _clusters(k=30, seed=1, n=10, shift=0.3):
    rng = random.Random(seed)
    return [(sum(rng.gauss(shift, 1) for _ in range(n)), n) for _ in range(k)]


# ---------------------------------------------------------------- module C

@pytest.mark.parametrize("estimand", ("patient_weighted", "seed_weighted"))
def test_the_linearised_se_is_t_intervals(estimand):
    cl = [(d, n) for (d, _), n in zip(_clusters(), [2, 18] * 15)]
    theta = stats.estimate(cl, estimand)
    assert v.lin_se(cl, estimand, theta) == pytest.approx(stats.t_interval(cl, estimand)[1], rel=1e-12)


def test_the_wild_shortcut_equals_direct_computation():
    """T*_b from the precomputed sums equals the statistic computed from the multiplied scores."""
    cl = [(d, n) for (d, _), n in zip(_clusters(12, 3), [2, 18] * 6)]
    a, b = v._score_ab(cl, "patient_weighted")
    rng = random.Random(7)
    for theta0 in (-0.4, 0.1, 0.9):
        w = [rng.choice(v.WEBB) for _ in cl]
        u = [wi * (x - theta0 * y) for wi, x, y in zip(w, a, b)]
        direct = statistics.fmean(u) / (statistics.stdev(u) / math.sqrt(len(u)))
        fast = v._tstat(sum(wi * x for wi, x in zip(w, a)) - theta0 * sum(wi * y for wi, y in zip(w, b)),
                        sum(wi * wi * x * x for wi, x in zip(w, a)) - 2 * theta0 * sum(wi * wi * x * y for wi, x, y in zip(w, a, b))
                        + theta0 ** 2 * sum(wi * wi * y * y for wi, y in zip(w, b)), len(u))
        assert fast == pytest.approx(direct, rel=1e-9)


@pytest.mark.parametrize("weights", (v.RADEMACHER, v.WEBB))
def test_the_wild_interval_contains_the_estimate_and_its_ends_are_at_alpha(weights):
    cl = _clusters(30, 5)
    theta = stats.estimate(cl, "patient_weighted")
    ci, why, disc = v.wild_interval(cl, "patient_weighted", 0.05, weights, 999, 3)
    assert why is None and not disc and ci[0] < theta < ci[1]
    se = v.lin_se(cl, "patient_weighted", theta)
    assert 2.5 * se < ci[1] - ci[0] < 6 * se                          # roughly +- 2 se


def test_multipliers_have_mean_0_and_variance_1():
    for w in (v.RADEMACHER, v.WEBB):
        assert statistics.fmean(w) == pytest.approx(0, abs=1e-12)
        assert statistics.fmean([x * x for x in w]) == pytest.approx(1, abs=1e-12)


def test_failures_are_reported_with_their_reason():
    flat = [(3.0, 10)] * 20                                            # every seed the same: se 0
    assert v.studentized_interval(flat, "patient_weighted", 0.05, 200, 1) == (None, "se 0")
    assert v.wild_interval(flat, "patient_weighted", 0.05, v.WEBB, 99, 1)[1] == "se 0"
    two = _clusters(2, 9)                                              # S = 2: the test cannot reject
    assert v.wild_interval(two, "patient_weighted", 0.05, v.RADEMACHER, 99, 1)[1] == "unbounded"
    assert v.studentized_interval([(1.0, 3)], "patient_weighted", 0.05)[1] == "fewer than two seeds"


def test_the_studentized_interval_is_close_to_t_for_normal_data():
    cl = _clusters(100, 11)
    ci, _ = v.studentized_interval(cl, "patient_weighted", 0.05, 2000, 4)
    t = stats.t_interval(cl, "patient_weighted")[0]
    assert ci[0] == pytest.approx(t[0], abs=0.05) and ci[1] == pytest.approx(t[1], abs=0.05)


def test_c_settings_and_a_small_run():
    s = v.c_settings()
    assert len(s) == 64 and all(x["methods"] == v.C_METHODS for x in s.values())
    assert {x["kind"] for x in s.values()} == {"binary", "continuous", "count"}
    names = ["C-bin-fixed-strong-common-rr0.5-S30", "C-cont-skewed-equal-shift-S30-pati",
             "C-count-rare-equal-null-S10"]
    res = v.run_ademp2c(reps=20, bootstrap=100, only=names, phase="test2c")
    assert len(res["rows"]) == 12 and res["module"] == "2c"
    assert set(res["decision"]["replacement"]) == {"binary", "continuous", "count"}
    text = v.ademp2c_report(res)
    assert "Decision 1" in text and v.ademp2c_report(res, educational=True).startswith(text)
    assert report.kind(res) == "ademp2c"


def test_decision_3_failures_make_a_method_inadequate():
    names = ["C-count-rare-equal-null-S10"]                            # rare counts at S = 10: se 0 happens
    res = v.run_ademp2c(reps=60, bootstrap=100, only=names, phase="test2c-fail")
    for r in res["rows"]:
        if r["failures"] > 0.01 * r["reps"]:
            assert r["adequate"] is False and r["failure_reasons"]


# ---------------------------------------------------------------- module D

@pytest.mark.parametrize("r", (0.5, 0.1, -0.4))
def test_the_contrasts_have_the_declared_correlation(r):
    spec = {"pattern": "global", "r": r, "clusters": "equal", "seeds": 3000, "missing": False}
    rows = [row for world in v.d_data(random.Random(f"d|{r}"), spec) for row in world]
    for i, j in ((0, 1), (0, 2), (1, 2)):
        assert statistics.correlation([x[i] for x in rows], [x[j] for x in rows]) == pytest.approx(r, abs=0.03)
    assert statistics.pvariance([x[0] for x in rows]) == pytest.approx(1.6, rel=0.05)


def test_missingness_and_the_fixed_family():
    spec = {"pattern": "partial", "r": 0.5, "clusters": "equal", "seeds": 400, "missing": True}
    rows = [row for world in v.d_data(random.Random("m"), spec) for row in world]
    share = sum(x is None for row in rows for x in row) / (3 * len(rows))
    assert share == pytest.approx(0.10, abs=0.01)
    name = "D-partial-r0.5-equal-S30-missing"
    out = v._d_one((name, v.d_settings()[name], 0, 0.05, 200, "test2d"))
    assert len(out["bonferroni"]["reject"]) == 3                       # three contrasts, always


def test_bonferroni_uses_alpha_over_three():
    cl = _clusters(30, 2)
    dist = stats.bootstrap_distribution(cl, "patient_weighted", 400, rng_seed=0)
    wide = (stats.quantile(dist, 0.05 / 6), stats.quantile(dist, 1 - 0.05 / 6))
    narrow = (stats.quantile(dist, 0.025), stats.quantile(dist, 0.975))
    assert wide[0] < narrow[0] and wide[1] > narrow[1]


def test_d_settings_a_small_run_and_the_decisions():
    s = v.d_settings()
    assert len(s) == 32 and sum(x["missing"] for x in s.values()) == 8
    names = ["D-global-r0.1-equal-S30", "D-partial-r-0.4-unequal-S30"]
    res = v.run_ademp2d(reps=40, bootstrap=200, only=names, phase="test2d")
    assert len(res["rows"]) == 4 and res["module"] == "2d"
    part = next(r for r in res["rows"] if r["setting"].startswith("D-partial") and r["method"] == "bonferroni")
    assert part["power"] is not None
    assert "Decision 1" in v.ademp2d_report(res) and report.kind(res) == "ademp2d"
    rows = [{"method": "bonferroni", "fwer": 0.06, "setting": "x", "pattern": "global", "r": 0.1,
             "simultaneous_adequate": True, "simultaneous_coverage": 0.95},
            {"method": "unadjusted", "fwer": 0.12, "setting": "x", "pattern": "global", "r": 0.1,
             "simultaneous_adequate": False, "simultaneous_coverage": 0.88}]
    d = v.decide_2d(rows, 0.05925)
    assert d["bonferroni_above_limit"] == [("x", 0.06)] and d["negative_control_detected"]
    rows[1]["fwer"] = 0.05
    assert v.decide_2d(rows, 0.05925)["verdict"].startswith("DEFECT")
