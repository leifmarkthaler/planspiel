"""A window beyond the float range is a named refusal of dist.arrivals.

The arrival minutes of a call are floats while they are drawn. A window bound that no float can hold (10**400) is
refused with the window's ValueError, first of all - whatever the rates and the bound are. It does not end in an
unnamed OverflowError, and with a zero bound it does not go on to ask for the rate of every minute.
"""
import pytest

from planspiel import core, dist
from kernel_names import kernel

HUGE = 10 ** 400
FUNCTIONS = [kernel.arrivals, getattr(kernel, "windowed_arrivals")]


def state():
    return {"seed": 5, "rng": {}, "clock": 0, "decisions": 0}


class Asked(Exception):
    pass


def never(minute):
    raise Asked("the rate was asked for")


@pytest.mark.parametrize("function", FUNCTIONS, ids=["arrivals", "windowed_arrivals"])
@pytest.mark.parametrize("start,end,rate,max_rate", [
    (0, HUGE, 60, None), (0, HUGE, 1e-3, None), (0, HUGE, never, 60.0), (0, HUGE, never, 0.0),
    (HUGE, HUGE + 10, 60, None), (HUGE, HUGE + 10, never, 0), (HUGE, 2 * HUGE, never, 60.0),
], ids=["end", "end-small-rate", "end-function", "end-zero-bound", "start", "start-zero-bound", "both"])
def test_a_window_beyond_the_float_range_is_refused_by_name_before_anything_else(function, start, end, rate, max_rate, monkeypatch):
    hashed = []
    monkeypatch.setattr(core, "keyed", lambda *a, **k: hashed.append(a) or 0.5)
    monkeypatch.setattr(kernel, "internal", lambda *a, **k: hashed.append(a) or 0.5)
    with pytest.raises(ValueError, match="^arrivals: .*float range") as info:
        function(state(), "arr", rate, start, end, max_rate=max_rate)
    assert not isinstance(info.value, (kernel.ArrivalRateError, kernel.ArrivalExpectedLimit)) and hashed == []


def test_a_long_window_inside_the_float_range_is_what_it_was():
    assert kernel.arrivals(state(), "arr", 1e-9, 0, 10 ** 6) == dist.arrivals(state(), "arr", 1e-9, 0, 10 ** 6) == []
    with pytest.raises(kernel.ArrivalExpectedLimit):
        kernel.arrivals(state(), "arr", 60.0, 0, 10 ** 9)
    with pytest.raises(kernel.ArrivalExpectedLimit):
        kernel.windowed_arrivals(state(), "arr", never, 0, 2 ** 1000, max_rate=60.0)
