"""0.5.5 D17-D21 (criteria release register; brief claude-auditor-1 714ecd5): vehicles with a location, choice among
alternatives, capability across pools, diversion, compatibility. Tests first; every expected value derived by hand
in the comments. Travel times on regions/toy.json (ambulance: start 2 + ceil(km * 1.3 / 75 * 60)):
kleinfeld-altstadt 42.2891 km -> 46; altstadt-dorf 35.4529 km -> 39; kleinfeld-dorf 37.9641 km -> 42."""
import json
import sys
import types

import pytest

from planspiel import core, geo
from planspiel.model import Model, ModelError, compile_into

TOY = geo.region_ref(geo.load_region("toy"))["digest"]


def compiled(model: Model):
    name = f"_test_d17_{model.name}"
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    compile_into(mod.__dict__, model)
    return mod


def world(model: Model, seed: int = 1, **params):
    m = compiled(model)
    final, _ = core.run(m.initial_state(seed, **params), lambda o: {}, m)
    assert final["done"]
    return m, final


# ---------------------------------------------------------------- D17: vehicles with a location

def ambulances(units=1, returns=None, subjects=2):
    """One ambulance pool based at kleinfeld; p01 is picked up at kleinfeld, p02 at dorf, both at minute 0, both to
    the klinikum at altstadt, by road."""
    M = Model("located", "0.1", horizon_min=2000, subjects=subjects)
    M.region(name="toy", digest=TOY, clock0=600)
    M.facility("klinikum", place="altstadt")
    M.pool("ambulance", units=units, base="kleinfeld", **({"returns": returns} if returns else {}))
    M.pathway("from_kleinfeld", origin="kleinfeld", on=["start"], when="index == 1",
              legs=[{"to": "klinikum", "mode": "ambulance", "vehicle": "ambulance"}])
    M.pathway("from_dorf", origin="dorf", on=["start"], when="index == 2",
              legs=[{"to": "klinikum", "mode": "ambulance", "vehicle": "ambulance"}])
    for p in ("from_kleinfeld", "from_dorf"):
        M.outcome(f"{p}_departure", f"realized('{p}', 'departure')", kind="time")
        M.outcome(f"{p}_arrival", f"realized('{p}', 'arrival:1')", kind="time")
    return M


def test_d17_the_second_pick_up_waits_for_the_approach_from_where_the_first_trip_ended():
    # p01: the ambulance is at its base, kleinfeld = the pick-up: no approach; departs 0, arrives 46 at altstadt -
    # the unit is now there. p02 (dorf): the unit is free at 46 at altstadt; approach altstadt -> dorf 39: pick-up 85;
    # trip dorf -> altstadt 39: arrives 124
    m, final = world(ambulances())
    assert m.outcome(final, "p01") == {"from_kleinfeld_departure": 0, "from_kleinfeld_arrival": 46,
                                       "from_dorf_departure": None, "from_dorf_arrival": None}
    assert m.outcome(final, "p02")["from_dorf_departure"] == 85
    assert m.outcome(final, "p02")["from_dorf_arrival"] == 124
    leg = final["patients"]["p02"]["paths"]["from_dorf"]["legs"][0]
    assert (leg["approach"], leg["vehicle_unit"]) == (39, 0)
    assert final["resources"]["ambulance"]["units"][0]["location"] == "altstadt"        # where the last trip ended


def test_d17_return_to_base_books_the_return_trip():
    # returns="base": p01 arrives 46, returns altstadt -> kleinfeld 46: free at 92 at kleinfeld. p02: approach
    # kleinfeld -> dorf 42: pick-up 134; trip 39: arrives 173; return 46: the booking ends at 219, the unit at base
    m, final = world(ambulances(returns="base"))
    assert m.outcome(final, "p01")["from_kleinfeld_arrival"] == 46
    assert (m.outcome(final, "p02")["from_dorf_departure"], m.outcome(final, "p02")["from_dorf_arrival"]) == (134, 173)
    b = final["patients"]["p02"]["paths"]["from_dorf"]["bookings"][0]
    assert (b["start"], b["until"]) == (92, 219)
    assert final["resources"]["ambulance"]["units"][0]["location"] == "kleinfeld"


