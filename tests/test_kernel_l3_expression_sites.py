"""Static expression sites (docs/random-streams.md), on the product's evaluator (through tests/kernel_names.py):

    kernel_expr.sites(expression)       [(site, family)] - the static site of every random call (Expr.sites)
    kernel_expr.evaluate(expression, env, draw=None, node_fn=None)
                                        Expr.evaluate, with draw(site, family)
    kernel_expr.random_call(site, family, args, draw)
                                        one uniform and the family's transform (expr.random_call)

THE RULES
  site      the position of a random call in a pre-order walk of the expression's syntax tree, counting random
            calls only; the OUTER call before its arguments (in `normal(uniform(0, 1), 1)` normal is site 0,
            uniform site 1). The tree is the one Python's `ast` gives and the walk takes a node's children in its
            order - which is the source order except for `a if c else b`, whose condition comes first (as it is
            evaluated first).
  draw      `draw(site, family)`: the address carries the static site, not an evaluation counter. A branch that is
            not evaluated draws nothing and the other sites keep their indices; evaluation still computes an inner
            call before the outer one.
  missing   a random call with a missing operand (None) returns None and draws NOTHING (0.5.4 consumed its
            uniforms).
  one       every family takes one uniform.
  address   [seed, "model:<mechanism>", "expr", <function>, [subject, mechanism, opportunity], site, 0] through
            core.internal. The opportunity is what the compiler passes.

TESTED HERE: nested sites, indices and order independence (e6); a missing operand consumes nothing (e7); equal
addresses in matched branches and distinct addresses of distinct sites (e8, a3); the address of a compiled draw as
bytes (e2). The trailing draw of an expression is in tests/test_kernel_restored_rules.py; the language without
random calls in tests/test_model_expr.py.

A random call where no draw is allowed is refused before its operands are looked at.
"""
import ast
import hashlib
import math
import os

import pytest

from planspiel import core, identity
from kernel_names import kernel
from planspiel.model import expr as model_expr
from planspiel.model.expr import Expr, ExprError


def rules():
    from kernel_names import kernel_expr
    return kernel_expr


def k1_of(address: bytes) -> float:
    return (2 * (int.from_bytes(hashlib.sha256(address).digest()[:8], "big") >> 12) + 1) / 2 ** 53


class Draws:
    """A draw callback that records (site, family) and returns the uniform given for that site."""

    def __init__(self, by_site=None, default=0.5):
        self.by_site, self.default, self.asked = dict(by_site or {}), default, []

    def __call__(self, site, family):
        self.asked.append((site, family))
        return self.by_site.get(site, self.default)


# ---------------------------------------------------------------- sites

SITES = [
    ("normal(uniform(0, 1), 1)", [(0, "normal"), (1, "uniform")]),
    ("(uniform(0, 1) if flag else 0) + uniform(0, 1)", [(0, "uniform"), (1, "uniform")]),
    ("normal(x, 1)", [(0, "normal")]),
    ("normal(uniform(0, 1), sd)", [(0, "normal"), (1, "uniform")]),
    ("bernoulli(0.5) and uniform(0, 1) < 0.3", [(0, "bernoulli"), (1, "uniform")]),
    ("x + 1", []),
    ("max(exponential(2), min(bernoulli(0.1), lognormal(1, uniform(0, 1))))",
     [(0, "exponential"), (1, "bernoulli"), (2, "lognormal"), (3, "uniform")]),
    ("exponential(exponential(exponential(1)))", [(0, "exponential"), (1, "exponential"), (2, "exponential")]),
    ("uniform(0, 1) < uniform(1, 2) < uniform(2, 3)", [(0, "uniform"), (1, "uniform"), (2, "uniform")]),
    ("-uniform(0, 1) ** bernoulli(0.5)", [(0, "uniform"), (1, "bernoulli")]),
    # `a if c else b`: the condition is first in the syntax tree, and it is evaluated first
    ("uniform(0, 1) if bernoulli(0.5) else exponential(1)", [(0, "bernoulli"), (1, "uniform"), (2, "exponential")]),
]


@pytest.mark.parametrize("text,expected", SITES, ids=[s[0][:40] for s in SITES])
def test_sites_number_the_random_calls_outer_first_in_pre_order(text, expected):
    f = rules()
    assert f.sites(Expr(text)) == expected
    assert f.sites(ast.parse(text, mode="eval")) == expected
    assert len(f.sites(Expr(text))) == Expr(text).draws


