"""The causal references against independent oracles written from their specifications
(tests/reference/independent_oracles.py - no Planspiel imports). Audit 0.5.1 section 2: the scenarios'
own oracles (`expected` / `oracle`, used by check E7) share the keyed draws, the risk function, the
policies and the agent-spec parser with the scenario - a defect in those would pass them. These tests
perturb only the production side and show that the independent comparison detects it."""
import ast
import json
import math
import os
import sys

import pytest

from planspiel import core
from planspiel.scenarios import causal_reference as c
from planspiel.scenarios import causal_reference_shared as cs
from planspiel.scenarios import resolve

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
import independent_oracles as ind  # noqa: E402

CAUSAL_AGENTS = ["treat_none", "treat_all", "treat_high", "treat_none>treat_all@5", "treat_all>treat_none@3",
                 'treat_none!3={"treat": true}', 'treat_high!0={"treat": false}']
SHARED_AGENTS = ["treat_none", "treat_all", "treat_high", "treat_all>treat_none@4",
                 'treat_all!0={"treat": false}', 'treat_none!2={"treat": true}', 'treat_all!2|p03={"treat": false}']


def run(module, start, agent, budget=500):
    """A world with the agent spec resolved per decision and decider, as Gleitzeit's decide task does."""
    state, obs = start, module.observations(start)
    for _ in range(budget):
        if state["done"]:
            break
        n = state["decisions"] + 1
        state, obs, _ = core.step(state, {k: resolve(module, agent, n, None, k)(o) for k, o in obs.items()}, module)
    return state


def simulated(module, final):
    return {pid: module.outcome(final, pid) for pid in sorted(final["patients"])}


# ---------------------------------------------------------------- independence and known vectors

def test_the_oracles_import_nothing_from_planspiel():
    tree = ast.parse(open(ind.__file__).read())
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names] + \
            [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    assert names and not [m for m in names if m.split(".")[0] == "planspiel"], names


@pytest.mark.parametrize("seed,variable,key,value", [
    (0, "baseline_x", "p01", 0.5413002848244809),
    (7, "outcome_u", "p10", 0.6837884982488925),
    (123, "baseline_x", ["p01", 0], 0.11843734205759204),
    (2 ** 40, "outcome_u", "p99", 0.8240508848057281),
])
def test_known_keyed_draw_vectors(seed, variable, key, value):
    """Pinned values of the specification's keyed uniform - both implementations must give them. Since sampling
    protocol 2 the uniform is the middle of one of 2**52 bins ((2m + 1) / 2**53, m the first eight bytes of the
    hash shifted right by 12); the four values were recomputed with shasum and bc."""
    assert ind.keyed(seed, variable, key) == value
    assert core.keyed({"seed": seed}, variable, key) == value


# ---------------------------------------------------------------- pathwise agreement

@pytest.mark.parametrize("agent", CAUSAL_AGENTS)
def test_causal_reference_world_by_world(agent):
    for seed in range(40):
        final = run(c, c.initial_state(seed, patients=10), agent)
        assert simulated(c, final) == ind.causal(seed, 10, agent), (seed, agent)


@pytest.mark.parametrize("slots", [1, 2])
@pytest.mark.parametrize("agent", SHARED_AGENTS)
def test_shared_reference_world_by_world(agent, slots):
    for seed in range(30):
        final = run(cs, cs.initial_state(seed, pairs=4, slots=slots), agent)
        assert simulated(cs, final) == ind.shared(seed, 4, slots, agent), (seed, agent, slots)


# ---------------------------------------------------------------- analytical targets and coupling

def test_population_targets_of_the_specification():
    """Risk untreated 0.30, treated 0.15 (spec): the independent oracle within 4 standard errors."""
    n, seeds = 10, 3000
    for agent, target in (("treat_none", 0.30), ("treat_all", 0.15)):
        rate = sum(v["adverse"] for s in range(seeds) for v in ind.causal(s, n, agent).values()) / (n * seeds)
        assert abs(rate - target) < 4 * math.sqrt(target * (1 - target) / (n * seeds)), (agent, rate)


def test_counterfactual_coupling_pathwise():
    """The same X and U under every policy: Y(1) <= Y(0) for every patient (the model's no-harm
    property), and the simulation's two worlds of a seed are the oracle's two counterfactuals."""
    for seed in range(40):
        none, every = ind.causal(seed, 10, "treat_none"), ind.causal(seed, 10, "treat_all")
        assert all(every[p]["adverse"] <= none[p]["adverse"] and every[p]["high_risk"] == none[p]["high_risk"]
                   for p in none)
        assert simulated(c, run(c, c.initial_state(seed), "treat_all")) == every


# ---------------------------------------------------------------- negative controls: production perturbed only

def mismatches(module, oracle, agent="treat_high", seeds=range(30), **world):
    bad = 0
    for seed in seeds:
        final = run(module, module.initial_state(seed, **world), agent)
        bad += simulated(module, final) != oracle(seed)
    return bad


def shared_oracle_passes(agent="treat_high", seeds=range(30)):
    """The scenario's own oracle (check E7) - it shares the perturbed component."""
    return all(c.oracle(run(c, c.initial_state(s), agent), agent, {"patients": 10}) == [] for s in seeds)


def test_a_policy_defect_is_found_by_the_independent_oracle_only(monkeypatch):
    monkeypatch.setitem(c.POLICIES, "treat_high", lambda obs: {"treat": obs["risk_group"] == "low"})
    assert mismatches(c, lambda s: ind.causal(s, 10, "treat_high")) > 0
    assert shared_oracle_passes()                       # the shared-code check cannot see it


def test_a_risk_defect_is_found_by_the_independent_oracle_only(monkeypatch):
    def swapped(scenario, treated, high):
        return scenario["risk"]["treated" if treated else "untreated"]["low" if high else "high"]
    monkeypatch.setattr(c, "risk", swapped)
    assert mismatches(c, lambda s: ind.causal(s, 10, "treat_high")) > 0
    assert shared_oracle_passes()


def test_a_draw_alignment_defect_is_found_by_the_independent_oracle_only(monkeypatch):
    original = core.keyed

    def misaligned(state, stream, key, at=None):       # the outcome draw keyed by the wrong patient
        if stream == "outcome_u" and isinstance(key, str) and key.startswith("p"):
            key = f"p{int(key[1:]) % 10 + 1:02d}"
        return original(state, stream, key, at)
    monkeypatch.setattr(core, "keyed", misaligned)
    assert mismatches(c, lambda s: ind.causal(s, 10, "treat_high")) > 0
    assert shared_oracle_passes()
    assert mismatches(cs, lambda s: ind.shared(s, 4, 1, "treat_high"), pairs=4, slots=1) > 0


def test_an_agent_spec_defect_is_found_by_the_independent_oracle(monkeypatch):
    """The production parser shifted by one moment - an intervention applied one decision late."""
    import planspiel.scenarios as sc
    original = sc.effective

    def late(spec, decision, actor=None):
        return original(spec, decision - 1 if "!" in spec and decision > 1 else decision, actor)
    monkeypatch.setattr(sc, "effective", late)
    agent = 'treat_none!3={"treat": true}'
    assert mismatches(c, lambda s: ind.causal(s, 10, agent), agent=agent) > 0


def test_the_unperturbed_scenario_passes_both():
    assert mismatches(c, lambda s: ind.causal(s, 10, "treat_high")) == 0 and shared_oracle_passes()
    json.dumps(ind.causal(0, 3, "treat_all"))           # plain data
