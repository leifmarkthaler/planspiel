"""The canonical model binds its declaration order (decision 0029, 0.5.4).

The compiler evaluates nodes (and hooks, interventions, outcomes, an action's fields) in declaration
order; canonical JSON sorts keys. Before model schema 2, two models declared in a different order -
and behaving differently - had one digest."""
import json
import sys
import types

import pytest

from planspiel import core
from planspiel.model import MODEL_SCHEMA, Model, compile_into, in_declared_order, problems


def _model(order, name="order_probe"):
    M = Model(name, version="0.1", horizon_min=600, subjects=1, arrival="0")
    decl = {"a": lambda: M.state("a", init="0", update="a + 1", on=["tick"]),
            "b": lambda: M.state("b", init="0", update="a * 10", on=["tick"])}
    for k in order:
        decl[k]()
    M.event("tick", at="60")
    M.event("end", at="120", terminal=True)
    M.outcome("b", "b", kind="count")
    return M


def _outcome(M, tag):
    name = f"_order_probe_{tag}"
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    try:
        compile_into(mod.__dict__, M)
        state = mod.initial_state(seed=1)
        state, _ = core.run(state, lambda o: {}, mod)
        from planspiel.scenarios import subjects
        return [mod.outcome(state, p) for p in subjects(mod, state)]
    finally:
        sys.modules.pop(name, None)


def test_reordered_models_that_behave_differently_have_different_digests():
    ab, ba = _model("ab"), _model("ba")
    assert _outcome(ab, "ab") != _outcome(ba, "ba")                    # declaration order changes the result
    assert ab.digest() != ba.digest()                                  # and now the identity
    assert ab.spec()["model_schema"] == MODEL_SCHEMA == 2
    assert ab.spec()["order"]["nodes"] == ["a", "b", "tick", "end"]


def test_the_same_model_declared_the_same_way_has_the_same_digest():
    assert _model("ab").digest() == _model("ab").digest()


def test_a_spec_read_back_from_json_compiles_in_its_declared_order():
    """Key order is not part of JSON's meaning: a spec shuffled on the way back (sorted keys) is put
    back into its recorded order before compiling."""
    spec = _model("ba").spec()
    shuffled = json.loads(json.dumps(spec, sort_keys=True))
    assert list(shuffled["nodes"]) != spec["order"]["nodes"]
    assert list(in_declared_order(shuffled)["nodes"]) == spec["order"]["nodes"]
    assert core.digest(shuffled) == core.digest(spec)


def test_an_order_that_does_not_name_the_model_is_a_problem():
    spec = _model("ab").spec()
    bad = json.loads(json.dumps(spec))
    bad["order"]["nodes"] = ["a", "tick", "end"]
    assert any("order.nodes" in p for p in problems(bad))
    bad = json.loads(json.dumps(spec))
    del bad["order"]
    assert any("without its declaration order" in p for p in problems(bad))


def test_a_schema_1_spec_keeps_its_recorded_digest_and_binds_no_order():
    """Older records: a spec without model_schema is digested as recorded - no reinterpretation; it
    does not acquire the order guarantee."""
    spec = _model("ab").spec()
    old = {k: v for k, v in spec.items() if k not in ("order", "model_schema")}
    assert core.digest(old) == core.digest(json.loads(json.dumps(old)))
    assert in_declared_order(old) is old
    assert not problems(old)


def test_hooks_interventions_outcomes_and_fields_are_in_the_order():
    M = Model("o2", version="0.1", horizon_min=100, subjects=1)
    M.state("x", init="0")
    M.action("decide", role="patient", fields={"z": {"type": "bool"}, "a": {"type": "bool"}}, on=["start"])
    M.outcome("second", "x", kind="count")
    M.outcome("first", "x", kind="count")
    M.intervention("hi", node="x", value="1")
    M.intervention("lo", node="x", value="0")
    order = M.spec()["order"]
    assert order["fields"] == {"decide": ["z", "a"]} and order["outcomes"] == ["second", "first"]
    assert order["interventions"] == ["hi", "lo"]