def test_d17_the_unit_that_reaches_the_pick_up_first_is_taken_and_an_unused_one_stays_at_its_base():
    # two units at kleinfeld, only p01 travels: unit 0 (ties: the lowest number) goes, unit 1 stays at kleinfeld
    m, final = world(ambulances(units=2, subjects=1))
    units = final["resources"]["ambulance"]["units"]
    assert [u["location"] for u in units] == ["altstadt", "kleinfeld"]
    # both subjects, two units: p02's unit 1 approaches kleinfeld -> dorf 42: pick-up 42, arrives 42 + 39 = 81
    m, final = world(ambulances(units=2))
    assert (m.outcome(final, "p02")["from_dorf_departure"], m.outcome(final, "p02")["from_dorf_arrival"]) == (42, 81)


def test_d17_the_location_is_recorded():
    m = compiled(ambulances())
    final, records = core.run(m.initial_state(1), lambda o: {}, m)
    moves = [o for o in final["patients"]["p01"]["paths"]["from_kleinfeld"]["legs"][0]["vehicle_moves"]]
    assert moves == [{"unit": 0, "from": "kleinfeld", "to": "altstadt"}]


def test_d17_a_located_vehicle_needs_routed_legs_and_a_known_base():
    M = Model("bad", "0.1", horizon_min=100, subjects=1)
    M.region(name="toy", digest=TOY)
    M.facility("klinikum", place="altstadt")
    M.pool("ambulance", units=1, base="nowhere")
    M.pathway("p", origin="kleinfeld", legs=[{"to": "klinikum", "minutes": "30", "vehicle": "ambulance"}])
    found = " | ".join(M.problems())
    assert "nowhere" in found and "routed" in found
    with pytest.raises(ModelError):
        Model("bad2", "0.1", horizon_min=100).pool("x", units=1, returns="home")


def test_d17_an_approach_that_cannot_be_travelled_fails_the_leg():
    # the ambulance is based on the island (inselort); p01 is picked up at kleinfeld on the mainland at 00:00
    # (clock0 0): the ferries run 06:30-18:30 and the road approach waits for one - but in a storm (wind 25 m/s, above
    # the ferries' 20) none sails within three days: no approach, the leg fails
    M = Model("stranded", "0.1", horizon_min=3000, subjects=1)
    M.region(name="toy", digest=TOY)
    M.weather(every=60, wind_ms="25", visibility_km="30")
    M.facility("klinikum", place="altstadt")
    M.pool("ambulance", units=1, base="inselort")
    M.pathway("go", origin="kleinfeld", on=["start"], legs=[{"to": "klinikum", "mode": "ambulance",
                                                             "vehicle": "ambulance"}])
    M.outcome("failed", "realized('go', 'failed')", kind="flag")
    M.outcome("arrival", "realized('go', 'arrival:1')", kind="time")
    m, final = world(M)
    assert m.outcome(final, "p01") == {"failed": True, "arrival": None}
    assert "crossing" in final["patients"]["p01"]["paths"]["go"]["legs"][0]["reason"]
    assert final["resources"]["ambulance"]["units"][0]["location"] == "inselort"      # it did not move
    assert final["patients"]["p01"]["paths"]["go"]["bookings"] == []                    # and is not held
    # released at once: held for no time (the kernel keeps the zero-length booking until its next prune)
    assert all(b["until"] == b["start"] for b in final["resources"]["ambulance"]["bookings"])


# ---------------------------------------------------------------- D18: choice among alternatives

def beds(choice=None, a_until="50", b_until="10"):
    """Ward A busy until a_until, ward B until b_until; the requirement prefers A (declared first)."""
    M = Model("choice", "0.1", horizon_min=600, subjects=1)
    M.facility("centre", place="centre", capabilities=["ward_a", "ward_b"])
    M.pool("ward_a", units=1, at="centre", provides=["ward_a"], occupied_until=a_until)
    M.pool("ward_b", units=1, at="centre", provides=["ward_b"], occupied_until=b_until)
    M.requirement("bed", alternatives=[[{"pool": "ward_a", "minutes": "60"}], [{"pool": "ward_b", "minutes": "60"}]],
                  on=["start"], **({"choose": choice} if choice else {}))
    M.outcome("access", "realized('bed', 'access')", kind="time")
    M.outcome("combination", "realized('bed', 'combination')", kind="count")
    return M


