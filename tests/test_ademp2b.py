"""ADEMP 2 module B (docs/validation/ademp2.md): the continuous and count
generators against their stated truths and moments, the settings as
specified, the decision rules, the report, and ADEMP 1 unchanged by the
shared helpers."""

import math
import random
import statistics

import pytest

from planspiel import report, stats, validation as v


def _spec(**kw):
    base = {"kind": "continuous", "shape": "normal", "clusters": "equal", "effect": "shift", "seeds": 4000,
            "rho": 0.30, "var": 1.6, "estimand": "patient_weighted"}
    base.update(kw)
    base["truth"] = v.b_truth(base)
    return base


@pytest.mark.parametrize("shape", v.B_SHAPES)
def test_the_shapes_are_standardized(shape):
    rng = random.Random(f"shape|{shape}")
    xs = [v._shape(rng, shape, v._HET[i % 2]) for i in range(200000)]
    assert statistics.fmean(xs) == pytest.approx(0, abs=0.02)
    if shape != "heavy":                                   # t3: the variance estimate converges too slowly
        assert statistics.pvariance(xs) == pytest.approx(1, abs=0.05)
    else:
        q1, q3 = statistics.quantiles(xs, n=4)[0], statistics.quantiles(xs, n=4)[2]
        assert (q3 - q1) == pytest.approx(2 * 0.7649 / math.sqrt(3), rel=0.03)  # t3 quartile 0.7649, scaled


def test_the_skewed_shape_is_skewed():
    rng = random.Random("skew")
    xs = [v._shape(rng, "skewed", 1.0) for _ in range(200000)]
    m = statistics.fmean(xs)
    skew = statistics.fmean([(x - m) ** 3 for x in xs]) / statistics.pstdev(xs) ** 3
    assert 3 < skew < 9                                    # about 6.2, a noisy third moment


@pytest.mark.parametrize("shape", v.B_SHAPES)
@pytest.mark.parametrize("clusters", ("equal", "unequal"))
@pytest.mark.parametrize("estimand", ("patient_weighted", "seed_weighted"))
def test_continuous_truths(shape, clusters, estimand):
    if clusters == "equal" and estimand == "seed_weighted":
        pytest.skip("equal clusters: one estimand")
    spec = _spec(shape=shape, clusters=clusters, estimand=estimand)
    data = v.b_continuous(random.Random(f"t|{shape}|{clusters}|{estimand}"), spec)
    est = stats.estimate([(sum(w), len(w)) for w in data], estimand)
    assert est == pytest.approx(spec["truth"], abs=0.03)
    assert spec["truth"] == (0.3 if clusters == "equal" else (0.22 if estimand == "patient_weighted" else 0.30))


def test_the_intracluster_correlation_is_as_declared():
    for rho in (0.05, 0.30, 0.70):
        spec = _spec(effect="null", rho=rho, seeds=3000)
        data = v.b_continuous(random.Random(f"icc|{rho}"), spec)
        between = statistics.pvariance([statistics.fmean(w) for w in data])
        within = statistics.fmean([statistics.pvariance(w) for w in data]) * 10 / 9   # unbiased within seeds
        # var of a seed mean = rho var + (1 - rho) var / n
        assert between - within / 10 == pytest.approx(rho * 1.6, abs=0.06)


@pytest.mark.parametrize("dist", v.B_COUNTS)
@pytest.mark.parametrize("effect", ("null", "shift"))
def test_count_truths(dist, effect):
    spec = {"kind": "count", "dist": dist, "clusters": "equal", "effect": effect, "seeds": 6000,
            "estimand": "patient_weighted"}
    truth = v.b_truth(spec)
    data = v.b_counts(random.Random(f"c|{dist}|{effect}"), spec)
    ds = [d for w in data for d in w]
    sd = statistics.pstdev(ds)
    assert statistics.fmean(ds) == pytest.approx(truth, abs=5 * sd / math.sqrt(len(ds)) * 3)
    expected = {"poisson": -0.770415, "overdispersed": -0.770415, "zero_inflated": -0.462249, "rare": -0.0770415}
    assert truth == pytest.approx(0.0 if effect == "null" else expected[dist], abs=1e-6)


