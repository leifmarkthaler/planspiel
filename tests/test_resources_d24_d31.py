"""0.5.5 D24, D25, D31 (booking semantics): release on an event, sequences at one facility, staggered starts.
Tests first; expected values derived by hand in the comments."""
import sys
import types

import pytest

from planspiel import core
from planspiel.model import Model, ModelError, compile_into


def compiled(model: Model):
    name = f"_test_d24_{model.name}"
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    compile_into(mod.__dict__, model)
    return mod


def world(model: Model, seed: int = 1, **params):
    m = compiled(model)
    final, _ = core.run(m.initial_state(seed, **params), lambda o: {}, m)
    assert final["done"]
    return m, final


def bookings(final, sid, name):
    return [(b["resource"], b["unit"], b["start"], b["until"]) for b in final["patients"][sid]["paths"][name]["bookings"]]


# ---------------------------------------------------------------- D24: release on an event

def held(second_arrives, discharge_at="50"):
    """One bed. p01 takes it at 0 and holds it until its own event 'discharge' (at discharge_at); p02 arrives at
    second_arrives and needs the bed for 30 minutes."""
    M = Model("hold", "0.1", horizon_min=600, subjects=2, arrival=f"0 if index == 1 else {second_arrives}")
    M.event("discharge", at=discharge_at)
    M.facility("ward", place="ward", capabilities=["bed"])
    M.pool("bed", units=1, at="ward", provides=["bed"])
    M.requirement("admit", alternatives=[[{"pool": "bed", "hold": "discharge"}]], on=["start"], when="index == 1")
    M.requirement("short", alternatives=[[{"pool": "bed", "minutes": "30"}]], on=["start"], when="index == 2")
    M.outcome("admitted", "realized('admit', 'access')", kind="time")
    M.outcome("short_access", "realized('short', 'access')", kind="time")
    M.outcome("short_failed", "realized('short', 'failed')", kind="flag")
    return M


def test_d24_a_held_unit_is_freed_at_the_events_minute_and_the_next_request_served_right_after():
    # p01 holds the bed from 0; discharge at 50 releases it: [0, 50). p02 arrives at 60: served at 60
    m, final = world(held(60))
    assert bookings(final, "p01", "admit") == [("bed", 0, 0, 50)]
    assert m.outcome(final, "p02")["short_access"] == 60


def test_d24_a_request_at_the_release_minute_is_served_at_once():
    # p02 arrives at 50, the minute of the discharge: events of p01 before p02's start at the same minute? the
    # release is p01's event at 50, p02's start at 50 - p01's event was scheduled first (at its start): served at 50
    m, final = world(held(50))
    assert m.outcome(final, "p02")["short_access"] == 50


def test_d24_a_held_unit_stays_unavailable_until_released():
    # p02 arrives at 20 while the bed is held (its release is not known): not available - D26's default continue
    m, final = world(held(20))
    assert m.outcome(final, "p02")["short_failed"] is True and m.outcome(final, "p02")["short_access"] is None


def test_d24_a_hold_names_an_event_and_is_canonical():
    M = held(60)
    assert M.spec()["requirements"]["admit"]["alternatives"][0][0]["hold"] == "discharge"
    assert "hold" not in M.spec()["requirements"]["short"]["alternatives"][0][0]        # only when used (D21)
    assert Model.from_spec(M.spec()).digest() == M.digest()
    bad = held(60)
    bad.requirements["admit"]["alternatives"][0][0]["hold"] = "nothing"
    assert any("nothing" in p for p in bad.problems())
    with pytest.raises(ModelError, match="minutes"):
        Model("x", "0.1", horizon_min=10).requirement("r", alternatives=[[{"pool": "p"}]])
