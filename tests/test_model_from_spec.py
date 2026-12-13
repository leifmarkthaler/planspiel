"""Model.from_spec (decision 0029): a declarative model rebuilt from its canonical JSON is the same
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