def test_an_inserted_earlier_draw_renumbers_the_later_sites_only():
    f = rules()
    assert f.sites(Expr("uniform(0, 1) + normal(0, 1)")) == [(0, "uniform"), (1, "normal")]
    assert f.sites(Expr("bernoulli(0.5) * uniform(0, 1) + normal(0, 1)")) == [(0, "bernoulli"), (1, "uniform"), (2, "normal")]
    assert f.sites(Expr("uniform(0, 1) + normal(0, 1) + bernoulli(0.5)"))[:2] == [(0, "uniform"), (1, "normal")]


# ---------------------------------------------------------------- the evaluator


def test_e6_nested_sites_keep_their_indices_whatever_the_order_of_evaluation():
    f = rules()
    e = Expr("exponential(uniform(1, 3))")
    d = Draws({0: 0.5, 1: 0.25})
    value = f.evaluate(e, {}, d)
    assert d.asked == [(1, "uniform"), (0, "exponential")]              # the inner call is computed first ...
    assert value == -(1 + 2 * 0.25) * math.log(1.0 - 0.5)                # ... and each uniform is its site's
    deep = Draws({0: 0.5, 1: 0.5, 2: 0.5})
    f.evaluate(Expr("exponential(exponential(exponential(1)))"), {}, deep)
    assert deep.asked == [(2, "exponential"), (1, "exponential"), (0, "exponential")]


@pytest.mark.parametrize("text,env,asked", [
    ("exponential(x)", {"x": None}, []),
    ("bernoulli(p)", {"p": None}, []),
    ("uniform(lo, 1)", {"lo": None}, []),
    ("normal(x, 1)", {"x": None}, []),
    ("lognormal(1, s)", {"s": None}, []),
    ("normal(uniform(0, 1), sd)", {"sd": None}, [(1, "uniform")]),
    ("exponential(uniform(0, 1) + x)", {"x": None}, [(1, "uniform")]),
    ("exponential(x) + uniform(0, 1)", {"x": None}, [(1, "uniform")]),
], ids=["exponential", "bernoulli", "uniform", "normal", "lognormal", "inner-drawn-outer-missing", "inner-plus-missing",
        "missing-then-another"])
def test_e7_a_random_call_with_a_missing_operand_is_none_and_draws_nothing(text, env, asked):
    d = Draws()
    out = rules().evaluate(Expr(text), env, d)
    assert d.asked == asked
    assert out is None


def test_a_short_circuit_and_a_conditional_draw_only_what_they_evaluate():
    f = rules()
    e = Expr("bernoulli(0.5) and uniform(0, 1) < 0.3")
    no, yes = Draws({0: 0.9, 1: 0.1}), Draws({0: 0.1, 1: 0.1})
    assert f.evaluate(e, {}, no) is False and no.asked == [(0, "bernoulli")]
    assert f.evaluate(e, {}, yes) is True and yes.asked == [(0, "bernoulli"), (1, "uniform")]
    c = Expr("uniform(0, 1) if bernoulli(0.5) else exponential(1)")
    a, b = Draws({0: 0.1}), Draws({0: 0.9})
    f.evaluate(c, {}, a), f.evaluate(c, {}, b)
    assert a.asked == [(0, "bernoulli"), (1, "uniform")] and b.asked == [(0, "bernoulli"), (2, "exponential")]


@pytest.mark.parametrize("family,text,rule", [
    ("uniform", "uniform(1, 3)", lambda u: 1 + 2 * u), ("bernoulli", "bernoulli(0.25)", lambda u: u < 0.25),
    ("exponential", "exponential(2)", lambda u: __import__("planspiel.dist").dist.exponential_rule(2)(u)),
], ids=["uniform", "bernoulli", "exponential"])
def test_a_one_uniform_family_is_its_transform_of_one_uniform(family, text, rule):
    f = rules()
    for u in (2.0 ** -53, 0.2, 0.7, 1.0 - 2.0 ** -53):
        d = Draws({0: u})
        out = f.evaluate(Expr(text), {}, d)
        assert out == rule(u) and type(out) is type(rule(u)) and d.asked == [(0, family)]
        assert f.random_call(0, family, [float(a.value) for a in Expr(text).tree.body.args], Draws({0: u})) == rule(u)


def test_a_random_call_where_no_draw_is_allowed_is_refused_as_today():
    f = rules()
    for text, env in (("uniform(0, 1)", {}), ("exponential(x)", {"x": None}), ("1 + bernoulli(0.5)", {})):
        with pytest.raises(ExprError) as new:
            f.evaluate(Expr(text), env)
        with pytest.raises(ExprError) as old:
            Expr(text).evaluate(env)
        assert str(new.value) == str(old.value) and "a random draw where none is allowed" in str(new.value)


