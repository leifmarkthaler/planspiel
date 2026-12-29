"""Refusals of dist.categorical and dist.arrivals at the edge of the float range, their order, and clock0.

1. AN INTEGER BEYOND THE FLOAT RANGE (10**400) as a weight, a rate or max_rate is a named refusal - ValueError for
   the categorical, ArrivalRateError for the arrivals - not an unnamed OverflowError from a conversion.
2. THE ORDER OF THE ARRIVAL CHECKS: the overflow and the expected-count refusals come before the check of every
   minute, so a call that is refused for its parameters does not first evaluate the rate at every minute of a long
   window. Where two refusals apply, the parameter refusal (overflow, expected count) wins over a rate of a single
   minute; a bound that is not finite or negative wins over both.
3. clock0 is an int, not a bool, in 0...1439, else refused with an error that names clock0.
"""
import pytest

from planspiel import core, dist
from kernel_names import kernel

HUGE = 10 ** 400


def state(seed=5):
    return {"seed": seed, "rng": {}, "clock": 0, "decisions": 0}


class Hashes:
    """Counts the hashed calls of the product without changing them."""

    def __init__(self, monkeypatch):
        self.n = 0
        draw, keyed = core.draw, core.keyed

        def d(*a, **k):
            self.n += 1
            return draw(*a, **k)

        def kk(*a, **k):
            self.n += 1
            return keyed(*a, **k)
        monkeypatch.setattr(core, "draw", d)
        monkeypatch.setattr(core, "keyed", kk)


class Rate:
    """A rate function that counts how often it is asked."""

    def __init__(self, value, spike_at=None, spike=None):
        self.value, self.spike_at, self.spike, self.asked = value, spike_at, spike, 0

    def __call__(self, minute):
        self.asked += 1
        return self.spike if minute == self.spike_at else self.value


# ---------------------------------------------------------------- 1. integers beyond the float range


@pytest.mark.parametrize("weights", [[1.0, HUGE], [HUGE], {"a": HUGE, "b": 1}, [HUGE, HUGE], [0.0, HUGE, 0.0]],
                         ids=["list", "alone", "dict", "two", "between-zeros"])
def test_a_weight_beyond_the_float_range_is_the_named_overflow_refusal(weights, monkeypatch):
    hashes = Hashes(monkeypatch)
    s = state()
    with pytest.raises(ValueError, match="^categorical: the total of the weights overflows"):
        kernel.categorical(s, "c", weights)
    assert hashes.n == 0 and s["rng"] == {}


def test_a_negative_weight_beyond_the_float_range_is_refused_as_negative(monkeypatch):
    hashes = Hashes(monkeypatch)
    with pytest.raises(ValueError, match="^categorical: weights must be finite and non-negative"):
        kernel.categorical(state(), "c", [1.0, -HUGE])
    assert hashes.n == 0


def test_large_integers_inside_the_float_range_are_ordinary_weights(monkeypatch):
    monkeypatch.setattr(core, "draw", lambda state, stream, at=None: 0.75)
    assert kernel.categorical(state(), "c", [10 ** 300, 10 ** 300]) == 1
    assert kernel.categorical(state(), "c", [1, 2, 1]) == 2


@pytest.mark.parametrize("rate,max_rate", [
    (HUGE, None), (HUGE, 60.0), (10, HUGE), ([1] * 23 + [HUGE], None), ([1] * 23 + [HUGE], 5.0),
    (lambda m: HUGE if m == 7 else 1.0, 5.0), (-HUGE, None), (lambda m: -HUGE, 5.0),
], ids=["rate", "rate-with-bound", "max-rate", "in-list-inferred", "in-list-with-bound", "function-minute",
        "negative", "negative-function"])
def test_a_rate_or_bound_beyond_the_float_range_is_an_arrival_rate_error(rate, max_rate, monkeypatch):
    hashes = Hashes(monkeypatch)
    with pytest.raises(kernel.ArrivalRateError, match="^arrivals: "):
        kernel.arrivals(state(), "arr", rate, 0, 1440, max_rate=max_rate)
    assert hashes.n == 0


def test_integer_rates_inside_the_float_range_are_ordinary():
    assert kernel.arrivals(state(), "arr", 30, 0, 600, max_rate=60) == \
        dist.arrivals(state(), "arr", 30, 0, 600, max_rate=60)
    assert kernel.arrivals(state(), "arr", [20 + h for h in range(24)], 0, 600) == \
        dist.arrivals(state(), "arr", [20 + h for h in range(24)], 0, 600)


