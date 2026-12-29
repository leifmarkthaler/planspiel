"""
Distributions on the kernel's random streams - so a scenario does not
hand-roll them.

Every function takes ONE uniform and draws it from `stream` in one of three ways:

    key=None      the stream's counter (core.draw) - follows the course of events;
    key=...       the family's own address for that key (core.internal: origin "dist", the family, the key) - the
                  same value for the same key in every branch, however often and in whatever order it is asked
                  for; allowed in observe(). Two families on one key never share a number, and a number a
                  scenario asks for with core.keyed() is never one a distribution drew;
    uniform=u     a uniform the caller obtained (from core.keyed) to share it between draws on purpose - nothing
                  is drawn here; a key beside it is refused.

    uniform(state, stream, lo, hi, key=None)
    bernoulli(state, stream, p, key=None) -> bool
    categorical(state, stream, weights, key=None) -> a key of `weights` (dict) or an index (list)
    normal(state, stream, mu, sigma, key=None)
    lognormal(state, stream, median, sigma, key=None)   sigma of the log
    exponential(state, stream, mean, key=None)
    weibull(state, stream, scale, shape, key=None)
    arrivals(state, stream, rate_per_hour, start, end, clock0=0) -> [minute]
    weibull_cdf(x, scale, shape), weibull_sf(x, scale, shape), weibull_ppf(p, scale, shape)     no draw

THE ORDER OF EVERY DRAW: the parameters are checked; the transform is evaluated at the two ends of the uniform's
range, 2**-53 and 1 - 2**-53, WITHOUT drawing, and refused there (EndpointFailure) if a draw could be non-finite, or
zero or subnormal where the support excludes zero; only then is the uniform taken; then the transform. A refusal
advances no counter and hashes nothing.

THE TRANSFORMS are the public library functions: scipy.stats.expon.ppf, scipy.stats.weibull_min.ppf/cdf/sf and, for
the normal quantile, scipy.special.ndtri - each called once on the array [u_lo, u, u_hi]. SciPy is imported when a
family that needs it is called. A normal takes one uniform; without a key the counter advances by two, the second
step unhashed, so a stream's later draws keep the positions they had when a normal took two uniforms.

categorical(): the total and every boundary are correctly rounded sums (math.fsum); a category of weight zero is
never chosen; weights that are not finite or negative, a total that overflows and a total below the smallest normal
number are refused.

arrivals() is a non-homogeneous Poisson process by thinning under `max_rate`: candidate k of a call draws its gap
and its acceptance at addresses that carry the window and the clock offset (origin "arrival", [start, end, clock0,
k]) - the same call gives the same arrivals in every branch, whatever the agents do; another window on the same
stream is independent. rate_per_hour: a number, 24 numbers (by hour of the day), or a function (minute of the
day) -> rate, which needs max_rate. Refused before anything is drawn: a window that is not integers with
0 <= start < end, a clock offset that is not an integer in 0..1439, a rate or bound that is not finite or is
negative, a rate above max_rate at any minute of the window, an expected number of candidates above
ARRIVAL_EXPECTED. More than ARRIVAL_CANDIDATES candidates inside the window is a named error.
"""
import math
import numbers
from typing import Any, Callable, Dict, List, Optional, Sequence, Union

from . import core

ARRIVAL_EXPECTED = 500_000           # expected candidates of one call: above it, refused before any draw
ARRIVAL_CANDIDATES = 1_000_000       # candidates inside the window of one call (the exit probe is not counted)
SMALLEST_NORMAL = 2.0 ** -1022
_TOP_GAP = 36.74                     # -log(2**-53), rounded up: the largest gap in units of 60 / max_rate


class ArrivalRateError(ValueError):
    """A rate or its bound that the thinning cannot be done with."""


class ArrivalExpectedLimit(ValueError):
    """The parameters of a call expect more candidates than ARRIVAL_EXPECTED - the same for every seed."""


class ArrivalCandidateLimit(RuntimeError):
    """A call met more candidates inside its window than ARRIVAL_CANDIDATES."""


def _finite(x: Any) -> bool:
    """math.isfinite, and False instead of an OverflowError for an integer beyond the float range."""
    try:
        return math.isfinite(x)
    except OverflowError:
        return False


def _beyond(x: Any) -> bool:
    """An integer too large to be a float (10**400): finite, but not a binary64 number."""
    try:
        math.isfinite(x)
    except OverflowError:
        return True
    return False


