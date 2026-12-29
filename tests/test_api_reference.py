"""docs/api.md against the code: every signature it lists is the installed
function's, every field of the experiment file and the analysis is documented,
and every required function of the scenario contract is named - so the
reference cannot drift from the code unnoticed."""
import importlib
import inspect
import os
import re

from planspiel import experiment
from planspiel.model import Model
from planspiel.scenarios import REQUIRED

DOC = open(os.path.join(os.path.dirname(__file__), "..", "docs", "api.md"), encoding="utf-8").read()


def rendered(f) -> str:
    parts = []
    for p in inspect.signature(f).parameters.values():
        if p.name == "self":
            continue
        if p.kind == p.VAR_KEYWORD:
            parts.append("**" + p.name)
        elif p.kind == p.VAR_POSITIONAL:
            parts.append("*" + p.name)
        else:
            parts.append(p.name if p.default is inspect.Parameter.empty else f"{p.name}={p.default!r}")
    return "(" + ", ".join(parts) + ")"


def test_every_listed_function_has_the_documented_signature():
    listed = re.findall(r"^(planspiel(?:\.\w+)+)(\(.*\))$", DOC, re.M)
    assert len(listed) >= 30
    for path, sig in listed:
        module, name = path.rsplit(".", 1)
        f = getattr(importlib.import_module(module), name)
        assert sig == rendered(f), f"{path}: documented {sig}, code {rendered(f)}"


def test_every_listed_model_method_has_the_documented_signature():
    listed = re.findall(r"`Model\.(\w+)(\([^`]*\))`", DOC)
    assert {n for n, _ in listed} >= {"baseline", "state", "measure", "event", "action", "outcome",
                                      "intervention", "hook", "reveals", "spec", "digest", "problems"}
    for name, sig in listed:
        assert sig == rendered(getattr(Model, name)), f"Model.{name}: documented {sig}"


def test_every_experiment_and_analysis_field_is_documented():
    for cls in (experiment.Experiment, experiment.Analysis):
        missing = [f for f in cls.model_fields if f"| `{f}` |" not in DOC]
        assert not missing, f"{cls.__name__}: {missing} not in docs/api.md"
    for cls in (experiment.Branching, experiment.Interventions, experiment.CompareAxis):
        assert all(f in DOC for f in cls.model_fields), cls.__name__


def test_the_required_scenario_contract_is_named():
    assert all(f"`{name}`" in DOC for name in REQUIRED)


def test_the_gleitzeit_floor_is_the_tested_version():
    """R3: the dependency floor is the Gleitzeit version this release is tested with - never one below it.
    REVISED for 0.5.5: 0.6.0, where it was 0.5.8 for 0.5.4."""
    import os
    import re
    text = open(os.path.join(os.path.dirname(__file__), "..", "pyproject.toml")).read()
    assert re.search(r'"gleitzeit>=0\.6\.0"', text)
