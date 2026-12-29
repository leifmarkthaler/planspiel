"""Three rules of the sampling kernel, on the product (through tests/kernel_names.py):

    dist.categorical   exact boundaries, a zero weight is never chosen, invalid weights refused before a draw
    dist.arrivals      rates checked against their bound, the window, the expected count, the candidate limit
    core.check_seed    a seed is an int

The test names carry short labels (f3a to f3g for the categorical, r1 to r14 for the arrivals, a2 for the seed, d2
for "a refusal draws nothing").

Every expected value is a literal, exact rational arithmetic in this file, or - where it says so - the product's
function on an input for which two rules agree. The uniforms are fed by a test double where a test needs a
particular one. The arrival addresses are tested in tests/test_kernel_l3_addresses.py and
tests/test_kernel_restored_rules.py.

The expected-count refusal is ArrivalExpectedLimit; the arrival errors for rates are ValueErrors; a seed that is not
an int, a bool included, is a TypeError.
"""
import collections
import hashlib
import math
import os
import random
import re
from fractions import Fraction

import pytest

from planspiel import core, dist, identity

TOP = float.fromhex("0x1.fffffffffffffp-1")          # 1 - 2**-53, the largest K1 uniform
LOW = float.fromhex("0x1.0000000000000p-53")         # 2**-53, the smallest
SMALLEST_NORMAL = 2.0 ** -1022
SIX = [0.7759585674357169, 0.24905265606175775, 0.05185325369909766, 0.15685132230226662, 0.3717933555623072, 0.0]
BATTERY_DIGEST = "c8bf1e7ffd23dd27afbed46d76578d59c76b685237c6605a6d4071cf042ed064"


def rules():
    from kernel_names import kernel
    return kernel


def state(seed=5):
    return {"seed": seed, "rng": {}, "clock": 0, "decisions": 0}


class Feed:
    """A test double for core.draw and core.keyed: returns the given uniforms in order (the last one again when
    they run out, if `repeat`), and records what was asked for."""

    def __init__(self, monkeypatch, uniforms, repeat=True):
        self.uniforms, self.repeat, self.asked = list(uniforms), repeat, []
        monkeypatch.setattr(core, "draw", lambda state, stream, at=None: self._next(("counter", stream)))
        monkeypatch.setattr(core, "keyed", lambda state, stream, key, at=None: self._next(("keyed", stream, key)))

    def _next(self, what):
        self.asked.append(what)
        i = len(self.asked) - 1
        if i < len(self.uniforms):
            return self.uniforms[i]
        assert self.repeat, "more uniforms asked for than the test gave"
        return self.uniforms[-1]


class Count:
    """Counts the hashed calls of the product without changing them, with key and value."""

    def __init__(self, monkeypatch):
        self.calls = []
        draw, keyed = core.draw, core.keyed

        def d(state, stream, at=None):
            u = draw(state, stream, at)
            self.calls.append((("counter", stream), u))
            return u

        def k(state, stream, key, at=None):
            u = keyed(state, stream, key, at)
            self.calls.append(((stream, tuple(key) if isinstance(key, list) else key), u))
            return u
        monkeypatch.setattr(core, "draw", d)
        monkeypatch.setattr(core, "keyed", k)


# ---------------------------------------------------------------- the categorical rule in exact arithmetic


def reference(items, u):
    """The categorical rule with exact rationals: the total and every prefix boundary are the correctly rounded exact
    sums, the target is the binary64 product, the result the first boundary above it, else the last positive
    weight. `items`: [(name, weight)] in the order of the rule. Returns ("is", name, fallback) or ("refused", why)."""
    ws = [w for _, w in items]
    if any(math.isnan(w) or math.isinf(w) or w < 0 for w in ws):
        return ("refused", "finite and non-negative")
    exact = sum((Fraction(w) for w in ws), Fraction(0))
    if exact >= Fraction(2) ** 1024 - Fraction(2) ** 970:           # rounds to infinity in binary64
        return ("refused", "overflows")
    total = exact.numerator / exact.denominator
    if total < SMALLEST_NORMAL:
        return ("refused", "smallest normal")
    target = u * total
    acc = Fraction(0)
    for name, w in items:
        acc += Fraction(w)
        if target < acc.numerator / acc.denominator:
            return ("is", name, False)
    return ("is", [name for name, w in items if w > 0][-1], True)