def _plain(value: Any) -> Any:
    """A NumPy integer or float given as a parameter, as the plain number it is; anything else as it is."""
    if type(value) in (int, float, bool):
        return value
    if isinstance(value, numbers.Integral):
        return int(value)
    if isinstance(value, numbers.Real):
        return float(value)
    return value


U_LO = 2.0 ** -53
U_HI = 1.0 - 2.0 ** -53


class EndpointFailure(ValueError):
    """Valid parameters with which a draw at an end of the uniform's range would be non-finite, or zero or
    subnormal where the support excludes zero. The same for every seed."""


class EndpointMismatch(ArithmeticError):
    """The ends of the one SciPy call that transforms the uniform are not those of the check before the draw."""


def _quiet():
    import numpy
    return numpy.errstate(all="ignore")           # SciPy's overflow warnings: the values are judged here instead


def _expon_ppf(us, mean):
    from scipy import stats
    with _quiet():
        return [float(x) for x in stats.expon.ppf(us, scale=float(mean))]


def _weibull_ppf(us, scale, shape):
    from scipy import stats
    with _quiet():
        return [float(x) for x in stats.weibull_min.ppf(us, float(shape), scale=float(scale))]


def _number(family: str, name: str, value: Any) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not _finite(value):
        raise ValueError(f"{family}: {name} must be a finite number, got {value!r:.40}")


def endpoints(family: str, ends: Sequence[float], positive: bool, bound: Optional[float] = None) -> None:
    """Step 2 of the order: refuse parameters whose draws at the two ends are not usable. `positive`: the support
    excludes zero. `bound`: the largest magnitude an expression may produce (None on the Python route)."""
    lo, hi = ends
    if not (math.isfinite(lo) and math.isfinite(hi)):
        raise EndpointFailure(f"{family}: with these parameters a draw at an end of the uniform's range is not finite "
                              f"({lo!r}, {hi!r})")
    if positive and not lo >= SMALLEST_NORMAL:
        raise EndpointFailure(f"{family}: with these parameters the smallest draw is zero or subnormal ({lo!r})")
    if bound is not None and max(abs(lo), abs(hi)) > bound:
        raise EndpointFailure(f"{family}: with these parameters a draw can reach {max(abs(lo), abs(hi)):.6g}, which "
                              f"exceeds the bound {bound:g}")



def _source(state: Dict, stream: str, family: str, key: Any, at: Optional[float], uniform: Optional[float]) -> float:
    """The one uniform of a family: a supplied one (explicit sharing - the address is the caller's), else the
    stream's counter when there is no key, else the family's own address of the key (core.internal)."""
    if uniform is not None:
        if key is not None:
            raise ValueError(f"{family}: uniform= together with key= - two sources for one draw")
        if type(uniform) is not float:
            raise TypeError(f"{family}: uniform= must be a float, got {type(uniform).__name__}")
        if not 2.0 ** -53 <= uniform <= 1.0 - 2.0 ** -53:
            raise ValueError(f"{family}: uniform= must lie in [2**-53, 1 - 2**-53], got {uniform!r}")
        return uniform
    if key is None:
        return core.draw(state, stream, at)
    return core.internal(state, stream, "dist", family, key, 0, at)


def _categorical(weights, uniform):
    items = sorted(weights.items()) if isinstance(weights, dict) else list(enumerate(weights))
    ws = [w for _, w in items]
    if any(w < 0 or not (_finite(w) or _beyond(w)) for w in ws):
        raise ValueError("categorical: weights must be finite and non-negative")
    if any(_beyond(w) for w in ws):
        raise ValueError("categorical: the total of the weights overflows")
    try:
        total = math.fsum(ws)
    except OverflowError:
        raise ValueError("categorical: the total of the weights overflows") from None
    if math.isinf(total):
        raise ValueError("categorical: the total of the weights overflows")
    if total < SMALLEST_NORMAL:
        raise ValueError("categorical: weights with a total below the smallest normal number (2**-1022)")
    target = uniform() * total
    for i, (name, _) in enumerate(items):
        if target < math.fsum(ws[:i + 1]):
            return name
    return [name for name, w in items if w > 0][-1]



def uniform_rule(lo, hi, bound=None):
    """(check, transform) of the uniform family: the parameters and ends are checked now; transform(u) later."""
    _number("uniform", "lo", lo), _number("uniform", "hi", hi)
    if hi < lo:
        raise ValueError(f"uniform: hi {hi} < lo {lo}")
    endpoints("uniform", [lo + (hi - lo) * U_LO, lo + (hi - lo) * U_HI], False, bound)
    return lambda u: lo + (hi - lo) * u


