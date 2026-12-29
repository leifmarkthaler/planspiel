"""The normal by inversion, on the product (through tests/kernel_names.py).

The inverse is scipy.special.ndtri, called once on the array [u_lo, u, u_hi].

T-N1   the inverse against independent anchors (tests/reference/anchors) on the normal grid, in decimal arithmetic.
T-U4   the two ends: -+8.2095...; finite and increasing between them.
T-F5   the lognormal by its median; an upper end that is not finite and a lower end that is zero or subnormal are
       refused before any draw.
T-D2   a refusal draws nothing, on the counter route and on the keyed route.
T-N2, T-N3  NormalDist.inv_cdf against ndtri: RECORDED FACTS of a measurement (s1-measurement.json), not asserted
       for this build or across builds.
And: one uniform per draw; the counter advances by two with one hash; core.keyed_gauss is the keyed dist.normal;
sigma = 0; the expression forms; parity of the Python and the expression route.

sigma = 0 still takes its uniform - the counter advances by two, a key is not hashed differently - and only the
inverse is skipped; a negative sigma is refused for the normal, the lognormal and core.gauss.
"""
import hashlib
import json
import math
import os
from decimal import Decimal, localcontext

import pytest
from scipy import special

from planspiel import core
from kernel_names import kernel as f
from kernel_names import kernel_expr as fe
from planspiel.model.expr import Expr, ExprError

HERE = os.path.dirname(os.path.abspath(__file__))
ANCHORS = os.path.join(HERE, "reference", "anchors")
ANCHORS_SHA256 = "031742f4dc38ee04441f718bb3ee3cd5e644641a6a273cbe4f9bd21092064717"
END = 8.209536151601387


def state(seed=7):
    return {"seed": seed, "rng": {}, "clock": 0, "decisions": 0}


def anchors():
    with open(os.path.join(ANCHORS, "anchors-v1.json"), "rb") as fh:
        raw = fh.read()
    return raw, json.loads(raw)


# ---------------------------------------------------------------- T-N1

def test_the_anchor_file_is_the_one_measured_and_names_its_generator():
    raw, data = anchors()
    assert hashlib.sha256(raw).hexdigest() == ANCHORS_SHA256
    with open(os.path.join(ANCHORS, "make_anchors.py"), "rb") as fh:
        assert hashlib.sha256(fh.read()).hexdigest() == data["script_sha256"]
    assert data["points"] == len(data["anchors"]) == 10025 and data["mpmath"] == "1.4.1"
    assert [a["kind"] for a in data["anchors"]].count("fixed") == 25
    us = [float.fromhex(a["u"]) for a in data["anchors"]]
    assert min(us) == f.U_LO and max(us) == f.U_HI and all(type(u) is float for u in us)
    # the hashed midpoints are K1 uniforms of their stated hashes
    hashed = [a for a in data["anchors"] if a["kind"] == "hashed"]
    for a in (hashed[0], hashed[4999], hashed[-1]):
        digest = hashlib.sha256(("f2-grid|" + str(a["i"])).encode()).digest()
        assert core.midpoint_uniform(digest).hex() == a["u"]


def test_t_n1_the_inverse_meets_the_tolerance_at_every_anchor():
    _, data = anchors()
    outside, worst = [], Decimal(0)
    with localcontext() as ctx:
        ctx.prec = 80
        for a in data["anchors"]:
            u = float.fromhex(a["u"])
            ref = Decimal(a["ref"])
            rtol = Decimal("1e-12") if 1e-6 <= u <= 1 - 1e-6 else Decimal("1e-9")
            tolerance = max(rtol * abs(ref), Decimal("1e-15"))
            ratio = abs(Decimal(f.normal_inverse(u)) - ref) / tolerance
            worst = max(worst, ratio)
            if ratio > 1:
                outside.append((a["kind"], a["i"], a["u"]))
    assert outside == [] and worst < Decimal("0.01")          # measured: about a thousandth of the tolerance
    assert f.normal_inverse(0.5) == 0.0


