"""The restricted expression language of declarative models (planspiel.model.expr)."""
import math

import pytest

from planspiel.model.expr import ExprError, parse


def test_canonical_text_names_refs_and_draws():
    e = parse("0.8+0.01*factor_b")
    assert e.text == "0.8 + 0.01 * factor_b" == parse("0.8 + 0.01 * factor_b").text
    assert e.names == {"factor_b"} and e.draws == 0
    r = parse("x + normal(0, sd) if occurred('onset') else previous('x')")
    assert r.names == {"x", "sd"} and r.refs == {"onset", "x"} and r.draws == 1 and r.uniforms == 1


def test_evaluation():
    env = {"a": 2, "b": 3, "flag": True}
    assert parse("a * b + 1").evaluate(env) == 7
    assert parse("a if flag else b").evaluate(env) == 2
    assert parse("1 < a < 3 and not False").evaluate(env) is True
    assert parse("clip(a * 10, 0, 5)").evaluate(env) == 5
    assert parse("max(a, b) ** 2").evaluate(env) == 9
    assert math.isclose(parse("exp(log(a))").evaluate(env), 2)


def test_an_unset_value_propagates_and_compares_false():
    assert parse("a + 1").evaluate({"a": None}) is None
    assert parse("a > 1").evaluate({"a": None}) is False


def test_draws_come_from_the_caller_in_order():
    seen = []

    def draw(i, family):
        seen.append(i)
        return 0.25
    assert parse("uniform(0, 4) + bernoulli(0.5)").evaluate({}, draw) == 1 + 1
    assert seen == [0, 1]
    with pytest.raises(ExprError, match="random draw"):
        parse("uniform(0, 1)").evaluate({})


def test_node_functions_go_to_the_caller():
    calls = []

    def node_fn(f, name):
        calls.append((f, name))
        return 7
    assert parse("elapsed('factor_b') + when('onset')").evaluate({}, None, node_fn) == 14
    assert calls == [("elapsed", "factor_b"), ("when", "onset")]


@pytest.mark.parametrize("bad,match", [
    ("x.y", "Attribute"), ("x[0]", "Subscript"), ("lambda: 1", "Lambda"), ("[1, 2]", "List"),
    ("__import__('os')", "only the functions"), ("open('f')", "only the functions"),
    ("normal(0)", "takes 2"), ("occurred(onset)", "in quotes"), ("min(a=1)", "positional"),
    ("1 +", "invalid syntax"), ("(x := 1)", "NamedExpr"),
])
def test_refused(bad, match):
    with pytest.raises(ExprError, match=match):
        parse(bad)


def test_size_bound_and_finite_values():
    with pytest.raises(ExprError, match="syntax nodes"):
        parse(" + ".join(["x"] * 400))
    with pytest.raises(ExprError, match="OverflowError"):
        parse("exp(a)").evaluate({"a": 1e6})
    with pytest.raises(ExprError, match="ZeroDivisionError"):
        parse("a / b").evaluate({"a": 1.0, "b": 0.0})
    with pytest.raises(ExprError, match="exceeds the bound"):      # 0.5.4 (F8): refused when a is read,
        parse("a * a").evaluate({"a": 1e200})                       # before a * a overflows to inf
    with pytest.raises(ExprError, match="exceeds the bound"):
        parse("a * a").evaluate({"a": 1e10})
    with pytest.raises(ExprError, match="unknown name"):
        parse("zz + 1").evaluate({})
