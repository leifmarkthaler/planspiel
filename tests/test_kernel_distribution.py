"""The blocking distribution checks of the sampling kernel, in the suite (docs/validation/README.md).

The list of statistical tests and its length m are fixed in tests/reference/blocking_tests.json; every test runs
at 0.01 / m. Seeds, keys and streams are fixed, so the checks are deterministic. The suite runs every test of the
list with N keys (the full size of 200,000 is run for the release evidence with the same code:
`python tests/reference/family_checks.py out.json`, a release step: docs/validation/README.md); the first arrival
test runs at its full size, the three added ones (a thinned case, and the dispersion of both) with 200 seeds.
At this size the tests are pins for gross errors and do not stand for the full-size run.

Exact checks beside the list: zero-weight categories never occur; the forced boundary controls of a rare category;
arrivals reproduced exactly; a repeated run of the reference worlds within a build.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import family_checks as f  # noqa: E402
from planspiel import dist  # noqa: E402

N = 5_000
PLAN = f.plan()


def test_the_list_is_the_fixed_one():
    assert f.M == 118 == len(PLAN) and f.LIST["ids"] == [t["id"] for t in PLAN]
    assert len(set(f.LIST["ids"])) == 118 and f.ALPHA == 0.01 / 118
    kinds = {}
    for t in PLAN:
        kinds[t["kind"]] = kinds.get(t["kind"], 0) + 1
    assert kinds == {"ks": 36, "uniform": 9, "bernoulli": 36, "categorical": 24, "arrivals": 4, "independence": 9}


@pytest.mark.parametrize("test", PLAN, ids=[t["id"] for t in PLAN])
def test_a_family_draws_its_distribution(test):
    result = f.run(test, N)
    assert result["p"] >= f.ALPHA, (test["id"], result)
    if test["kind"] == "independence":
        assert result["r_sqrt_n"] <= result["threshold"]
    if test["kind"] == "uniform":
        assert result["inside"]
    if test["kind"] == "bernoulli":
        assert result["booleans"]
    if test["kind"] == "categorical":
        assert result["zero_cells_empty"], result["counts"]


def test_a_category_of_weight_zero_never_occurs():
    for seed in f.SEEDS:
        s = f.state(seed)
        keyed = {dist.categorical(s, "f2-categorical", f.WEIGHTS["zero"], key=k) for k in range(20_000)}
        counter = {dist.categorical(s, "f2-categorical", f.WEIGHTS["zero"]) for _ in range(20_000)}
        assert keyed == counter == {0, 2}
        assert {dist.categorical(s, "c", {"a": 0.0, "b": 1.0, "c": 0.0}, key=k) for k in range(2_000)} == {"b"}


def test_the_forced_boundary_of_a_rare_category():
    weights = f.WEIGHTS["rare"]
    import math
    boundary = weights[0] / math.fsum(weights)                       # the rare category is chosen below it
    below, above = math.nextafter(boundary, 0.0), math.nextafter(boundary, 1.0)
    assert dist.categorical(f.state(1), "c", weights, uniform=below) == 0
    assert dist.categorical(f.state(1), "c", weights, uniform=above) == 1
    assert dist.categorical(f.state(1), "c", weights, uniform=2.0 ** -53) == 0
    assert dist.categorical(f.state(1), "c", weights, uniform=1 - 2.0 ** -53) == 1


def test_arrivals_are_reproduced_exactly():
    first = dist.arrivals(f.state(3), "f2-arr", 60, 0, 600, max_rate=60)
    assert dist.arrivals(f.state(3), "f2-arr", 60, 0, 600, max_rate=60) == first and len(first) > 500
    assert first == sorted(first) and all(type(m) is int and 0 <= m < 600 for m in first)


def test_r1_the_reference_worlds_are_identical_on_a_repeated_run():
    from make_reference_hashes import compute
    assert compute() == compute()
