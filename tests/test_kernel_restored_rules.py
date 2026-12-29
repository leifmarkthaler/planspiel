"""Rules of the sampling kernel stated on the product with expected values from outside it
(docs/random-streams.md).

    arrival addresses carry window, clock and candidate, families arrival-gap / arrival-accept
    T-R4   a high-rate control            T-R5   a gap that does not advance
    T-R6   the candidate ceiling is the named error ArrivalCandidateLimit
    T-R8   another window is independent  T-R11  two hashes per candidate and one more
    the bytes of an internal address      T-A3   distinct canonical addresses
    T-E5   the trailing draw of an expression keeps its site
    the interim producer is one of an EARLIER known protocol

WHERE THE EXPECTED VALUES COME FROM. None is taken from planspiel.dist or planspiel.core:
  - address bytes: written out by hand from the address form, and compared with tests/reference/independent_k1.py;
  - arrival counts, minutes and digests: literals computed with tests/reference/independent_arrivals.py (its own
    thinning loop on independent_k1's hash; no Planspiel import) BEFORE the product was run on these cases, and
    the product is also compared with that reference call by call;
  - T-R5 and T-E5: supplied uniforms and hand arithmetic (60 + 1.1e-16 is 60.0; 10 + 0.75 * 10 is 17.5);
  - T-A3: the byte strings themselves.
"""
import hashlib
import json
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference"))

from planspiel import core, dist, identity, verify  # noqa: E402
from planspiel.model.expr import Expr  # noqa: E402
import independent_arrivals as reference  # noqa: E402
import independent_k1 as k1  # noqa: E402

PREFIX = b"planspiel-internal|2|"
LOW = 2.0 ** -53
TOP = 1.0 - 2.0 ** -53


def state(seed=7):
    return {"seed": seed, "rng": {}, "clock": 0, "decisions": 0}


def digest(minutes):
    return hashlib.sha256(json.dumps(minutes).encode()).hexdigest()


class Record:
    """Replaces core.internal: records (stream, origin, family, key, site) and returns the real uniform, or the
    supplied ones in order."""

    def __init__(self, monkeypatch, uniforms=None):
        self.asked, original = [], core.internal

        def internal(state, stream, origin, family, key, site=0, at=None):
            self.asked.append((stream, origin, family, key, site))
            if uniforms is None:
                return original(state, stream, origin, family, key, site, at)
            return uniforms[len(self.asked) - 1]            # an IndexError if more is asked than was supplied
        monkeypatch.setattr(core, "internal", internal)