# ---------------------------------------------------------------- 2. the order of the arrival checks


def test_an_expected_count_above_the_limit_is_refused_without_asking_for_a_single_rate(monkeypatch):
    hashes = Hashes(monkeypatch)
    rate = Rate(60.0)
    with pytest.raises(kernel.ArrivalExpectedLimit):
        kernel.arrivals(state(), "arr", rate, 0, 600_000, max_rate=60.0)
    assert rate.asked == 0 and hashes.n == 0


def test_an_overflowing_bound_is_refused_without_asking_for_a_single_rate(monkeypatch):
    hashes = Hashes(monkeypatch)
    rate = Rate(0.0)
    with pytest.raises(kernel.ArrivalRateError, match="overflow"):
        kernel.arrivals(state(), "arr", rate, 0, 600, max_rate=1e-307)
    assert rate.asked == 0 and hashes.n == 0


def test_where_two_refusals_apply_the_parameter_refusal_comes_first(monkeypatch):
    spike = Rate(30.0, spike_at=137, spike=600.0)               # one minute above the bound ...
    with pytest.raises(kernel.ArrivalExpectedLimit):          # ... in a window that expects too many candidates
        kernel.arrivals(state(), "arr", spike, 0, 1_100_000, max_rate=30.0)
    assert spike.asked == 0
    negative = Rate(-1.0)
    with pytest.raises(kernel.ArrivalRateError, match="overflow"):
        kernel.arrivals(state(), "arr", negative, 0, 600, max_rate=1e-307)
    assert negative.asked == 0


def test_a_bound_that_is_not_finite_or_negative_still_comes_before_everything(monkeypatch):
    for bad in (float("inf"), float("nan"), -1.0):
        rate = Rate(60.0)
        with pytest.raises(kernel.ArrivalRateError, match="max_rate must be finite"):
            kernel.arrivals(state(), "arr", rate, 0, 600_000, max_rate=bad)
        assert rate.asked == 0


def test_the_window_still_comes_first_and_a_valid_call_asks_every_minute_once_before_drawing(monkeypatch):
    rate = Rate(60.0)
    with pytest.raises(ValueError, match="start"):
        kernel.arrivals(state(), "arr", rate, -5, 600_000, max_rate=60.0)
    assert rate.asked == 0
    hashes = Hashes(monkeypatch)
    rate = Rate(30.0, spike_at=590, spike=600.0)
    with pytest.raises(kernel.ArrivalRateError, match="590"):
        kernel.arrivals(state(), "arr", rate, 0, 600, max_rate=60.0)
    assert rate.asked == 591 and hashes.n == 0                    # every minute up to the first bad one, no draw


def test_no_accepted_input_changes():
    wave = lambda minute: 30.0 + 20.0 * (minute % 7) / 7.0       # noqa: E731
    for seed in range(8):
        for args, kwargs in (((120, 0, 600), {}), ((30, 0, 600), {"max_rate": 60}), ((wave, 0, 1440), {"max_rate": 50.0}),
                             ((0.001, 5, 50), {}), ((0, 0, 600), {"max_rate": 0}), (([20.0 + h for h in range(24)], 30, 900, 700), {})):
            assert kernel.arrivals(state(seed), "arr", *args, **kwargs) == \
                dist.arrivals(state(seed), "arr", *args, **kwargs), (seed, args)
    assert kernel.arrivals(state(), "arr", 0.0, 0, 600, max_rate=5e-324 * 0) == []     # zero bound: no overflow check


# ---------------------------------------------------------------- 3. clock0: an integer minute of the day (confirmed 26 December 2026)

@pytest.mark.parametrize("clock0", [1440, -1, 2880, 0.0, 720.5, True, False, None, "0", 10 ** 6],
                         ids=["1440", "minus-one", "two-days", "float-zero", "fraction", "true", "false", "none",
                              "text", "million"])
def test_clock0_outside_an_integer_minute_of_the_day_is_refused_by_name(clock0):
    with pytest.raises((ValueError, TypeError), match="clock0"):
        kernel.arrivals(state(), "arr", 30, 0, 600, clock0, max_rate=60)


@pytest.mark.parametrize("clock0", [0, 1, 700, 1439], ids=["0", "1", "700", "1439"])
def test_clock0_inside_the_day_is_accepted(clock0):
    by_hour = [20.0 + h for h in range(24)]
    assert kernel.arrivals(state(), "arr", by_hour, 0, 600, clock0) == \
        dist.arrivals(state(), "arr", by_hour, 0, 600, clock0)