def bernoulli_rule(p, bound=None):
    _number("bernoulli", "p", p)
    if not 0 <= p <= 1:
        raise ValueError(f"bernoulli: p {p} not in [0, 1]")
    return lambda u: u < p


def exponential_rule(mean, bound=None):
    _number("exponential", "mean", mean)
    if mean <= 0:
        raise ValueError("exponential: mean > 0")
    ends = _expon_ppf([U_LO, U_HI], mean)
    endpoints("exponential", ends, True, bound)

    def transform(u):
        lo, x, hi = _expon_ppf([U_LO, u, U_HI], mean)
        if [lo, hi] != ends:
            raise EndpointMismatch(f"exponential: the ends of the transform changed between the check and the draw")
        return x
    return transform


def weibull_rule(scale, shape, bound=None):
    _number("weibull", "scale", scale), _number("weibull", "shape", shape)
    if scale <= 0 or shape <= 0:
        raise ValueError(f"weibull: scale and shape > 0, got {scale!r}, {shape!r}")
    ends = _weibull_ppf([U_LO, U_HI], scale, shape)
    endpoints("weibull", ends, True, bound)

    def transform(u):
        lo, x, hi = _weibull_ppf([U_LO, u, U_HI], scale, shape)
        if [lo, hi] != ends:
            raise EndpointMismatch(f"weibull: the ends of the transform changed between the check and the draw")
        return x
    return transform



def _in_range(family: str, u: Any) -> None:
    """The normal quantile is asked only inside the range of the kernel's uniform - never at 0 or 1."""
    if not (isinstance(u, float) and U_LO <= u <= U_HI):
        raise ValueError(f"{family}: the uniform must lie in [2**-53, 1 - 2**-53], got {u!r:.40}")


def _ndtri(us):
    import numpy
    from scipy import special
    with _quiet():
        return [float(x) for x in special.ndtri(numpy.array(us, dtype=float))]


def _normal_ends():
    lo, hi = _ndtri([U_LO, U_HI])
    if not (math.isfinite(lo) and lo == -hi and 8.2 < hi < 8.22):
        raise EndpointMismatch(f"normal: the inverse at the two ends of the uniform's range is {lo!r}, {hi!r}")
    return lo, hi


def normal_inverse(u: float) -> float:
    """The standard normal quantile of a uniform in [2**-53, 1 - 2**-53]: scipy.special.ndtri, called once on the
    array [u_lo, u, u_hi]. Odd at the two ends, which are -+8.2095..."""
    if type(u) is not float or not U_LO <= u <= U_HI:
        raise ValueError(f"normal_inverse: a float in [2**-53, 1 - 2**-53], got {u!r}")
    ends = _normal_ends()
    lo, z, hi = _ndtri([U_LO, u, U_HI])
    if (lo, hi) != ends:
        raise EndpointMismatch("normal: the ends of the inverse changed between two calls")
    return z


def _exp(x: float) -> float:
    try:
        return math.exp(x)
    except OverflowError:
        return math.inf


def normal_rule(mu, sigma, bound=None):
    """(check, transform) of the normal: mu + sigma * z. sigma = 0: mu exactly, and the inverse is not called."""
    _number("normal", "mu", mu), _number("normal", "sigma", sigma)
    if sigma < 0:
        raise ValueError("normal: sigma >= 0")
    if sigma == 0:
        endpoints("normal", [mu, mu], False, bound)
        return lambda u: mu
    z_lo, z_hi = _normal_ends()
    ends = [mu + sigma * z_lo, mu + sigma * z_hi]
    endpoints("normal", ends, False, bound)

    def transform(u):
        _in_range("normal", u)
        lo, z, hi = _ndtri([U_LO, u, U_HI])
        if [mu + sigma * lo, mu + sigma * hi] != ends:
            raise EndpointMismatch("normal: the ends of the transform changed between the check and the draw")
        return mu + sigma * z
    return transform