def test_the_inverse_is_ndtri_in_its_one_call_form():
    import numpy
    _, data = anchors()
    us = [float.fromhex(a["u"]) for a in data["anchors"][::7]]
    assert [f.normal_inverse(u) for u in us] == [float(special.ndtri(numpy.array([f.U_LO, u, f.U_HI]))[1]) for u in us]
    assert [f.normal_inverse(u) for u in us] == [float(x) for x in special.ndtri(numpy.array(us))]   # shape: no effect
    for bad in (0.0, 1.0, 2.0 ** -54, -0.1, float("nan")):
        with pytest.raises(ValueError, match="normal_inverse"):
            f.normal_inverse(bad)
    for bad in (1, "0.5", None, True):
        with pytest.raises(ValueError, match="normal_inverse"):
            f.normal_inverse(bad)


def test_the_product_uses_no_other_inverse():
    with open(f.__file__) as fh:
        source = fh.read()
    assert "special.ndtri" in source and "NormalDist" not in source and "norm.ppf" not in source
    assert "erfinv" not in source and "sqrt(-2" not in source                    # no Box-Muller, no own formula


# ---------------------------------------------------------------- T-U4 (the normal)

def test_t_u4_the_two_ends_are_minus_and_plus_8_2095():
    lo, hi = f.normal_inverse(f.U_LO), f.normal_inverse(f.U_HI)
    assert lo == -hi and abs(hi - END) < 1e-12 and math.isfinite(hi)
    assert f.l4_normal(state(), "x", 10.0, 2.0, uniform=f.U_LO) == 10.0 + 2.0 * lo
    assert f.l4_normal(state(), "x", 10.0, 2.0, uniform=f.U_HI) == 10.0 + 2.0 * hi
    _, data = anchors()
    us = sorted({float.fromhex(a["u"]) for a in data["anchors"]})
    zs = [f.normal_inverse(u) for u in us]
    assert all(math.isfinite(z) for z in zs) and all(a < b for a, b in zip(zs, zs[1:]))
    assert all(z < 0 for u, z in zip(us, zs) if u < 0.5) and all(z > 0 for u, z in zip(us, zs) if u > 0.5)


@pytest.mark.parametrize("mu, sigma", [(1e308, 1e308), (-1e308, 1e308), (0.0, 1.7e308)])
def test_a_normal_whose_end_is_not_finite_is_refused_before_any_draw(mu, sigma):
    s = state()
    with pytest.raises(f.EndpointFailure, match="normal"):
        f.l4_normal(s, "x", mu, sigma)
    assert s["rng"] == {}


@pytest.mark.parametrize("mu, sigma, message", [(0.0, -1.0, "sigma >= 0"), (float("nan"), 1.0, "mu"),
                                                (0.0, float("inf"), "sigma"), (True, 1.0, "mu"), ("0", 1.0, "mu")])
def test_t_d2_a_refused_normal_draws_nothing_on_either_route(mu, sigma, message, monkeypatch):
    asked = []
    monkeypatch.setattr(f, "internal", lambda *a, **k: asked.append(a) or 0.5)
    s = state()
    for key in (None, "p1"):
        with pytest.raises(ValueError, match=message):
            f.l4_normal(s, "x", mu, sigma, key)
        with pytest.raises(ValueError, match=message):
            f.l4_keyed_gauss(s, "x", "p1", mu, sigma) if key else f.l4_gauss(s, "x", mu, sigma)
    assert s["rng"] == {} and asked == []


# ---------------------------------------------------------------- one uniform; the counter; the keyed address

def test_the_counter_route_takes_one_uniform_and_advances_the_counter_by_two():
    s, t = state(), state()
    x = f.l4_normal(s, "vitals", 37.0, 0.5)
    u0 = core.draw(t, "vitals")
    assert s["rng"] == {"vitals": 2} and x == 37.0 + 0.5 * float(special.ndtri(u0))
    core.draw(t, "vitals")                                    # the place of the second uniform of 0.5.4
    assert core.draw(s, "vitals") == core.draw(t, "vitals")   # every later draw keeps its position
    a, b = state(), state()
    assert f.l4_gauss(a, "vitals", 37.0, 0.5) == x and a["rng"] == {"vitals": 2}
    assert f.l4_lognormal(b, "vitals", 3.0, 0.25) == 3.0 * math.exp(0.25 * float(special.ndtri(u0)))
    assert b["rng"] == {"vitals": 2}


