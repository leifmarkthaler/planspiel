"""The numeric invariant of declarative expressions (F8, 0.5.4).

Every number an expression reads or produces is finite and within MAX_VALUE (1e15): the numbers written in
it (checked when the model is built), the parameters (checked when declared and when a world sets them),
and at run time every value read by name, every unary result and every node function's result - not only
arithmetic results and final values. On 5df5f00 a validated model could bring inf, nan or 1e20 into a
comparison, a conditional or min(); the reproduction below was accepted there (the record shows the run).
Missing values (None) and booleans keep their semantics."""
import math
import sys
import types

import pytest

from planspiel import core
from planspiel.model import Model, ModelError, compile_into
from planspiel.model.expr import MAX_VALUE, ExprError, parse


def world(expr, params=None, **override):
    M = Model("f8", "0.1", horizon_min=10, subjects=1, arrival="0", params=params or {})
    M.baseline("x", "1")
    M.baseline("y", expr)
    m = types.ModuleType("_f8_world")
    sys.modules[m.__name__] = m
    try:
        compile_into(m.__dict__, M)
        return m.initial_state(1, **override)["patients"]["p01"]["hidden"]
    finally:
        sys.modules.pop(m.__name__, None)


REFUSED = (ExprError, ModelError, ValueError)


@pytest.mark.parametrize("expr", ["x < 1e999", "x < 1e20", "(1e20 if x > 0 else 0) > 5", "min(1e20, x)"])
def test_a_number_written_beyond_the_bound_is_refused_when_the_model_is_built(expr):
    with pytest.raises(REFUSED, match="bound|finite"):
        world(expr)


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan"), 1e20])
def test_a_parameter_default_beyond_the_bound_is_refused(value):
    with pytest.raises(REFUSED, match="bound|finite"):
        world("x < big", {"big": value})


@pytest.mark.parametrize("value", [float("inf"), float("nan"), 1e20])
def test_a_world_override_beyond_the_bound_is_refused(value):
    with pytest.raises(REFUSED, match="bound|finite"):
        world("x < big", {"big": 1.0}, big=value)


def test_at_run_time_every_value_read_by_name_is_checked():
    e = parse("x < big")
    for bad in (float("inf"), float("nan"), 1e20):
        with pytest.raises(ExprError, match="bound|finite"):
            e.evaluate({"x": 1, "big": bad})


def test_a_unary_result_and_a_node_function_result_are_checked():
    with pytest.raises(ExprError, match="bound|finite"):
        parse("-v < 0").evaluate({"v": float("inf")})
    with pytest.raises(ExprError, match="bound|finite"):
        parse("when('e') > 0").evaluate({}, node_fn=lambda f, name: 1e20)


def test_the_bound_itself_missing_values_and_booleans_are_unchanged():
    """Positive control (passes on 5df5f00 too). A constant unary part (-1e16) was refused already."""
    with pytest.raises(REFUSED, match="bound"):
        world("x > -1e16")
    assert world("x < 1e15") == {"x": 1, "y": True}
    assert parse("v > 3").evaluate({"v": None}) is False             # an unset value: not compared
    assert parse("v + 1").evaluate({"v": None}) is None              # an unset value propagates
    assert parse("not v").evaluate({"v": False}) is True
    assert parse("x * 2").evaluate({"x": MAX_VALUE / 2}) == MAX_VALUE
    assert math.isclose(parse("exp(1)").evaluate({}), math.e)


def test_valid_trajectories_are_unchanged():
    """The packaged declarative reference ends as before (its reference hashes are pinned elsewhere): a
    run under the invariant equals a run with the run-time checks bypassed."""
    from planspiel import scenarios
    from planspiel.model import expr as ex
    ref = scenarios.load("declarative_reference")
    finals = []
    for check in (ex.bounded, lambda v, what: v):
        original = ex.bounded
        ex.bounded = check
        try:
            f, _ = core.run(ref.initial_state(3, patients=4), scenarios.policies(ref)["treat_high"], ref)
        finally:
            ex.bounded = original
        finals.append(core.digest(f))
    assert finals[0] == finals[1]