def test_d18_first_and_earliest_book_different_combinations():
    # first (the default): A is available (at 50, no latest) - booked, though B would be free at 10
    m, final = world(beds())
    assert m.outcome(final, "p01") == {"access": 50, "combination": 1}
    m, final = world(beds("first"))
    assert m.outcome(final, "p01") == {"access": 50, "combination": 1}
    # earliest: the combination with the earliest common start - B at 10
    m, final = world(beds("earliest"))
    assert m.outcome(final, "p01") == {"access": 10, "combination": 2}


def test_d18_earliest_ties_go_to_the_declared_order():
    # both free at 20: combination 1
    m, final = world(beds("earliest", a_until="20", b_until="20"))
    assert m.outcome(final, "p01") == {"access": 20, "combination": 1}


def test_d18_earliest_skips_a_combination_that_cannot_be_booked_and_books_nothing_twice():
    # latest 30: A (50) cannot; B (10) can - booked once, A untouched
    M = beds("earliest")
    M.requirements["bed"]["latest"] = "30"
    m, final = world(Model.from_spec(M.spec()))
    assert m.outcome(final, "p01") == {"access": 10, "combination": 2}
    assert [b["resource"] for b in final["patients"]["p01"]["paths"]["bed"]["bookings"]] == ["ward_b"]
    assert all(not b["id"].startswith("ward_a:") or b.get("until", 0) <= 50
               for b in final["resources"]["ward_a"]["bookings"])


def test_d18_the_choice_is_canonical_and_checked():
    assert "choose" not in beds().spec()["requirements"]["bed"]                     # default: not in the spec
    assert beds("earliest").spec()["requirements"]["bed"]["choose"] == "earliest"
    assert Model.from_spec(beds("earliest").spec()).digest() == beds("earliest").digest()
    with pytest.raises(ModelError, match="choose"):
        beds("soonest")


# ---------------------------------------------------------------- D19: capability across pools

def two_providers(need):
    """Two pools at the centre provide 'imaging': alpha (first by name) busy until 40, beta until 15."""
    M = Model("providers", "0.1", horizon_min=600, subjects=1)
    M.baseline("size", "3")
    M.facility("centre", place="centre", capabilities=["imaging"])
    M.pool("alpha", units=[{"max_size": 5}], at="centre", provides=["imaging"], occupied_until="40")
    M.pool("beta", units=[{"max_size": 2}, {"max_size": 9}], at="centre", provides=["imaging"],
           occupied_until="15 + 10 * unit")
    M.requirement("scan", alternatives=[[need]], on=["start"])
    M.outcome("access", "realized('scan', 'access')", kind="time")
    return M


def booked(final):
    return [(b["resource"], b["unit"], b["start"]) for b in final["patients"]["p01"]["paths"]["scan"]["bookings"]]


def test_d19_a_capability_need_takes_the_earliest_eligible_unit_across_every_pool():
    # alpha's unit at 40, beta's units at 15 and 25: beta unit 0 at 15
    m, final = world(two_providers({"capability": "imaging", "at": "centre", "minutes": "30"}))
    assert m.outcome(final, "p01")["access"] == 15 and booked(final) == [("beta", 0, 15)]


def test_d19_eligibility_is_per_unit_across_the_pools():
    # size 3: beta unit 0 (max 2) is excluded; beta unit 1 (max 9) at 25 beats alpha (max 5) at 40
    m, final = world(two_providers({"capability": "imaging", "at": "centre", "minutes": "30",
                                    "where": "size <= max_size"}))
    assert booked(final) == [("beta", 1, 25)]


def test_d19_a_named_pool_is_the_only_one_considered():
    m, final = world(two_providers({"pool": "alpha", "minutes": "30"}))
    assert booked(final) == [("alpha", 0, 40)]