def test_the_counter_route_hashes_once(monkeypatch):
    hashes = []
    original = core.draw
    monkeypatch.setattr(core, "draw", lambda state, stream, at=None: hashes.append(stream) or original(state, stream, at))
    s = state()
    f.l4_normal(s, "v", 0.0, 1.0), f.l4_lognormal(s, "v", 1.0, 0.5), f.l4_gauss(s, "v")
    assert hashes == ["v", "v", "v"] and s["rng"] == {"v": 6}


def test_the_keyed_route_is_the_family_tagged_address_and_changes_no_state():
    s = state()
    x = f.l4_normal(s, "x", 5.0, 2.0, key="p1")
    u = f.internal(state(), "x", "dist", "normal", "p1", 0)
    assert x == 5.0 + 2.0 * f.normal_inverse(u) and s == state()
    assert f.l4_normal(state(), "x", 5.0, 2.0, "p1") == x == f.l4_normal(state(), "x", 5.0, 2.0, key="p1", at=90.0)
    assert f.internal_address(7, "x", "dist", "normal", "p1", 0, 0) == b'planspiel-internal|2|[7,"x","dist","normal","p1",0,0]'
    # core.keyed_gauss in its new form is the same draw as the keyed dist.normal
    assert f.l4_keyed_gauss(state(), "x", "p1", 5.0, 2.0) == x
    # the lognormal has its own family: another uniform on the same key
    v = f.internal(state(), "x", "dist", "lognormal", "p1", 0)
    assert v != u and f.l4_lognormal(state(), "x", 3.0, 0.25, key="p1") == 3.0 * math.exp(0.25 * f.normal_inverse(v))


def test_a_supplied_uniform_is_used_as_it_is_and_excludes_a_key():
    assert f.l4_normal(state(), "x", 1.0, 2.0, uniform=0.5) == 1.0
    assert f.l4_normal(state(), "x", 1.0, 2.0, uniform=0.75) == 1.0 + 2.0 * f.normal_inverse(0.75)
    with pytest.raises(ValueError, match="two sources"):
        f.l4_normal(state(), "x", 1.0, 2.0, key="p1", uniform=0.5)
    with pytest.raises(ValueError, match="uniform="):
        f.l4_lognormal(state(), "x", 1.0, 2.0, uniform=1.0)


def test_sigma_zero_is_the_centre_exactly_without_an_inverse_call(monkeypatch):
    monkeypatch.setattr(f, "_ndtri", lambda us: (_ for _ in ()).throw(AssertionError("the inverse was called")))
    s = state()
    assert f.l4_normal(s, "v", 12.5, 0.0) == 12.5 and f.l4_normal(s, "v", 12.5, 0) == 12.5
    assert f.l4_lognormal(s, "v", 3.0, 0.0) == 3.0 and f.l4_normal(state(), "v", 7, 0.0, key="k") == 7
    assert s["rng"] == {"v": 6}                              # each still takes its place in the stream


# ---------------------------------------------------------------- T-F5

def test_t_f5_the_lognormal_is_parameterised_by_its_median():
    assert f.l4_lognormal(state(), "x", 3.0, 0.8, uniform=0.5) == 3.0                 # z = 0: the median
    for u in (0.1, 0.25, 0.9):
        assert f.l4_lognormal(state(), "x", 3.0, 0.8, uniform=u) == 3.0 * math.exp(0.8 * f.normal_inverse(u))
    lo, hi = f.l4_lognormal(state(), "x", 3.0, 0.8, uniform=f.U_LO), f.l4_lognormal(state(), "x", 3.0, 0.8, uniform=f.U_HI)
    assert 0 < lo < 3.0 < hi and abs(lo * hi - 9.0) < 1e-9                             # symmetric about the median


