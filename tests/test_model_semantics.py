"""Semantics of compiled declarative models - the acceptance tests of
the declarative model's semantics (items noted per test)."""
import sys
import types

import pytest

from planspiel import core
from planspiel.checks import check_scenario, temporal_integrity
from planspiel.model import Model, ModelError, compile_into, every, fire, set_


def compiled(model: Model, policies=None):
    name = f"_test_model_{model.name}"
    mod = types.ModuleType(name)
    sys.modules[name] = mod
    compile_into(mod.__dict__, model, policies)
    return mod


def ops(records, subject=None):
    """(minute, op, node) of every processed model operation."""
    return [(e["at"], e["op"], e.get("node")) for r in records for e in r["processed_events"]
            if subject is None or e.get("subject") == subject]


# ---------------------------------------------------------------- 5: a tick-free asynchronous world

def async_model():
    M = Model("async", "0.1", horizon_min=10_000, subjects=1)
    M.state("factor_b", init="5", update="factor_b + 100", on=["onset"])
    M.event("onset", after="exponential(300)")
    M.measure("test_1", of="factor_b + normal(0, 1)", on=["onset"], delay=60)
    M.state("treated", init="False")
    M.event("recovered", terminal=True)
    M.action("treat", role="physician", fields={"treatment": {"type": "bool"}}, on=["released:test_1"],
             effects=[set_("treated", "treatment"), fire("recovered", delay=120, when="treatment")])
    M.outcome("recovered_at", "when('recovered')", kind="time", unit="min")
    return M


def test_a_tick_free_world_follows_its_exact_event_trace():
    m = compiled(async_model(), {"physician": {"treat": lambda o: {"treatment": True}}})
    start = m.initial_state(3)
    p = start["patients"]["p01"]
    onset = p["hidden"]["onset"]
    # up to the first decision (initial_state): onset, factor_b updated, specimen collected at onset, released
    assert start["clock"] == onset + 60 and p["hidden"]["factor_b"] == 105
    assert p["released"]["test_1"]["collected"] == onset and p["released"]["test_1"]["released"] == onset + 60
    assert start["pending"] == ["physician:physician/p01"]
    final, records = core.run(start, m.POLICIES["physician"]["treat"], m)
    assert ops(records) == [(onset + 60, "set", "treated"), (onset + 180, "occur", "recovered")]
    assert final["done"] and m.outcome(final, "p01")["recovered_at"] == onset + 180
    assert not any(op == "periodic" for _, op, _ in ops(records))          # no periodic event anywhere


# ---------------------------------------------------------------- 6: frozen at collection

def test_a_released_value_is_the_one_frozen_at_collection():
    M = Model("frozen", "0.1", horizon_min=1000, subjects=1)
    M.state("x", init="0", update="x + 10", on=[every(30)])
    M.measure("x_lab", of="x", on=["start"], delay=95)
    M.action("look", role="r", fields={"ok": {"type": "bool"}}, on=["released:x_lab"])
    M.event("end", at="200", terminal=True)
    m = compiled(M, {"r": {"look": lambda o: {"ok": True}}})
    s = m.initial_state(1)
    assert s["clock"] == 95
    obs = s["pending"] and m.observe(s, s["pending"][0])
    assert obs["measurements"]["x_lab"] == {"value": 10, "collected": 0, "released": 95}   # x at 0 (after its g=0 update)
    assert s["patients"]["p01"]["hidden"]["x"] == 40                                   # x by 95: updates at 0,30,60,90


# ---------------------------------------------------------------- 7, 17, 19: simultaneous, several deciders, sequential

def test_simultaneous_subjects_and_several_deciders_decide_at_one_moment():
    M = Model("multi", "0.1", horizon_min=1000, subjects=2, arrival="0")
    M.measure("lab", of="1", on=["start"], delay=10)
    M.action("prescribe", role="physician", fields={"rx": {"type": "bool"}}, on=["released:lab"])
    M.action("advise", role="ai", fields={"flag": {"type": "bool"}}, on=["released:lab"])
    m = compiled(M)
    s = m.initial_state(1)
    assert s["clock"] == 10
    assert s["pending"] == ["ai:ai/p01", "ai:ai/p02", "physician:physician/p01", "physician:physician/p02"]