def battery():
    """300 weight vectors (zeros, ordinary, very small and very large weights mixed; the six-vector first) and for
    each the two ends, eight hashed K1 midpoints and two uniforms exactly on a boundary ratio."""
    rnd = random.Random(20261223)
    vectors = [SIX, [0.7, 0.2, 0.1, 0.0], [0.1, 0.2, 0.3, 0.4], [SMALLEST_NORMAL, 0.0], [0.0, 1.0]]
    while len(vectors) < 300:
        n = rnd.randint(1, 8)
        scale = rnd.choice([1.0, 1.0, 1e-300, 1e300, 1e-150])
        v = [rnd.choice([0.0, rnd.random(), rnd.random() * scale, 10.0 ** rnd.uniform(-12, 12)]) for _ in range(n)]
        vectors.append(v)
    cases = []
    for i, v in enumerate(vectors):
        us = [LOW, TOP, 0.25, 0.5]
        for j in range(8):
            p = int.from_bytes(hashlib.sha256(f"f2-categorical|{i}|{j}".encode()).digest()[:8], "big")
            us.append((2 * (p >> 12) + 1) / 2 ** 53)
        cases += [(v, u) for u in us]
    return cases


def battery_lines(result_of):
    return [f"{[w.hex() for w in v]}|{u.hex()}|{result_of(list(enumerate(v)), u)!r}" for v, u in battery()]


def test_reference_gives_the_designs_prepared_cases():
    top = lambda w: reference(list(enumerate(w)), TOP)      # noqa: E731
    assert top([0.7, 0.2, 0.1, 0.0]) == ("is", 2, False)
    assert top(SIX) == ("is", 4, False)
    assert top([5e-324, 0.0]) == ("refused", "smallest normal")
    assert top([SMALLEST_NORMAL, 0.0]) == ("is", 0, True)
    assert reference(list(enumerate([0.0, 1.0])), LOW) == ("is", 1, False)
    assert reference(list(enumerate([1.0, 1.0, 2.0])), 0.25) == ("is", 1, False)
    assert reference(list(enumerate([1e308, 1e308])), 0.5) == ("refused", "overflows")
    assert reference(list(enumerate([0.0, 0.0])), 0.5) == ("refused", "smallest normal")
    assert math.fsum(SIX) == 1.6055091550611462


def test_reference_battery_has_the_recorded_digest():
    lines = battery_lines(reference)
    assert len(lines) == 3600
    assert hashlib.sha256("\n".join(lines).encode()).hexdigest() == BATTERY_DIGEST


# ---------------------------------------------------------------- categorical (T-F3a to T-F3g)


def result(weights, u, monkeypatch, key=None):
    Feed(monkeypatch, [u])
    try:
        return ("is", rules().categorical(state(), "c", weights, key=key))
    except ValueError as e:
        return ("refused", str(e))


def test_f3a_a_trailing_zero_is_never_chosen_at_the_highest_midpoint(monkeypatch):
    assert result([0.7, 0.2, 0.1, 0.0], TOP, monkeypatch) == ("is", 2)
    assert result(SIX, TOP, monkeypatch) == ("is", 4)
    assert result([0.0, 1.0], LOW, monkeypatch) == ("is", 1)
    assert result({"b": 1.0, "a": 1.0}, LOW, monkeypatch) == ("is", "a")
    assert result({"b": 1.0, "a": 1.0, "c": 0.0}, TOP, monkeypatch) == ("is", "b")


@pytest.mark.parametrize("weights", [[5e-324, 0.0], [0.0, 0.0], [], [1e-320, 1e-320], {}],
                         ids=["subnormal", "all-zero", "empty-list", "subnormal-sum", "empty-dict"])