@pytest.mark.parametrize("median, sigma, what", [
    (1e300, 3.0, "not finite"),            # the upper end overflows
    (1.0, 100.0, "not finite"),            # exp itself overflows
    (1e-300, 3.0, "zero or subnormal"),    # the lower end is subnormal
    (1e-250, 20.0, "zero or subnormal"),   # ... also with a larger sigma, the upper end still finite
])
def test_t_f5_overflow_and_underflow_at_the_ends_are_refused_before_any_draw(median, sigma, what):
    s = state()
    with pytest.raises(f.EndpointFailure, match=what):
        f.l4_lognormal(s, "x", median, sigma)
    with pytest.raises(f.EndpointFailure, match=what):
        f.l4_lognormal(s, "x", median, sigma, key="p1")
    assert s["rng"] == {}


@pytest.mark.parametrize("median, sigma, message", [(0.0, 1.0, "median > 0"), (-1.0, 1.0, "median > 0"),
                                                    (1.0, -0.5, "sigma >= 0"), (float("inf"), 1.0, "median"),
                                                    (1.0, float("nan"), "sigma")])
def test_t_d2_a_refused_lognormal_draws_nothing(median, sigma, message):
    s = state()
    with pytest.raises(ValueError, match=message):
        f.l4_lognormal(s, "x", median, sigma)
    assert s["rng"] == {}


# ---------------------------------------------------------------- the expression route

def test_an_expression_normal_takes_one_uniform_at_its_site_and_equals_the_python_route():
    asked = []

    def draw(site, family):
        asked.append((site, family))
        return [0.3, 0.8, 0.6][site]
    value = fe.evaluate_l4(Expr("normal(10, 2) + lognormal(3, 0.25) * uniform(0, 1)"), {}, draw)
    assert asked == [(0, "normal"), (1, "lognormal"), (2, "uniform")]
    assert value == f.l4_normal(state(), "x", 10, 2, uniform=0.3) + f.l4_lognormal(state(), "x", 3, 0.25, uniform=0.8) * 0.6
    assert fe.sites(Expr("normal(uniform(0, 1), 1)")) == [(0, "normal"), (1, "uniform")]
    assert fe.evaluate_l4(Expr("normal(x, 1)"), {"x": None}, lambda *a: asked.append("no") or 0.5) is None
    assert "no" not in asked                                                    # a missing operand draws nothing


@pytest.mark.parametrize("text, message", [("normal(0, -1)", "sigma >= 0"), ("lognormal(0, 1)", "median > 0"),
                                           ("lognormal(1, -1)", "sigma >= 0"), ("normal(0, 1e15)", "exceeds the bound"),
                                           ("lognormal(1e14, 1)", "exceeds the bound")])
def test_an_expression_refusal_is_an_expr_error_and_draws_nothing(text, message):
    asked = []
    with pytest.raises(ExprError, match=message):
        fe.evaluate_l4(Expr(text), {}, lambda site, family: asked.append(site) or 0.5)
    assert asked == []


# ---------------------------------------------------------------- T-N2, T-N3: recorded facts

def test_t_n2_t_n3_the_measurement_is_recorded_as_facts():
    with open(os.path.join(ANCHORS, "s1-measurement.json")) as fh:
        m = json.load(fh)
    assert m["selection"] == "scipy.special.ndtri" and m["anchors_sha256"] == ANCHORS_SHA256
    assert m["x86_64_was_emulated"] is True and len(m["builds"]) == 6
    assert all(n == 0 for build in m["outside_the_anchor_tolerance"].values() for n in build.values())
    # NormalDist.inv_cdf differed from ndtri in most points on every measured build, and between platforms in more
    # points than ndtri did - recorded, not asserted for the build these tests run on
    assert all(v["M"] > 600000 for v in m["normaldist_against_ndtri_within_a_build"].values())
    assert all(v == 0 for v in m["norm_ppf_against_ndtri_within_a_build"].values())
    pair = "linux-amd64-3.11 | macos-arm64-311"
    assert m["cross_build_mismatches"]["ndtri-M"][pair] == 161770
    assert m["cross_build_mismatches"]["normaldist-M"][pair] == 513822
    assert m["cross_build_mismatches"]["norm_ppf-M"][pair] == 161770