def test_a_decision_can_trigger_a_second_decision_at_the_same_minute():
    M = Model("seq", "0.1", horizon_min=1000, subjects=1)
    M.event("escalated")
    M.action("triage", role="nurse", fields={"urgent": {"type": "bool"}}, on=["start"],
             effects=[fire("escalated", when="urgent")])
    M.action("treat", role="physician", fields={"rx": {"type": "bool"}}, on=["escalated"])
    m = compiled(M, {"nurse": {"yes": lambda o: {"urgent": True}},
                     "physician": {"yes": lambda o: {"rx": True}}})
    s = m.initial_state(1)
    s2, obs, rec = core.step(s, {"nurse:nurse/p01": {"urgent": True}}, m)
    assert s2["clock"] == 0 and list(obs) == ["physician:physician/p01"]


# ---------------------------------------------------------------- 8: conditions

def test_conditions_rising_edge_once_and_refractory():
    def fired(mode, refractory=None):
        M = Model(f"cond_{mode}_{refractory}", "0.1", horizon_min=600, subjects=1)
        M.state("x", init="0", update="1 - x", on=[every(60)])         # 1, 0, 1, 0, ... at 0, 60, 120 ...
        M.event("high", when="x > 0.5", mode=mode, refractory=refractory)
        M.state("n", init="0", update="n + 1", on=["high"])
        M.state("last", init="-1", update="now", on=["high"])
        m = compiled(M)
        h = m.initial_state(1)["patients"]["p01"]["hidden"]          # no decider: the whole world runs
        return h["n"], h["last"]
    assert fired("once") == (1, 0)
    # the observation window includes H = 600 (horizon contract 2, 0.5.4): x is 1 again at 600
    assert fired("rising") == (6, 600)                                  # 0, 120, 240, 360, 480, 600
    assert fired("rising", 150) == (3, 480)                             # 0, 240, 480 (600: 120 after 480)


# ---------------------------------------------------------------- 11: previous, elapsed

def test_previous_and_elapsed_on_irregular_updates():
    M = Model("prev", "0.1", horizon_min=1000, subjects=1)
    M.state("x", init="1", update="x * 2", on=["bump"])
    M.event("bump", at="70")
    M.event("bump2", at="250")
    M.state("y", init="0", update="previous('x') * 100 + elapsed('x')", on=["bump2"])
    m = compiled(M)
    final, _ = core.run(m.initial_state(1), {}, m)
    assert final["patients"]["p01"]["hidden"]["y"] == 1 * 100 + (250 - 70)


# ---------------------------------------------------------------- 12: horizon, terminal, bounded state

def test_a_terminal_subject_takes_no_later_updates_or_decisions_and_the_state_stays_small():
    M = Model("term", "0.1", horizon_min=100_000, subjects=1)
    M.state("x", init="0", update="x + 1", on=[every(10)])
    M.event("dead", when="x >= 5", terminal=True)
    M.action("act", role="r", fields={"a": {"type": "bool"}}, on=[every(15)])
    m = compiled(M, {"r": {"go": lambda o: {"a": True}}})
    final, records = core.run(m.initial_state(1), m.POLICIES["r"]["go"], m, max_decisions=500)
    assert final["done"] and final["patients"]["p01"]["hidden"]["x"] == 5
    assert final["patients"]["p01"]["hidden"]["dead"] == 40
    assert len(records) == 3                                       # decisions at 0, 15, 30 - none after 40
    assert len(core.canonical(final)) < 3000


# ---------------------------------------------------------------- 21, 24: visibility and availability

