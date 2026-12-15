"""0.5.5: declarative resources, capabilities, joint requirements and regions (criteria D1-D10; release register
fa9ec12). Written before the implementation; every expected value is derived by hand in the test's comment.
docs: docs/api.md "Resources, capabilities and regions"."""
import json
import os
import sys
import types

import pytest

from planspiel import core, geo, resources
from planspiel.model import Model, ModelError, compile_into, follow, request
from planspiel.model.expr import inverse

HERE = os.path.dirname(os.path.abspath(__file__))


def compiled(model: Model):
    name = f"_test_res_{model.name}"
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    compile_into(mod.__dict__, model)
    return mod


def world(model: Model, seed: int = 1, **params):
    """An agentless world run to its end (horizon), and its compiled module."""
    m = compiled(model)
    state = m.initial_state(seed, **params)
    final, _ = core.run(state, lambda o: {}, m)
    assert final["done"]
    return m, final


def realized(m, final, sid="p01"):
    return m.outcome(final, sid)


# ---------------------------------------------------------------- D8: three analytical references

def theatre(or_until=None, anaesthetist_until=None, latest=None, minutes="60"):
    """One facility with an operating room and an anaesthetist; the subject asks for both together at its start."""
    M = Model("theatre", "0.1", horizon_min=600, subjects=1)
    M.facility("centre", place="centre", capabilities=["surgery", "anaesthesia"])
    M.pool("or_room", units=1, at="centre", provides=["surgery"], occupied_until=or_until)
    M.pool("anaesthetist", units=1, at="centre", provides=["anaesthesia"], occupied_until=anaesthetist_until)
    M.requirement("operate", alternatives=[[{"pool": "or_room", "minutes": minutes},
                                            {"pool": "anaesthetist", "minutes": minutes}]],
                  latest=latest, on=["start"])
    M.outcome("access", "realized('operate', 'access')", kind="time", unit="min")
    M.outcome("failed", "realized('operate', 'failed')", kind="flag")
    return M


def test_d8_a_free_resource_is_ready_at_once():
    # both units free from minute 0, the request at minute 0: access 0
    m, final = world(theatre())
    assert realized(m, final) == {"access": 0, "failed": False}


def test_d8_an_occupied_or_with_a_known_release():
    # the OR is busy until 40, the anaesthetist free: together, so the common start is 40
    m, final = world(theatre(or_until="40"))
    assert realized(m, final) == {"access": 40, "failed": False}


def test_d8_a_joint_requirement_where_the_anaesthetist_binds():
    # OR busy until 10, anaesthetist until 55: the later of the two binds - 55
    m, final = world(theatre(or_until="10", anaesthetist_until="55"))
    assert realized(m, final) == {"access": 55, "failed": False}
    a = {x["resource"]: x for x in final["patients"]["p01"]["paths"]["operate"]["bookings"]}
    assert a["or_room"]["start"] == a["anaesthetist"]["start"] == 55
    assert a["or_room"]["until"] == a["anaesthetist"]["until"] == 115            # held 60 minutes


# ---------------------------------------------------------------- D4: joint cases

def test_d4_a_block_in_the_way_moves_the_common_start():
    # the OR is blocked [20, 50): a 60-minute booking from 0 would overlap it, so the OR starts at 50,
    # and together the anaesthetist starts at 50 too
    M = theatre()
    M.pools["or_room"]["blocks"] = [{"start": "20", "until": "50", "when": None}]
    m, final = world(Model.from_spec(M.spec()))
    assert realized(m, final) == {"access": 50, "failed": False}


def test_d4_a_latest_refusal_books_nothing():
    # the anaesthetist is busy until 55; the latest acceptable start is 30 minutes after the request: refused,
    # nothing booked in either pool
    m, final = world(theatre(anaesthetist_until="55", latest="30"))
    assert realized(m, final) == {"access": None, "failed": True}
    assert final["patients"]["p01"]["paths"]["operate"]["bookings"] == []
    assert all(not p["bookings"] for p in final["resources"].values())