def test_d19_in_a_combination_every_capability_need_considers_every_provider():
    # imaging (alpha at 40 / beta at 15) together with a nurse free at 20: beta + nurse at 20 (alpha + nurse: 40)
    M = two_providers({"capability": "imaging", "at": "centre", "minutes": "30"})
    M.facilities["centre"]["capabilities"].append("nursing")
    M.pool("nurse", units=1, at="centre", provides=["nursing"], occupied_until="20")
    M.requirements["scan"]["alternatives"][0].append({"pool": "nurse", "capability": None, "at": None,
                                                      "minutes": "30", "where": None})
    m, final = world(Model.from_spec(M.spec()))
    assert sorted(booked(final)) == [("beta", 0, 20), ("nurse", 0, 20)]


# ---------------------------------------------------------------- D17/D19 corrections (owner decision 0414dae):
# a unit must be chosen by the start its COMPLETE booking can get, not by when it is next free

def blocked_pool(unit_blocked, need=None):
    """Two identical units; the one named is blocked [20, 50) (announced). The subject arrives at 10 and needs a
    unit for 30 minutes, at the latest at once (latest 0)."""
    M = Model("fit", "0.1", horizon_min=600, subjects=1, arrival="10")
    M.facility("centre", place="centre", capabilities=["imaging"])
    M.pool("alpha", units=2, at="centre", provides=["imaging"],
           blocks=[{"start": "20", "until": "50", "when": f"unit == {unit_blocked}"}])
    M.requirement("scan", alternatives=[[need or {"capability": "imaging", "at": "centre", "minutes": "30"}]],
                  latest="0", on=["start"])
    M.outcome("access", "realized('scan', 'access')", kind="time")
    return M


@pytest.mark.parametrize("unit_blocked, free_unit", [(0, 1), (1, 0)])
def test_d19_correction_the_unit_whose_whole_booking_fits_is_chosen(unit_blocked, free_unit):
    # at 10, a 30-minute booking on the blocked unit would overlap [20, 50) and start at 50 (refused: latest 10);
    # the other unit is free: the booking starts at 10 there, whichever unit the block is on
    m, final = world(blocked_pool(unit_blocked))
    assert m.outcome(final, "p01")["access"] == 10
    assert [(b["resource"], b["unit"]) for b in final["patients"]["p01"]["paths"]["scan"]["bookings"]] == \
        [("alpha", free_unit)]
    m, final = world(blocked_pool(unit_blocked, {"pool": "alpha", "minutes": "30"}))      # a named pool as well
    assert m.outcome(final, "p01")["access"] == 10


@pytest.mark.parametrize("unit_blocked", [0, 1])
def test_d17_correction_the_vehicle_whose_whole_trip_fits_is_chosen(unit_blocked):
    # two ambulances at kleinfeld; one is blocked [5, 60). p01 (kleinfeld, minute 0) needs approach 0 + trip 46:
    # on the blocked unit that would overlap the block and start at 60; the other departs at 0 - either way
    M = ambulances(units=2, subjects=1)
    M.pools["ambulance"]["blocks"] = [{"start": "5", "until": "60", "when": f"unit == {unit_blocked}"}]
    m, final = world(Model.from_spec(M.spec()))
    assert m.outcome(final, "p01")["from_kleinfeld_departure"] == 0
    assert final["patients"]["p01"]["paths"]["from_kleinfeld"]["legs"][0]["vehicle_unit"] == 1 - unit_blocked


@pytest.mark.parametrize("unit_blocked", [0, 1])
def test_a_vehicle_without_a_location_is_chosen_by_its_whole_trip_too(unit_blocked):
    # the same with an ordinary vehicle pool (no base) and a 30-minute leg: departs at 0 on the free unit
    M = Model("plainfit", "0.1", horizon_min=600, subjects=1)
    M.facility("centre", place="city")
    M.pool("truck", units=2, blocks=[{"start": "5", "until": "60", "when": f"unit == {unit_blocked}"}])
    M.pathway("go", origin="town", on=["start"], legs=[{"to": "centre", "minutes": "30", "vehicle": "truck"}])
    M.outcome("departure", "realized('go', 'departure')", kind="time")
    m, final = world(M)
    assert m.outcome(final, "p01")["departure"] == 0
    assert [b["unit"] for b in final["patients"]["p01"]["paths"]["go"]["bookings"]] == [1 - unit_blocked]
