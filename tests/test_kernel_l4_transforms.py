"""The transforms of the sampling kernel other than the normal, on the product (through tests/kernel_names.py):

    kernel.l4_uniform, l4_bernoulli, l4_exponential, l4_weibull      dist.uniform, bernoulli, exponential, weibull
    kernel.weibull_cdf, weibull_sf, weibull_ppf                      the Weibull functions of dist
    kernel_expr.random_call_l4, evaluate_l4, PURE_L4                 the expression route (planspiel.model.expr)

The exponential and the Weibull go through the public SciPy functions.

THE ORDER, for every one-uniform family on both routes:
    1 the parameters are valid          else refused: "invalid input"
    2 the transform at u_lo = 2**-53 and u_hi = 1 - 2**-53, WITHOUT drawing, is finite - and where the support
      excludes zero (exponential, Weibull) the lower one is neither zero nor subnormal; in an expression neither
      lies beyond MAX_VALUE              else refused: "endpoint failure" - the same for every seed
    3 the draw is allocated: the counter advances, or the address is hashed
    4 the transform of the uniform: for the exponential and the Weibull ONE SciPy call on [u_lo, u, u_hi], whose
      ends must be those of step 2
A refusal therefore consumes no counter step and hashes nothing (d2).

TESTED HERE: uniform (f1), bernoulli (f2), exponential (f4), the Python and expression forms in parity with the
parameter order value, scale, shape (w11), shape 1 is the exponential, bit for bit, at the same probability and
scale (w12), and d2. The normal and the lognormal are in tests/test_kernel_l4_normal.py.

EndpointFailure is a ValueError. The pure function weibull_ppf refuses a result that is not finite, or zero for
p > 0.
"""
import ast
import hashlib
import math
import types
import warnings

import pytest
from scipy import stats

from planspiel import core, dist
from kernel_names import kernel
from planspiel.model import expr as model_expr
from kernel_names import kernel_expr
from planspiel.model.expr import Expr, ExprError

LO, HI = 2.0 ** -53, 1.0 - 2.0 ** -53
PREFIX = b"planspiel-internal|2|"


def state(seed=7):
    return {"seed": seed, "rng": {}, "clock": 0, "decisions": 0}


def k1_of(address: bytes) -> float:
    return (2 * (int.from_bytes(hashlib.sha256(address).digest()[:8], "big") >> 12) + 1) / 2 ** 53


def grid(n=400, tag="f2-grid"):
    out = [LO, HI, 0.5, 1e-9, 1 - 1e-9]
    for i in range(n):
        p = int.from_bytes(hashlib.sha256(f"{tag}|{i}".encode()).digest()[:8], "big")
        out.append((2 * (p >> 12) + 1) / 2 ** 53)
    return out


class Watch:
    """Counts every allocation of a draw - core.draw, core.keyed, kernel.internal - without changing it."""

    def __init__(self, monkeypatch):
        self.n = 0
        for module, name in ((core, "draw"), (core, "keyed"), (kernel, "internal")):
            original = getattr(module, name)
            monkeypatch.setattr(module, name, self._wrap(original))

    def _wrap(self, original):
        def wrapper(*a, **k):
            self.n += 1
            return original(*a, **k)
        return wrapper


class Draws:
    def __init__(self, u=0.5):
        self.u, self.asked = u, []

    def __call__(self, site, family):
        self.asked.append((site, family))
        return self.u


def tree(text):
    """An expression given as a syntax tree the test builds itself."""
    return types.SimpleNamespace(text=text, tree=ast.parse(text, mode="eval"))


PY = {"uniform": lambda s, a, **k: kernel.l4_uniform(s, "x", *a, **k),
      "bernoulli": lambda s, a, **k: kernel.l4_bernoulli(s, "x", *a, **k),
      "exponential": lambda s, a, **k: kernel.l4_exponential(s, "x", *a, **k),
      "weibull": lambda s, a, **k: kernel.l4_weibull(s, "x", *a, **k)}
