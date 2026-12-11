"""ADEMP 3 (docs/validation/ademp3.md, revision 3) - its generators, truths and
estimators, deterministically, before any pilot: the truths equal the
protocol's table, the generators reproduce them in large samples, the
ratio estimator's cluster-t SE equals a hand computation, the percentile
bootstrap uses the production quantile."""
import math
import random

import numpy as np
import pytest

from planspiel import stats
from planspiel import validation3 as v3


def spec(name):
    return v3.settings()[name]


def test_the_grid_has_51_settings_and_the_negative_control():
    assert len(v3.settings()) == 51 and v3.NEGATIVE_CONTROL in v3.settings()


@pytest.mark.parametrize("name,estimand,truth", [
    ("I-unequal-S30", "sys_world", -0.045), ("I-unequal-S30", "sys_patient", -0.025),
    ("I-equal-S30", "sys_world", -0.03), ("I-equal-S30", "sys_patient", -0.03),
    ("N-unequal-S30", "sys_world", 0.0225), ("N-unequal-S30", "sys_patient", 0.0125),
    ("N-equal-S30", "sys_world", 0.015), ("S-unequal-S30", "total", 0.0), ("S-unequal-S30", "peer", -0.15),
    ("R-unequal-S30", "recipient", -0.07), ("R-unequal-S30", "sys_world", -0.021),
    ("R-unequal-S30", "sys_patient", -0.07 / 6), ("R-unequal-S30", "applied_recipient", -0.07 / 0.6),
    ("R-unequal-S30", "applied_sys_world", -0.035), ("R-unequal-S30", "applied_sys_patient", -0.07 / 0.6 / 6),
    ("R-equal-S30", "applied_sys_world", -0.07 / 0.6 / 5), ("Z-unequal-S30", "recipient", 0.0),
    ("M-d0.5-informative-S30", "branch_weighted", -0.195), ("M-d0.8-informative-S30", "branch_weighted", -0.222),
    ("M-d0.8-informative-S30", "seed_weighted", -0.15), ("M-d0.5-equal-S30", "branch_weighted", -0.15),
])
def test_the_truths_are_the_protocols(name, estimand, truth):
    assert math.isclose(v3.truths(spec(name))[estimand], truth, abs_tol=1e-12)


def pooled(name, n=40_000):
    """Large-sample estimates from the generator: every estimand pooled over n worlds (one seed each)."""
    rng, s = random.Random(f"test|{name}"), spec(name)
    worlds = [v3.world(rng, s) for _ in range(n)]
    return {k: v3.estimate(c, k) for k, c in v3.clusters(worlds, s["dgm"]).items()}, worlds


@pytest.mark.parametrize("name", ["I-unequal-S30", "S-unequal-S30", "N-unequal-S30", "R-unequal-S30",
                                  "Z-unequal-S30", "M-d0.8-informative-S30"])
def test_the_generators_reproduce_the_truths(name):
    got, _ = pooled(name)
    for k, t in v3.truths(spec(name)).items():
        assert abs(got[k] - t) < 0.012, (name, k, got[k], t)


def test_structural_zeros_are_exact_and_the_stochastic_null_is_not_degenerate():
    for name in ("I-equal-S30", "N-unequal-S30", "R-equal-S30", "Z-equal-S30"):
        _, worlds = pooled(name, 5000)
        assert all(b[1] == 0 for w in worlds for b in w["branches"])          # peer sums: exactly 0
    _, worlds = pooled("Z-equal-S30", 20_000)
    effects = {b[0] for w in worlds for b in w["branches"]}
    assert effects == {-1, 0, 1}                                              # individual effects in both directions


def test_rejection_is_informative_and_restores_the_original():
    _, worlds = pooled("R-unequal-S30", 40_000)
    applied = [b[2] for w in worlds for b in w["branches"]]
    assert abs(sum(applied) / len(applied) - 0.6) < 0.01
    assert all(b[0] == 0 for w in worlds for b in w["branches"] if not b[2])  # refused: no change at all


def test_the_ratio_cluster_t_se_is_the_hand_computation():
    c = [(1.0, 2), (-3.0, 8), (0.0, 2), (-2.0, 8), (1.0, 4)]                  # informative counts
    theta = sum(a for a, _ in c) / sum(b for _, b in c)
    bbar = sum(b for _, b in c) / 5
    se = math.sqrt(sum((a - theta * b) ** 2 for a, b in c) / (5 * 4 * bbar ** 2))
    lo, hi = v3.t_interval(c, "branch_weighted", 0.05)
    assert math.isclose((hi - lo) / 2, stats.t_quantile(0.975, 4) * se)
    (slo, shi), _ = stats.t_interval(c, "patient_weighted", 0.05)            # the production ratio interval
    assert math.isclose(lo, slo) and math.isclose(hi, shi)
    applied = [(0.0, 0), (-1.0, 1), (0.0, 1), (-1.0, 1), (0.0, 0)]            # applied-only: seeds without one drop out
    lo, hi = v3.t_interval(applied, "applied_recipient", 0.05)
    assert lo < -2 / 3 < hi


def test_the_percentile_uses_the_production_quantile_and_fails_without_a_denominator():
    c = [(1.0, 2), (-1.0, 2), (0.0, 2), (2.0, 2)]
    idx = np.random.default_rng(1).integers(0, 4, size=(500, 4))
    lo, hi = v3.percentile(c, "recipient", 0.05, idx, np)
    dist = sorted((np.array([a for a, _ in c])[idx].sum(axis=1) / np.array([b for _, b in c])[idx].sum(axis=1)).tolist())
    assert math.isclose(lo, stats.quantile(dist, 0.025)) and math.isclose(hi, stats.quantile(dist, 0.975))
    none = [(0.0, 0)] * 4
    assert v3.percentile(none, "applied_recipient", 0.05, idx, np) is None


def test_a_small_run_has_every_measure_and_a_decision():
    out = v3.run(reps=20, bootstrap=200, workers=1, phase="test3", only=["I-equal-S10", "R-unequal-S10",
                                                                        "M-d0.8-K8-S100", "Z-equal-S10"])
    assert out["decision"]["structural_zeros_exact"] is True
    assert out["decision"]["negative_control"]["setting"] == v3.NEGATIVE_CONTROL
    row = next(r for r in out["rows"] if r["setting"] == "M-d0.8-K8-S100" and r["method"] == "branch_bootstrap")
    assert row["within_seed_correlation"] is not None and row["variance_inflation"] is not None
    assert any(r.get("cross") for r in out["rows"])                          # applied vs the attempted truth
    assert "Decision 1" in v3.report(out)
