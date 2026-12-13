"""Parameter variation and experiment metadata (decision 0029, 0.5.4).

Acceptance: correct parameter variation, pairing and stratification - checked against the independent
oracle (tests/reference/independent_declarative.py, no Planspiel code): each world gets its parameter
values, worlds are paired only with the same values, and each value is its own stratum."""
import json
import os
import sys

import pytest
from pydantic import ValidationError

from planspiel import core, scenarios, stats
from planspiel.experiment import Experiment, world_id
from planspiel.model import Model

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))
import independent_declarative as oracle  # noqa: E402
from test_model_policies import _module, _reference_with_declared_policies  # noqa: E402

REF = scenarios.load("declarative_reference")


# ---------------------------------------------------------------- the kernel

def test_a_world_carries_its_parameter_values_in_its_scenario():
    a = REF.initial_state(3, patients=2)
    b = REF.initial_state(3, patients=2, p_high=0.9)
    assert b["scenario"]["params"]["p_high"] == 0.9 and a["scenario"]["params"]["p_high"] == 0.5
    assert core.digest(a["scenario"]) != core.digest(b["scenario"])      # in every record's scenario_hash
    assert REF.initial_state(3, patients=2, p_high=0.5)["scenario"] == a["scenario"]   # the default = no override
    assert REF.MODEL["params"]["p_high"] == 0.5                          # the model itself is unchanged


@pytest.mark.parametrize("given,message", [({"p_hi": 0.9}, "declares"), ({"p_high": "high"}, "not a float"),
                                           ({"outcome_after_min": 30.5}, "not a int"), ({"p_high": True}, "not a float")])
def test_a_parameter_the_model_does_not_declare_or_of_another_type_is_refused(given, message):
    with pytest.raises(ValueError, match=message):
        REF.initial_state(3, **given)


@pytest.mark.parametrize("params", [{"p_high": 0.2}, {"p_high": 0.8, "treated_factor": 0.25},
                                    {"risk_low": 0.05, "risk_high": 0.9}])
def test_varied_parameters_against_the_independent_oracle(params):
    mod = _module(_reference_with_declared_policies(), "params")
    try:
        for policy in oracle.POLICIES:
            for seed in range(10):
                final, _ = core.run(mod.initial_state(seed=seed, patients=5, **params),
                                    scenarios.policies(mod)[policy], mod)
                got = {pid: {k: mod.outcome(final, pid)[k] for k in ("high_risk", "treated", "adverse")}
                       for pid in scenarios.subjects(mod, final)}
                assert got == oracle.world(seed, 5, policy, params), (policy, seed, params)
    finally:
        sys.modules.pop("_policy_params", None)


# ---------------------------------------------------------------- the experiment file

BASE = {"name": "sens", "scenario": "declarative_reference", "seeds": {"start": 0, "stop": 3},
        "agents": ["treat_none", "treat_all"], "worlds": {"patients": [4]}}


def test_parameter_axes_multiply_the_worlds_and_name_them():
    exp = Experiment.model_validate({**BASE, "parameters": {"p_high": [0.2, 0.8], "treated_factor": [0.5]}})
    configs = exp.world_configs()
    assert len(configs) == 3 * 2 and {c["p_high"] for c in configs} == {0.2, 0.8}
    assert all(c["treated_factor"] == 0.5 for c in configs)
    ids = {world_id(c, "treat_all", exp.axes()) for c in configs}
    assert "s0-p4-p_high0.2-treated_factor0.5-treat_all" in ids and len(ids) == 6
    plain = Experiment.model_validate(BASE)
    assert world_id(plain.world_configs()[0], "treat_all", plain.axes()) == "s0-p4-treat_all"   # unchanged without


@pytest.mark.parametrize("parameters,message", [
    ({"p_hi": [0.1]}, "declares"), ({"p_high": []}, "non-empty"), ({"p_high": [0.1, 0.1]}, "more than once"),
    ({"p_high": ["x"]}, "not a float"), ({"patients": [3]}, "world axis"),
])
def test_wrong_parameters_are_refused(parameters, message):
    with pytest.raises(ValidationError, match=message):
        Experiment.model_validate({**BASE, "parameters": parameters})