NAN, INF = float("nan"), float("inf")
INVALID = [("uniform", [3.0, 1.0]), ("uniform", [NAN, 1.0]), ("uniform", [0.0, INF]), ("uniform", [-INF, 0.0]),
           ("bernoulli", [1.5]), ("bernoulli", [-0.1]), ("bernoulli", [NAN]), ("bernoulli", [INF]),
           ("exponential", [0.0]), ("exponential", [-1.0]), ("exponential", [NAN]), ("exponential", [INF]),
           ("weibull", [0.0, 2.0]), ("weibull", [1.0, 0.0]), ("weibull", [-1.0, 2.0]), ("weibull", [1.0, -2.0]),
           ("weibull", [NAN, 2.0]), ("weibull", [1.0, INF])]
ENDPOINT = [("uniform", [-1e308, 1e308]), ("exponential", [1e-300]), ("exponential", [5e-324]), ("exponential", [1e308]),
            ("weibull", [1.0, 0.0051]), ("weibull", [1.0, 0.04]), ("weibull", [1.0, 0.001]), ("weibull", [1e306, 0.5]),
            ("weibull", [1e-300, 2.0])]


def ids(cases):
    return [f"{f}{a}" for f, a in cases]


# ---------------------------------------------------------------- the order: a refusal draws nothing (T-D2)


@pytest.mark.parametrize("family,args", INVALID, ids=ids(INVALID))
def test_d2_an_invalid_parameter_is_refused_before_anything_is_drawn_on_both_routes(family, args, monkeypatch):
    watch = Watch(monkeypatch)
    for kwargs in ({}, {"key": "p1"}, {"uniform": 0.5}):
        s = state()
        with pytest.raises(ValueError, match=f"^{family}: ") as info:
            PY[family](s, args, **kwargs)
        assert s == state() and not isinstance(info.value, kernel.EndpointFailure)
    d = Draws()
    with pytest.raises(ExprError, match=f"{family}: "):
        kernel_expr.random_call_l4(0, family, args, d)
    assert d.asked == [] and watch.n == 0


@pytest.mark.parametrize("family,args", ENDPOINT, ids=ids(ENDPOINT))
def test_d2_an_endpoint_failure_is_refused_before_anything_is_drawn_and_is_the_same_for_every_seed(family, args, monkeypatch):
    watch = Watch(monkeypatch)
    messages = set()
    for seed in (1, 2, 3):
        for kwargs in ({}, {"key": "p1"}, {"uniform": 0.5}):
            s = state(seed)
            with pytest.raises(kernel.EndpointFailure, match=f"^{family}: ") as info:
                PY[family](s, args, **kwargs)
            messages.add(str(info.value))
            assert s == state(seed)
    d = Draws()
    with pytest.raises(ExprError, match=f"{family}: "):
        kernel_expr.random_call_l4(0, family, args, d)
    assert d.asked == [] and watch.n == 0 and len(messages) == 1 and isinstance(info.value, ValueError)


def test_the_evaluator_checks_a_parameter_before_it_asks_for_the_uniform():
    for text in ("bernoulli(1.5)", "exponential(0)", "exponential(-1)", "uniform(0, 1) + bernoulli(2)"):
        for evaluate in (kernel_expr.evaluate, kernel_expr.evaluate_l4):
            d = Draws()
            with pytest.raises(ExprError):
                evaluate(Expr(text), {}, d)
            assert [f for _, f in d.asked] == (["uniform"] if "uniform" in text else []), text


def test_an_expression_endpoint_beyond_the_bound_of_the_language_is_refused_only_there():
    d = Draws()
    with pytest.raises(ExprError, match="exponential: .*1e\\+15"):
        kernel_expr.random_call_l4(0, "exponential", [1e14], d)
    with pytest.raises(ExprError, match="uniform: .*1e\\+15"):
        kernel_expr.random_call_l4(0, "uniform", [0.0, 1e16], d)
    assert d.asked == []
    assert kernel.l4_exponential(state(), "x", 1e14, uniform=0.5) == float(stats.expon.ppf(0.5, scale=1e14))
    assert kernel_expr.random_call_l4(0, "exponential", [1e13], Draws(0.5)) == float(stats.expon.ppf(0.5, scale=1e13))


# ---------------------------------------------------------------- allocation: counter, tagged address, uniform=


