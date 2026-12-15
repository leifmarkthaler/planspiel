"""0.5.5 D20: diversion between candidate facilities, deciding only on facts realized at that moment (no lookahead:
owner decision 0414dae). Tests first; values derived by hand in the comments."""
import sys
import types

import pytest

from planspiel import core
from planspiel.model import Model, ModelError, compile_into


def world(model: Model, seed: int = 1):
    name = f"_test_d20_{model.name}"
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    compile_into(mod.__dict__, model)
    final, _ = core.run(mod.initial_state(seed), lambda o: {}, mod)
    assert final["done"]
    return mod, final


def diverting(a_blocks=(), b_until=None, a_until=None, then_leg=False):
    """Leg 1: 10 minutes to hospital a, needing a bed there (latest 0); else divert to b (15 minutes from a)."""
    M = Model("divert", "0.1", horizon_min=600, subjects=1)
    M.facility("a", place="a", capabilities=["bed"])
    M.facility("b", place="b", capabilities=["bed"])
    M.facility("home", place="home")
    M.pool("bed_a", units=1, at="a", provides=["bed"], occupied_until=a_until, blocks=list(a_blocks))
    M.pool("bed_b", units=1, at="b", provides=["bed"], occupied_until=b_until)
    M.requirement("bed_at_a", alternatives=[[{"pool": "bed_a", "minutes": "60"}]], latest="0")
    M.requirement("bed_at_b", alternatives=[[{"pool": "bed_b", "minutes": "60"}]], latest="0")
    legs = [{"to": "a", "minutes": "10", "requirement": "bed_at_a",
             "divert": [{"to": "b", "minutes": "15", "requirement": "bed_at_b"}]}]
    if then_leg:
        legs.append({"to": "home", "minutes": "5"})
    M.pathway("go", origin="street", on=["start"], legs=legs)
    M.outcome("ready", "realized('go', 'ready')", kind="time")
    M.outcome("at_b", "realized('go', 'facility') == 'b'", kind="flag")
    M.outcome("diversions", "realized('go', 'diversions')", kind="count")
    M.outcome("failed", "realized('go', 'failed')", kind="flag")
    return M


def test_d20_a_full_first_facility_diverts_to_the_second():
    # a's bed busy until 100 - not available at 10 (latest 0): divert to b, 15 minutes: arrive 25, its bed free: 25
    m, final = world(diverting(a_until="100"))
    assert m.outcome(final, "p01") == {"ready": 25, "at_b": True, "diversions": 1, "failed": False}
    tried = final["patients"]["p01"]["paths"]["go"]["legs"][0]["tried"]
    assert [(t["to"], t["arrive"], t["access"]) for t in tried] == [("a", 10, None), ("b", 25, 25)]


def test_d20_no_diversion_when_the_first_is_available():
    m, final = world(diverting())
    assert m.outcome(final, "p01") == {"ready": 10, "at_b": False, "diversions": 0, "failed": False}


def test_d20_a_diversion_that_also_fails():
    # b's bed busy until 100 as well: not available at 25 either - failed (continue), the last facility tried is b
    m, final = world(diverting(a_until="100", b_until="100"))
    assert m.outcome(final, "p01") == {"ready": None, "at_b": True, "diversions": 1, "failed": True}


def test_d20_the_next_leg_starts_where_the_diversion_ended():
    # diverted to b (ready 25), then 5 minutes home: the second leg departs from b at 25, arrives 30
    M = diverting(a_until="100", then_leg=True)
    M.outcome("home_at", "realized('go', 'arrival:2')", kind="time")
    m, final = world(M)
    assert m.outcome(final, "p01")["home_at"] == 30
    assert m.outcome(final, "p01")["ready"] == 30


def test_d20_the_decision_does_not_depend_on_a_block_starting_after_the_decision_minute():
    # at 10, a's bed is free: booked [10, 70), no diversion - whether or not an unannounced block on it starts at 30
    # (or at 40); it is revealed later and cuts the booking then (interrupts), but the decision at 10 is the same
    without = world(diverting())[1]["patients"]["p01"]["paths"]["go"]["legs"][0]["tried"]
    for start in ("30", "40"):
        m, final = world(diverting(a_blocks=[{"start": start, "until": "90", "when": None, "announced": False,
                                              "interrupts": True}]))
        tried = final["patients"]["p01"]["paths"]["go"]["legs"][0]["tried"]
        assert [(t["to"], t["arrive"]) for t in tried] == [(t["to"], t["arrive"]) for t in without] == [("a", 10)]
        assert m.outcome(final, "p01")["diversions"] == 0
    # the positive control: an ANNOUNCED block [10, 90) at a is a published constraint - known at 10: it diverts
    m, final = world(diverting(a_blocks=[{"start": "10", "until": "90", "when": None}]))
    assert m.outcome(final, "p01")["diversions"] == 1


def test_d20_canonical_and_checked():
    M = diverting()
    assert Model.from_spec(M.spec()).digest() == M.digest()
    assert "divert" not in Model("x", "0.1", horizon_min=10).pathway(
        "p", origin="a", legs=[{"to": "f", "minutes": "1"}]).pathways["p"]["legs"][0]        # only when used (D21)
    bad = diverting()
    bad.pathways["go"]["legs"][0]["divert"][0]["to"] = "nowhere"
    assert any("nowhere" in p for p in bad.problems())
    with pytest.raises(ModelError, match="divert"):
        Model("y", "0.1", horizon_min=10).pathway("p", origin="a", legs=[
            {"to": "f", "minutes": "1", "divert": [{"to": "g", "minutes": "1"}]}])            # no requirement
