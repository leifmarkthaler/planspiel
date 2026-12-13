"""Expression bounds (decision 0029, 0.5.4): the interpreter must not hang, allocate without limit or
return values no model needs - checked at the boundaries, statically where the values are constants,
at run time where they become known only during a simulation."""
import time

import pytest

from planspiel.model import Model, ModelError
from planspiel.model.expr import MAX_NODES, MAX_VALUE, ExprError, parse


def _eval(src, **env):
    return parse(src).evaluate(env)


@pytest.mark.parametrize("src,env", [
    ("10 ** 10 ** 10", {}), ("x ** y", {"x": 10, "y": 10 ** 10}), ("x ** y", {"x": 2.0, "y": 1e6}),
    ('"a" * n', {"n": 10 ** 12}), ("n * 'a'", {"n": 3}), ("x * x", {"x": 1e8}), ("x + x", {"x": MAX_VALUE}),
    ("-x - x", {"x": MAX_VALUE}), ("exp(x)", {"x": 1000}), ("(-8) ** 0.5", {}), ("x ** 0.5", {"x": -1}),
    ("0 ** x", {"x": -1}), ("x / y", {"x": 1, "y": 0}), ("max(x, y)", {"x": 1, "y": 1e16}),
])
def test_refused_quickly_and_deterministically(src, env):
    t = time.perf_counter()
    with pytest.raises(ExprError):
        _eval(src, **env)
    assert time.perf_counter() - t < 0.05


@pytest.mark.parametrize("src,env,value", [
    ("x", {"x": MAX_VALUE}, MAX_VALUE), ("10 ** 15", {}, 10 ** 15), ("2 ** 49", {}, 2 ** 49),
    ("-x", {"x": MAX_VALUE}, -MAX_VALUE), ("x ** -2", {"x": 1e-6}, 1e12), ("0.5 ** 1000", {}, 0.5 ** 1000),
    ("1 ** 1e9", {}, 1), ("(-1) ** 1001", {}, -1), ("sqrt(x)", {"x": 4}, 2.0), ("True + 1", {}, 2),
    ("x if flag else y", {"x": 1, "y": 2, "flag": False}, 2), ("occurred_like == 'a'", {"occurred_like": "a"}, True),
])
def test_values_inside_the_bounds_are_unchanged(src, env, value):
    assert _eval(src, **env) == pytest.approx(value) if isinstance(value, float) else _eval(src, **env) == value


def test_the_boundary_itself():
    assert _eval("x", x=10 ** 15) == 10 ** 15
    with pytest.raises(ExprError, match="exceeds the bound"):
        _eval("x + 1", x=10 ** 15)
    with pytest.raises(ExprError, match="exceeds the bound"):
        _eval("2 ** 50")
    with pytest.raises(ExprError, match="exceeds the bound"):
        _eval("x", x=1e15 * 1.000001)                     # a value handed in is bounded too


def test_constant_parts_are_refused_when_the_model_is_built():
    with pytest.raises(ExprError, match="exceeds the bound"):
        parse("x + 10 ** 10 ** 10")                       # no world needed to find it
    M = Model("b", version="0.1", horizon_min=10, subjects=1)
    with pytest.raises((ExprError, ModelError)):
        M.state("s", init="2 ** 64")
    parse("x ** 2 + 10 ** 3")                              # a constant part inside the bound is fine


def test_the_size_bound_holds():
    parse(" + ".join(["x"] * 60))                         # 60 names, 59 additions: 178 syntax nodes
    with pytest.raises(ExprError, match=f"more than {MAX_NODES} syntax nodes"):
        parse(" + ".join(["x"] * 200))


def test_a_random_draw_is_bounded_too():
    e = parse("lognormal(m, s)")
    with pytest.raises(ExprError, match="exceeds the bound"):
        e.evaluate({"m": 1e10, "s": 10}, draw=lambda i: 1e-12 if i == 0 else 0.0)     # z = 7.4