def test_counts_are_integers_and_zero_inflation_holds():
    spec = {"kind": "count", "dist": "zero_inflated", "clusters": "equal", "effect": "null", "seeds": 2000,
            "estimand": "patient_weighted"}
    ds = [d for w in v.b_counts(random.Random("zi"), spec) for d in w]
    assert all(d == int(d) for d in ds)
    assert sum(1 for d in ds if d == 0) / len(ds) > 0.4


def test_poisson_by_inversion():
    rng = random.Random("pois")
    for lam in (0.05, 1.0, 7.5, 60.0):
        xs = [v._poisson(rng, lam) for _ in range(40000)]
        assert statistics.fmean(xs) == pytest.approx(lam, rel=0.03, abs=0.005)
        assert statistics.pvariance(xs) == pytest.approx(lam, rel=0.06, abs=0.005)


def test_the_settings_are_as_specified():
    s = v.b_settings()
    assert len(s) == 165 and sum(len(x["methods"]) for x in s.values()) == 489
    nc = [x for x in s.values() if x["negative"]]
    assert len(nc) == 3 and all(x["patients_as_clusters"] and x["rho"] == 0.70 for x in nc)
    assert {x["truth"] for n, x in s.items() if "-unequal-shift-" in n and n.startswith("B-cont")} == {0.22, 0.30}


def test_a_small_run_the_decisions_and_the_report():
    names = [n for n in v.b_settings() if n.endswith("-S30-pati") and "-equal-" in n and "normal" in n] + \
        ["B-NC-subject-bootstrap-S30", "B-count-poisson-equal-null-S30-pati"]
    res = v.run_ademp2b(reps=30, bootstrap=100, only=names, phase="test2b")
    assert {r["group"] for r in res["rows"]} == {"continuous", "count"}
    d = res["decision"]
    assert set(d) >= {"validated_seeds", "percentile_inadequate", "replacement", "negative_control_detected",
                      "type1_outside_band", "verdict"}
    text = v.ademp2b_report(res)
    assert "Decision 1" in text and "Decision 5" in text and "Methodology references" in text
    edu = v.ademp2b_report(res, educational=True)
    assert edu.startswith(text) and "Continuous and count outcomes" in edu
    assert report.kind(res) == "ademp2b"


def _row(group, S, adequate, method="percentile", negative=False, effect="shift", rejection=0.05, kind=None):
    return {"setting": f"{group}-{S}-{effect}-{'nc' if negative else 'real'}", "method": method, "negative_control": negative, "seeds": S,
            "group": group, "outcome_kind": kind or ("count" if group.startswith("count") else "continuous"),
            "adequate": adequate, "coverage": 0.95 if adequate else 0.90, "mean_width": 1.0, "effect": effect,
            "rejection": rejection, "shape": "normal", "clusters": "equal", "estimand": "patient_weighted",
            "rho": 0.3, "var": 1.6}


def test_the_decision_rules():
    rows = [_row("continuous", 30, False), _row("continuous", 100, True), _row("count", 30, True),
            _row("count", 100, True), _row("count_rare", 30, False), _row("count_rare", 100, False),
            _row("continuous", 30, False, negative=True), _row("continuous", 30, True, effect="null", rejection=0.09)]
    for r in list(rows):
        if not r["negative_control"]:
            for m in ("bca", "t"):
                rows.append({**r, "method": m})
    d = v.decide_2b(rows, 5000)
    assert d["validated_seeds"] == {"continuous": 100, "count": 30, "count_rare": None}
    assert d["negative_control_detected"] is True
    assert any(x["rejection"] == 0.09 for x in d["type1_outside_band"])
    assert "count_rare: not validated" in d["verdict"]
    missed = v.decide_2b([_row("continuous", 30, True, negative=True)], 5000)
    assert missed["negative_control_detected"] is False and missed["verdict"].startswith("DEFECT")
