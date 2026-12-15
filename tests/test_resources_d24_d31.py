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


# ---------------------------------------------------------------- D25: sequences at one facility

def sequence(or_latest=None, second_after="end", second_minutes="30"):
    """One leg to the centre (0 minutes): CT (free, 20 min), then OR (busy until 40, 60 min) `second_minutes` after
    CT's start or end, then ICU (busy until 150, 120 min) right after the OR's end."""
    M = Model("sequence", "0.1", horizon_min=1000, subjects=1)
    M.facility("centre", place="city", capabilities=["ct", "or", "icu"])
    M.pool("ct", units=1, at="centre", provides=["ct"])
    M.pool("or_room", units=1, at="centre", provides=["or"], occupied_until="40")
    M.pool("icu", units=1, at="centre", provides=["icu"], occupied_until="150")
    M.requirement("scan", alternatives=[[{"pool": "ct", "minutes": "20"}]])
    M.requirement("operate", alternatives=[[{"pool": "or_room", "minutes": "60"}]], latest=or_latest)
    M.requirement("intensive", alternatives=[[{"pool": "icu", "minutes": "120"}]])
    M.pathway("care", origin="home", on=["start"], legs=[{"to": "centre", "minutes": "0", "sequence": [
        {"requirement": "scan"},
        {"requirement": "operate", "after": second_after, "minutes": second_minutes},
        {"requirement": "intensive"}]}])
    for i in (1, 2, 3):
        M.outcome(f"step{i}", f"realized('care', 'step:1:{i}')", kind="time")
    M.outcome("ct_from", "realized('care', 'access@ct')", kind="time")
    M.outcome("icu_from", "realized('care', 'access@icu')", kind="time")
    M.outcome("ready", "realized('care', 'ready')", kind="time")
    M.outcome("failed", "realized('care', 'failed')", kind="flag")
    M.outcome("leg_access", "realized('care', 'access:1')", kind="time")
    return M


def test_d25_a_three_step_sequence_with_a_gap():
    # CT [0, 20); the OR is requested 30 after CT's end = 50 (free since 40): [50, 110); the ICU requested at 110,
    # busy until 150: [150, 270). ready = the last step's access = 150
    m, final = world(sequence())
    assert m.outcome(final, "p01") == {"step1": 0, "step2": 50, "step3": 150, "ready": 150, "failed": False,
                                       "leg_access": 150, "ct_from": 0, "icu_from": 150}
    steps = final["patients"]["p01"]["paths"]["care"]["legs"][0]["steps"]
    assert [(s["requirement"], s["requested"], s["access"]) for s in steps] == \
        [("scan", 0, 0), ("operate", 50, 50), ("intensive", 110, 150)]


def test_d25_an_offset_from_the_previous_start():
    # the OR 15 after CT's START: requested at 15, free at 40: [40, 100); ICU requested at 100, free at 150
    m, final = world(sequence(second_after="start", second_minutes="15"))
    r = m.outcome(final, "p01")
    assert (r["step1"], r["step2"], r["step3"]) == (0, 40, 150)


def test_d25_a_step_that_is_not_available():
    # the OR with latest 5: requested at 50, free at 40 - fine; make it busy longer: the OR occupied until 100,
    # latest 5: at 50 not available (continue, the default): the step fails, the next step is requested at the failed
    # step's request minute (50) and gets the ICU at 150; the pathway is failed
    M = sequence(or_latest="5")
    M.pools["or_room"]["occupied_until"] = "100"
    m, final = world(Model.from_spec(M.spec()))
    assert m.outcome(final, "p01") == {"step1": 0, "step2": None, "step3": 150, "ready": 150, "failed": True,
                                       "leg_access": 150, "ct_from": 0, "icu_from": 150}


def test_d25_a_sequence_is_canonical_and_checked():
    M = sequence()
    assert Model.from_spec(M.spec()).digest() == M.digest()
    assert "sequence" not in Model("x", "0.1", horizon_min=10).pathway(
        "p", origin="a", legs=[{"to": "f", "minutes": "1"}]).pathways["p"]["legs"][0]          # only when used
    bad = sequence()
    bad.pathways["care"]["legs"][0]["sequence"][1]["requirement"] = "nothing"
    assert any("nothing" in p for p in bad.problems())
    with pytest.raises(ModelError, match="sequence"):
        Model("y", "0.1", horizon_min=10).pathway("p", origin="a", legs=[
            {"to": "f", "minutes": "1", "requirement": "r", "sequence": [{"requirement": "r"}]}])


# ---------------------------------------------------------------- D31: staggered starts within a combination

def staggered(or_block=None, anaesthetist_block=None, latest=None):
    """The incision (OR, 60 min) is the reference; anaesthesia starts 15 minutes before it and lasts 75 - booked
    together, all or none. The request comes at minute 0."""
    M = Model("staggered", "0.1", horizon_min=1000, subjects=1)
    M.facility("centre", place="city", capabilities=["surgery", "anaesthesia"])
    M.pool("or_room", units=1, at="centre", provides=["surgery"],
           blocks=[or_block] if or_block else [])
    M.pool("anaesthetist", units=1, at="centre", provides=["anaesthesia"],
           blocks=[anaesthetist_block] if anaesthetist_block else [])
    M.requirement("operate", latest=latest, on=["start"], alternatives=[[
        {"pool": "or_room", "minutes": "60"},
        {"pool": "anaesthetist", "minutes": "75", "offset": "-15"}]])
    M.outcome("access", "realized('operate', 'access')", kind="time")
    M.outcome("failed", "realized('operate', 'failed')", kind="flag")
    return M


def test_d31_an_offset_need_starts_before_the_reference():
    # anaesthesia at R - 15 >= 0: R = 15; anaesthetist [0, 75), OR [15, 75); access (the reference start) 15
    m, final = world(staggered())
    assert m.outcome(final, "p01") == {"access": 15, "failed": False}
    assert sorted(bookings(final, "p01", "operate")) == [("anaesthetist", 0, 0, 75), ("or_room", 0, 15, 75)]


def test_d31_a_block_moves_the_whole_combination():
    # the OR blocked [20, 40): the OR at 15 for 60 would overlap - its earliest is 40: R = 40; anaesthesia at 25:
    # anaesthetist [25, 100), OR [40, 100)
    m, final = world(staggered(or_block={"start": "20", "until": "40"}))
    assert m.outcome(final, "p01")["access"] == 40
    assert sorted(bookings(final, "p01", "operate")) == [("anaesthetist", 0, 25, 100), ("or_room", 0, 40, 100)]
    # the anaesthetist blocked [10, 30): anaesthesia from 0 for 75 would overlap - its earliest is 30, so R = 45;
    # the OR free at 45: anaesthetist [30, 105), OR [45, 105)
    m, final = world(staggered(anaesthetist_block={"start": "10", "until": "30"}))
    assert sorted(bookings(final, "p01", "operate")) == [("anaesthetist", 0, 30, 105), ("or_room", 0, 45, 105)]


def test_d31_all_or_none():
    # latest 10 for the reference start, the OR block makes it 40: refused, nothing booked anywhere
    m, final = world(staggered(or_block={"start": "20", "until": "40"}, latest="10"))
    assert m.outcome(final, "p01") == {"access": None, "failed": True}
    assert all(not p["bookings"] for p in final["resources"].values())


def test_d31_canonical():
    M = staggered()
    assert M.spec()["requirements"]["operate"]["alternatives"][0][1]["offset"] == "-15"
    assert "offset" not in M.spec()["requirements"]["operate"]["alternatives"][0][0]     # only when used (D21)
    assert Model.from_spec(M.spec()).digest() == M.digest()
