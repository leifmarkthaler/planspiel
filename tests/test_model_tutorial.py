"""The tutorial's declarative example (docs/tutorial-scenarios.md) compiles and
passes every scenario check, calibration without flags, and strict temporal
integrity - so the documentation cannot drift from the code."""
import os
import sys
import types

from planspiel.checks import calibration, check_scenario, temporal_integrity

DOC = os.path.join(os.path.dirname(__file__), "..", "docs", "tutorial-scenarios.md")


def tutorial_model():
    text = open(DOC).read()
    start = text.index("# mylab/infection.py")
    code = text[start:text.index("```", start)]
    mod = types.ModuleType("_tutorial_infection")
    sys.modules["_tutorial_infection"] = mod
    exec(compile(code, "tutorial", "exec"), mod.__dict__)      # the tutorial's own code, as written
    return mod


def test_the_tutorial_model_passes_every_check():
    m = tutorial_model()
    assert not any(check_scenario(m, range(20)).values())
    assert calibration(m, range(20))["flags"] == []
    res = temporal_integrity(m, range(3), strict=True)
    assert res["status"] == "passed"