def test_parameters_need_a_declarative_model():
    with pytest.raises(ValidationError, match="not a declarative model"):
        Experiment.model_validate({"name": "x", "scenario": "causal_reference", "seeds": [0],
                                   "agents": ["treat_none", "treat_all"], "parameters": {"p_high": [0.3]}})


def _rows(exp, mod):
    """An experiment's original worlds, run by the kernel (no Gleitzeit), in the runner's row format."""
    rows = []
    for cfg in exp.world_configs():
        for agent in exp.agents:
            world = {k: v for k, v in cfg.items() if k != "seed"}
            start = mod.initial_state(cfg["seed"], **world)
            state, obs, steps = start, mod.observations(start), []
            policy = scenarios.policies(mod)[agent]
            while not state["done"]:
                state, obs, record = core.step(state, {p: policy(o) for p, o in obs.items()}, mod)
                steps.append({"record": record, "state": state})
            rows.append({"id": world_id(cfg, agent, exp.axes(mod)), "config": cfg, "agent": agent,
                         "method": "original", "ok": True, "start": start, "steps": steps})
    return rows


def test_pairing_and_stratification_by_parameter_against_the_oracle():
    """Worlds are paired only with the same parameter values; each value is its own stratum; every
    stratum's paired difference is the oracle's (no Planspiel code) to the last subject."""
    mod = scenarios.load("declarative_reference")
    exp = Experiment.model_validate({**BASE, "seeds": {"start": 0, "stop": 12}, "worlds": {"patients": [5]},
                                     "parameters": {"p_high": [0.2, 0.8]},
                                     "analysis": {"primary": "adverse", "compare": ["treat_none", "treat_all"]}})
    result = stats.compare(_rows(exp, mod), mod, exp.analysis.model_dump(), exp.agents)
    strata = {c["world"]["p_high"]: c for c in result["primary_by_world"]}
    assert set(strata) == {0.2, 0.8}
    twin = {"treat_none": "d_treat_none", "treat_all": "d_treat_all"}
    for p_high, c in strata.items():
        diffs = []
        for seed in range(12):
            a = oracle.world(seed, 5, twin["treat_all"], {"p_high": p_high})
            r = oracle.world(seed, 5, twin["treat_none"], {"p_high": p_high})
            diffs += [int(a[pid]["adverse"]) - int(r[pid]["adverse"]) for pid in a]
        assert c["n"] == 60 and c["seeds"] == 12
        assert c["difference"] == pytest.approx(sum(diffs) / len(diffs)), p_high
    pooled = next(x for x in result["primary"] if x["metric"] == "adverse")
    assert pooled["n"] == 120                                          # both strata, each world paired in its own


def test_conditions_can_be_compared_along_a_parameter():
    exp = Experiment.model_validate({**BASE, "agents": ["treat_none"], "parameters": {"p_high": [0.2, 0.8]},
                                     "analysis": {"primary": "adverse", "compare": {"axis": "p_high",
                                                                                      "reference": 0.2}}})
    assert exp.axis_mode()


# ---------------------------------------------------------------- metadata

def test_metadata_travels_with_the_experiment_and_changes_nothing_that_runs():
    meta = {"description": "Evidence-augmented triage", "research_question": "Does evidence reduce undertriage?",
            "authors": ["A. Researcher"], "tags": ["clinical", "triage"]}
    exp = Experiment.model_validate({**BASE, **meta})
    plain = Experiment.model_validate(BASE)
    assert exp.world_configs() == plain.world_configs() and exp.scenario_arg() == plain.scenario_arg()
    from planspiel.analysis import markdown
    with open(os.path.join(os.path.dirname(__file__), "data", "studio", "ci-dataset-052", "checks.json")) as f:
        summary = json.load(f)
    text = markdown({**summary, "metadata": meta, "parameters": {"p_high": [0.2, 0.8]}})
    head = text.split("\n## ", 1)[0]
    for line in ("Evidence-augmented triage", "Research question: Does evidence reduce undertriage?",
                 "Authors: A. Researcher - tags: clinical, triage", "Parameters varied (sensitivity): p_high = 0.2, 0.8"):
        assert line in head
