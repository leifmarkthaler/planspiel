"""The internal address domain, the family tags and the arrival addresses of the sampling kernel
(docs/random-streams.md), on the product.

The tests name the product's functions through tests/kernel_names.py:

    kernel.internal_address    core.internal_address - the canonical bytes of an internal address
    kernel.internal            core.internal - the midpoint uniform of such an address
    kernel.tagged_uniform, tagged_bernoulli, tagged_categorical, tagged_exponential
                               dist.uniform, bernoulli, categorical, exponential - one uniform at the family's
                               own address, with the optional uniform= for explicit sharing
    kernel.windowed_arrivals   dist.arrivals - addresses that carry the window and the clock
    kernel.arrivals            dist.arrivals as well: the two names are one function

THE ADDRESS:  b"planspiel-internal|2|" + canonical([seed, stream, origin, family, key, site, 0])
  origin  "dist", "expr" or "arrival" - set by the library, never by a caller
  site    the static site of an expression draw; 0 for dist and arrival draws
  the last element is reserved and always 0

TESTED HERE: sharing across branches (a7), dist and expr separated by origin (a6), arrivals (r7, r9, r13, r14), a
refusal draws nothing (d2). The bytes of an address, distinct addresses, the content of the arrival addresses and
their independence across windows are in tests/test_kernel_restored_rules.py; the comparison of dist.arrivals with
an independent reference is there too.

`site` must be a non-negative int. uniform= together with key= is refused; a call with uniform= and no key is the
sharing form.
"""
import hashlib
import inspect
import math

import pytest

from planspiel import core, dist, identity
from kernel_names import kernel

PREFIX = b"planspiel-internal|2|"
LOW = 2.0 ** -53
TOP = 1.0 - 2.0 ** -53


def state(seed=7, **extra):
    return dict({"seed": seed, "rng": {}, "clock": 0, "decisions": 0}, **extra)


def k1_of(address: bytes) -> float:
    return (2 * (int.from_bytes(hashlib.sha256(address).digest()[:8], "big") >> 12) + 1) / 2 ** 53


class Record:
    """Replaces kernel.internal: records what is asked for and returns the given uniforms in order (the last
    again), or - with `real` - what the real function returns."""

    def __init__(self, monkeypatch, uniforms=(0.5,), real=False):
        self.asked, self.uniforms = [], list(uniforms)
        original = kernel.internal

        def internal(state, stream, origin, family, key, site=0, at=None):
            self.asked.append((stream, origin, family, key, site))
            if real:
                return original(state, stream, origin, family, key, site, at)
            return self.uniforms[min(len(self.asked) - 1, len(self.uniforms) - 1)]
        monkeypatch.setattr(kernel, "internal", internal)


class Core:
    """Counts core.draw and core.keyed without changing them."""

    def __init__(self, monkeypatch):
        self.calls = []
        draw, keyed = core.draw, core.keyed
        monkeypatch.setattr(core, "draw", lambda s, stream, at=None: self.calls.append(("draw", stream)) or draw(s, stream, at))
        monkeypatch.setattr(core, "keyed", lambda s, stream, key, at=None: self.calls.append(("keyed", stream, key)) or keyed(s, stream, key, at))


# ---------------------------------------------------------------- the canonical bytes


def test_a6_the_same_tuple_from_dist_and_from_an_expression_has_other_bytes():
    key = ["p01", "high_risk", "baseline"]
    d = kernel.internal_address(41, "model:high_risk", "dist", "bernoulli", key, 0, 0)
    e = kernel.internal_address(41, "model:high_risk", "expr", "bernoulli", key, 0, 0)
    assert d != e
    assert hashlib.sha256(d).hexdigest() == "5904b7a3c49f3aa0342b5060488908d54bc0f14c10abdb2e6ef48dd4f93f20ac"
    assert hashlib.sha256(e).hexdigest() == "b940c21ff4c175a32b1e2175c081d629f22e98ba190f0bf7b50810799f48368f"


