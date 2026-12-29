"""The README's quickstart, taken from the README as written: the declarative
model and its procedural version compile, pass every scenario check, give the
stated calibration - and the same worlds."""
import os
import sys
import types

from planspiel import core
from planspiel.checks import calibration, check_scenario

README = os.path.join(os.path.dirname(__file__), "..", "README.md")


def quickstart(marker: str, name: str) -> types.ModuleType:
    text = open(README).read()
    start = text.index(marker, text.index("## Quickstart"))
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    exec(compile(text[start:text.index("```", start)], "README", "exec"), mod.__dict__)
    return mod


def test_the_quickstart_works_as_written_both_ways():
    text = open(README).read()
    decl = quickstart("from planspiel.model import", "treatment")
    proc = quickstart("import sys\n\nfrom planspiel import core", "treatment_procedural")
    for m in (decl, proc):
        assert not any(check_scenario(m, range(20)).values())
        rates = {name: round(row["adverse"]["rate"], 2) for name, row in calibration(m, range(20))["policies"].items()}
        assert rates == {"treat_all": 0.15, "treat_high_risk": 0.2, "treat_none": 0.32}       # sampling protocol 2
    assert "treat_all: adverse 15%" in text and "treat_none: adverse 32%" in text
    for name in decl.POLICIES["patient"]:
        for seed in range(15):
            fd, rd = core.run(decl.initial_state(seed), decl.POLICIES["patient"][name], decl)
            fp, rp = core.run(proc.initial_state(seed), proc.POLICIES["patient"][name], proc)
            assert {k: decl.outcome(fd, k) for k in fd["patients"]} == {k: proc.outcome(fp, k) for k in fp["patients"]}
            assert [r["clock"] for r in rd] == [r["clock"] for r in rp]
            assert [r["applied_actions"] for r in rd] == [r["applied_actions"] for r in rp]
