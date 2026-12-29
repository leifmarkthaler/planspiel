"""Temporal integrity compares both prefixes at the same cut.

The unperturbed and the perturbed course are each cut at t and compared: their lengths first, then per position
the time, the deciders, the observations and the actions. A decision that the perturbation inserts before the
cut, removes, or moves is a failure - also when the unperturbed prefix is empty. A course ended by the step
budget is "not tested" for that cut, never "passed".
"""
import sys
import types

from planspiel import checks, core
from planspiel.checks import temporal_integrity, temporal_report
from planspiel.scenarios import causal_reference, load


# ---------------------------------------------------------------- the external case

def anticipating(name="anticipating_causal_reference", declared_at=100):
    """causal_reference with one patient whose arrival - the first decision - is at minute 10 or 80 by a draw
    made at setup and declared effective at minute `declared_at`. With 100 the declared future decides the
    present; with 10 - the earliest minute the draw can act - the declaration is honest."""
    m = types.ModuleType(name)
    m.__dict__.update({k: getattr(causal_reference, k) for k in dir(causal_reference) if not k.startswith("__")})

    def initial_state(seed, patients=1, noise="keyed", scenario=None):
        sc = dict(scenario or causal_reference.SCENARIO)
        state = core.new_state(seed, sc, 400, noise=noise)
        pid = causal_reference._pid(1)
        state["patients"][pid] = {"id": pid, "index": 1, "x": None, "treated": None, "monitored": False,
                                  "hidden": {}, "adverse": None}
        late = core.keyed(state, "arrival_when", pid, at=declared_at) < 0.5
        core.schedule(state, 80 if late else 10, "arrival", priority=0, patient=pid)
        return core.first_moment(state, m)
    m.initial_state = initial_state
    sys.modules[name] = m
    return m


def first_decision(engine, seed, cut=None):
    if cut is None:
        return engine.initial_state(seed)["clock"]
    with core.perturb_future(cut):
        return engine.initial_state(seed)["clock"]


def test_a_first_decision_that_moves_from_80_to_10_before_the_cut_fails():
    """Unperturbed: the first decision at minute 80, none before the cut. Perturbed after the cut: at minute 10.
    Before, the check looked only at the unperturbed prefix, found nothing to compare, and passed."""
    engine = anticipating()
    seed = next(s for s in range(200) if first_decision(engine, s) == 80
                and any(first_decision(engine, s, cut) == 10 for cut in (20, 27, 40, 50, 55)))
    res = temporal_integrity(engine, [seed], cuts=(0.25, 0.5))
    assert res["status"] == "failed", temporal_report(res)
    assert any("0 before the cut in the unperturbed course, 1 in the perturbed" in f for f in res["failures"])


def test_the_same_scenario_with_an_honest_declaration_passes():
    """The same draw declared effective at minute 10, where it first acts: a cut before 10 replaces it, and both
    first decisions (10 or 80) lie after such a cut; a cut from 10 on keeps it."""
    engine = anticipating("honest_arrival_reference", declared_at=10)
    res = temporal_integrity(engine, range(20), cuts=(0.02, 0.25, 0.5))
    assert res["status"] == "passed" and res["failures"] == [] and res["not_tested"] == [], temporal_report(res)
    assert res["coverage"]["arrival_when"]["perturbed"] > 0 and res["coverage"]["arrival_when"]["kept"] > 0


# ---------------------------------------------------------------- the comparison of two prefixes

def entry(clock, deciders=("p1",), obs=1, action=0):
    return {"clock": clock, "observations": {d: {"seen": obs} for d in deciders},
            "actions": {d: {"do": action} for d in deciders}}


BASE = [entry(10), entry(20), entry(30)]


def differences(other, base=BASE, cut=35):
    return checks.prefix_differences([m for m in base if m["clock"] <= cut], [m for m in other if m["clock"] <= cut], cut)


def test_equal_prefixes_have_no_difference():
    assert differences([entry(10), entry(20), entry(30)]) == []
    assert differences([entry(10), entry(20), entry(30), entry(90, obs=7)]) == []      # after the cut: not compared


def test_an_inserted_decision_fails():
    found = differences([entry(10), entry(15), entry(20), entry(30)])
    assert len(found) == 1 and "3 before the cut in the unperturbed course, 4 in the perturbed" in found[0]


def test_a_deleted_decision_fails():
    found = differences([entry(10), entry(30)])
    assert len(found) == 1 and "3 before the cut in the unperturbed course, 2 in the perturbed" in found[0]


def test_an_inserted_decision_fails_when_the_unperturbed_prefix_is_empty():
    found = differences([entry(10)], base=[entry(80)], cut=50)
    assert len(found) == 1 and "0 before the cut in the unperturbed course, 1 in the perturbed" in found[0]


def test_a_reordered_decision_fails():
    base = [entry(10, ("p1",)), entry(20, ("p2",)), entry(30, ("p3",))]
    found = differences([entry(10, ("p2",)), entry(20, ("p1",)), entry(30, ("p3",))], base=base)
    assert found and "decision 1" in found[0] and "deciders" in found[0]


def test_a_decision_at_another_time_fails():
    found = differences([entry(10), entry(25), entry(30)])
    assert found and "decision 2" in found[0] and "minute 20" in found[0] and "minute 25" in found[0]


def test_another_observation_or_action_fails_and_is_named():
    assert any("observation of p1" in f for f in differences([entry(10), entry(20, obs=2), entry(30)]))
    assert any("action of p1" in f for f in differences([entry(10), entry(20, action=1), entry(30)]))


# ---------------------------------------------------------------- a course ended by the budget

def test_a_course_ended_by_the_budget_is_not_tested_never_passed():
    res = temporal_integrity(load("illness_x"), range(1), budget=2)
    assert res["status"] == "not tested", temporal_report(res)
    assert res["not_tested"] and all("budget" in why for why in res["not_tested"])
    assert "not tested" in temporal_report(res) and "budget" in temporal_report(res)


def test_a_complete_course_has_no_untested_cut():
    res = temporal_integrity(load("causal_reference"), range(2))
    assert res["status"] == "passed" and res["not_tested"] == []
