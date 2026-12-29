"""Model.from_spec: a declarative model rebuilt from its canonical JSON is the same
model - the same digest, and the same trajectories as the native one (the acceptance criterion:
identical trajectories from native and reconstructed models)."""
import json
import os
import sys
import types

import pytest

from planspiel import core, scenarios
from planspiel.model import Model, ModelError, compile_into

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))


def _compiled(M, policies, tag):
    name = f"_from_spec_{tag}"
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    compile_into(mod.__dict__, M, policies=policies)
    return mod


def _trajectory(mod, seed, policy, **world):
    state = mod.initial_state(seed=seed, **world)
    final, records = core.run(state, policy, mod)
    return core.digest(state), [(r["action_hash"], r["resulting_state_hash"]) for r in records], core.digest(final)


FIXTURES = [("planspiel.scenarios.declarative_reference", ["treat_none", "treat_all"], [{}, {"patients": 3}]),
            ("exposure_reference", [None], [{}, {"intervention": "low_exposure"}])]


@pytest.mark.parametrize("module,agents,worlds", FIXTURES, ids=[f[0].split(".")[-1] for f in FIXTURES])
def test_a_rebuilt_model_gives_identical_trajectories(module, agents, worlds):
    native = scenarios.load(module)
    spec = json.loads(json.dumps(native.MODEL, sort_keys=True))          # through JSON, keys reordered
    rebuilt = Model.from_spec(spec)
    assert rebuilt.digest() == native.MODEL_DIGEST
    policies = getattr(native, "POLICIES", None)
    mod = _compiled(rebuilt, policies, module.split(".")[-1])
    try:
        assert mod.MODEL_DIGEST == native.MODEL_DIGEST and mod.WORLD == native.WORLD
        for agent in agents:
            policy = scenarios.policies(native)[agent] if agent else (lambda o: {})
            for world in worlds:
                for seed in range(5):
                    assert _trajectory(mod, seed, policy, **world) == _trajectory(native, seed, policy, **world), \
                        (agent, world, seed)
    finally:
        sys.modules.pop(f"_from_spec_{module.split('.')[-1]}", None)


def _spec():
    return json.loads(json.dumps(scenarios.load("declarative_reference").MODEL))


def test_a_schema_1_spec_is_refused():
    old = {k: v for k, v in _spec().items() if k not in ("order", "model_schema")}
    with pytest.raises(ModelError, match="model schema"):
        Model.from_spec(old)


@pytest.mark.parametrize("key,value", [("compiler", "0.3.0"), ("temporal_semantics", "tick/1"),
                                       ("key_scheme", "other"), ("priorities", {"start": 9})])
def test_another_compilers_spec_is_refused(key, value):
    spec = _spec()
    spec[key] = value
    with pytest.raises(ModelError, match=key):
        Model.from_spec(spec)


def test_a_spec_that_is_not_canonical_is_refused():
    """Expressions are stored in canonical text; a hand-edited 'a+b' rebuilds to 'a + b' - another digest."""
    spec = _spec()
    k = next(k for k, n in spec["nodes"].items() if n["kind"] == "state" and n.get("update"))
    spec["nodes"][k]["update"] = spec["nodes"][k]["update"].replace(" ", "")
    with pytest.raises(ModelError, match="digest differs"):
        Model.from_spec(spec)


def test_an_invalid_model_is_refused_by_the_constructors():
    spec = _spec()
    k = next(iter(spec["nodes"]))
    spec["nodes"][k]["expr" if "expr" in spec["nodes"][k] else "init"] = "__import__('os')"
    with pytest.raises(Exception):
        Model.from_spec(spec)


def test_a_hook_is_code_and_never_taken_from_the_spec():
    def grow(state, subject):
        return None
    M = Model("hooked", version="0.1", horizon_min=100, subjects=1)
    M.state("x", init="0")
    M.event("tick", at="10")
    M.hook("grow", grow, on=["tick"])
    spec = json.loads(json.dumps(M.spec()))
    with pytest.raises(ModelError, match="hook grow is code"):
        Model.from_spec(spec)
    def other(state, subject):
        return None
    with pytest.raises(ModelError, match="the spec names"):
        Model.from_spec(spec, hooks={"grow": other})
    assert Model.from_spec(spec, hooks={"grow": grow}).digest() == M.digest()


def test_the_key_scheme_states_the_address_the_compiler_draws_at():
    """The sentence is a field of every specification. It names the key, the family and the static site of
    a draw and every opportunity the compiler forms - and no slot, which the address does not have."""
    from planspiel.model import KEY_SCHEME
    assert _spec()["key_scheme"] == KEY_SCHEME
    assert KEY_SCHEME.startswith("[subject, mechanism, opportunity] with the draw's family and its static site")
    assert "slot" not in KEY_SCHEME
    for word in ("baseline", "init", "at", "after", "[minute, n]", "['g', g]", "['do', opportunity]", "['do', minute]",
                 "declared opportunity"):
        assert word in KEY_SCHEME


