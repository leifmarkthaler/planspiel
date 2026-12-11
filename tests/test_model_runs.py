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