def test_a_valid_call_allocates_exactly_one_draw_at_its_address(monkeypatch):
    watch = Watch(monkeypatch)
    for family, args in (("uniform", [1.0, 3.0]), ("bernoulli", [0.25]), ("exponential", [2.0]), ("weibull", [60.0, 1.5])):
        s = state()
        PY[family](s, args)
        assert s["rng"] == {"x": 1} and watch.n == 1
        keyed = PY[family](state(), args, key=["p1", 4])
        assert watch.n == 2
        u = k1_of(PREFIX + core.canonical([7, "x", "dist", family, ["p1", 4], 0, 0]))
        assert keyed == PY[family](state(), args, uniform=u) and watch.n == 2
        watch.n = 0


def test_a_supplied_uniform_beside_a_key_is_refused_after_the_parameters_and_before_any_draw(monkeypatch):
    watch = Watch(monkeypatch)
    for family, args in (("uniform", [1.0, 3.0]), ("bernoulli", [0.25]), ("exponential", [2.0]), ("weibull", [60.0, 1.5])):
        with pytest.raises(ValueError, match="uniform=.*key="):
            PY[family](state(), args, key="p1", uniform=0.5)
    assert watch.n == 0


# ---------------------------------------------------------------- T-F1: uniform


def test_f1_uniform_is_the_affine_map_closed_at_hi_and_exact_for_an_empty_interval():
    f = lambda lo, hi, u: kernel.l4_uniform(state(), "x", lo, hi, uniform=u)       # noqa: E731
    for u in grid(60):
        assert f(1.0, 3.0, u) == 1.0 + (3.0 - 1.0) * u == dist_uniform(1.0, 3.0, u)
        assert f(5.0, 5.0, u) == 5.0 and f(-2.5, -2.5, u) == -2.5
    assert f(1.0, 2.0, HI) == 2.0 and f(1.0, 2.0, LO) == 1.0 and f(0.0, 1.0, HI) == HI
    assert f(-1e307, 1e307, 0.5) == 0.0 and type(f(0, 1, 0.5)) is float


def dist_uniform(lo, hi, u):
    return lo + (hi - lo) * u                                    # dist.uniform's expression


# ---------------------------------------------------------------- T-F2: bernoulli


def test_f2_bernoulli_is_u_below_p_never_at_zero_and_always_at_one():
    f = lambda p, u: kernel.l4_bernoulli(state(), "x", p, uniform=u)                # noqa: E731
    for u in (LO, 0.3, HI):
        assert f(0.0, u) is False and f(1.0, u) is True and f(0, u) is False and f(1, u) is True
        assert f(0.3, u) is (u < 0.3)
    assert f(LO, LO) is False and f(math.nextafter(LO, 1.0), LO) is True


# ---------------------------------------------------------------- T-F4: exponential through SciPy


def test_f4_exponential_is_scipys_public_function_at_the_uniform():
    for mean in (1.0, 2.5, 60.0, 1e4, 1e-3):
        for u in grid(300):
            x = kernel.l4_exponential(state(), "x", mean, uniform=u)
            assert type(x) is float and x == float(stats.expon.ppf(u, scale=mean)) and x > 0.0
            if u not in (1e-9, 1 - 1e-9):                    # a K1 midpoint: 1 - u is exact, and 0.5.4's form
                assert abs(x - (-mean * math.log(1.0 - u))) <= 1e-15 * x        # differs in the last bits at most
    lo, hi = kernel.l4_exponential(state(), "x", 1.0, uniform=LO), kernel.l4_exponential(state(), "x", 1.0, uniform=HI)
    assert 1.1e-16 < lo < 1.2e-16 and 36.73 < hi < 36.74
    # CORRECTED after the first run: off the midpoints 1 - u is rounded, and it is 0.5.4's form that is inexact -
    # at u = 1e-9 by about 3e-8 of the value; SciPy takes log1p(-u)
    x = kernel.l4_exponential(state(), "x", 1.0, uniform=1e-9)
    assert x == -math.log1p(-1e-9) and 1e-8 < abs(x - (-math.log(1.0 - 1e-9))) / x < 1e-7


def test_exponential_differs_from_the_form_of_today_somewhere_and_only_in_the_last_bits():
    differ = [(m, u) for m in (1.0, 2.5, 60.0) for u in grid(1500)
              if kernel.l4_exponential(state(), "x", m, uniform=u) != -m * math.log(1.0 - u)]
    assert 0 < len(differ) < 0.05 * 3 * 1505