def lognormal_rule(median, sigma, bound=None):
    """(check, transform) of the lognormal by its median: median * exp(sigma * z). sigma = 0: the median exactly.
    Refused before any draw: an upper end that is not finite, a lower end that is zero or subnormal."""
    _number("lognormal", "median", median), _number("lognormal", "sigma", sigma)
    if median <= 0:
        raise ValueError("lognormal: median > 0")
    if sigma < 0:
        raise ValueError("lognormal: sigma >= 0")
    if sigma == 0:
        endpoints("lognormal", [median, median], True, bound)
        return lambda u: median
    z_lo, z_hi = _normal_ends()
    ends = [median * _exp(sigma * z_lo), median * _exp(sigma * z_hi)]
    endpoints("lognormal", ends, True, bound)

    def transform(u):
        _in_range("lognormal", u)
        lo, z, hi = _ndtri([U_LO, u, U_HI])
        if [median * _exp(sigma * lo), median * _exp(sigma * hi)] != ends:
            raise EndpointMismatch("lognormal: the ends of the transform changed between the check and the draw")
        return median * math.exp(sigma * z)
    return transform


def _normal_source(state: Dict, stream: str, family: str, key: Any, at: Optional[float],
                   uniform: Optional[float]) -> float:
    """The one uniform of a normal or lognormal. Without a key the stream's counter gives it, and the counter is
    advanced once more without a hash: the place of the second uniform of today stays taken."""
    if uniform is not None or key is not None:
        return _source(state, stream, family, key, at, uniform)
    u = core.draw(state, stream, at)
    state["rng"][stream] = state["rng"].get(stream, 0) + 1
    return u



# ---------------------------------------------------------------- the families

def uniform(state: Dict, stream: str, lo: float, hi: float, key: Any = None, at: Optional[float] = None,
            uniform: Optional[float] = None) -> float:
    transform = uniform_rule(_plain(lo), _plain(hi))
    return transform(_source(state, stream, "uniform", key, at, uniform))


def bernoulli(state: Dict, stream: str, p: float, key: Any = None, at: Optional[float] = None,
              uniform: Optional[float] = None) -> bool:
    transform = bernoulli_rule(_plain(p))
    return transform(_source(state, stream, "bernoulli", key, at, uniform))


def categorical(state: Dict, stream: str, weights: Union[Dict[str, float], Sequence[float]], key: Any = None,
                at: Optional[float] = None, uniform: Optional[float] = None):
    """A dict: one of its keys (in sorted order - the result does not depend on how the dict was built); a list:
    an index."""
    return _categorical(weights, lambda: _source(state, stream, "categorical", key, at, uniform))


def normal(state: Dict, stream: str, mu: float = 0.0, sigma: float = 1.0, key: Any = None,
           at: Optional[float] = None, uniform: Optional[float] = None) -> float:
    transform = normal_rule(_plain(mu), _plain(sigma))
    return transform(_normal_source(state, stream, "normal", key, at, uniform))


def lognormal(state: Dict, stream: str, median: float, sigma: float, key: Any = None,
              at: Optional[float] = None, uniform: Optional[float] = None) -> float:
    transform = lognormal_rule(_plain(median), _plain(sigma))
    return transform(_normal_source(state, stream, "lognormal", key, at, uniform))


def exponential(state: Dict, stream: str, mean: float, key: Any = None, at: Optional[float] = None,
                uniform: Optional[float] = None) -> float:
    transform = exponential_rule(_plain(mean))
    return transform(_source(state, stream, "exponential", key, at, uniform))


def weibull(state: Dict, stream: str, scale: float, shape: float, key: Any = None, at: Optional[float] = None,
            uniform: Optional[float] = None) -> float:
    """A Weibull draw; the parameter order is scale, then shape, everywhere."""
    transform = weibull_rule(_plain(scale), _plain(shape))
    return transform(_source(state, stream, "weibull", key, at, uniform))


def _weibull_parameters(name: str, scale, shape) -> None:
    _number(name, "scale", scale), _number(name, "shape", shape)
    if scale <= 0 or shape <= 0:
        raise ValueError(f"{name}: scale and shape > 0, got {scale!r}, {shape!r}")


def weibull_cdf(x: float, scale: float, shape: float) -> float:
    """P(X <= x); 0 for x <= 0. A value that saturates at 0 or 1 is returned as it is."""
    _number("weibull_cdf", "x", x)
    _weibull_parameters("weibull_cdf", scale, shape)
    if x <= 0:
        return 0.0
    from scipy import stats
    with _quiet():
        return float(stats.weibull_min.cdf(float(x), float(shape), scale=float(scale)))


def weibull_sf(x: float, scale: float, shape: float) -> float:
    """P(X > x); 1 for x <= 0. A value that saturates at 0 or 1 is returned as it is."""
    _number("weibull_sf", "x", x)
    _weibull_parameters("weibull_sf", scale, shape)
    if x <= 0:
        return 1.0
    from scipy import stats
    with _quiet():
        return float(stats.weibull_min.sf(float(x), float(shape), scale=float(scale)))