def test_d4_an_age_attribute_excludes_a_unit():
    # unit 0 (min_age 6) is free at once; unit 1 (min_age 0) only from 25. The subject is 4: unit 0 is excluded,
    # unit 1 is booked at 25. Without the condition unit 0 would be booked at 0.
    def model(where):
        M = Model("ages", "0.1", horizon_min=600, subjects=1)
        M.baseline("age", "4")
        M.facility("centre", place="centre", capabilities=["anaesthesia"])
        M.pool("anaesthetist", units=[{"min_age": 6}, {"min_age": 0}], at="centre", provides=["anaesthesia"],
               blocks=[{"start": "0", "until": "25", "when": "unit == 1"}])
        need = {"capability": "anaesthesia", "at": "centre", "minutes": "30"}
        if where:
            need["where"] = where
        M.requirement("anaesthesia", alternatives=[[need]], on=["start"])
        M.outcome("access", "realized('anaesthesia', 'access')", kind="time")
        return M
    m, final = world(model("age >= min_age"))
    b = final["patients"]["p01"]["paths"]["anaesthesia"]["bookings"]
    assert realized(m, final)["access"] == 25 and [x["unit"] for x in b] == [1]
    m, final = world(model(None))
    b = final["patients"]["p01"]["paths"]["anaesthesia"]["bookings"]
    assert realized(m, final)["access"] == 0 and [x["unit"] for x in b] == [0]


def test_d4_alternatives_are_tried_in_order_and_the_booked_one_is_named():
    # alternative 1 needs a bed on ward A (none free within latest 0); alternative 2 a bed on ward B (free): combination 2
    M = Model("alts", "0.1", horizon_min=600, subjects=1)
    M.facility("centre", place="centre", capabilities=["ward_a", "ward_b"])
    M.pool("ward_a", units=1, at="centre", provides=["ward_a"], occupied_until="100")
    M.pool("ward_b", units=1, at="centre", provides=["ward_b"])
    M.requirement("bed", alternatives=[[{"pool": "ward_a", "minutes": "60"}], [{"pool": "ward_b", "minutes": "60"}]],
                  latest="0", on=["start"])
    M.outcome("access", "realized('bed', 'access')", kind="time")
    M.outcome("combination", "realized('bed', 'combination')", kind="count")
    m, final = world(M)
    assert realized(m, final) == {"access": 0, "combination": 2}


# ---------------------------------------------------------------- D5: a two-leg pathway with a stop

def two_legs(ambulance_until=None):
    """local: resuscitation (free); a 30-minute stop; then the centre: surgery (OR busy until 200).
    leg 1: 20 minutes by a shared ambulance; leg 2: 90 minutes."""
    M = Model("legs", "0.1", horizon_min=1000, subjects=1)
    M.facility("local", place="town", capabilities=["resuscitation"])
    M.facility("centre", place="city", capabilities=["resuscitation", "surgery"])
    M.pool("ambulance", units=1, occupied_until=ambulance_until)
    M.pool("local_team", units=1, at="local", provides=["resuscitation"])
    M.pool("centre_team", units=1, at="centre", provides=["resuscitation"])
    M.pool("or_room", units=1, at="centre", provides=["surgery"], occupied_until="200")
    M.requirement("resus_local", alternatives=[[{"capability": "resuscitation", "at": "local", "minutes": "30"}]])
    M.requirement("operate", alternatives=[[{"capability": "surgery", "at": "centre", "minutes": "60"}]])
    M.pathway("via_local", origin="home", on=["start"], legs=[
        {"to": "local", "minutes": "20", "vehicle": "ambulance", "stop": "30", "requirement": "resus_local"},
        {"to": "centre", "minutes": "90", "requirement": "operate"}])
    for what in ("departure", "arrival:1", "access:1", "arrival:2", "access:2", "ready",
                 "access@resuscitation", "access@surgery"):
        M.outcome(what.replace(":", "_").replace("@", "_at_"), f"realized('via_local', '{what}')", kind="time")
    return M


def test_d5_a_two_leg_pathway_with_a_stop():
    # departure 0; arrival at local 20 (access to resuscitation 20); the stop ends at 50; arrival at the centre
    # 50 + 90 = 140; the OR is busy until 200: surgery access 200 = ready
    m, final = world(two_legs())
    assert realized(m, final) == {"departure": 0, "arrival_1": 20, "access_1": 20, "arrival_2": 140,
                                  "access_2": 200, "ready": 200, "access_at_resuscitation": 20,
                                  "access_at_surgery": 200}