# ---------------------------------------------------------------- the Weibull draw and functions; T-W12


def test_weibull_is_scipys_weibull_min_with_scale_before_shape():
    for scale, shape in ((1.0, 0.5), (1.0, 1.5), (60.0, 3.0), (1e4, 2.0), (1.0, 0.1), (2.5, 20.0)):
        for u in grid(120):
            x = kernel.l4_weibull(state(), "x", scale, shape, uniform=u)
            assert type(x) is float and x == float(stats.weibull_min.ppf(u, shape, scale=scale)) and x > 0.0
            assert x == kernel.weibull_ppf(u, scale, shape)
        for v in (0.0, 1e-9, 0.5 * scale, scale, 3.0 * scale, 1e3 * scale):
            assert kernel.weibull_cdf(v, scale, shape) == float(stats.weibull_min.cdf(v, shape, scale=scale))
            assert kernel.weibull_sf(v, scale, shape) == float(stats.weibull_min.sf(v, shape, scale=scale))


def test_w12_shape_one_is_the_exponential_bit_for_bit_at_the_same_probability_and_scale():
    for m in (1.0, 2.5, 60.0, 1e4, 1e-3):
        for u in grid(600, "f2-w12"):
            w = kernel.l4_weibull(state(), "x", m, 1.0, uniform=u)
            assert w == kernel.l4_exponential(state(), "x", m, uniform=u) == float(stats.expon.ppf(u, scale=m))


def test_the_known_exact_values_and_saturation():
    f = kernel
    for scale, shape in ((1.0, 2.0), (60.0, 0.5), (1e4, 20.0)):
        assert f.weibull_ppf(0.0, scale, shape) == 0.0 and f.weibull_ppf(0, scale, shape) == 0.0
        for x in (0.0, -1.0, -1e300):
            assert f.weibull_cdf(x, scale, shape) == 0.0 and f.weibull_sf(x, scale, shape) == 1.0
    assert f.weibull_sf(30.0, 1.0, 2.0) == 0.0 and f.weibull_cdf(30.0, 1.0, 2.0) == 1.0        # saturation: accepted
    assert 0.0 < f.weibull_sf(26.0, 1.0, 2.0) < 2.0 ** -900                                   # a small probability
    assert f.weibull_cdf(1e300, 1.0, 2.0) == 1.0 and f.weibull_sf(1e300, 1.0, 2.0) == 0.0
    assert all(type(v) is float for v in (f.weibull_ppf(0.5, 1.0, 2.0), f.weibull_cdf(1, 1, 2), f.weibull_sf(1, 1, 2)))


@pytest.mark.parametrize("call", [
    lambda f: f.weibull_ppf(1.0, 1.0, 2.0), lambda f: f.weibull_ppf(-0.1, 1.0, 2.0), lambda f: f.weibull_ppf(1.5, 1.0, 2.0),
    lambda f: f.weibull_ppf(NAN, 1.0, 2.0), lambda f: f.weibull_ppf(0.5, 0.0, 2.0), lambda f: f.weibull_ppf(0.5, 1.0, -1.0),
    lambda f: f.weibull_ppf(0.999999, 1.0, 0.001), lambda f: f.weibull_ppf(1e-9, 1.0, 0.001),
    lambda f: f.weibull_cdf(NAN, 1.0, 2.0), lambda f: f.weibull_cdf(INF, 1.0, 2.0), lambda f: f.weibull_cdf(1.0, INF, 2.0),
    lambda f: f.weibull_cdf(1.0, 1.0, 0.0), lambda f: f.weibull_sf(-INF, 1.0, 2.0), lambda f: f.weibull_sf(1.0, NAN, 2.0),
    lambda f: f.weibull_sf(1.0, 1.0, NAN),
], ids=["ppf-p-one", "ppf-p-negative", "ppf-p-above-one", "ppf-p-nan", "ppf-scale-zero", "ppf-shape-negative",
        "ppf-overflow", "ppf-underflow-to-zero", "cdf-x-nan", "cdf-x-inf", "cdf-scale-inf", "cdf-shape-zero", "sf-x-inf",
        "sf-scale-nan", "sf-shape-nan"])
