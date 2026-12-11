"""A declarative scenario's canonical model travels with its runs (design note §8):
a declared input of the run's first task, checked against the loaded module."""
import copy

import pytest

from planspiel.scenarios import declarative_reference as ref, load
from planspiel.model import check_run_model as check_model
from planspiel.workflow import model_input


def test_the_model_is_a_run_input_and_must_match_the_module():
    model = model_input("declarative_reference")
    assert model == ref.MODEL
    check_model(ref, model, "declarative_reference")                        # the same: accepted
    changed = copy.deepcopy(model)
    changed["params"]["p_high"] = 0.9
    with pytest.raises(ValueError, match="not the one"):
        check_model(ref, changed, "declarative_reference")
    with pytest.raises(ValueError, match="must carry the model"):
        check_model(ref, None, "declarative_reference")


def test_procedural_scenarios_take_no_model():
    assert model_input("causal_reference") is None
    check_model(load("causal_reference"), None, "causal_reference")       # nothing to check


def test_the_runs_definition_carries_the_model_as_the_first_tasks_input():
    """What Gleitzeit records and archives: the workflow definition with every task's inputs."""
    import json
    from planspiel.workflow import encounter
    d = encounter.to_dict(0, "treat_all", None, None, None, None, 90, "declarative_reference", {"patients": 2})
    text = json.dumps(d)
    assert '"key_scheme"' in text and ref.MODEL["temporal_semantics"] in text
    procedural = json.dumps(encounter.to_dict(0, "treat_all", None, None, None, None, 90, "causal_reference",
                                              {"patients": 2}))
    assert '"key_scheme"' not in procedural