def test_d5_a_busy_vehicle_delays_the_departure():
    # the ambulance is busy until 15: departure 15, everything 15 later, except surgery (bound by the OR at 200)
    m, final = world(two_legs(ambulance_until="15"))
    r = realized(m, final)
    assert (r["departure"], r["arrival_1"], r["access_1"], r["arrival_2"], r["access_2"]) == (15, 35, 35, 155, 200)


def test_d5_the_pathway_records_its_events_with_explicit_times():
    m = compiled(two_legs())
    final, records = core.run(m.initial_state(1), lambda o: {}, m)
    p = final["patients"]["p01"]["paths"]["via_local"]
    assert [(l["depart"], l["arrive"], l["access"], l["leaves"]) for l in p["legs"]] == \
        [(0, 20, 20, 50), (50, 140, 200, None)]


# ---------------------------------------------------------------- D1: a region by name and digest

def test_d1_routes_on_the_toy_region_equal_the_hand_derived_times():
    # kleinfeld -> altstadt, great circle 42.2891 km: ambulance start 2 + ceil(42.2891 * 1.3 / 75 * 60) = 2 + 44 = 46;
    # helicopter start 5 + ceil(42.2891 / 220 * 60) = 5 + 12 = 17 - in daylight: the world starts at 10:00 (clock0 600;
    # the toy region's daylight is [450, 1020), no night flying)
    toy = geo.load_region("toy")
    M = Model("routes", "0.1", horizon_min=2000, subjects=1)
    M.region(name="toy", digest=geo.region_ref(toy)["digest"], clock0=600)
    M.facility("klinikum", place="altstadt", capabilities=["surgery"])
    M.pool("or_room", units=1, at="klinikum", provides=["surgery"])
    M.requirement("operate", alternatives=[[{"pool": "or_room", "minutes": "60"}]])
    for mode in ("ambulance", "air"):
        M.pathway(f"by_{mode}", origin="kleinfeld", on=["start"], legs=[{"to": "klinikum", "mode": mode}])
        M.outcome(f"{mode}_arrival", f"realized('by_{mode}', 'arrival:1')", kind="time")
    m, final = world(M)
    assert realized(m, final) == {"ambulance_arrival": 46, "air_arrival": 17}


def test_d1_a_ferry_route_waits_for_the_timetable():
    # inselort -> altstadt by ambulance at world minute 0, clock0 420 (07:00): at the port 2 + 8 = 10; the next
    # departure to the mainland is 570 (09:30) = world minute 150; across 50 -> 200; westhafen -> altstadt
    # ceil(75.2698 * 1.3 / 75 * 60) = 79: 279
    toy = geo.load_region("toy")
    M = Model("ferry", "0.1", horizon_min=2000, subjects=1)
    M.region(name="toy", digest=geo.region_ref(toy)["digest"], clock0=420)
    M.facility("klinikum", place="altstadt")
    M.pathway("by_road", origin="inselort", on=["start"], legs=[{"to": "klinikum", "mode": "ambulance"}])
    M.outcome("arrival", "realized('by_road', 'arrival:1')", kind="time")
    m, final = world(M)
    assert realized(m, final) == {"arrival": 279}
    assert geo.route(toy, "ambulance", "inselort", "altstadt", 0, 420)["arrive"] == 279     # geo's semantics


def test_d1_a_region_with_another_digest_is_refused():
    M = Model("wrong", "0.1", horizon_min=100, subjects=1)
    with pytest.raises(ModelError, match="digest"):
        M.region(name="toy", digest="sha256:" + "0" * 64)


def test_d1_an_inline_region_and_bad_weather_ground_the_helicopter():
    # the same toy region inline; wind 30 m/s (above the limit 22): no flight - the pathway fails, the road one does not
    toy = geo.load_region("toy")
    M = Model("weather", "0.1", horizon_min=2000, subjects=1)
    M.region(inline=toy, clock0=600)                              # daylight: only the wind grounds it
    M.weather(every=60, wind_ms="30", visibility_km="30")
    M.facility("klinikum", place="altstadt")
    M.pathway("by_air", origin="kleinfeld", on=["start"], legs=[{"to": "klinikum", "mode": "air"}])
    M.pathway("by_road", origin="kleinfeld", on=["start"], legs=[{"to": "klinikum", "mode": "ambulance"}])
    M.outcome("air_failed", "realized('by_air', 'failed')", kind="flag")
    M.outcome("road_arrival", "realized('by_road', 'arrival:1')", kind="time")
    m, final = world(M)
    assert realized(m, final) == {"air_failed": True, "road_arrival": 46}
    assert final["patients"]["p01"]["paths"]["by_air"]["legs"][0]["reason"] == "not flyable"
    calm = Model.from_spec({**M.spec(), "weather": {"every": 60, "wind_ms": "10", "visibility_km": "30"}})
    m, final = world(calm)
    assert realized(m, final) == {"air_failed": False, "road_arrival": 46}           # wind 10: it flies


