"""Geography and travel (geo.py) on the invented toy region."""

import copy

import pytest

from planspiel import geo

R = geo.load_region("toy")
SHIFT = 420                                     # the world starts at 07:00


def storm_until(minute, wind=25.0):
    return lambda m: {"wind_ms": wind if m < minute else 6.0, "visibility_km": 20.0}


def fog(m):
    return {"wind_ms": 4.0, "visibility_km": 0.4}


def test_the_toy_region_is_valid_and_has_a_stable_reference():
    assert geo.validate(R) == []
    ref = geo.region_ref(R)
    assert ref["name"] == "toy" and ref["digest"] == geo.region_ref(geo.load_region("toy"))["digest"]
    changed = copy.deepcopy(R)
    changed["links"][0]["minutes"] = 51
    assert geo.region_ref(changed)["digest"] != ref["digest"]   # a changed file is a different region


def test_distance():
    one_degree = {"name": "x", "places": {"a": {"lat": 54.0, "lon": 9.0}, "b": {"lat": 55.0, "lon": 9.0}}}
    assert geo.km(one_degree, "a", "b") == pytest.approx(111.2, abs=0.1)
    assert geo.km(R, "dorf", "altstadt") == pytest.approx(geo.km(R, "altstadt", "dorf"))


def test_a_road_trip_on_one_land():
    r = geo.route(R, "parents", "dorf", "altstadt", 0, SHIFT)
    spec = R["modes"]["parents"]
    drive = geo.km(R, "dorf", "altstadt") * spec["detour"] / spec["kmh"] * 60
    assert r["ok"] and [leg["kind"] for leg in r["legs"]] == ["road"]
    assert r["minutes"] == spec["start_min"] + -(-drive // 1)


def test_from_the_island_by_the_ferry_timetable():
    r = geo.route(R, "parents", "inselort", "altstadt", 0, SHIFT)
    assert [leg["kind"] for leg in r["legs"]] == ["road", "wait", "link", "road"]
    sails = r["legs"][2]["depart"]
    assert (SHIFT + sails) % geo.DAY == 570                     # the 09:30 ferry
    legs = r["legs"]
    assert all(a["arrive"] == b["depart"] for a, b in zip(legs, legs[1:]))   # no gaps, no overlaps


def test_a_storm_cancels_ferries_until_it_ends():
    calm = geo.route(R, "parents", "inselort", "altstadt", 0, SHIFT)
    stormy = geo.route(R, "parents", "inselort", "altstadt", 0, SHIFT, weather=storm_until(600))
    assert stormy["legs"][2]["depart"] >= 600 > calm["legs"][2]["depart"]


def test_a_storm_that_does_not_end_leaves_no_way_by_road():
    r = geo.route(R, "ambulance", "inselort", "kleinfeld", 0, SHIFT, weather=storm_until(10 ** 6))
    assert not r["ok"] and "no crossing" in r["reason"]


def test_on_the_island_no_ferry_is_needed():
    r = geo.route(R, "ambulance", "inselhafen", "inselort", 0, SHIFT, weather=storm_until(10 ** 6))
    assert r["ok"] and [leg["kind"] for leg in r["legs"]] == ["road"]


def test_air_needs_flyable_weather_and_daylight():
    assert geo.route(R, "air", "inselort", "altstadt", 60, SHIFT)["ok"]
    assert geo.route(R, "air", "inselort", "altstadt", 60, SHIFT, weather=fog)["reason"] == "not flyable"
    assert geo.route(R, "air", "inselort", "altstadt", 60, SHIFT, weather=storm_until(100))["reason"] == "not flyable"
    night = 700                                                 # 18:40 - after the toy's daylight (17:00)
    assert geo.route(R, "air", "inselort", "altstadt", night, SHIFT)["reason"] == "dark - no night flying"
    assert geo.route(R, "air", "inselort", "altstadt", night, SHIFT, night_ok=True)["ok"]


def test_air_ignores_the_ferry_and_is_faster():
    air = geo.route(R, "air", "inselort", "altstadt", 60, SHIFT)
    road = geo.route(R, "ambulance", "inselort", "altstadt", 60, SHIFT)
    assert air["minutes"] < road["minutes"] / 3


@pytest.mark.parametrize("mode,a,b", [("parents", "inselort", "altstadt"), ("ambulance", "kleinfeld", "inselort"),
                                      ("ambulance", "dorf", "kleinfeld")])
def test_leaving_later_never_arrives_earlier(mode, a, b):
    """Waiting is allowed - the earliest arrival is monotone in the departure."""
    arrivals = [geo.route(R, mode, a, b, t, SHIFT)["arrive"] for t in range(0, 2 * geo.DAY, 7)]
    assert arrivals == sorted(arrivals)


def test_the_timetable_repeats_daily():
    today = geo.route(R, "parents", "inselort", "altstadt", 0, SHIFT)
    tomorrow = geo.route(R, "parents", "inselort", "altstadt", geo.DAY, SHIFT)
    assert tomorrow["arrive"] - today["arrive"] == geo.DAY


@pytest.mark.parametrize("break_it,problem", [
    (lambda r: r["hospitals"]["inselklinik"].update(place="atlantis"), "unknown place"),
    (lambda r: r["links"][0].update(to="inselort"), "both ends on moeweninsel"),
    (lambda r: r["links"][0].update(departures=[1500]), "minutes of the day"),
    (lambda r: r["links"][0].update(carries=["air"]), "carries only"),
    (lambda r: r["modes"]["air"].update(kmh=0), "mode air"),
    (lambda r: r.update(daylight=[1000, 400]), "daylight"),
])
def test_a_broken_region_is_refused(break_it, problem):
    r = copy.deepcopy(R)
    break_it(r)
    assert any(problem in p for p in geo.validate(r))


def test_unknown_modes_and_places_are_errors():
    with pytest.raises(ValueError):
        geo.route(R, "bicycle", "dorf", "altstadt", 0)
    with pytest.raises(ValueError):
        geo.route(R, "parents", "dorf", "atlantis", 0)
