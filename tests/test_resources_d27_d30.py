"""0.5.5 D27 (recurring availability), D29 (local weather), D30 (variable road travel). Tests first; values derived
by hand in the comments."""
import sys
import types

import pytest

from planspiel import core, geo
from planspiel.model import Model, ModelError, compile_into

TOY = geo.region_ref(geo.load_region("toy"))["digest"]


def world(model: Model, seed: int = 1):
    name = f"_test_d27_{model.name}"
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    compile_into(mod.__dict__, model)
    final, _ = core.run(mod.initial_state(seed), lambda o: {}, mod)
    assert final["done"]
    return mod, final


# ---------------------------------------------------------------- D27: recurring availability

def shifts(arrivals, calendar, on="pool", horizon=8000):
    arrival = str(arrivals[-1])
    for i, a in reversed(list(enumerate(arrivals[:-1]))):
        arrival = f"{a} if index == {i + 1} else ({arrival})"
    M = Model("calendar", "0.1", horizon_min=horizon, subjects=len(arrivals), arrival=arrival)
    M.calendar("shift", **calendar)
    M.facility("centre", place="city", capabilities=["surgery"], **({"calendar": "shift"} if on == "facility" else {}))
    M.pool("or_room", units=1, at="centre", provides=["surgery"], **({"calendar": "shift"} if on == "pool" else {}))
    M.requirement("operate", alternatives=[[{"pool": "or_room", "minutes": "60"}]], on=["start"])
    M.outcome("access", "realized('operate', 'access')", kind="time")
    return M


NIGHT = {"open": [{"from": 22 * 60, "until": 6 * 60}], "clock0": 20 * 60}           # 22:00-06:00, world 0 = 20:00


def test_d27_a_night_shift_across_the_day_boundary():
    # world 0 is 20:00: the shift opens at 22:00 = 120 and runs to 06:00 = 600. At 0 for 60: 120. At 550 for 60:
    # [550, 610) would cross 06:00 - the next shift opens at 22:00 the next day: 120 + 1440 = 1560
    m, final = world(shifts([0, 550], NIGHT))
    assert (m.outcome(final, "p01")["access"], m.outcome(final, "p02")["access"]) == (120, 1560)


def test_d27_a_weekday_window_skips_the_weekend():
    # 08:00-16:00 Monday to Friday; world 0 is Friday 00:00 (weekday0 4). At 0: Friday 08:00 = 480. At 1440 (Saturday
    # 00:00): closed Saturday and Sunday - Monday 08:00 = 3 * 1440 + 480 = 4800
    week = {"open": [{"days": [0, 1, 2, 3, 4], "from": 8 * 60, "until": 16 * 60}], "clock0": 0, "weekday0": 4}
    m, final = world(shifts([0, 1440], week))
    assert (m.outcome(final, "p01")["access"], m.outcome(final, "p02")["access"]) == (480, 4800)


def test_d27_a_facility_calendar_closes_every_pool_there():
    m, final = world(shifts([0], NIGHT, on="facility"))
    assert m.outcome(final, "p01")["access"] == 120


def test_d27_a_calendar_combines_with_drawn_blocks():
    # the night shift and a drawn block [120, 200): the first possible start is 200
    M = shifts([0], NIGHT)
    M.pools["or_room"]["blocks"] = [{"start": "120", "until": "200", "when": None}]
    m, final = world(Model.from_spec(M.spec()))
    assert m.outcome(final, "p01")["access"] == 200


def test_d27_canonical_and_checked():
    M = shifts([0], NIGHT)
    assert Model.from_spec(M.spec()).digest() == M.digest()
    assert "calendar" not in Model("x", "0.1", horizon_min=10).pool("p", units=1).pools["p"]      # only when used
    bad = shifts([0], NIGHT)
    bad.pools["or_room"]["calendar"] = "nonexistent"
    assert any("nonexistent" in p for p in bad.problems())
    with pytest.raises(ModelError, match="days"):
        Model("y", "0.1", horizon_min=10).calendar("c", open=[{"days": [7], "from": 0, "until": 60}])


# ---------------------------------------------------------------- D29: local weather

def flights(coast_wind="30", inland_wind="5"):
    """Region-wide weather calm (the default); the coast (kleinfeld) and inland (altstadt) each their own wind.
    p01 flies kleinfeld -> altstadt, p02 altstadt -> kleinfeld, at 10:00 (daylight)."""
    M = Model("local", "0.1", horizon_min=600, subjects=2)
    M.region(name="toy", digest=TOY, clock0=600)
    M.weather(every=60, wind_ms=coast_wind, visibility_km="30", area="coast", places=["kleinfeld"])
    M.weather(every=60, wind_ms=inland_wind, visibility_km="30", area="inland", places=["altstadt"])
    M.facility("klinikum", place="altstadt")
    M.facility("kreisklinik", place="kleinfeld")
    M.pathway("east", origin="kleinfeld", on=["start"], when="index == 1",
              legs=[{"to": "klinikum", "mode": "air"}])
    M.pathway("west", origin="altstadt", on=["start"], when="index == 2",
              legs=[{"to": "kreisklinik", "mode": "air"}])
    M.outcome("east", "realized('east', 'arrival:1')", kind="time")
    M.outcome("west", "realized('west', 'arrival:1')", kind="time")
    return M


def test_d29_air_grounded_at_one_place_flyable_at_another():
    # the coast's 30 m/s (above 22): no take-off from kleinfeld; inland 5 m/s: from altstadt, 5 + 12 = 17
    m, final = world(flights())
    assert m.outcome(final, "p01")["east"] is None
    assert final["patients"]["p01"]["paths"]["east"]["legs"][0]["reason"] == "not flyable"
    assert m.outcome(final, "p02")["west"] == 17


def test_d29_the_region_wide_weather_is_the_default_elsewhere():
    # both areas calm: both fly, 17 each
    m, final = world(flights(coast_wind="3"))
    assert (m.outcome(final, "p01")["east"], m.outcome(final, "p02")["west"]) == (17, 17)


def test_d29_local_slots_are_drawn_per_world_and_area():
    M = flights(coast_wind="uniform(0, 30)", inland_wind="uniform(0, 30)")
    name = "_test_d29_draws"
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    compile_into(mod.__dict__, M)
    s = mod.initial_state(3)
    coast = [mod.weather_at(s, t, "kleinfeld")["wind_ms"] for t in range(0, 600, 60)]
    inland = [mod.weather_at(s, t, "altstadt")["wind_ms"] for t in range(0, 600, 60)]
    assert coast != inland and coast == [mod.weather_at(mod.initial_state(3), t, "kleinfeld")["wind_ms"]
                                         for t in range(0, 600, 60)]
    assert mod.weather_at(s, 0, "dorf") == {"wind_ms": 3.0, "visibility_km": 30.0}         # outside: calm default


def test_d29_canonical_and_checked():
    M = flights()
    assert Model.from_spec(M.spec()).digest() == M.digest()
    bad = flights()
    bad.local_weather["coast"]["places"] = ["atlantis"]
    assert any("atlantis" in p for p in bad.problems())
    with pytest.raises(ModelError, match="places"):
        Model("x", "0.1", horizon_min=10).weather(area="a")