def test_f3b_a_total_below_the_smallest_normal_is_refused(weights, monkeypatch):
    feed = Feed(monkeypatch, [0.5])
    with pytest.raises(ValueError, match=r"^categorical: .*smallest normal"):
        rules().categorical(state(), "c", weights)
    assert feed.asked == []


def test_f3c_a_smallest_normal_total_gives_a_positive_category(monkeypatch):
    assert result([SMALLEST_NORMAL, 0.0], TOP, monkeypatch) == ("is", 0)
    assert result([0.0, SMALLEST_NORMAL, 0.0], TOP, monkeypatch) == ("is", 1)        # the fallback: last positive
    assert result([SMALLEST_NORMAL, 0.0], LOW, monkeypatch) == ("is", 0)
    assert result({"a": 0.0, "b": SMALLEST_NORMAL, "c": 0.0}, TOP, monkeypatch) == ("is", "b")


def test_f3d_boundaries_are_exact_and_the_target_on_a_boundary_goes_up(monkeypatch):
    assert result([1.0, 1.0, 2.0], 0.25, monkeypatch) == ("is", 1)
    assert result([1.0, 1.0, 2.0], math.nextafter(0.25, 0.0), monkeypatch) == ("is", 0)
    assert result([1.0, 1.0, 2.0], 0.5, monkeypatch) == ("is", 2)
    assert result([1.0, 1.0, 2.0], math.nextafter(0.5, 0.0), monkeypatch) == ("is", 1)
    # the correctly rounded prefix 0.1 + 0.2 + 0.3 is 0.6; a running sum gives 0.6000000000000001
    assert result([0.1, 0.2, 0.3, 0.4], 0.6, monkeypatch) == ("is", 3)
    assert result([0.1, 0.2, 0.3, 0.4], math.nextafter(0.6, 0.0), monkeypatch) == ("is", 2)


@pytest.mark.parametrize("weights,why", [
    ([1e308, 1e308], "the total of the weights overflows"),
    ([1.0, -0.5], "finite and non-negative"),
    ([1.0, float("nan")], "finite and non-negative"),
    ([1.0, float("inf")], "finite and non-negative"),
    ({"a": 1.0, "b": -1e-300}, "finite and non-negative"),
], ids=["overflow", "negative", "nan", "infinite", "negative-in-a-dict"])
def test_invalid_weights_are_refused_by_name_before_any_draw(weights, why, monkeypatch):
    feed = Feed(monkeypatch, [0.5])
    s = state()
    with pytest.raises(ValueError, match="^categorical: .*" + re.escape(why)):
        rules().categorical(s, "c", weights)
    assert feed.asked == [] and s["rng"] == {}                    # T-D2


def test_f3e_agrees_with_scipy_rv_discrete_away_from_boundaries(monkeypatch):
    from scipy import stats
    rnd = random.Random(7)
    checked = 0
    for _ in range(60):
        v = [rnd.choice([0.0, rnd.random(), rnd.random()]) for _ in range(rnd.randint(2, 7))]
        total = math.fsum(v)
        if total <= 0:
            continue
        probs = [w / total for w in v]
        table = stats.rv_discrete(values=(list(range(len(v))), probs))
        bounds = [math.fsum(v[:i + 1]) / total for i in range(len(v))]
        for _ in range(25):
            u = rnd.random()
            if any(abs(u - b) < 1e-9 for b in bounds):
                continue
            assert result(v, u, monkeypatch) == ("is", int(table.ppf(u))), (v, u)
            checked += 1
    assert checked > 1200


def test_f3f_equals_the_exact_rule_on_the_battery(monkeypatch):
    f = rules()
    words = {"finite and non-negative": "finite and non-negative", "overflows": "the total of the weights overflows",
             "smallest normal": "smallest normal"}
    fallbacks = 0
    for v, u in battery():
        expected = reference(list(enumerate(v)), u)
        feed = Feed(monkeypatch, [u])
        if expected[0] == "refused":
            with pytest.raises(ValueError, match=re.escape(words[expected[1]])):
                f.categorical(state(), "c", v)
            assert feed.asked == []
        else:
            assert f.categorical(state(), "c", v) == expected[1], (v, u)
            assert v[expected[1]] > 0
            assert feed.asked == [("counter", "c")]
            fallbacks += expected[2]
    assert fallbacks >= 1


