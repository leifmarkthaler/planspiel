"""The README's quickstart model, taken from the README as written: it compiles,
passes every scenario check, and its calibration shows the stated rates."""
import os
import sys
import types

from planspiel.checks import calibration, check_scenario

README = os.path.join(os.path.dirname(__file__), "..", "README.md")


def test_the_quickstart_model_works_as_written():
    text = open(README).read()
    start = text.index("from planspiel.model import", text.index("## Quickstart"))
    mod = types.ModuleType("treatment")
    sys.modules["treatment"] = mod
    exec(compile(text[start:text.index("```", start)], "README", "exec"), mod.__dict__)
    assert not any(check_scenario(mod, range(20)).values())
    rates = {name: round(row["adverse"]["rate"], 2)
             for name, row in calibration(mod, range(20))["policies"].items()}
    assert rates == {"treat_all": 0.16, "treat_high_risk": 0.2, "treat_none": 0.3}
    assert "treat_all: adverse 16%" in text and "treat_none: adverse 30%" in text
