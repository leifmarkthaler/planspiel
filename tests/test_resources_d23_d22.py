"""0.5.5 D23 (priority among competing requests) and D22 (dynamic competing demand). Tests first; values derived by
hand in the comments."""
import sys
import types

import pytest

from planspiel import core
from planspiel.model import Model, ModelError, compile_into


def world(model: Model, seed: int = 1, **params):
    name = f"_test_d23_{model.name}"
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    compile_into(mod.__dict__, model)
    final, _ = core.run(mod.initial_state(seed, **params), lambda o: {}, mod)
    assert final["done"]
    return mod, final


def units(final, sid):
    return [(b["unit"], b["start"]) for b in final["patients"][sid]["paths"]["operate"]["bookings"]]


# ---------------------------------------------------------------- D23: priority among competing requests

def competing(priority=None):
    """Two ORs: unit 0 free at once, unit 1 busy until 30. Both subjects ask at minute 0 for 60 minutes; p02 is more
    severe (severity = index)."""
    M = Model("priority", "0.1", horizon_min=600, subjects=2)
    M.baseline("severity", "index")
    M.facility("centre", place="city", capabilities=["surgery"])
    M.pool("or_room", units=2, at="centre", provides=["surgery"], occupied_until="30 if unit == 1 else 0")
    M.requirement("operate", alternatives=[[{"pool": "or_room", "minutes": "60"}]], on=["start"],
                  **({"priority": priority} if priority else {}))
    M.outcome("access", "realized('operate', 'access')", kind="time")
    return M


def test_d23_first_come_is_the_default():
    # p01 asks first (its start is handled first): unit 0 at 0; p02: unit 1 at 30
    m, final = world(competing())
    assert units(final, "p01") == [(0, 0)] and units(final, "p02") == [(1, 30)]


def test_d23_a_declared_priority_books_differently():
    # priority = severity: p02 (2) before p01 (1) - p02 gets unit 0 at 0, p01 unit 1 at 30
    m, final = world(competing("severity"))
    assert units(final, "p02") == [(0, 0)] and units(final, "p01") == [(1, 30)]
    b = final["patients"]["p02"]["paths"]["operate"]["bookings"][0]
    assert (b["priority"], b["rule"]) == (2, "requirement operate: priority severity (higher first; ties by request)")


def test_d23_ties_go_to_the_request_order():
    # equal priorities: as first come
    m, final = world(competing("1"))
    assert units(final, "p01") == [(0, 0)] and units(final, "p02") == [(1, 30)]


def test_d23_canonical():
    assert "priority" not in competing().spec()["requirements"]["operate"]
    M = competing("severity")
    assert Model.from_spec(M.spec()).digest() == M.digest()
    bad = competing("nonsense_name")
    assert any("nonsense_name" in p for p in bad.problems())