def test_f3g_the_battery_has_the_same_digest_on_this_interpreter(monkeypatch):
    f = rules()

    def result_of(items, u):
        Feed(monkeypatch, [u])
        try:
            return ("is", f.categorical(state(), "c", [w for _, w in items]))
        except ValueError as e:
            return ("refused", next(k for k in ("finite and non-negative", "overflows", "smallest normal")
                                    if k in str(e)))
    lines = battery_lines(lambda items, u: result_of(items, u) if reference(items, u)[0] == "refused"
                          else result_of(items, u) + (reference(items, u)[2],))
    assert hashlib.sha256("\n".join(lines).encode()).hexdigest() == BATTERY_DIGEST


# ---------------------------------------------------------------- arrivals: refusals (T-R1 to T-R3, T-R10, T-R12)


def refused(error, match, monkeypatch, *args, **kwargs):
    f = rules()
    counted = Count(monkeypatch)
    s = state()
    with pytest.raises(ValueError if error == "ValueError" else getattr(f, error), match=match) as info:
        f.arrivals(s, "arr", *args, **kwargs)
    assert counted.calls == [] and s["rng"] == {}                  # T-D2: nothing was drawn
    return info.value


def test_r1_a_rate_above_its_bound_is_refused(monkeypatch):
    e = refused("ArrivalRateError", "arrivals: .*max_rate", monkeypatch, 60, 0, 600, max_rate=30)
    assert isinstance(e, ValueError)


def test_r2_a_single_minute_above_the_bound_is_refused(monkeypatch):
    spike = lambda minute: 600.0 if minute == 137 else 30.0      # noqa: E731
    refused("ArrivalRateError", "arrivals: .*137", monkeypatch, spike, 0, 600, max_rate=30)
    assert len(rules().arrivals(state(), "arr", spike, 0, 137, max_rate=30)) > 0     # the window ends before it
    refused("ArrivalRateError", "arrivals: .*", monkeypatch, spike, 0, 600, 1440 - 137 + 5, max_rate=30)


def test_r3_a_positive_rate_with_a_zero_bound_is_refused_and_zero_with_zero_is_empty(monkeypatch):
    refused("ArrivalRateError", "arrivals: .*max_rate", monkeypatch, 10, 0, 600, max_rate=0)
    counted = Count(monkeypatch)
    f = rules()
    assert f.arrivals(state(), "arr", 0, 0, 600, max_rate=0) == []
    assert f.arrivals(state(), "arr", 0, 0, 600) == []
    assert f.arrivals(state(), "arr", [0.0] * 24, 0, 600) == []
    assert f.arrivals(state(), "arr", lambda m: 0.0, 0, 600, max_rate=0.0) == []
    assert counted.calls == []                                     # zero draws, no terminating gap


@pytest.mark.parametrize("rate,max_rate", [
    (-1, None), (float("nan"), None), (float("inf"), None), (lambda m: -0.5 if m == 3 else 1.0, 2.0),
    (10, float("inf")), (10, float("nan")), (10, -1.0), ([1.0] * 23 + [float("nan")], 5.0),
], ids=["negative", "nan", "infinite", "negative-minute", "max-infinite", "max-nan", "max-negative", "nan-in-list"])
def test_rates_and_the_bound_must_be_finite_and_not_negative(rate, max_rate, monkeypatch):
    refused("ArrivalRateError", "^arrivals: ", monkeypatch, rate, 0, 1440, max_rate=max_rate)


@pytest.mark.parametrize("start,end", [(-10, 50), (50, 50), (60, 10), (0.5, 10), (0, 10.0), (True, 10), (0, None)],
                         ids=["negative-start", "empty", "reversed", "fractional-start", "float-end", "bool", "none"])
def test_the_window_is_integers_with_zero_le_start_lt_end(start, end, monkeypatch):
    e = refused("ValueError", "^arrivals: .*start", monkeypatch, 10, start, end)
    assert not isinstance(e, rules().ArrivalRateError)