def test_the_weibull_functions_refuse_what_is_outside_their_domain(call):
    with pytest.raises(ValueError, match="^weibull"):
        call(kernel)


def test_no_result_depends_on_the_warning_filter():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert kernel.weibull_sf(1e300, 1.0, 2.0) == 0.0 and kernel.weibull_cdf(1e300, 1.0, 2.0) == 1.0
        with pytest.raises(kernel.EndpointFailure):
            kernel.l4_weibull(state(), "x", 1.0, 0.001)
        with pytest.raises(ValueError):
            kernel.weibull_ppf(0.999999, 1.0, 0.001)
        assert kernel.l4_exponential(state(), "x", 2.0, uniform=0.5) > 0


# ---------------------------------------------------------------- T-W11: the expression forms, in parity


def test_w11_the_random_calls_of_an_expression_are_the_python_forms_at_the_same_uniform():
    cases = (("uniform", [1.0, 3.0]), ("uniform", [2, 2]), ("bernoulli", [0.25]), ("bernoulli", [1]),
             ("exponential", [2.0]), ("exponential", [60]), ("weibull", [60.0, 1.5]), ("weibull", [1, 1]), ("weibull", [2.5, 0.5]))
    for family, args in cases:
        for u in grid(80):
            d = Draws(u)
            out = kernel_expr.random_call_l4(3, family, args, d)
            expected = PY[family](state(), args, uniform=u)
            assert out == expected and type(out) is type(expected) and d.asked == [(3, family)]


def test_w11_the_pure_weibull_functions_of_an_expression_are_the_python_functions():
    assert sorted(kernel_expr.PURE_L4) == ["weibull_cdf", "weibull_ppf", "weibull_sf"]
    for name, python in (("weibull_cdf", kernel.weibull_cdf), ("weibull_sf", kernel.weibull_sf),
                         ("weibull_ppf", kernel.weibull_ppf)):
        for a, scale, shape in ((0.5, 1.0, 2.0), (0.0, 60.0, 0.5), (0.99, 2.5, 20.0), (-1.0, 1.0, 2.0), (1.0, 1.0, 0.0),
                                (NAN, 1.0, 2.0), (1.0, 1.0, 2.0), (30.0, 1.0, 2.0)):
            try:
                expected = ("value", python(a, scale, shape))
            except ValueError as e:
                expected = ("refused", str(e))
            try:
                got = ("value", kernel_expr.PURE_L4[name](a, scale, shape))
            except ExprError as e:
                got = ("refused", str(e))
            assert got == expected, (name, a, scale, shape)


def test_an_expression_with_the_weibull_functions_through_the_evaluator():
    f = kernel_expr
    e = tree("weibull(60, 1.5) + weibull_cdf(x, 1, 2) * exponential(weibull(1, 2))")
    assert f.sites(e) == [(0, "weibull"), (1, "exponential"), (2, "weibull")]
    us = {0: 0.2, 1: 0.6, 2: 0.9}
    asked = []

    def draw(site, family):
        asked.append((site, family))
        return us[site]
    w = lambda scale, shape, u: kernel.l4_weibull(state(), "x", scale, shape, uniform=u)      # noqa: E731
    expected = w(60, 1.5, 0.2) + kernel.weibull_cdf(0.7, 1, 2) * kernel.l4_exponential(state(), "x", w(1, 2, 0.9), uniform=0.6)
    assert f.evaluate_l4(e, {"x": 0.7}, draw) == expected
    assert asked == [(0, "weibull"), (2, "weibull"), (1, "exponential")]
    none = []
    assert f.evaluate_l4(tree("weibull(x, 2) + 1"), {"x": None}, lambda s, fam: none.append(s) or 0.5) is None and none == []
    assert f.evaluate_l4(tree("weibull_sf(x, 1, 2)"), {"x": None}) is None
    assert f.evaluate_l4(Expr("normal(3, 2)"), {}, lambda site, family: 0.5) == 3.0
    with pytest.raises(ExprError, match="1e\\+15"):
        f.evaluate_l4(tree("weibull_ppf(0.999999, 1e12, 0.3)"), {})

