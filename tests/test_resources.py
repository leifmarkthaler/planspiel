"""Shared resources (resources.py) - fixed slots and variable missions."""

import pytest

from planspiel import core, resources


def world(clock=0, **pools):
    s = core.new_state(1, {"version": "t"}, 10_000)
    s["clock"] = clock
    s["resources"].update(pools)
    return s


def test_fixed_slots_earliest_available_then_lowest_unit():
    s = world(clock=100, scanner=resources.pool(2, free_from=60))
    out = resources.allocate(s, "scanner", ["p1", "p2", "p3"], "by id", 120)
    assert [(a["unit"], a["start"], a["until"]) for a in out] == [(0, 100, 220), (1, 100, 220), (0, 220, 340)]
    assert [a["rank"] for a in out] == [1, 2, 3] and {a["competing"] for a in out} == {3}
    assert s["resources"]["scanner"]["bookings"][0] == {"id": "scanner:1", "patient": "p1", "start": 100, "until": 220,
                                                    "unit": 0}   # an id and `until` on every booking (0.3.0)
    assert [a["booking"] for a in out] == ["scanner:1", "scanner:2", "scanner:3"]
    assert resources.problems(s["resources"]["scanner"]) == []


def test_longest_idle_differs_from_earliest_available():
    pool = resources.pool(2)
    pool["next_free"] = [50, 10]                   # both free at 100; unit 1 idle longer
    s = world(clock=100, scanner=pool)
    assert resources.allocate(s, "scanner", ["p1"], "r", 60, choose="longest_idle")[0]["unit"] == 1
    pool2 = resources.pool(2)
    pool2["next_free"] = [50, 10]
    t = world(clock=100, scanner=pool2)
    assert resources.allocate(t, "scanner", ["p1"], "r", 60, choose="earliest_available")[0]["unit"] == 0


def test_variable_missions_with_a_custom_choice_the_nearest_unit():
    """Ambulances: the nearest free one; a mission lasts by its distance."""
    stations = [{"at_km": 0}, {"at_km": 30}]
    s = world(clock=0, ambulance=resources.pool(2, attrs=stations, variable=True))
    calls = {"c1": 25, "c2": 5}                    # where each call is

    def nearest(unit, next_free, now, attrs):
        return (max(now, next_free[unit]), abs(attrs[unit]["at_km"] - calls[current[0]]), unit)

    def mission(pid, unit, start):
        return 2 * abs(stations[unit]["at_km"] - calls[pid]) + 30

    out = []
    for pid in ["c1", "c2"]:                       # one call at a time, as a dispatcher would
        current = [pid]
        out += resources.allocate(s, "ambulance", [pid], "call order", mission, choose=nearest)
    assert [(a["patient"], a["unit"]) for a in out] == [("c1", 1), ("c2", 0)]
    assert out[0]["until"] == 0 + 2 * 5 + 30
    b = s["resources"]["ambulance"]["bookings"]
    assert all("until" in x for x in b) and resources.problems(s["resources"]["ambulance"]) == []


def test_allocations_go_to_the_record_not_the_state():
    from planspiel.scenarios import illness_x as engine
    from planspiel.scenarios.illness_x_policies import POLICIES
    final, records = core.run(engine.initial_state(5, patients=2, spacing_min=0), POLICIES["scan_now"], engine)
    allocs = [a for r in records for a in r["allocations"]]
    assert allocs and all(a["resource"] == "scan_2" and a["until"] > a["start"] >= a["requested_at"] for a in allocs)
    assert "last_allocations" not in final["resources"]["scan_2"]


def test_the_invariants_find_double_bookings_and_too_many_at_once():
    p = resources.pool(1, variable=True)
    p["bookings"] = [{"patient": "a", "start": 0, "until": 60, "unit": 0},
                     {"patient": "b", "start": 30, "until": 90, "unit": 0}]
    found = " | ".join(resources.problems(p, what="ambulance"))
    assert "ambulance 0 booked twice at once" in found and "more ambulances busy" in found
    p["bookings"] = [{"patient": "a", "start": 0, "until": 60, "unit": 0},
                     {"patient": "b", "start": 60, "until": 90, "unit": 0}]   # back to back is fine
    assert resources.problems(p) == []
    p["bookings"].append({"patient": "c", "start": 0, "until": 5, "unit": 3})
    assert any("does not exist" in x for x in resources.problems(p))


@pytest.mark.parametrize("call,match", [
    (lambda: resources.pool(0), "at least one"),
    (lambda: resources.pool(2, attrs=[{}]), "attributes"),
    (lambda: resources.allocate(world(m=resources.pool(1)), "m", ["p"], "r", -5), "cannot last"),
    (lambda: resources.allocate(world(m=resources.pool(1)), "m", ["p"], "r", 5, choose="random"), "choose"),
    (lambda: resources.problems({"next_free": [0], "bookings": [{"start": 0, "unit": 0}]}), "slot length"),
])
def test_wrong_use_is_an_error(call, match):
    with pytest.raises(ValueError, match=match):
        call()