def test_role_specific_observations_and_availability():
    M = Model("vis", "0.1", horizon_min=1000, subjects=1)
    M.state("sick", init="True")
    M.measure("lab", of="1 if sick else 0", on=["start"], delay=5, visible_to=["physician"])
    M.measure("vitals", of="2", on=["start"], delay=5)
    M.action("order", role="physician", fields={"rx": {"type": "bool"}}, on=["released:lab"],
             available="lab > 0.5")
    M.action("note", role="ai", fields={"text": {"type": "str"}}, on=["released:vitals"], available="lab > 0.5")
    with pytest.raises(ModelError, match="ai cannot see"):
        compiled(M)
    M.nodes["note"]["available"] = "vitals > 0"
    m = compiled(M)
    s = m.initial_state(1)
    phys, ai = m.observe(s, "physician:physician/p01"), m.observe(s, "ai:ai/p01")
    assert set(phys["measurements"]) == {"lab", "vitals"} and set(ai["measurements"]) == {"vitals"}
    assert "sick" not in str(phys) and phys["decide"] == ["order"]
    assert m.validate(s, "physician:physician/p01", {"rx": True})[1] is None
    assert "not available" in m.validate(s, "ai:ai/p01", {"rx": True})[1] or \
        "unknown field" in m.validate(s, "ai:ai/p01", {"rx": True})[1]


def test_an_unavailable_action_is_not_offered_and_is_refused():
    M = Model("avail", "0.1", horizon_min=1000, subjects=1)
    M.measure("lab", of="0", on=["start"], delay=5)
    M.action("order", role="physician", fields={"rx": {"type": "bool"}}, on=["released:lab"],
             available="lab > 0.5")
    m = compiled(M)
    s = m.initial_state(1)
    assert s["pending"] == []                          # not available: nobody is asked
    key = "physician:physician/p01"
    assert m.observe(s, key)["decide"] == []
    assert "not available" in m.validate(s, key, {"rx": True})[1]
    assert m.validate(s, key, {"rx": None})[1] is None


# ---------------------------------------------------------------- 10, 23: coupling of disturbances

def coupling_model(extra_lab: bool):
    M = Model("couple_" + str(extra_lab), "0.1", horizon_min=2000, subjects=3)
    M.state("x", init="normal(0, 1)", update="x + normal(0, 1)", on=[every(100)])
    M.measure("lab", of="x + normal(0, 0.1)", on=["start"] + (["extra"] if extra_lab else []), delay=10)
    M.event("extra", at="250")
    M.outcome("x_end", "x", kind="grade")
    return compiled(M)


def test_an_extra_measurement_changes_no_other_disturbance():
    a, b = coupling_model(False), coupling_model(True)
    fa, _ = core.run(a.initial_state(7), {}, a)
    fb, _ = core.run(b.initial_state(7), {}, b)
    for pid in fa["patients"]:
        assert fa["patients"][pid]["hidden"]["x"] == fb["patients"][pid]["hidden"]["x"]


def test_distinct_specimens_at_one_minute_and_explicit_opportunities():
    M = Model("spec", "0.1", horizon_min=100, subjects=1)
    M.state("x", init="0")
    M.event("a", at="10")
    M.event("b", at="10")
    M.measure("lab", of="normal(0, 1)", on=["a", "b"], delay=1)
    M.action("see", role="r", fields={"ok": {"type": "bool"}}, on=["released:lab"])
    M.state("seen", init="0", update="seen + lab", on=["released:lab"])
    m = compiled(M)
    s = m.initial_state(1)
    assert s["clock"] == 11 and s["pending"] == ["r:r/p01"]
    # both collected at 10, under opportunities [10, 0] and [10, 1]: two different values
    import math
    z = [math.sqrt(-2 * math.log(core.keyed(s, "model:lab", ["p01", "lab", [10, n], 0], at=10)))
         * math.cos(2 * math.pi * core.keyed(s, "model:lab", ["p01", "lab", [10, n], 1], at=10)) for n in (0, 1)]
    assert z[0] != z[1]
    # an explicit opportunity: the second order's draw does not depend on the first
    M2 = Model("spec2", "0.1", horizon_min=100, subjects=1)
    M2.event("a", at="10")
    M2.event("b", at="10")
    M2.measure("lab", of="normal(0, 1)", on=["b"], delay=1, opportunity="via")          # a's order suppressed
    M3 = Model("spec3", "0.1", horizon_min=100, subjects=1)
    M3.event("a", at="10")
    M3.event("b", at="10")
    M3.measure("lab", of="normal(0, 1)", on=["a", "b"], delay=1, opportunity="via")    # the order's own id
    m2, m3 = compiled(M2), compiled(M3)
    f2, _ = core.run(m2.initial_state(4), {}, m2)
    f3, _ = core.run(m3.initial_state(4), {}, m3)
    v2 = f2["patients"]["p01"]["released"]["lab"]["value"]
    assert v2 == f3["patients"]["p01"]["released"]["lab"]["value"]   # b's specimen: the same with or without a's