def test_a_refused_parameter_of_a_family_is_the_refusal_of_today():
    f = rules()
    for text in ("bernoulli(1.5)", "exponential(0)", "exponential(-1)"):
        with pytest.raises(ExprError) as new:
            f.evaluate(Expr(text), {}, Draws())
        with pytest.raises(ExprError) as old:
            Expr(text).evaluate({}, lambda i: 0.5)
        assert str(new.value) == str(old.value)


# ---------------------------------------------------------------- addresses (T-E2, T-E8, T-A1, T-A3)


def site_draw(state, mechanism="m", pid="p1", opp="baseline", at=None):
    return lambda site, family: kernel.internal(state, f"model:{mechanism}", "expr", family, [pid, mechanism, opp], site, at)


def state(seed=7, **extra):
    return dict({"seed": seed, "rng": {}, "clock": 0, "decisions": 0}, **extra)


def test_e2_a_draw_of_an_expression_is_at_the_internal_address_of_its_site():
    f = rules()
    s = state()
    out = f.evaluate(Expr("bernoulli(0.25)"), {}, site_draw(s))
    assert out == (k1_of(b'planspiel-internal|2|[7,"model:m","expr","bernoulli",["p1","m","baseline"],0,0]') < 0.25)
    u0 = k1_of(b'planspiel-internal|2|[7,"model:m","expr","exponential",["p1","m",[30,1]],0,0]')
    u1 = k1_of(b'planspiel-internal|2|[7,"model:m","expr","uniform",["p1","m",[30,1]],1,0]')
    assert f.evaluate(Expr("exponential(uniform(1, 3))"), {}, site_draw(s, opp=[30, 1])) == -(1 + 2 * u1) * math.log(1.0 - u0)
    assert s == state()


def test_e8_the_same_site_has_the_same_address_and_value_in_two_branches():
    f = rules()
    a, b = state(), state(clock=300, decisions=8, rng={"x": 3}, branch="other")
    e = Expr("(uniform(0, 1) if flag else 0) + uniform(0, 1)")
    assert f.evaluate(e, {"flag": True}, site_draw(a)) == f.evaluate(e, {"flag": True}, site_draw(b))
    one = k1_of(b'planspiel-internal|2|[7,"model:m","expr","uniform",["p1","m","baseline"],1,0]')
    assert f.evaluate(e, {"flag": False}, site_draw(a)) == f.evaluate(e, {"flag": False}, site_draw(b)) == one


def test_a3_distinct_sites_subjects_mechanisms_and_opportunities_have_distinct_addresses():
    a = kernel.internal_address
    addresses = {
        a(7, "model:m", "expr", "uniform", ["p1", "m", "baseline"], 0, 0),
        a(7, "model:m", "expr", "uniform", ["p1", "m", "baseline"], 1, 0),          # another site of the same family
        a(7, "model:m", "expr", "bernoulli", ["p1", "m", "baseline"], 0, 0),        # another family
        a(7, "model:m", "expr", "uniform", ["p2", "m", "baseline"], 0, 0),          # another subject
        a(7, "model:k", "expr", "uniform", ["p1", "k", "baseline"], 0, 0),          # another mechanism
        a(7, "model:m", "expr", "uniform", ["p1", "m", "init"], 0, 0),
        a(7, "model:m", "expr", "uniform", ["p1", "m", [30, 0]], 0, 0),
        a(7, "model:m", "expr", "uniform", ["p1", "m", [30, 1]], 0, 0),
        a(7, "model:m", "expr", "uniform", ["p1", "m", ["do", [30, 0]]], 0, 0),
        a(7, "model:m", "expr", "uniform", ["p1", "m", ["g", 2]], 0, 0),
        a(7, "model:m", "expr", "uniform", ["p1", "m", 2], 0, 0),
        a(7, "model:m", "dist", "uniform", ["p1", "m", "baseline"], 0, 0),          # a dist call on the same tuple
        a(8, "model:m", "expr", "uniform", ["p1", "m", "baseline"], 0, 0),
        b"keyed|" + core.canonical([7, "model:m", ["p1", "m", "baseline", 0]]),     # the address of 0.5.4
    }
    assert len(addresses) == 14


# ---------------------------------------------------------------- no second evaluator in the package


def test_no_module_of_the_package_names_a_second_evaluator():
    assert callable(rules().sites)
    root = os.path.dirname(os.path.dirname(model_expr.__file__))
    uses = []
    for folder, _, names in os.walk(root):
        for name in names:
            if name.endswith(".py") and name != "f2_pending_expr.py":
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    if "f2_pending_expr" in f.read():
                        uses.append(os.path.relpath(os.path.join(folder, name), root))
    assert uses == []