# ---------------------------------------------------------------- D2, D3: capabilities, attributes, keyed availability

def drawn(seed=7, route=1):
    M = Model("drawn", "0.1", horizon_min=2000, subjects=3, params={"route": 1})
    M.facility("centre", place="city", capabilities=["surgery"])
    M.pool("or_room", units=2, at="centre", provides=["surgery"], occupied_until="uniform(0, 120)",
           blocks=[{"start": "uniform(200, 300)", "until": "uniform(300, 400)", "when": "bernoulli(0.5)"}])
    M.pool("ambulance", units=1, occupied_until="uniform(0, 30)")
    M.weather(every=60, wind_ms="uniform(0, 30)", visibility_km="uniform(1, 30)")
    M.requirement("operate", alternatives=[[{"pool": "or_room", "minutes": "60"}]])
    M.pathway("a", origin="town", on=["start"], when="route == 1",
              legs=[{"to": "centre", "minutes": "40", "vehicle": "ambulance", "requirement": "operate"}])
    M.pathway("b", origin="town", on=["start"], when="route == 2",
              legs=[{"to": "centre", "minutes": "70", "requirement": "operate"}])
    M.outcome("ready_a", "realized('a', 'ready')", kind="time")
    M.outcome("ready_b", "realized('b', 'ready')", kind="time")
    return world(M, seed, route=route)


def test_d3_the_same_seed_gives_the_same_world():
    (m1, f1), (m2, f2) = drawn(7), drawn(7)
    assert f1["resources"] == f2["resources"] and core.digest(f1) == core.digest(f2)
    (m3, f3) = drawn(8)
    assert m3.outcome(f3, "p01") != m1.outcome(f1, "p01") or f3["resources"] != f1["resources"]


def test_d3_occupancy_is_the_declared_draw_on_keyed_randomness():
    # occupied_until of OR unit 1 = uniform(0, 120) with the keyed uniform [pool, unit, field, 0] of stream model:pool
    m = compiled(_drawn_model())
    state = m.initial_state(7)
    u = core.keyed(state, "model:pool", ["or_room", 1, "occupied_until", 0], at=0)
    blocks = [b for b in state["resources"]["or_room"].get("blocks", []) if b["unit"] == 1 and b["start"] == 0]
    assert blocks and blocks[0]["until"] == int(round(inverse("uniform", u, None, [0, 120])))


def _drawn_model():
    M = Model("drawn", "0.1", horizon_min=2000, subjects=3, params={"route": 1})
    M.facility("centre", place="city", capabilities=["surgery"])
    M.pool("or_room", units=2, at="centre", provides=["surgery"], occupied_until="uniform(0, 120)")
    M.requirement("operate", alternatives=[[{"pool": "or_room", "minutes": "60"}]], on=["start"])
    return M


def test_d2_a_capability_is_distinct_from_the_units_that_provide_it():
    # the centre can do surgery (structural), but no pool there provides it: a need for it is refused statically
    M = Model("nounits", "0.1", horizon_min=100, subjects=1)
    M.facility("centre", place="city", capabilities=["surgery"])
    M.requirement("operate", alternatives=[[{"capability": "surgery", "at": "centre", "minutes": "60"}]])
    assert any("surgery" in p and "no pool" in p for p in M.problems())


# ---------------------------------------------------------------- D6: common random numbers across pathways