@pytest.mark.parametrize("bad", [
    dict(origin="user"), dict(origin="keyed"), dict(origin=None), dict(origin="DIST"),
    dict(seed=1.0), dict(seed=True), dict(seed="7"),
    dict(slot=2), dict(slot=-1), dict(slot=True), dict(slot=0.0),
    dict(site=-1), dict(site=1.5), dict(site=True), dict(site=None),
], ids=lambda b: "-".join(f"{k}={v!r}" for k, v in b.items()))
def test_an_address_outside_the_domain_is_refused(bad):
    args = dict(seed=7, stream="pain", origin="dist", family="normal", key="p1", site=0, slot=0)
    args.update(bad)
    with pytest.raises((ValueError, TypeError), match="|".join(bad)):
        kernel.internal_address(**args)


# ---------------------------------------------------------------- internal(): the K1 uniform of the address


def test_internal_is_the_k1_uniform_of_its_address_and_changes_nothing():
    s = state()
    u = kernel.internal(s, "pain", "dist", "normal", "p1")
    assert u == k1_of(b'planspiel-internal|2|[7,"pain","dist","normal","p1",0,0]') == \
        core.midpoint_uniform(hashlib.sha256(kernel.internal_address(7, "pain", "dist", "normal", "p1", 0, 0)).digest())
    assert LOW <= u <= TOP and s == state()
    assert kernel.internal(s, "pain", "expr", "normal", "p1", 3) == \
        k1_of(b'planspiel-internal|2|[7,"pain","expr","normal","p1",3,0]')


def test_a7_the_same_draw_in_two_branches_has_the_same_bytes_and_value():
    a = state(clock=0)
    b = state(clock=300, decisions=9, rng={"pain": 4})
    assert kernel.internal(a, "pain", "dist", "bernoulli", ["p1", 2]) == \
        kernel.internal(b, "pain", "dist", "bernoulli", ["p1", 2])
    assert kernel.tagged_bernoulli(a, "pain", 0.5, key="p1") == kernel.tagged_bernoulli(b, "pain", 0.5, key="p1")
    assert kernel.tagged_uniform(a, "x", 1.0, 2.0, key=3) == kernel.tagged_uniform(b, "x", 1.0, 2.0, key=3)
    assert b["rng"] == {"pain": 4}


def test_internal_refuses_an_origin_outside_the_set_and_a_seed_that_is_not_an_integer():
    with pytest.raises(ValueError, match="origin"):
        kernel.internal(state(), "pain", "scenario", "normal", "p1")
    with pytest.raises(TypeError, match="seed"):
        kernel.internal(state(seed=1.5), "pain", "dist", "normal", "p1")


def test_a_temporal_perturbation_replaces_an_internal_draw_after_the_cut_and_counts_it():
    s = state(clock=10)
    plain = kernel.internal(s, "pain", "dist", "normal", "p1", at=20)
    with core.perturb_future(after=15) as coverage:
        late = kernel.internal(s, "pain", "dist", "normal", "p1", at=20)
        early = kernel.internal(s, "pain", "dist", "normal", "p1", at=12)
    assert late != plain and early == kernel.internal(s, "pain", "dist", "normal", "p1", at=12)
    assert coverage["pain"]["perturbed"] == 1 and coverage["pain"]["kept"] == 1
    assert late == k1_of(b'planspiel-internal|2|[7,"pain","dist","normal","p1",0,0]|future')


# ---------------------------------------------------------------- family tags

FAMILIES = [
    ("uniform", lambda f, s, **k: f.tagged_uniform(s, "x", 1.0, 3.0, **k), lambda u: 1.0 + 2.0 * u),
    ("bernoulli", lambda f, s, **k: f.tagged_bernoulli(s, "x", 0.25, **k), lambda u: u < 0.25),
    ("categorical", lambda f, s, **k: f.tagged_categorical(s, "x", {"a": 0.25, "b": 0.75}, **k),
     lambda u: "a" if u < 0.25 else "b"),
    ("exponential", lambda f, s, **k: f.tagged_exponential(s, "x", 2.0, **k), lambda u: dist.exponential_rule(2.0)(u)),      # the library transform (scipy.stats.expon.ppf)
]


