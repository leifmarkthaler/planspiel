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