def test_the_existing_refusals_of_form_stay(monkeypatch):
    f = rules()
    with pytest.raises(ValueError, match="24 numbers"):
        f.arrivals(state(), "arr", [1.0] * 23, 0, 60)
    with pytest.raises(ValueError, match="needs max_rate"):
        f.arrivals(state(), "arr", lambda m: 1.0, 0, 60)


def test_r10_a_bound_whose_largest_gap_overflows_is_refused(monkeypatch):
    refused("ArrivalRateError", "arrivals: .*overflow", monkeypatch, 1e-307, 0, 600)
    refused("ArrivalRateError", "arrivals: .*overflow", monkeypatch, 1e-307, 0, 600, max_rate=1e-307)
    refused("ArrivalRateError", "arrivals: .*overflow", monkeypatch, 0.0, 0, 600, max_rate=5e-324)
    assert 60.0 / 1e-300 * 36.74 < 2.0 ** 1023
    assert rules().arrivals(state(), "arr", 1e-300, 0, 600) == []          # one gap, far beyond the window


def test_r12_an_expected_count_above_the_limit_is_refused_before_any_draw(monkeypatch):
    f = rules()
    assert f.ARRIVAL_EXPECTED == 500_000 and f.ARRIVAL_CANDIDATES == 1_000_000
    refused("ArrivalExpectedLimit", "arrivals: .*500000", monkeypatch, 60.0, 0, 500_001)
    refused("ArrivalExpectedLimit", "arrivals: ", monkeypatch, 10.0, 0, 500_001, max_rate=60.0)
    monkeypatch.setattr(f, "ARRIVAL_EXPECTED", 10)
    assert isinstance(f.arrivals(state(), "arr", 60.0, 0, 10), list)         # exactly at the limit: not above it
    refused("ArrivalExpectedLimit", "arrivals: ", monkeypatch, 60.0, 0, 11)
    assert isinstance(rules().ArrivalExpectedLimit("x"), ValueError)


# ---------------------------------------------------------------- arrivals: what a valid call gives


def test_r7_arrivals_are_equal_in_two_branches():
    f = rules()
    a = state(9)
    b = dict(state(9), clock=300, decisions=4, rng={"arr": 17, "other": 3})
    assert f.arrivals(a, "arr", 40, 0, 300) == f.arrivals(b, "arr", 40, 0, 300) != []
    assert a["rng"] == {} and b["rng"] == {"arr": 17, "other": 3}


def candidates(calls):
    gaps = {key[1][1]: u for key, u in calls if key[1][0] == "gap"}
    accepts = {key[1][1]: u for key, u in calls if key[1][0] == "accept"}
    return gaps, accepts


# ---------------------------------------------------------------- the seed (T-A2)


@pytest.mark.parametrize("seed", [0, 5, -3, 2 ** 70], ids=["zero", "five", "negative", "large"])
def test_a2_an_integer_seed_is_accepted_and_its_counter_address_starts_with_its_decimal_form(seed):
    assert rules().check_seed(seed) is seed
    assert re.fullmatch(r"-?[0-9]+\|s\|0", f"{seed}|s|0")


@pytest.mark.parametrize("seed", [1.0, 1.5, "1", None, True, False, [1], b"1", float("nan"), 1 + 0j],
                         ids=["float-whole", "float", "text", "none", "true", "false", "list", "bytes", "nan",
                              "complex"])
def test_a2_anything_else_is_refused(seed):
    with pytest.raises(TypeError, match="seed"):
        rules().check_seed(seed)


# ---------------------------------------------------------------- no second implementation in the package


def test_no_module_of_the_package_names_a_pending_module():
    assert callable(rules().arrivals)
    root = os.path.dirname(core.__file__)
    uses = []
    for folder, _, names in os.walk(root):
        for name in names:
            # no module of the package names a module called f2_pending (the name of an earlier second implementation)
            if name.endswith(".py") and name not in ("f2_pending.py", "f2_pending_expr.py"):
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    if "f2_pending" in f.read():
                        uses.append(os.path.relpath(os.path.join(folder, name), root))
    assert uses == []