@pytest.mark.parametrize("family,call,rule", FAMILIES, ids=[f[0] for f in FAMILIES])
def test_a_keyed_family_draws_at_its_family_tagged_address(family, call, rule, monkeypatch):
    seen = Core(monkeypatch)
    s = state()
    out = call(kernel, s, key=["p1", 4])
    u = k1_of(PREFIX + core.canonical([7, "x", "dist", family, ["p1", 4], 0, 0]))
    assert out == rule(u) and type(out) is type(rule(u))
    assert seen.calls == [] and s == state()                       # not the user domain, no counter
    recorded = Record(monkeypatch)
    call(kernel, state(), key=["p1", 4], at=12)
    assert recorded.asked == [("x", "dist", family, ["p1", 4], 0)]


def test_families_on_one_key_never_share_and_the_raw_key_stays_in_the_user_domain():
    s = state()
    values = [kernel.internal(s, "x", "dist", f, "k") for f in ("uniform", "bernoulli", "categorical", "exponential")]
    values.append(core.midpoint_uniform(hashlib.sha256(b'keyed|[7,"x","k"]').digest()))
    assert len(set(values)) == 5
    assert core.keyed(s, "x", "k") == int.from_bytes(hashlib.sha256(b'keyed|[7,"x","k"]').digest()[:8], "big") / 2 ** 64


@pytest.mark.parametrize("family,call,rule", FAMILIES, ids=[f[0] for f in FAMILIES])
def test_without_a_key_a_family_draws_from_the_counter_as_today(family, call, rule, monkeypatch):
    recorded = Record(monkeypatch)
    a, b = state(), state()
    old = {"uniform": lambda s: dist.uniform(s, "x", 1.0, 3.0), "bernoulli": lambda s: dist.bernoulli(s, "x", 0.25),
           "categorical": lambda s: kernel.categorical(s, "x", {"a": 0.25, "b": 0.75}),
           "exponential": lambda s: dist.exponential(s, "x", 2.0)}[family]
    assert [call(kernel, a) for _ in range(20)] == [old(b) for _ in range(20)]
    assert a["rng"] == b["rng"] == {"x": 20} and recorded.asked == []


# ---------------------------------------------------------------- uniform= (explicit sharing)


@pytest.mark.parametrize("family,call,rule", FAMILIES, ids=[f[0] for f in FAMILIES])
def test_a_supplied_uniform_is_used_as_it_is_and_nothing_is_drawn(family, call, rule, monkeypatch):
    seen, recorded = Core(monkeypatch), Record(monkeypatch)
    for u in (LOW, 0.2, 0.7, TOP):
        s = state()
        assert call(kernel, s, uniform=u) == rule(u)
        assert s == state()
    assert seen.calls == [] and recorded.asked == []


def test_a7_one_uniform_shared_on_purpose_reaches_both_consumers():
    s = state()
    shared = core.midpoint_uniform(hashlib.sha256(b'keyed|[7,"shared","p1"]').digest())   # what core.keyed gives under K1
    assert kernel.tagged_bernoulli(s, "a", 0.5, uniform=shared) == (shared < 0.5)
    assert kernel.tagged_uniform(s, "b", 0.0, 10.0, uniform=shared) == 10.0 * shared


@pytest.mark.parametrize("family,call,rule", FAMILIES, ids=[f[0] for f in FAMILIES])
def test_a_supplied_uniform_together_with_a_key_is_refused(family, call, rule, monkeypatch):
    seen, recorded = Core(monkeypatch), Record(monkeypatch)
    with pytest.raises(ValueError, match="uniform=.*key="):
        call(kernel, state(), uniform=0.5, key="p1")
    assert seen.calls == [] and recorded.asked == []


@pytest.mark.parametrize("u", [0.0, 1.0, 2.0 ** -54, math.nextafter(TOP, 2.0), -0.5, 1.5, float("nan"), float("inf"),
                               0, 1, True, "0.5", [0.5]],
                         ids=["zero", "one", "below-low", "above-top", "negative", "above-one", "nan", "inf", "int-0",
                              "int-1", "bool", "text", "list"])
def test_a_supplied_uniform_is_a_float_inside_the_k1_range(u):
    with pytest.raises((ValueError, TypeError), match="uniform="):
        kernel.tagged_bernoulli(state(), "x", 0.5, uniform=u)


# ---------------------------------------------------------------- T-D2 for the tagged families


