"""The Monte Carlo benchmark of the paired statistics (planspiel.validation) -
a small, deterministic CI version (300 repetitions, 400 resamples). The full
benchmark: python -m planspiel.validation (5,000 x 2,000)."""

import pytest

from planspiel import validation

REPS, BOOT = 300, 400


@pytest.fixture(scope="module")
def results():
    return {s: validation.run_setting(s, REPS, 0.05, BOOT) for s in validation.SETTINGS}


@pytest.mark.parametrize("setting", [s for s, v in validation.SETTINGS.items() if not v[4]])
def test_the_estimator_is_unbiased_and_covers(results, setting):
    r = results[setting]
    assert abs(r["bias"]) < 4 * r["empirical_sd"] / REPS ** 0.5, r
    assert r["verdict"] == "ok", r


@pytest.mark.parametrize("setting", [s for s, v in validation.SETTINGS.items() if v[4]])
def test_the_negative_controls_are_detected(results, setting):
    assert results[setting]["verdict"] == "detected", results[setting]


def test_the_wrong_weighting_is_biased_by_the_difference_of_the_estimands(results):
    r = results["wrong_weighting"]
    assert r["bias"] == pytest.approx(-0.175 - -0.075, abs=4 * r["empirical_sd"] / REPS ** 0.5)


def test_ignoring_clusters_gives_too_narrow_intervals(results):
    assert results["patient_bootstrap"]["mean_width"] < 0.85 * results["clustered_outcomes"]["mean_width"]


def test_the_null_rejects_at_about_alpha(results):
    assert results["null_independent"]["excludes_zero"] <= 0.05 + 3 * (0.05 * 0.95 / REPS) ** 0.5 + 0.02


def test_it_is_reproducible():
    a = validation.run_setting("rare_events", 50, 0.05, 200)
    b = validation.run_setting("rare_events", 50, 0.05, 200)
    assert {k: v for k, v in a.items() if k != "runtime_s"} == {k: v for k, v in b.items() if k != "runtime_s"}


# ---------------------------------------------------------------- the ADEMP benchmark - structure, small

def test_the_ademp_grid_is_the_designed_one():
    s = validation.ademp_settings()
    assert len([k for k, v in s.items() if not v["negative"]]) == 48          # amendment 1: + mixed effect
    assert len([k for k, v in s.items() if v["negative"]]) == 6
    assert s["S30-unequal-rr0.5-patient_weighted"]["truth"] == pytest.approx(-0.11)
    assert s["S30-unequal-rr0.5-seed_weighted"]["truth"] == pytest.approx(-0.15)
    assert s["S30-fixed-none-rare-rr0.5"]["truth"] == pytest.approx(-0.01)
    assert s["S30-fixed-strong-common-mixed"]["truth"] == pytest.approx(-0.075)
    assert s["S30-fixed-none-rare-mixed"]["truth"] == pytest.approx(-0.005)


def test_the_generated_effects_match_their_truths():
    """Each generator's mean against the truth derived before the run (amendment 1, table)."""
    import random
    for name in ("S100-fixed-strong-common-mixed", "S100-fixed-none-common-null", "S100-fixed-strong-rare-rr0.5"):
        spec = validation.ademp_settings()[name]
        rng = random.Random(name)
        diffs = [d for _ in range(20) for ds in validation.gen_fixed(rng, 100, spec["between"], spec["rate"],
                                                                     spec["effect"]) for d in ds]
        assert abs(sum(diffs) / len(diffs) - spec["truth"]) < 4 * (0.6 / len(diffs)) ** 0.5, name


def test_the_null_generator_has_mean_zero_and_variation():
    import random
    rng = random.Random(1)
    diffs = [d for ds in validation.gen_fixed(rng, 400, "strong", "common", "null") for d in ds]
    assert abs(sum(diffs) / len(diffs)) < 4 * (0.3 / len(diffs)) ** 0.5 and len(set(diffs)) == 3


def test_a_small_ademp_run():
    names = ["S30-fixed-none-common-rr0.5", "S30-unequal-rr0.5-seed_weighted", "S30-NC-wrong-weighting"]
    res = validation.run_ademp(reps=60, bootstrap=200, only=names, phase="pilot")
    rows = {(r["setting"], r["method"]): r for r in res["rows"]}
    assert set(rows) == {(names[0], m) for m in validation.METHODS} | {(names[1], m) for m in validation.METHODS} | \
        {(names[2], "percentile")}
    assert rows[(names[2], "percentile")]["bias"] == pytest.approx(-0.04, abs=0.03)   # -0.15 against -0.11
    assert all(r["failures"] == 0 for r in res["rows"])
    assert all(r["coverage_unconditional"] == r["coverage"] for r in res["rows"])   # no failure: equal
    assert "Decision (rule fixed before the run)" in validation.ademp_report(res)


def test_the_decision_rule():
    def row(setting, method, cov, adequate, width=0.1):
        return {"setting": setting, "method": method, "negative_control": False, "seeds": 30, "coverage": cov,
                "adequate": adequate, "mean_width": width}
    rows = [row("a", "percentile", 0.92, False), row("a", "bca", 0.94, True), row("a", "t", 0.93, False),
            row("b", "percentile", 0.95, True), row("b", "bca", 0.945, True), row("b", "t", 0.93, True)]
    d = validation.decide(rows)
    assert d["alternatives"]["bca"]["qualifies"] and not d["alternatives"]["t"]["qualifies"]
    assert d["verdict"].startswith("bca qualifies")
    rows[4]["coverage"] = 0.93                                              # bca now > 1 point worse in b
    assert validation.decide(rows)["verdict"].startswith("the percentile interval stays")
