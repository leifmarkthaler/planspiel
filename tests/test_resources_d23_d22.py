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


# ---------------------------------------------------------------- D22: dynamic competing demand

def busy(interarrival="30", latest=None, subject_at="15"):
    """Background demand on one OR: arrivals from minute 10 every `interarrival` (until 100), each holding the OR for
    20 minutes; one subject asks at `subject_at` for 10 minutes."""
    M = Model("demand", "0.1", horizon_min=600, subjects=1, arrival=subject_at)
    M.facility("centre", place="city", capabilities=["surgery"])
    M.pool("or_room", units=1, at="centre", provides=["surgery"])
    M.demand("background", needs=[{"capability": "surgery", "at": "centre", "minutes": "20"}],
             interarrival=interarrival, start="10", until="100", **({"latest": latest} if latest else {}))
    M.requirement("operate", alternatives=[[{"pool": "or_room", "minutes": "10"}]], on=["start"])
    M.outcome("access", "realized('operate', 'access')", kind="time")
    return M


def test_d22_a_fixed_arrival_schedule_books_like_other_subjects():
    # arrivals at 10, 40, 70 (100 is not before `until`): the OR [10, 30), [40, 60), [70, 90); the subject asks at 15:
    # the OR is free at 30 - and [30, 40) fits before the next arrival at 40
    m, final = world(busy())
    arrivals = final["demand"]["background"]
    assert [(a["at"], a["access"]) for a in arrivals] == [(10, 10), (40, 40), (70, 70)]
    assert m.outcome(final, "p01")["access"] == 30


def test_d22_background_demand_meets_the_subject_where_it_comes_later():
    # the subject asks at 5 for 10: [5, 15) - the first arrival at 10 waits until 15: [15, 35); the next at 40
    m, final = world(busy(subject_at="5"))
    assert m.outcome(final, "p01")["access"] == 5
    assert [(a["at"], a["access"]) for a in final["demand"]["background"]] == [(10, 15), (40, 40), (70, 70)]


def test_d22_an_arrival_beyond_its_latest_is_lost():
    # latest 0, the subject holds [5, 15): the arrival at 10 cannot start at once - lost; 40 and 70 are served
    m, final = world(busy(subject_at="5", latest="0"))
    assert [(a["at"], a["access"], a["lost"]) for a in final["demand"]["background"]] == \
        [(10, None, True), (40, 40, False), (70, 70, False)]


def test_d22_drawn_arrivals_are_reproducible():
    one = world(busy(interarrival="exponential(30)"), seed=4)[1]["demand"]["background"]
    two = world(busy(interarrival="exponential(30)"), seed=4)[1]["demand"]["background"]
    other = world(busy(interarrival="exponential(30)"), seed=5)[1]["demand"]["background"]
    assert one == two and [a["at"] for a in one] != [a["at"] for a in other]


def test_d22_canonical_and_checked():
    M = busy()
    assert Model.from_spec(M.spec()).digest() == M.digest()
    bad = busy()
    bad.demand_spec["background"]["needs"][0]["at"] = "nowhere"
    assert any("nowhere" in p for p in bad.problems())
    with pytest.raises(ModelError, match="interarrival"):
        Model("x", "0.1", horizon_min=10).demand("d", needs=[{"pool": "p", "minutes": "1"}], interarrival=None)
