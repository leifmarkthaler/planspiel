"""0.5.5 D28: observable current state - per pool, a decider sees whether each unit is free NOW (and, if declared, the
known end of what occupies it now), never a later booking or block (no lookahead). Tests first."""
import sys
import types

import pytest

from planspiel import core
from planspiel.model import Model, compile_into


def compiled(model: Model):
    name = f"_test_d28_{model.name}"
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    compile_into(mod.__dict__, model)
    return mod


def theatre(observable="release", later_block=None, policy=False):
    """Two ORs: unit 0 occupied until 40, unit 1 free; p01 arrives at 10 and a dispatcher decides then."""
    M = Model("observe", "0.1", horizon_min=600, subjects=1, arrival="10")
    M.facility("centre", place="city", capabilities=["surgery"])
    M.pool("or_room", units=2, at="centre", provides=["surgery"], occupied_until="40 if unit == 0 else 0",
           blocks=[later_block] if later_block else [], **({"observable": observable} if observable else {}))
    M.pool("hidden", units=1, at="centre", provides=["surgery"])
    M.action("dispatch", role="dispatcher", fields={"go": {"type": "bool"}}, on=["start"])
    if policy:
        M.policy("when_free", role="dispatcher", fields={"go": "free('or_room') > 0"})
    return M


def seen(model: Model, seed: int = 1):
    m = compiled(model)
    state = m.initial_state(seed)
    return m, state, m.observations(state)["dispatcher:dispatcher/p01"]


def test_d28_the_observation_is_the_state_at_the_decision_minute():
    # at 10: unit 0 busy until 40 (the end of its current occupancy, declared observable), unit 1 free
    m, state, obs = seen(theatre())
    assert state["clock"] == 10
    assert obs["resources"] == {"or_room": {"free": 1, "units": [{"free": False, "until": 40},
                                                                   {"free": True, "until": None}]}}


def test_d28_status_only_shows_no_release_time_and_undeclared_pools_are_absent():
    m, state, obs = seen(theatre(observable="status"))
    assert obs["resources"] == {"or_room": {"free": 1, "units": [{"free": False, "until": None},
                                                                   {"free": True, "until": None}]}}
    m, state, obs = seen(theatre(observable=None))
    assert "resources" not in obs                                   # no observable pool: the observation as before


def test_d28_a_later_block_drawn_differently_does_not_change_the_observation():
    # an unannounced block on unit 1 starting at 30 or at 50 (or none): at 10 the observation is the same
    _, _, none = seen(theatre())
    for start in ("30", "50"):
        _, _, obs = seen(theatre(later_block={"start": start, "until": "90", "when": None, "announced": False}))
        assert obs == none
    # an announced block on unit 1 from 30 is a published commitment - but it does not occupy unit 1 NOW either
    _, _, obs = seen(theatre(later_block={"start": "30", "until": "90", "when": None}))
    assert obs["resources"] == none["resources"]


def test_d28_a_declared_policy_reads_the_current_state():
    m, state, obs = seen(theatre(policy=True))
    assert m.POLICIES["dispatcher"]["when_free"](obs) == {"go": True}


def test_d28_canonical_and_checked():
    M = theatre()
    assert Model.from_spec(M.spec()).digest() == M.digest()
    assert "observable" not in theatre(observable=None).spec()["pools"]["or_room"]
    bad = theatre(observable=None, policy=True)
    assert any("free('or_room')" in p or "or_room" in p for p in bad.problems())   # free() of an unobservable pool
