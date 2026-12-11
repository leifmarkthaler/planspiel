"""
Distributions on the kernel's random streams - so a scenario does not
hand-roll them.

Every function draws from `stream` either as a sequence (key=None: the
stream's counter, core.draw - follows the course of events) or per key
(key=...: core.keyed - the same value for the same key in every branch,
however often and in whatever order it is asked for; allowed in observe()).
A value that needs several uniforms takes them as [key, 0], [key, 1], ...

    uniform(state, stream, lo, hi, key=None)
    bernoulli(state, stream, p, key=None) -> bool
    categorical(state, stream, weights, key=None) -> a key of `weights` (dict) or an index (list)
    normal(state, stream, mu, sigma, key=None)
    lognormal(state, stream, median, sigma, key=None)   sigma of the log
    exponential(state, stream, mean, key=None)
    arrivals(state, stream, rate_per_hour, start, end, clock0=0) -> [minute]

arrivals() is a non-homogeneous Poisson process by thinning, entirely keyed
(candidate k's gap and acceptance are keys of their own): the same arrivals
in every branch, whatever the agents do. rate_per_hour: a number, 24 numbers
(by hour of the day), or a function (minute of the day) -> rate.
"""
import math
from typing import Any, Callable, Dict, List, Optional, Sequence, Union

from . import core


def _u(state: Dict, stream: str, key: Any, i: Optional[int] = None, at: Optional[float] = None) -> float:
    if key is None:
        return core.draw(state, stream, at)
    return core.keyed(state, stream, key if i is None else [key, i], at)


def uniform(state: Dict, stream: str, lo: float, hi: float, key: Any = None, at: Optional[float] = None) -> float:
    if hi < lo:
        raise ValueError(f"uniform: hi {hi} < lo {lo}")
    return lo + (hi - lo) * _u(state, stream, key, at=at)


def bernoulli(state: Dict, stream: str, p: float, key: Any = None, at: Optional[float] = None) -> bool:
    if not 0 <= p <= 1:
        raise ValueError(f"bernoulli: p {p} not in [0, 1]")
    return _u(state, stream, key, at=at) < p


def categorical(state: Dict, stream: str, weights: Union[Dict[str, float], Sequence[float]], key: Any = None,
                at: Optional[float] = None):
    """A dict: one of its keys (in sorted order - the result does not depend on
    how the dict was built); a list: an index."""
    items = sorted(weights.items()) if isinstance(weights, dict) else list(enumerate(weights))
    if not items or any(w < 0 for _, w in items) or sum(w for _, w in items) <= 0:
        raise ValueError("categorical: non-negative weights with a positive sum")
    target = _u(state, stream, key, at=at) * sum(w for _, w in items)
    acc = 0.0
    for name, w in items:
        acc += w
        if target < acc:
            return name
    return items[-1][0]


def normal(state: Dict, stream: str, mu: float = 0.0, sigma: float = 1.0, key: Any = None,
           at: Optional[float] = None) -> float:
    if sigma < 0:
        raise ValueError("normal: sigma >= 0")
    if key is None:
        return core.gauss(state, stream, mu, sigma, at)
    return core.keyed_gauss(state, stream, key, mu, sigma, at)


def lognormal(state: Dict, stream: str, median: float, sigma: float, key: Any = None,
              at: Optional[float] = None) -> float:
    if median <= 0:
        raise ValueError("lognormal: median > 0")
    return median * math.exp(normal(state, stream, 0.0, sigma, key, at))


def exponential(state: Dict, stream: str, mean: float, key: Any = None, at: Optional[float] = None) -> float:
    if mean <= 0:
        raise ValueError("exponential: mean > 0")
    return -mean * math.log(1.0 - _u(state, stream, key, at=at))


def _rate_fn(rate_per_hour) -> Callable[[int], float]:
    if callable(rate_per_hour):
        return rate_per_hour
    if isinstance(rate_per_hour, (int, float)):
        return lambda minute_of_day: float(rate_per_hour)
    if len(rate_per_hour) != 24:
        raise ValueError("arrivals: a rate per hour of the day needs 24 numbers")
    return lambda minute_of_day: float(rate_per_hour[(minute_of_day // 60) % 24])


def arrivals(state: Dict, stream: str, rate_per_hour, start: int, end: int, clock0: int = 0,
             max_rate: Optional[float] = None) -> List[int]:
    """Arrival minutes in [start, end) - see the module's docstring. `max_rate`:
    an upper bound of the rate (needed for a function; else computed)."""
    rate = _rate_fn(rate_per_hour)
    if max_rate is None:
        if callable(rate_per_hour):
            raise ValueError("arrivals: a rate function needs max_rate")
        values = [rate_per_hour] if isinstance(rate_per_hour, (int, float)) else list(rate_per_hour)
        max_rate = max(values)
    if any(rate((clock0 + m) % 1440) < 0 for m in range(start, end, 60)):
        raise ValueError("arrivals: rates >= 0")
    if max_rate <= 0:
        return []
    out, t, k = [], float(start), 0
    while True:
        t += -60.0 / max_rate * math.log(1.0 - core.keyed(state, stream, ["gap", k], at=t))
        if t >= end:
            return out
        minute = int(t)
        if core.keyed(state, stream, ["accept", k], at=minute) < rate((clock0 + minute) % 1440) / max_rate:
            out.append(minute)
        k += 1
