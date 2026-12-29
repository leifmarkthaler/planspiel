"""Distributions on the kernel's streams (dist.py)."""

import copy
import math

import pytest

from planspiel import core, dist


def fresh(seed=1):
    return core.new_state(seed, {"version": "t"}, 10_000)


def test_keyed_draws_leave_the_state_alone_and_repeat():
    s = fresh()
    before = core.digest(s)
    a = [dist.exponential(s, "consult", 20, key=f"p{i}") for i in range(5)]
    assert core.digest(s) == before
    assert a == [dist.exponential(copy.deepcopy(s), "consult", 20, key=f"p{i}") for i in range(5)]
    assert dist.bernoulli(s, "flag", 0.3, key="p1") == (core.internal(s, "flag", "dist", "bernoulli", "p1") < 0.3)   # its own address


def test_sequence_draws_advance_their_stream_only():
    s = fresh()
    dist.exponential(s, "a", 10)
    dist.normal(s, "b", 0, 1)
    assert s["rng"] == {"a": 1, "b": 2}                       # Box-Muller: two uniforms


def test_the_means_are_right():
    s = fresh()
    n = 20000
    assert abs(sum(dist.exponential(s, "e", 15, key=i) for i in range(n)) / n - 15) < 0.4
    assert abs(sum(dist.bernoulli(s, "b", 0.2, key=i) for i in range(n)) / n - 0.2) < 0.01
    assert abs(sum(dist.uniform(s, "u", 2, 4, key=i) for i in range(n)) / n - 3) < 0.02
    logs = sorted(dist.lognormal(s, "l", 30, 0.5, key=i) for i in range(n))
    assert abs(logs[n // 2] - 30) < 1.0                                  # the median
    counts = {}
    for i in range(n):
        c = dist.categorical(s, "c", {"minor": 6, "moderate": 3, "serious": 1}, key=i)
        counts[c] = counts.get(c, 0) + 1
    assert abs(counts["serious"] / n - 0.1) < 0.01 and abs(counts["minor"] / n - 0.6) < 0.015
    assert dist.categorical(s, "c", [0, 0, 5], key=1) == 2


def test_categorical_does_not_depend_on_how_the_dict_was_built():
    s = fresh()
    a = [dist.categorical(s, "c", {"x": 1, "y": 2, "z": 3}, key=i) for i in range(50)]
    b = [dist.categorical(s, "c", {"z": 3, "x": 1, "y": 2}, key=i) for i in range(50)]
    assert a == b


def test_arrivals_follow_the_rate_and_its_hours():
    s = fresh()
    day = [0.0] * 6 + [4.0] * 12 + [1.0] * 6                       # quiet night, busy day
    calls = []
    for seed in range(40):
        calls += dist.arrivals(fresh(seed), "calls", day, 0, 1440)
    expected = 40 * sum(day)
    assert abs(len(calls) - expected) < 4 * math.sqrt(expected)
    assert not [m for m in calls if m < 360]                          # no rate, no arrivals
    one = dist.arrivals(s, "calls", day, 0, 1440)
    assert one == sorted(one) and all(0 <= m < 1440 for m in one)
    assert one == dist.arrivals(copy.deepcopy(s), "calls", day, 0, 1440)   # keyed: always the same


def test_arrivals_with_a_shift_start_and_a_rate_function():
    s = fresh()
    night_only = dist.arrivals(s, "calls", lambda mod: 6.0 if mod < 360 else 0.0, 0, 600, clock0=1320,
                               max_rate=6.0)                     # 22:00 + 10 h: only 00:00-06:00 count
    assert night_only and all(120 <= m < 480 for m in night_only)


def test_a_constant_rate():
    s = fresh()
    assert dist.arrivals(s, "calls", 0, 0, 1440) == []
    assert len(dist.arrivals(s, "calls", 3, 0, 600)) > 0


@pytest.mark.parametrize("call", [
    lambda s: dist.bernoulli(s, "x", 1.5),
    lambda s: dist.categorical(s, "x", {}),
    lambda s: dist.categorical(s, "x", {"a": -1, "b": 2}),
    lambda s: dist.exponential(s, "x", 0),
    lambda s: dist.lognormal(s, "x", -1, 1),
    lambda s: dist.uniform(s, "x", 3, 1),
    lambda s: dist.arrivals(s, "x", [1] * 23, 0, 60),
    lambda s: dist.arrivals(s, "x", lambda m: 1.0, 0, 60),
])
def test_wrong_parameters_are_errors(call):
    with pytest.raises(ValueError):
        call(fresh())
