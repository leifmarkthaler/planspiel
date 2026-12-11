"""docs/scenarios.md - "Two ways to write a scenario": every example's declarative
and procedural versions are taken from the page as written, compiled or
imported, and run side by side. They must produce the same worlds and pass
every check - so the page cannot drift from the code."""
import os
import sys
import types

import pytest

from planspiel import core
from planspiel.checks import calibration, check_scenario, temporal_integrity

PAGE = os.path.join(os.path.dirname(__file__), "..", "docs", "scenarios.md")


def block(marker: str) -> types.ModuleType:
    """The code block starting with `marker`, run as a module of its own."""
    text = open(PAGE).read()
    start = text.index(marker)
    name = "_page_" + marker.split()[1].replace(".py", "") + "_" + marker.split()[-1]
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    exec(compile(text[start:text.index("```", start)], marker, "exec"), mod.__dict__)
    return mod


def run(m, seed, policy, patients):
    final, records = core.run(m.initial_state(seed, patients=patients), policy, m, max_decisions=500)
    assert final["done"]
    return final, records


@pytest.mark.parametrize("example,role,policies,observations", [
    ("binary", "patient", ["treat_none", "treat_all", "treat_high"], False),
    ("infection", "physician", ["never", "always", "threshold"], True),
])
def test_both_versions_give_the_same_worlds(example, role, policies, observations):
    d, p = block(f"# {example}.py - declarative"), block(f"# {example}.py - procedural")
    for name in policies:
        for seed in range(15):
            fd, rd = run(d, seed, d.POLICIES[role][name], 6)
            fp, rp = run(p, seed, p.POLICIES[role][name], 6)
            assert {k: d.outcome(fd, k) for k in fd["patients"]} == {k: p.outcome(fp, k) for k in fp["patients"]}
            assert [r["clock"] for r in rd] == [r["clock"] for r in rp]
            assert [r["applied_actions"] for r in rd] == [r["applied_actions"] for r in rp]
            if observations:
                assert [r["observation_hashes"] for r in rd] == [r["observation_hashes"] for r in rp]


@pytest.mark.parametrize("marker", ["# binary.py - declarative", "# binary.py - procedural",
                                    "# infection.py - declarative", "# infection.py - procedural"])
def test_every_version_passes_every_check(marker):
    m = block(marker)
    assert not any(check_scenario(m, range(15)).values())
    assert calibration(m, range(15))["flags"] == []
    assert temporal_integrity(m, range(2), strict=True)["status"] == "passed"