def test_d6_two_pathways_on_one_seeded_world_meet_the_same_draws():
    (ma, fa), (mb, fb) = drawn(7, route=1), drawn(7, route=2)
    m = compiled(_crn_model())
    sa, sb = m.initial_state(7, route=1), m.initial_state(7, route=2)
    # exogenous: the drawn occupancy and blocks of every pool, and the weather of every slot, before any consequence
    assert sa["resources"] == sb["resources"]
    assert [m.weather_at(sa, t) for t in range(0, 1440, 60)] == [m.weather_at(sb, t) for t in range(0, 1440, 60)]
    assert len({m.weather_at(sa, t)["wind_ms"] for t in range(0, 1440, 60)}) > 1          # it is drawn, not constant
    # their own consequences differ: pathway a books the ambulance, pathway b does not
    ra, rb = ma.outcome(fa, "p01"), mb.outcome(fb, "p01")
    assert ra["ready_a"] is not None and ra["ready_b"] is None
    assert rb["ready_b"] is not None and rb["ready_a"] is None
    assert any(a["resource"] == "ambulance" for a in fa["patients"]["p01"]["paths"]["a"]["bookings"])


def _crn_model():
    M = Model("crn", "0.1", horizon_min=2000, subjects=3, params={"route": 1})
    M.facility("centre", place="city", capabilities=["surgery"])
    M.pool("or_room", units=2, at="centre", provides=["surgery"], occupied_until="uniform(0, 120)",
           blocks=[{"start": "uniform(200, 300)", "until": "uniform(300, 400)", "when": "bernoulli(0.5)"}])
    M.pool("ambulance", units=1, occupied_until="uniform(0, 30)")
    M.weather(every=60, wind_ms="uniform(0, 30)", visibility_km="uniform(1, 30)")
    return M


# ---------------------------------------------------------------- D7: equivalence with the Python API

def _occupied(state, pool, unit, lo, hi):
    u = core.keyed(state, "model:pool", [pool, unit, "occupied_until", 0], at=0)
    return int(round(lo + (hi - lo) * u))


@pytest.mark.parametrize("seed", [1, 2, 3, 5, 8, 13])
def test_d7_a_joint_requirement_equals_the_hand_written_scenario(seed):
    """Declarative: OR (2 units) and anaesthetist (1 unit), occupancy drawn; 3 subjects arrive 30 minutes apart and
    each asks for both together for 60 minutes. Hand-written: the same pools with resources.pool / block and
    resources.allocate_joint(together=True) at each arrival."""
    M = Model("joint", "0.1", horizon_min=2000, subjects=3, arrival="(index - 1) * 30")
    M.facility("centre", place="city", capabilities=["surgery", "anaesthesia"])
    M.pool("or_room", units=2, at="centre", provides=["surgery"], occupied_until="uniform(0, 90)")
    M.pool("anaesthetist", units=1, at="centre", provides=["anaesthesia"], occupied_until="uniform(0, 90)")
    M.requirement("operate", alternatives=[[{"pool": "or_room", "minutes": "60"},
                                            {"pool": "anaesthetist", "minutes": "60"}]], on=["start"])
    m, final = world(M, seed)
    declarative = [(b["resource"], b["unit"], b["start"], b["until"])
                   for sid in ("p01", "p02", "p03") for b in final["patients"][sid]["paths"]["operate"]["bookings"]]

    hand = core.new_state(seed, {"version": "hand-written"}, 2000)
    hand["resources"] = {"or_room": resources.pool(2), "anaesthetist": resources.pool(1)}
    for pool, units in (("or_room", 2), ("anaesthetist", 1)):
        for u in range(units):
            until = _occupied(hand, pool, u, 0, 90)
            if until > 0:
                resources.block(hand, pool, u, 0, until, "occupied")
    expected = []
    for i, sid in enumerate(("p01", "p02", "p03")):
        hand["clock"] = i * 30
        out, why = resources.allocate_joint(hand, [{"pool": "or_room", "patient": sid, "duration": 60},
                                                   {"pool": "anaesthetist", "patient": sid, "duration": 60}],
                                            "operate", together=True)
        assert why is None
        expected += [(a["resource"], a["unit"], a["start"], a["until"]) for a in out]
    assert declarative == expected