def test_a_spec_with_the_sentence_of_0_5_4_is_refused():
    spec = _spec()
    spec["key_scheme"] = "[subject, mechanism, opportunity, slot]; opportunity: baseline | init | [minute, n] | g | do"
    with pytest.raises(ModelError, match="key_scheme"):
        Model.from_spec(spec)


@pytest.mark.parametrize("name", ["declared-threshold.json", "declared-treatment.json"])
def test_the_stored_specifications_carry_this_compilers_sentence(name):
    import os
    from planspiel.model import KEY_SCHEME
    here = os.path.dirname(os.path.abspath(__file__))
    spec = json.load(open(os.path.join(here, "..", "experiments", "models", name)))
    assert spec["key_scheme"] == KEY_SCHEME
    Model.from_spec(spec)


def _opportunities_the_compiler_forms():
    """Read from model/compile.py's syntax tree: the opportunity argument of every call of its three inner functions
    evaluate(state, p, text, mechanism, opp, at), assign(state, p, node, text, opp, at) and collect(state, p, k, opp, via),
    each named as the specification sentence names it. A form this function does not know is an error, so a new
    way of forming an opportunity cannot go unnoticed."""
    import ast
    from planspiel.model import compile as compiler
    with open(compiler.__file__, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    position = {"evaluate": 4, "assign": 4, "collect": 3}
    found = set()
    for call in ast.walk(tree):
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id in position):
            continue
        arg = call.args[position[call.func.id]]
        if isinstance(arg, ast.Name) and arg.id == "opp":                    # passed on unchanged
            continue
        if isinstance(arg, ast.Constant) and arg.value is None:              # collect(): formed inside, read there
            continue
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            # the expression of a measure's declared opportunity is evaluated under the word "opportunity"; its
            # value is the opportunity (a random call in it is refused when the model is built)
            found.add("a measure's declared opportunity" if arg.value == "opportunity" else arg.value)
        elif isinstance(arg, ast.Call) and isinstance(arg.func, ast.Name) and arg.func.id == "opportunity":
            found.add("[minute, n]")
        elif isinstance(arg, ast.Subscript) and ast.unparse(arg) == "event['g']":
            found.add("g of a periodic update")
        elif isinstance(arg, ast.List) and ast.unparse(arg) == "['g', event['g']]":
            found.add("['g', g] of a periodic measure")
        elif isinstance(arg, ast.List) and ast.unparse(arg) == "['do', opp]":
            found.add("['do', opportunity] under an intervention on an assignment")
        elif isinstance(arg, ast.List) and ast.unparse(arg) == "['do', now]":
            found.add("['do', minute] under an intervention on a delayed set effect")
        else:
            raise AssertionError(f"compile.py line {call.lineno}: an opportunity this test does not know: {ast.unparse(arg)}")
    return found


def test_the_key_scheme_lists_exactly_the_opportunities_the_compiler_forms():
    from planspiel.model import KEY_SCHEME
    head, _, listed = KEY_SCHEME.partition("; opportunity: ")
    assert head == "[subject, mechanism, opportunity] with the draw's family and its static site in the expression"
    assert sorted(listed.split(" | ")) == sorted(_opportunities_the_compiler_forms())


def test_the_compilers_own_description_names_every_opportunity():
    from planspiel.model import compile as compiler
    text = " ".join(compiler.__doc__.split())
    for word in ('"baseline"', '"init"', '"at"', '"after"', "[minute, n]", '["g", g]', '["do", opportunity]', '["do", minute]',
                 "declared `opportunity`"):
        assert word in text, word


def test_the_compiler_version_is_that_of_0_5_5_and_a_0_4_0_specification_is_refused_by_name():
    """The compiler of 0.5.5 draws at other addresses than that of 0.5.4 (static sites, the internal domain, a
    missing operand draws nothing): a specification written for compiler 0.4.0 does not describe the same worlds."""
    from planspiel.model import COMPILER_VERSION
    assert COMPILER_VERSION == "0.5.5" and _spec()["compiler"] == "0.5.5"
    spec = _spec()
    spec["compiler"] = "0.4.0"
    with pytest.raises(ModelError) as info:
        Model.from_spec(spec)
    assert str(info.value) == "from_spec: compiler '0.4.0' - this compiler's is '0.5.5'"


@pytest.mark.parametrize("name", ["declared-threshold.json", "declared-treatment.json"])
def test_the_stored_specifications_are_of_this_compiler(name):
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    spec = json.load(open(os.path.join(here, "..", "experiments", "models", name)))
    assert spec["compiler"] == "0.5.5"