# ---------------------------------------------------------------- interventions, static checks, contract

def test_an_intervention_replaces_an_equation_in_its_window():
    M = Model("do", "0.1", horizon_min=1000, subjects=2)
    M.state("x", init="1", update="x + 1", on=[every(100)])
    M.intervention("clamp", "x", "0", from_min=300)
    M.outcome("x", "x", kind="grade")
    m = compiled(M)
    assert m.WORLD["intervention"]["default"] == "none"
    plain, _ = core.run(m.initial_state(1), {}, m)
    clamped, _ = core.run(m.initial_state(1, intervention="clamp"), {}, m)
    # updates at 0, 100, ..., 1000 - eleven, the one at H included (horizon contract 2): 1 + 11 = 12
    assert plain["patients"]["p01"]["hidden"]["x"] == 12 and clamped["patients"]["p01"]["hidden"]["x"] == 0
    with pytest.raises(ValueError, match="intervention"):
        m.initial_state(1, intervention="nope")


@pytest.mark.parametrize("build,match", [
    (lambda M: M.state("y", init="zz"), "unknown names"),
    (lambda M: M.state("y", init="0", update="1", on=["nowhere"]), "names no start"),
    (lambda M: M.event("e", when="x > 1", on=["start"]), "at most one"),
    (lambda M: M.action("a", role="r", fields={"x": {"type": "bool"}}, on=["start"]), "fields named like"),
    (lambda M: M.action("a", role="r", fields={"f": {"type": "bool"}}, on=["start"], effects=[set_("nope", "1")]),
     "no state node"),
    (lambda M: M.intervention("i", "nope", "1"), "no state or baseline"),
    (lambda M: (M.event("e1", when="x > 1"), M.state("z", init="0", update="1", on=["e1"]),
                M.nodes["x"].update(update="z", on=["e1"])), "same-minute cycle"),
])
def test_static_checks_refuse_a_wrong_model(build, match):
    M = Model("bad", "0.1", horizon_min=100, subjects=1)
    M.state("x", init="0")
    with pytest.raises(ModelError, match=match):
        build(M)
        compiled(M)


def test_compiled_models_pass_every_kernel_check_and_temporal_integrity_strictly():
    m = compiled(async_model(), {"physician": {"treat": lambda o: {"treatment": True},
                                               "wait": lambda o: {"treatment": False}}})
    assert not any(check_scenario(m, range(5)).values())
    res = temporal_integrity(m, range(3), strict=True)
    assert res["status"] == "passed" and res["undeclared_setup"] == [] and res["undeclared_later"] == []


def test_the_model_digest_is_in_every_record():
    m = compiled(async_model(), {"physician": {"treat": lambda o: {"treatment": True}}})
    _, records = core.run(m.initial_state(3), m.POLICIES["physician"]["treat"], m)
    assert {r["scenario_hash"] for r in records} == {core.digest(m.SCENARIO)}
    assert m.SCENARIO["model_digest"] == core.digest(m.MODEL)


def test_hook_and_policy_modules_join_the_source_identity():
    helper = types.ModuleType("_hook_helpers")
    sys.modules["_hook_helpers"] = helper
    exec("def book(state, subject):\n    state['patients'][subject]['hidden']['booked'] = True", helper.__dict__)
    M = Model("hooked", "0.1", horizon_min=100, subjects=1)
    M.state("booked", init="False")
    M.hook("book", helper.book, on=["start"])
    m = compiled(M, {"r": {}})
    assert m.SOURCE_MODULES == ["_hook_helpers"]
    assert m.initial_state(1)["patients"]["p01"]["hidden"]["booked"] is True
