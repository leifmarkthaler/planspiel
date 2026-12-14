"""Varied parameters and declared policies (F5, 0.5.4).

The 0.5.4 contract: a declared policy reads the model's default value of a parameter, never a world's
varied value (blinded). An experiment that varies a parameter a declared policy reads is refused unless it
acknowledges it by name (fixed_policy_parameters); the acknowledgement is recorded with the run. The
acknowledgement is not a bypass: a name not both varied and read by a declared policy is refused.

The threshold case of the criteria: default 0.3, world override 0.5; the policy treats when
`threshold > 0.4` - by hand: under 0.3 it never treats, under 0.5 it would always treat."""
import copy
import json
import os
import sys

import pytest
from pydantic import ValidationError

from planspiel import core, scenarios
from planspiel.experiment import Experiment
from planspiel.model import Model

sys.path.insert(0, os.path.dirname(__file__))
from test_model_policies import _module  # noqa: E402

REF = scenarios.load("declarative_reference")
NAME = "_policy_f5"


@pytest.fixture(scope="module")
def mod():
    spec = json.loads(json.dumps(REF.MODEL))
    spec["params"]["threshold"] = 0.3
    M = Model.from_spec(spec)
    M.policy("d_cut", "patient", {"treat": "threshold > 0.4"})
    M.policy("d_never", "patient", {"treat": "False"})
    m = _module(M, "f5")
    yield m
    sys.modules.pop(NAME, None)


def experiment(**more):
    return {"name": "f5", "scenario": NAME, "seeds": [0, 1], "agents": ["d_cut", "d_never"],
            "worlds": {"patients": [3]}, **more}


def test_varying_a_parameter_a_declared_policy_reads_is_refused_without_the_acknowledgement(mod):
    with pytest.raises(ValidationError, match=r"'threshold' is varied, and declared policy d_cut reads it.*"
                                              r"fixed_policy_parameters: \[threshold\]"):
        Experiment.model_validate(experiment(parameters={"threshold": [0.5]}))


def test_with_the_acknowledgement_it_runs_the_policy_at_the_default_and_the_world_at_the_override(mod):
    exp = Experiment.model_validate(experiment(parameters={"threshold": [0.5]}, fixed_policy_parameters=["threshold"]))
    assert exp.fixed_policy_parameters == ["threshold"]
    (config,) = [c for c in exp.world_configs() if c["seed"] == 0]
    state = mod.initial_state(seed=0, patients=3, threshold=config["threshold"])
    assert state["scenario"]["params"]["threshold"] == 0.5                   # the world: the override
    final, records = core.run(state, scenarios.policies(mod)["d_cut"], mod)
    treated = [a.get("treat") for r in records for a in r["applied_actions"].values()]
    assert treated and not any(treated)                                       # the policy: 0.3 > 0.4 is False
    seen = mod.observations(mod.initial_state(seed=0, patients=3, threshold=0.5))
    assert seen and all("threshold" not in json.dumps(o) and "0.5" not in json.dumps(o["known"]) for o in seen.values())


def test_the_acknowledgement_is_recorded_with_the_run(mod):
    from planspiel.experiment import recorded_variation
    exp = Experiment.model_validate(experiment(parameters={"threshold": [0.5]}, fixed_policy_parameters=["threshold"]))
    assert recorded_variation(exp) == {"parameters": {"threshold": [0.5]}, "fixed_policy_parameters": ["threshold"]}


@pytest.mark.parametrize("given,message", [
    (["nope"], "not a parameter of the model"),                         # unknown
    (["p_high"], "not both varied here and read by a declared policy"),  # a parameter no policy reads
    (["threshold", "threshold"], "more than once"),
])
def test_the_acknowledgement_is_not_a_general_bypass(mod, given, message):
    with pytest.raises(ValidationError, match=message):
        Experiment.model_validate(experiment(parameters={"threshold": [0.5], "p_high": [0.9]},
                                             fixed_policy_parameters=given))


def test_an_acknowledgement_without_variation_is_refused(mod):
    with pytest.raises(ValidationError, match="only for parameters this experiment varies"):
        Experiment.model_validate(experiment(fixed_policy_parameters=["threshold"]))


def test_varying_a_parameter_no_declared_policy_reads_needs_no_acknowledgement(mod):
    """Control - unchanged (passes on 5df5f00 too)."""
    exp = Experiment.model_validate(experiment(parameters={"p_high": [0.9]}))
    assert exp.parameters == {"p_high": [0.9]}


def test_the_threshold_by_hand(mod):
    """The policy's own arithmetic, independent of the experiment: default 0.3 -> no treatment."""
    m = copy.deepcopy(mod.MODEL)
    assert m["params"]["threshold"] == 0.3 and m["policies"]["d_cut"]["fields"]["treat"] == "threshold > 0.4"