@pytest.mark.parametrize("seed", [1, 2, 3, 5, 8])
def test_d7_a_routed_pathway_equals_geo_and_resources(seed):
    """Declarative: an ambulance (drawn occupancy) carries the subject from kleinfeld to the klinikum (routed), where
    an OR (drawn occupancy) is requested on arrival. Hand-written: resources.allocate for the ambulance with geo.route
    as its duration, then resources.allocate for the OR at the arrival."""
    toy = geo.load_region("toy")
    M = Model("routed", "0.1", horizon_min=3000, subjects=1)
    M.region(name="toy", digest=geo.region_ref(toy)["digest"])
    M.facility("klinikum", place="altstadt", capabilities=["surgery"])
    M.pool("ambulance", units=1, occupied_until="uniform(0, 60)")
    M.pool("or_room", units=1, at="klinikum", provides=["surgery"], occupied_until="uniform(0, 240)")
    M.requirement("operate", alternatives=[[{"pool": "or_room", "minutes": "90"}]])
    M.pathway("go", origin="kleinfeld", on=["start"],
              legs=[{"to": "klinikum", "mode": "ambulance", "vehicle": "ambulance", "requirement": "operate"}])
    M.outcome("arrival", "realized('go', 'arrival:1')", kind="time")
    M.outcome("ready", "realized('go', 'ready')", kind="time")
    m, final = world(M, seed)

    hand = core.new_state(seed, {"version": "hand-written"}, 3000)
    hand["resources"] = {"ambulance": resources.pool(1), "or_room": resources.pool(1)}
    for pool, hi in (("ambulance", 60), ("or_room", 240)):
        until = _occupied(hand, pool, 0, 0, hi)
        if until > 0:
            resources.block(hand, pool, 0, 0, until, "occupied")
    trip = resources.allocate(hand, "ambulance", ["p01"], "go",
                              lambda pid, unit, start: geo.route(toy, "ambulance", "kleinfeld", "altstadt",
                                                                 int(start))["minutes"])[0]
    hand["clock"] = trip["until"]
    op = resources.allocate(hand, "or_room", ["p01"], "operate", 90)[0]
    assert m.outcome(final, "p01") == {"arrival": trip["until"], "ready": op["start"]}


# ---------------------------------------------------------------- D9: canonical and reproducible

def test_d9_the_new_constructs_are_part_of_the_spec_digest_and_from_spec():
    M = two_legs()
    spec = json.loads(json.dumps(M.spec()))                       # as read back from JSON
    for part in ("facilities", "pools", "requirements", "pathways"):
        assert spec[part]
    again = Model.from_spec(spec)
    assert again.digest() == M.digest() and again.spec() == M.spec()
    changed = two_legs(ambulance_until="15")
    assert changed.digest() != M.digest()


@pytest.mark.parametrize("break_it, message", [
    (lambda M: M.requirement("x", alternatives=[[{"capability": "dialysis", "at": "centre", "minutes": "5"}]]),
     "dialysis"),
    (lambda M: M.requirement("y", alternatives=[[{"pool": "nowhere", "minutes": "5"}]]), "nowhere"),
    (lambda M: M.facility("ghost", place="atlantis"), "atlantis"),
    (lambda M: M.requirement("z", alternatives=[[{"pool": "or_room", "minutes": "5", "where": "age >= min_weight"}]]),
     "min_weight"),
    (lambda M: M.pathway("p", origin="kleinfeld", legs=[{"to": "nohospital", "mode": "ambulance"}]), "nohospital"),
])
def test_d9_problems_name_invalid_references(break_it, message):
    toy = geo.load_region("toy")
    M = Model("refs", "0.1", horizon_min=100, subjects=1)
    M.region(name="toy", digest=geo.region_ref(toy)["digest"])
    M.baseline("age", "4")
    M.facility("centre", place="altstadt", capabilities=["surgery"])
    M.pool("or_room", units=[{"min_age": 0}], at="centre", provides=["surgery"])
    assert M.problems() == []
    break_it(M)
    assert any(message in p for p in M.problems())


# ---------------------------------------------------------------- D10: backward compatible

def _frozen():
    with open(os.path.join(HERE, "data", "model_digests-0.5.4.json")) as f:
        return json.load(f)


def test_d10_every_existing_declarative_model_keeps_its_spec_and_digest():
    """Planspiel's own declarative models - the packaged scenario, the test reference scenario and the model files
    the CI experiments run - as the released 0.5.4 recorded them (tests/make_model_digests.py): rebuilt by this
    Planspiel, the same spec and the same digest."""
    frozen = _frozen()
    assert frozen["planspiel"] == "0.5.4" and len(frozen["models"]) == 4
    for name, m in frozen["models"].items():
        assert core.digest(m["spec"]) == m["digest"], name
        again = Model.from_spec(m["spec"])
        assert again.digest() == m["digest"] and again.spec() == m["spec"], name
        for part in ("region", "weather", "facilities", "pools", "requirements", "pathways", "resources_schema"):
            assert part not in again.spec(), (name, part)


