"""0.5.5 D26: the declared consequence of an unavailable requirement - continue (default), wait (retry every N minutes
until the original deadline or a limit), abort. Tests first; values derived by hand in the comments."""
import sys
import types

import pytest

from planspiel import core
from planspiel.model import Model, ModelError, compile_into


def world(model: Model, seed: int = 1):
    name = f"_test_d26_{model.name}"
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    compile_into(mod.__dict__, model)
    final, _ = core.run(mod.initial_state(seed), lambda o: {}, mod)
    assert final["done"]
    return mod, final


def two_legs(**consequence):
    """Leg 1 (10 min) to a clinic whose room is busy until 100, needed with latest 0; leg 2 (20 min) onwards."""
    M = Model("legs26", "0.1", horizon_min=600, subjects=1)
    M.facility("clinic", place="a", capabilities=["room"])
    M.facility("hub", place="b")
    M.pool("room", units=1, at="clinic", provides=["room"], occupied_until="100")
    M.requirement("see", alternatives=[[{"pool": "room", "minutes": "30"}]], latest="0", **consequence)
    M.pathway("go", origin="home", on=["start"], legs=[{"to": "clinic", "minutes": "10", "requirement": "see"},
                                                       {"to": "hub", "minutes": "20"}])
    for what in ("failed", "ready", "arrival:2"):
        M.outcome(what.replace(":", "_"), f"realized('go', '{what}')", kind="time")
    return M


def test_d26_continue_is_the_default():
    # the room is not available at 10: the leg goes on - leg 2 departs at 10, arrives 30 = ready
    m, final = world(two_legs())
    assert m.outcome(final, "p01") == {"failed": True, "ready": 30, "arrival_2": 30}
    m, final = world(two_legs(unavailable="continue"))
    assert m.outcome(final, "p01") == {"failed": True, "ready": 30, "arrival_2": 30}


def test_d26_abort_stops_the_pathway():
    m, final = world(two_legs(unavailable="abort"))
    assert m.outcome(final, "p01") == {"failed": True, "ready": None, "arrival_2": None}
    assert final["patients"]["p01"]["paths"]["go"]["aborted"] is True


def held_bed(**consequence):
    """One bed, held by p01 from 0 until its discharge at 50; p02 arrives at 20 and needs it for 30 minutes."""
    M = Model("wait26", "0.1", horizon_min=600, subjects=2, arrival="0 if index == 1 else 20")
    M.event("discharge", at="50")
    M.facility("ward", place="ward", capabilities=["bed"])
    M.pool("bed", units=1, at="ward", provides=["bed"])
    M.requirement("admit", alternatives=[[{"pool": "bed", "hold": "discharge"}]], on=["start"], when="index == 1")
    M.requirement("short", alternatives=[[{"pool": "bed", "minutes": "30"}]], on=["start"], when="index == 2",
                  **consequence)
    M.outcome("access", "realized('short', 'access')", kind="time")
    M.outcome("failed", "realized('short', 'failed')", kind="flag")
    M.outcome("attempts", "realized('short', 'attempts')", kind="count")
    return M


def test_d26_wait_retries_until_the_unit_is_released():
    # p02 asks at 20, 30, 40 (held), 50 (released at 50 by p01's discharge, an event before the retry): access 50
    m, final = world(held_bed(unavailable="wait", retry_every="10"))
    assert m.outcome(final, "p02") == {"access": 50, "failed": False, "attempts": 4}


def test_d26_wait_stops_at_its_limit():
    # retries=2: attempts at 20, 30, 40 - still held: not available
    m, final = world(held_bed(unavailable="wait", retry_every="10", retries=2))
    assert m.outcome(final, "p02") == {"access": None, "failed": True, "attempts": 3}


def test_d26_wait_stops_at_the_original_deadline():
    # latest 25: the deadline is 20 + 25 = 45 - attempts at 20, 30, 40; 50 would be after it
    m, final = world(held_bed(unavailable="wait", retry_every="10", latest="25"))
    assert m.outcome(final, "p02") == {"access": None, "failed": True, "attempts": 3}


def test_d26_canonical_and_checked():
    assert "unavailable" not in two_legs().spec()["requirements"]["see"]                 # the default (D21)
    assert "unavailable" not in two_legs(unavailable="continue").spec()["requirements"]["see"]
    M = held_bed(unavailable="wait", retry_every="10", retries=2)
    assert Model.from_spec(M.spec()).digest() == M.digest()
    with pytest.raises(ModelError, match="retry_every"):
        held_bed(unavailable="wait")
    with pytest.raises(ModelError, match="unavailable"):
        two_legs(unavailable="skip")