def weibull_ppf(p: float, scale: float, shape: float) -> float:
    """The quantile at 0 <= p < 1; 0 at p = 0. p = 1 is refused (SciPy returns infinity there)."""
    _number("weibull_ppf", "p", p)
    _weibull_parameters("weibull_ppf", scale, shape)
    if not 0 <= p < 1:
        raise ValueError(f"weibull_ppf: p {p} not in [0, 1)")
    if p == 0:
        return 0.0
    x = _weibull_ppf([float(p)], scale, shape)[0]
    if not math.isfinite(x) or x == 0.0:
        raise ValueError(f"weibull_ppf: the quantile at p {p!r} is not a finite positive number ({x!r})")
    return x



# ---------------------------------------------------------------- arrivals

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
    """Arrival minutes in [start, end) - see the module's docstring. `max_rate`: an upper bound of the rate
    (needed for a function; else computed). A continuous process is one call over the whole span, sliced by the
    caller: two calls with different windows are independent."""
    start, end, clock0 = _plain(start), _plain(end), _plain(clock0)
    return _arrivals(rate_per_hour, start, end, clock0, max_rate,
                     lambda k, t: core.internal(state, stream, "arrival", "arrival-gap", [start, end, clock0, k], 0, t),
                     lambda k, minute: core.internal(state, stream, "arrival", "arrival-accept",
                                                     [start, end, clock0, k], 0, minute))


def _arrivals(rate_per_hour, start, end, clock0, max_rate, gap, accept) -> List[int]:
    if type(start) is not int or type(end) is not int or not 0 <= start < end:
        raise ValueError(f"arrivals: start and end must be integers with 0 <= start < end, got {start!r}, {end!r}")
    try:
        float(start), float(end)
    except OverflowError:               # the minutes of a call are floats while they are drawn
        raise ValueError("arrivals: start and end must lie inside the float range") from None
    if type(clock0) is not int or not 0 <= clock0 <= 1439:
        raise ValueError(f"arrivals: clock0 must be an integer minute of the day, 0 to 1439, got {clock0!r:.40}")
    rate = _rate_fn(rate_per_hour)
    if max_rate is None:
        if callable(rate_per_hour):
            raise ValueError("arrivals: a rate function needs max_rate")
        values = [rate_per_hour] if isinstance(rate_per_hour, (int, float)) else list(rate_per_hour)
        max_rate = max(values) if all(v == v for v in values) else float("nan")
    if not _finite(max_rate) or max_rate < 0:
        raise ArrivalRateError(f"arrivals: max_rate must be finite and >= 0, got {max_rate!r:.40}")
    # the refusals of the parameters first: they need no rate of any minute
    if max_rate > 0:
        if not 60.0 / max_rate * _TOP_GAP < 2.0 ** 1023:
            raise ArrivalRateError(f"arrivals: with max_rate {max_rate!r} the largest gap would overflow")
        if max_rate / 60 * (end - start) > ARRIVAL_EXPECTED:
            raise ArrivalExpectedLimit(f"arrivals: max_rate {max_rate!r} over {end - start} minutes expects more "
                                       f"than {ARRIVAL_EXPECTED} candidates")
    for minute in range(start, end):
        try:
            r = rate((clock0 + minute) % 1440)
        except OverflowError:                 # a number given as the rate that is beyond the float range
            r = None
        if r is None or not _finite(r) or r < 0:
            shown = "beyond the float range" if r is None else f"{r!r:.40}"
            raise ArrivalRateError(f"arrivals: the rate at minute {minute} is {shown}: rates must be finite and >= 0")
        if r > max_rate:
            raise ArrivalRateError(f"arrivals: the rate at minute {minute} is {r!r}, above max_rate {max_rate!r}")
    if max_rate == 0:
        return []
    out, t, k = [], float(start), 0
    while True:
        t += -60.0 / max_rate * math.log(1.0 - gap(k, t))
        if t >= end:
            return out
        if k >= ARRIVAL_CANDIDATES:
            raise ArrivalCandidateLimit(f"arrivals: more than {ARRIVAL_CANDIDATES} candidates inside the window")
        minute = int(t)
        if accept(k, minute) < rate((clock0 + minute) % 1440) / max_rate:
            out.append(minute)
        k += 1