@pytest.mark.parametrize("call", [
    lambda f, s, **k: f.tagged_uniform(s, "x", 3.0, 1.0, **k), lambda f, s, **k: f.tagged_bernoulli(s, "x", 1.5, **k),
    lambda f, s, **k: f.tagged_categorical(s, "x", [5e-324, 0.0], **k),
    lambda f, s, **k: f.tagged_exponential(s, "x", 0.0, **k),
], ids=["uniform", "bernoulli", "categorical", "exponential"])
def test_d2_a_refused_parameter_draws_nothing_on_any_route(call, monkeypatch):
    seen, recorded = Core(monkeypatch), Record(monkeypatch)
    for kwargs in ({}, {"key": "p1"}, {"uniform": 0.5}):
        s = state()
        with pytest.raises(ValueError):
            call(kernel, s, **kwargs)
        assert s == state()
    assert seen.calls == [] and recorded.asked == []


# ---------------------------------------------------------------- arrivals with the window in the address


def test_arrivals_draw_nothing_from_the_user_domain_or_the_counter(monkeypatch):
    seen = Core(monkeypatch)
    s = state(5)
    assert kernel.windowed_arrivals(s, "arr", 60, 0, 600) != []
    assert seen.calls == [] and s == state(5)


def test_r9_one_call_over_the_span_is_sliced_by_the_caller():
    whole = kernel.windowed_arrivals(state(5), "arr", 60, 0, 1200)
    left, right = [m for m in whole if m < 600], [m for m in whole if m >= 600]
    assert left + right == whole and left and right
    two = kernel.windowed_arrivals(state(5), "arr", 60, 0, 600) + kernel.windowed_arrivals(state(5), "arr", 60, 600, 1200)
    assert two != whole                                           # the same law, not the same realisation
    assert abs(len(two) - len(whole)) < 200 and all(0 <= m < 1200 for m in two)


def test_r7_arrivals_are_equal_in_two_branches():
    a, b = state(9), state(9, clock=300, decisions=4, rng={"arr": 17})
    assert kernel.windowed_arrivals(a, "arr", 40, 0, 300) == kernel.windowed_arrivals(b, "arr", 40, 0, 300) != []
    assert b["rng"] == {"arr": 17}


def test_r13_r14_a_common_maximum_gives_identical_candidates_and_inferred_maxima_do_not(monkeypatch):
    recorded = Record(monkeypatch, real=True)
    high = kernel.windowed_arrivals(state(5), "arr", 60, 0, 600, max_rate=60)
    asked_high = list(recorded.asked)
    del recorded.asked[:]
    low = kernel.windowed_arrivals(state(5), "arr", 30, 0, 600, max_rate=60)
    assert recorded.asked == asked_high and len(low) < len(high)
    remaining = list(high)
    for minute in low:                                            # a subset, repeated minutes counted
        remaining.remove(minute)
    del recorded.asked[:]
    inferred = kernel.windowed_arrivals(state(5), "arr", 30, 0, 600)
    assert len(recorded.asked) != len(asked_high) and inferred != low      # other candidates: no subset claim


@pytest.mark.parametrize("args,kwargs,error", [
    ((60, 0, 600), {"max_rate": 30}, "ArrivalRateError"), ((10, 0, 600), {"max_rate": 0}, "ArrivalRateError"),
    ((1e-307, 0, 600), {}, "ArrivalRateError"), ((60.0, 0, 500_001), {}, "ArrivalExpectedLimit"),
    ((10 ** 400, 0, 600), {}, "ArrivalRateError"), ((10, -1, 5), {}, "ValueError"),
], ids=["above-bound", "zero-bound", "overflow", "expected", "beyond-float", "window"])
def test_every_refusal_of_the_arrivals_holds_and_draws_nothing(args, kwargs, error, monkeypatch):
    recorded, seen = Record(monkeypatch), Core(monkeypatch)
    with pytest.raises(getattr(kernel, error, ValueError)):
        kernel.windowed_arrivals(state(), "arr", *args, **kwargs)
    assert recorded.asked == [] and seen.calls == []
    assert kernel.windowed_arrivals(state(), "arr", 0, 0, 600, max_rate=0) == [] and recorded.asked == []