def test_the_references_of_this_file_import_nothing_from_planspiel():
    import ast
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference")
    for name in ("independent_arrivals.py", "independent_k1.py"):
        tree = ast.parse(open(os.path.join(here, name), encoding="utf-8").read())
        names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names] + \
                [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        assert names and not [m for m in names if m.split(".")[0] == "planspiel"], (name, names)


# ---------------------------------------------------------------- the canonical bytes

def test_the_bytes_of_an_internal_address_are_the_designs():
    a = core.internal_address
    cases = [
        ((7, "pain", "dist", "normal", "p1", 0), b'planspiel-internal|2|[7,"pain","dist","normal","p1",0,0]'),
        ((41, "service", "dist", "normal", "job", 0), b'planspiel-internal|2|[41,"service","dist","normal","job",0,0]'),
        ((3, "arr", "arrival", "arrival-gap", [0, 600, 0, 5], 0),
         b'planspiel-internal|2|[3,"arr","arrival","arrival-gap",[0,600,0,5],0,0]'),                    # a list key
        ((-2, "s", "dist", "bernoulli", {"b": 1, "a": [2, "x"]}, 0),
         b'planspiel-internal|2|[-2,"s","dist","bernoulli",{"a":[2,"x"],"b":1},0,0]'),   # negative seed, key order
        ((41, "model:high_risk", "expr", "bernoulli", ["p01", "high_risk", "baseline"], 2),
         b'planspiel-internal|2|[41,"model:high_risk","expr","bernoulli",["p01","high_risk","baseline"],2,0]'),
    ]
    for args, expected in cases:
        assert a(*args) == expected == k1.internal_address(*args)
    assert a(7, "pain", "dist", "normal", "p1") == cases[0][1]                       # site 0 when not given
    assert core.INTERNAL_PREFIX == PREFIX and core.ORIGINS == ("dist", "expr", "arrival")
    # the value: the midpoint uniform of the hash of exactly those bytes (hex computed by the independent hash)
    assert core.internal(state(7), "pain", "dist", "normal", "p1").hex() == "0x1.9e627276037a4p-3"
    assert core.internal(state(3), "arr", "arrival", "arrival-gap", [0, 600, 0, 5]).hex() == "0x1.f537e80756733p-1"


def test_a3_every_kind_of_draw_has_its_own_canonical_address():
    a = core.internal_address
    seed, stream, key = 7, "pain", "p1"
    addresses = {
        "counter": f"{seed}|{stream}|0".encode(),
        "raw keyed": b"keyed|" + json.dumps([seed, stream, key], separators=(",", ":")).encode(),
        "raw keyed, a key that spells an internal address":
            b"keyed|" + json.dumps([seed, stream, ["dist", "normal", key, 0, 0]], separators=(",", ":")).encode(),
        "arrival gap": a(seed, stream, "arrival", "arrival-gap", [0, 600, 0, 0]),
        "arrival acceptance": a(seed, stream, "arrival", "arrival-accept", [0, 600, 0, 0]),
        "arrival gap, next candidate": a(seed, stream, "arrival", "arrival-gap", [0, 600, 0, 1]),
        "arrival gap, another window": a(seed, stream, "arrival", "arrival-gap", [600, 1200, 0, 0]),
        "arrival gap, another clock": a(seed, stream, "arrival", "arrival-gap", [0, 600, 30, 0]),
        "expression origin, same tuple": a(seed, stream, "expr", "normal", key),
        "expression origin, the next site": a(seed, stream, "expr", "normal", key, 1),
    }
    for family in ("uniform", "bernoulli", "categorical", "exponential", "normal", "lognormal", "weibull"):
        addresses[f"dist {family}"] = a(seed, stream, "dist", family, key)
    assert len(set(addresses.values())) == len(addresses) == 17
    for name, value in addresses.items():
        assert value.startswith(PREFIX) != name.startswith(("counter", "raw")), name
    # the product hashes the two user domains at exactly those bytes
    assert core.keyed(state(seed), stream, key) == k1.k1(hashlib.sha256(addresses["raw keyed"]).digest())
    assert core.draw(state(seed), stream) == k1.k1(hashlib.sha256(addresses["counter"]).digest())


# ---------------------------------------------------------------- arrivals

def test_arrival_addresses_carry_the_window_the_clock_and_the_candidate(monkeypatch):
    recorded = Record(monkeypatch)
    assert dist.arrivals(state(5), "arr", 120, 0, 4) == [0, 0, 0, 2, 2, 3]
    expected = []
    for k in range(6):                                              # six candidates inside the window
        expected += [("arr", "arrival", "arrival-gap", [0, 4, 0, k], 0), ("arr", "arrival", "arrival-accept", [0, 4, 0, k], 0)]
    assert recorded.asked == expected + [("arr", "arrival", "arrival-gap", [0, 4, 0, 6], 0)]
    del recorded.asked[:]
    assert dist.arrivals(state(5), "arr", 120, 10, 14, 30) == [10, 11, 12, 12, 12, 12, 13, 13]
    assert recorded.asked[0] == ("arr", "arrival", "arrival-gap", [10, 14, 30, 0], 0)                # clock0 as given
    assert {a[3][:3] == [10, 14, 30] for a in recorded.asked} == {True} and len(recorded.asked) == 2 * 8 + 1


def test_r8_a_repeated_window_is_identical_and_another_window_is_independent(monkeypatch):
    recorded = Record(monkeypatch)
    first = dist.arrivals(state(5), "arr", 60, 0, 600)
    assert dist.arrivals(state(5), "arr", 60, 0, 600) == first
    second = dist.arrivals(state(5), "arr", 60, 600, 1200)
    assert (len(first), first[:5], digest(first)) == \
        (592, [0, 0, 1, 2, 2], "16716e9ffb3ff2c42cace63989b58ec3b7693880098634da5c1fd9ecd9bfbe69")
    assert (len(second), second[:5], digest(second)) == \
        (637, [600, 600, 601, 604, 606], "fbbe0da754a59f188f1eb53a7dd2e93f77f7abce08dda51f80a60572c7381a18")
    assert [m - 600 for m in second] != first                    # 0.5.4 gave the same candidates in both windows
    keys = [tuple(a[3]) for a in recorded.asked]
    assert (0, 600, 0, 0) in keys and (600, 1200, 0, 0) in keys
    assert not {k for k in keys if k[:2] == (0, 600)} & {k for k in keys if k[:2] == (600, 1200)}


def test_r11_a_call_hashes_two_per_candidate_and_one_more(monkeypatch):
    recorded = Record(monkeypatch)
    assert len(dist.arrivals(state(5), "arr", 120, 0, 4)) == 6
    assert len(recorded.asked) == 2 * 6 + 1
    del recorded.asked[:]
    assert len(dist.arrivals(state(5), "arr", 30, 0, 600, max_rate=60)) == 286       # 592 candidates, thinned
    assert len(recorded.asked) == 2 * 592 + 1
    assert [a[2] for a in recorded.asked[:4]] == ["arrival-gap", "arrival-accept", "arrival-gap", "arrival-accept"]
    assert recorded.asked[-1][2] == "arrival-gap" and recorded.asked[-1][3] == [0, 600, 0, 592]


def test_r11_the_hashes_are_counted_at_the_hash_function_too(monkeypatch):
    calls, real = [], hashlib.sha256
    monkeypatch.setattr(core.hashlib, "sha256", lambda data=b"": calls.append(bytes(data)) or real(data))
    out = dist.arrivals(state(5), "arr", 120, 0, 4)
    monkeypatch.undo()
    assert out == [0, 0, 0, 2, 2, 3] and len(calls) == 13 and all(c.startswith(PREFIX) for c in calls)
    assert calls[0] == b'planspiel-internal|2|[5,"arr","arrival","arrival-gap",[0,4,0,0],0,0]'
    assert calls[1] == b'planspiel-internal|2|[5,"arr","arrival","arrival-accept",[0,4,0,0],0,0]'


def test_r5_a_gap_that_does_not_advance_gives_an_arrival_at_the_same_time(monkeypatch):
    assert 60.0 + -60.0 / 60 * math.log(1.0 - LOW) == 60.0                    # 1.1e-16 minutes: no advance
    recorded = Record(monkeypatch, [LOW, LOW, LOW, LOW, LOW, LOW, TOP])       # gap, accept, ... and a far gap
    assert dist.arrivals(state(), "arr", 60, 60, 90) == [60, 60, 60]
    assert [(a[2], a[3]) for a in recorded.asked] == [
        ("arrival-gap", [60, 90, 0, 0]), ("arrival-accept", [60, 90, 0, 0]), ("arrival-gap", [60, 90, 0, 1]),
        ("arrival-accept", [60, 90, 0, 1]), ("arrival-gap", [60, 90, 0, 2]), ("arrival-accept", [60, 90, 0, 2]),
        ("arrival-gap", [60, 90, 0, 3])]


def test_r6_more_candidates_than_the_ceiling_is_a_named_error_and_the_exit_probe_is_not_counted(monkeypatch):
    assert dist.ARRIVAL_CANDIDATES == 1_000_000
    assert len(reference.candidates(5, "arr", 120, 0, 4)[0]) == 6
    monkeypatch.setattr(dist, "ARRIVAL_CANDIDATES", 6)
    assert len(dist.arrivals(state(5), "arr", 120, 0, 4)) == 6                # six candidates and the probe
    monkeypatch.setattr(dist, "ARRIVAL_CANDIDATES", 5)
    with pytest.raises(dist.ArrivalCandidateLimit, match="arrivals: more than 5 candidates inside the window"):
        dist.arrivals(state(5), "arr", 120, 0, 4)
    assert issubclass(dist.ArrivalCandidateLimit, RuntimeError) and not issubclass(dist.ArrivalCandidateLimit, ValueError)


BY_HOUR = [20.0 + h for h in range(24)]


def wave(minute):
    return 30.0 + 20.0 * math.sin(minute / 229.0)


def test_r4_a_high_rate_control():
    from scipy import stats
    out = dist.arrivals(state(5), "arr", 120, 0, 600)
    lo, hi = stats.poisson.interval(0.999, 1200)
    assert lo <= len(out) <= hi and len(out) == 1168
    assert out[:5] == [0, 0, 0, 1, 1] and digest(out) == "3cad0bafec50ca844d9873431b14411a269953db4e88bbd508071a208192eb21"
    assert out == sorted(out) and all(type(m) is int and 0 <= m < 600 for m in out)


@pytest.mark.parametrize("args,kwargs,rate,max_rate", [
    ((120, 0, 600), {}, lambda m: 120.0, 120), ((30, 0, 600), {"max_rate": 60}, lambda m: 30.0, 60),
    ((BY_HOUR, 30, 900, 700), {}, lambda m: BY_HOUR[m // 60], 43.0), ((wave, 0, 1440), {"max_rate": 50.0}, wave, 50.0),
    ((0.001, 5, 50), {}, lambda m: 0.001, 0.001), ((60, 600, 1200, 1439), {}, lambda m: 60.0, 60),
], ids=["constant", "thinned", "by-hour-with-clock", "function", "rare", "second-window-last-clock"])
def test_the_arrivals_are_those_of_the_independent_reference(args, kwargs, rate, max_rate):
    """The product against a thinning loop written apart from it."""
    total = 0
    for seed in range(12):
        start, end = args[1], args[2]
        clock0 = args[3] if len(args) > 3 else 0
        expected = reference.arrivals(seed, "arr", rate, max_rate, start, end, clock0)
        assert dist.arrivals(state(seed), "arr", *args, **kwargs) == expected, seed
        total += len(expected)
    assert total > 0 or max_rate < 1


# ---------------------------------------------------------------- expressions (T-E5)

def test_e5_the_trailing_draw_keeps_its_site_and_value_for_both_outcomes_of_the_flag():
    e = Expr("(uniform(0, 1) if flag else 0) + uniform(10, 20)")
    assert e.sites == [(0, "uniform"), (1, "uniform")]
    for flag, asked, value in ((True, [(0, "uniform"), (1, "uniform")], 0.25 + 17.5), (False, [(1, "uniform")], 17.5)):
        seen = []

        def draw(site, family):
            seen.append((site, family))
            return {0: 0.25, 1: 0.75}[site]
        assert e.evaluate({"flag": flag}, draw) == value and seen == asked


# ---------------------------------------------------------------- the interim producer

def producer(protocol):
    return {**identity.engine_identity(), "simulation_digest": "sha256:" + "7" * 64, "source_digest": "sha256:" + "8" * 64,
            "sampling_protocol": protocol}                                    # SYNTHETIC digests


def test_interim_is_an_earlier_known_protocol_not_any_other(monkeypatch):
    assert identity.SAMPLING_PROTOCOL == 2 and identity.KNOWN_PROTOCOLS == (1, 2)
    assert verify.producer_kind(producer(1)) == ("interim", None)
    assert verify.producer_kind(producer(2)) == ("current", None)
    assert verify.producer_kind(producer(3))[0] == "unreadable"               # unknown today
    monkeypatch.setattr(identity, "KNOWN_PROTOCOLS", (1, 2, 3))               # a build that could read a later one
    kind, why = verify.producer_kind(producer(3))
    assert kind == "unreadable" and "later" in why and "3" in why             # never interim, never current
    assert verify.producer_kind(producer(1)) == ("interim", None)