def test_d10_the_packaged_and_reference_scenarios_compile_to_their_recorded_digests():
    from planspiel.scenarios import declarative_reference
    sys.path.insert(0, os.path.join(HERE, "reference"))
    try:
        import exposure_reference
    finally:
        sys.path.pop(0)
    frozen = _frozen()["models"]
    assert declarative_reference.MODEL_DIGEST == frozen["planspiel.scenarios.declarative_reference"]["digest"]
    assert exposure_reference.MODEL_DIGEST == frozen["exposure_reference"]["digest"]


def test_d10_the_experiment_model_files_compile_to_their_recorded_digests():
    from planspiel.scenarios import load
    for f in ("declared-threshold.json", "declared-treatment.json"):
        engine = load(f"model:{os.path.join(HERE, '..', 'experiments', 'models', f)}")
        assert engine.MODEL_DIGEST == _frozen()["models"][f"experiments/models/{f}"]["digest"], f


def test_d10_a_hook_still_works_beside_the_new_constructs():
    seen = []

    def note(state, subject):
        seen.append((state["clock"], subject))
    M = theatre()
    M.hook("note", note, on=["start"])
    m, final = world(M)
    assert seen == [(0, "p01")] and realized(m, final)["access"] == 0


# ---------------------------------------------------------------- effects: a decision chooses a pathway

def test_a_decision_chooses_a_pathway_with_follow():
    M = Model("choose", "0.1", horizon_min=1000, subjects=1)
    M.facility("centre", place="city", capabilities=["surgery"])
    M.pool("or_room", units=1, at="centre", provides=["surgery"])
    M.requirement("operate", alternatives=[[{"pool": "or_room", "minutes": "60"}]])
    M.pathway("fast", origin="town", legs=[{"to": "centre", "minutes": "30", "requirement": "operate"}])
    M.pathway("slow", origin="town", legs=[{"to": "centre", "minutes": "80", "requirement": "operate"}])
    M.action("route", role="dispatcher", fields={"fast": {"type": "bool"}}, on=["start"],
             effects=[follow("fast", when="fast"), follow("slow", when="not fast")])
    M.outcome("ready", "max(realized('fast', 'ready') or 0, realized('slow', 'ready') or 0)", kind="time")
    m = compiled(M)
    for fast, ready in ((True, 30), (False, 80)):
        final, _ = core.run(m.initial_state(1), {"dispatcher": lambda o, f=fast: {"fast": f}}, m)
        assert m.outcome(final, "p01")["ready"] == ready


def test_request_as_an_effect():
    M = theatre(or_until="40")
    M.requirements["operate"]["on"] = []
    M.action("ask", role="surgeon", fields={"go": {"type": "bool"}}, on=["start"],
             effects=[request("operate", delay=10, when="go")])
    m = compiled(Model.from_spec(M.spec()))
    final, _ = core.run(m.initial_state(1), {"surgeon": lambda o: {"go": True}}, m)
    assert m.outcome(final, "p01")["access"] == 40                 # asked at 10, the OR free at 40


# ---------------------------------------------------------------- D11: the worked example

def test_the_worked_example_is_the_json_model_the_experiment_runs():
    """docs' worked example (tests/reference/resources_example.py) is the model experiments/ci-resources.yaml runs
    as data (experiments/models/declared-resources.json) - regenerate the file when the example changes."""
    sys.path.insert(0, os.path.join(HERE, "reference"))
    try:
        import resources_example
    finally:
        sys.path.pop(0)
    M = resources_example.model()
    assert M.problems() == []
    with open(os.path.join(HERE, "..", "experiments", "models", "declared-resources.json")) as f:
        assert json.load(f) == json.loads(json.dumps(M.spec()))
    for route, ready in ((1, [73, 118, 163, 208, 253]), (2, [108, 153, 198, 243, 288])):
        m, final = world(M, 3, route=route)
        assert [m.outcome(final, f"p0{i}")["ready"] for i in range(1, 6)] == ready
