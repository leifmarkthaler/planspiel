"""
An agentless analytical reference - a MATHEMATICAL TEST SCENARIO (tests only,
not packaged): worlds in which nobody decides, compared by a world condition.
Written as a declarative model without actions (planspiel.model), so it also
tests that path.

    X ~ Bernoulli(0.3)                      sensitive (hidden)
    exposure = 1.0, or do(exposure = 0.5)   the world condition (WORLD axis intervention)
    U ~ Uniform(0, 1)                       keyed per subject
    revision = 1[U < 0.05 + 0.3 x exposure x X]   at the follow-up, day 1

Known answer: risk 0.14 (standard) against 0.095 (low exposure): difference
-0.045; `same` (do(exposure = 1.0)) is a no-effect control - identical worlds.
"""
from planspiel import core
from planspiel.model import Model, compile_into

M = Model("exposure_reference", version="0.1.0", horizon_min=2 * 1440, subjects=50,
          params={"p_sensitive": 0.3, "base": 0.05, "effect": 0.3})
M.baseline("sensitive", "bernoulli(p_sensitive)")
M.baseline("exposure", "1.0")
M.state("revision", init="False", update="uniform(0, 1) < base + effect * exposure * (1 if sensitive else 0)",
        on=["followup"])
M.event("followup", at="1440", terminal=True)
M.intervention("low_exposure", "exposure", "0.5")
M.intervention("same", "exposure", "1.0")
M.outcome("revision", "revision", kind="flag", better="lower", safety=True)

compile_into(globals(), M)

TRUE = {"none": 0.14, "low_exposure": 0.095, "same": 0.14}


def expected(seed, world):
    """Every subject's revision from the closed form - X and U at their addresses, computed without the kernel
    (exposure_expected.py: this directory's own hash), no queue."""
    import os
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import exposure_expected
    return exposure_expected.expected(seed, world)


def oracle(final, agent, world):
    want = expected(final["seed"], world)
    return [f"{pid}: simulated {outcome(final, pid)}, closed form {w}"
            for pid, w in want.items() if outcome(final, pid) != w]
