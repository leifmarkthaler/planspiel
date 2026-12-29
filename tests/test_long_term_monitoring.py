"""long_term_monitoring - the longitudinal ENGINE TEST case (placeholder numbers, no
clinical claim): the mechanisms the scenario-development review asked to be
shown - prescription vs intake, interactions without double counting,
delayed results, missed visits, exogenous keyed events, time integration,
always vs terminal invariants."""

import copy

import pytest

from planspiel import core
from planspiel.checks import check_scenario
from planspiel.scenarios import contract
from planspiel.scenarios import long_term_monitoring as sc

WEEK = sc.WEEK
RULES = sc.SCENARIO["interactions"]


def act(**kw):
    return {**sc.NO_CHANGE, **kw}


def advance_to(state, minute, action_for=lambda obs: act(follow_up_weeks=26)):
    """Step with a fixed action until the clock reaches `minute` or the world ends."""
    while not state["done"] and state["clock"] < minute:
        state = core.step(state, {k: action_for(o) for k, o in sc.observations(state).items()}, sc)[0]
    return state


def test_it_is_marked_as_an_engine_test():
    assert sc.SCENARIO["engine_test"] is True and "ENGINE TEST" in sc.SCENARIO["name"]
    assert "ENGINE TEST" in sc.prompt(sc.observe(sc.initial_state(1), "p1"))
    assert "not a clinical model" in sc.__doc__


def test_the_scenario_checks_pass():
    assert contract(sc) == []
    result = check_scenario(sc, range(8), [{}, {"patients": 2, "months": 18}, {"adherence": 0.0}])
    assert not any(result.values()), {k: v[:2] for k, v in result.items() if v}


def test_a_prescription_without_intake_gives_no_exposure():
    s = sc.initial_state(3, adherence=0.0)
    s = core.step(s, {"p1": act(start="drug_a", follow_up_weeks=26)}, sc)[0]
    s = advance_to(s, 20 * WEEK)
    p = s["patients"]["p1"]
    assert "drug_a" in p["prescriptions"] and p["exposure"]["drug_a"] == 0
    s = sc.initial_state(3, adherence=1.0)
    s = core.step(s, {"p1": act(start="drug_a", follow_up_weeks=26)}, sc)[0]
    s = advance_to(s, 20 * WEEK)
    assert s["patients"]["p1"]["exposure"]["drug_a"] == s["patients"]["p1"]["tally"]["weeks"] > 0


def test_a_stopped_drug_is_no_longer_taken():
    s = sc.initial_state(3, adherence=1.0)
    s = core.step(s, {"p1": act(start="drug_b", follow_up_weeks=4)}, sc)[0]
    while "drug_b" in s["patients"]["p1"]["prescriptions"]:     # the next contact stops it
        s = core.step(s, {"p1": act(stop="drug_b", follow_up_weeks=26)}, sc)[0]
    taken = s["patients"]["p1"]["exposure"]["drug_b"]
    assert taken > 0
    s = advance_to(s, 30 * WEEK)
    assert s["patients"]["p1"]["exposure"]["drug_b"] == taken


@pytest.mark.parametrize("action,category", [
    (act(start="drug_a"), "duplicate"),
    (act(stop="drug_c"), "invalid_parameter"),
    ({"start": "drug_a"}, None),                       # malformed: the form check (missing fields)
])
def test_duplicate_and_impossible_orders_are_recorded_as_invalid(action, category):
    s = sc.initial_state(3)
    s = core.step(s, {"p1": act(start="drug_a", follow_up_weeks=1)}, sc)[0]
    s = advance_to(s, 1)                             # the next contact
    _, _, record = core.step(s, {"p1": action}, sc)
    problem = record["invalid_actions"]["p1"]
    assert (problem["category"] == category) if category else isinstance(problem, str)


def test_self_medication_is_exposure_nobody_documents():
    """monitor_closely never prescribes drug C - yet patients with a high symptom score buy it."""
    found = 0
    for seed in range(30):
        final, records = core.run(sc.initial_state(seed), sc.POLICIES["monitor_closely"], sc)
        p = final["patients"]["p1"]
        assert not any(r["applied_actions"]["p1"] and r["applied_actions"]["p1"]["start"] == "drug_c"
                       for r in records)
        if p["exposure"]["drug_c"]:
            found += 1
            assert "drug_c" not in sc.observe(final, "p1")["prescriptions"]
    assert found >= 3


@pytest.mark.parametrize("exposed,expected", [
    (set(), (1.0, None)),
    ({"drug_c"}, (2.0, "drug_c")),
    ({"drug_a", "illness"}, (3.0, "drug_a_or_b_in_illness")),
    ({"drug_b", "illness"}, (3.0, "drug_a_or_b_in_illness")),
    ({"drug_a", "drug_b"}, (1.0, None)),
    ({"drug_a", "drug_b", "drug_c"}, (5.0, "drugs_abc")),            # not 2 x 5: nested, not multiplied
    ({"drug_a", "drug_b", "drug_c", "illness"}, (8.0, "drugs_abc_in_illness")),
    ({"drug_d", "illness"}, (1.0, None)),
])
def test_interactions_apply_only_under_their_conditions_and_are_not_double_counted(exposed, expected):
    assert sc.event_e_multiplier(exposed, RULES) == expected


def test_the_risk_is_per_week():
    p = sc.weekly_probability(0.002, 5.0)
    assert 0.0099 < p < 0.0100                      # 1 - exp(-0.01)


def test_a_result_is_fixed_at_collection_and_seen_only_after_release():
    s = sc.initial_state(3)
    s = core.step(s, {"p1": act(labs=True, follow_up_weeks=26)}, sc)[0]
    lab = s["patients"]["p1"]["labs"][0]
    assert s["clock"] >= 2 * 24 * 60                    # the next decision comes after the release
    assert lab["taken_at"] == 0 and lab["released_at"] == 2 * 24 * 60
    # before release, the clinic sees nothing of it
    before = copy.deepcopy(sc.initial_state(3))
    sc.apply(before, {"p1": act(labs=True, follow_up_weeks=26)})
    obs = sc.observe(before, "p1")
    assert obs["labs"] == [] and obs["labs_pending"] == 1
    assert before["patients"]["p1"]["labs"][0]["level_1"] == lab["level_1"]      # the value: fixed at collection


def test_exogenous_events_draw_no_counter_and_observing_changes_nothing():
    final, _ = core.run(sc.initial_state(4), sc.POLICIES["usual"], sc)
    streams = set(final["rng"])
    assert not any(k.startswith(("illness:", "attend:", "pain_report:")) for k in streams)
    before = core.digest(final)
    sc.observe(final, "p1")
    assert core.digest(final) == before


def test_illness_weeks_are_the_same_under_every_policy():
    weeks = {}
    for name, policy in sc.POLICIES.items():
        s, ill = sc.initial_state(9, months=24), set()
        while not s["done"]:
            s = core.step(s, {k: policy(o) for k, o in sc.observations(s).items()}, sc)[0]
        for w in range(1, s["weeks"] + 1):
            if core.keyed(s, "illness:p1", w) < sc.SCENARIO["illness_weekly_p"]:
                ill.add(w)
        weeks[name] = ill
    assert len({frozenset(v) for v in weeks.values()}) == 1 and weeks["usual"]


def test_a_missed_visit_brings_the_patient_back_later():
    for seed in range(40):
        final, records = core.run(sc.initial_state(seed, months=24), sc.POLICIES["monitor_closely"], sc)
        missed = [h for h in final["patients"]["p1"]["history"] if h["what"] == "missed visit"]
        if missed:
            assert final["patients"]["p1"]["tally"]["missed"] == len(missed)
            return
    pytest.fail("no missed visit in 40 seeds")


def test_outcomes_integrate_over_followed_time():
    final, _ = core.run(sc.initial_state(2, months=24), sc.POLICIES["usual"], sc)
    o, t = sc.outcome(final, "p1"), final["patients"]["p1"]["tally"]
    assert o["followed_weeks"] == final["weeks"] == 104
    assert 0 <= o["bp_in_target"] <= 1 and o["mean_symptom"] == round(t["symptom_sum"] / 104, 3)
    assert final["end"] == "horizon"


def test_always_and_terminal_invariants_are_separate():
    s = advance_to(sc.initial_state(2), 10 * WEEK)
    assert sc.invariants_always(s) == []
    assert sc.invariants(s)                          # terminal: not yet followed for the horizon
    final, _ = core.run(sc.initial_state(2), sc.POLICIES["usual"], sc)
    assert sc.invariants(final) == [] and sc.invariants_always(final) == []
    broken = copy.deepcopy(final)
    broken["patients"]["p1"]["labs"].append({"taken_at": 500, "released_at": 100, "level_1": 1, "level_2": 1})
    assert "before its specimen" in sc.invariants_always(broken)[0]


def test_the_world_is_long_enough_to_need_continuations():
    """max_moments 4 in an experiment: 24 months under close monitoring is many runs."""
    final, records = core.run(sc.initial_state(1, months=24), sc.POLICIES["monitor_closely"], sc)
    assert len(records) > 8


# ---------------------------------------------------------------- the review of 1d0d558

def test_one_drugs_intake_does_not_shift_with_another_prescription():
    """Intake is keyed by patient, drug and week - it was one sequential stream:
    starting a second drug shifted the first drug's weekly draws."""
    def drug_a_weeks(extra):
        s = sc.initial_state(6, adherence=0.5)
        s = core.step(s, {"p1": act(start="drug_a", follow_up_weeks=2)}, sc)[0]
        if extra:
            while "drug_b" not in s["patients"]["p1"]["prescriptions"]:
                s = core.step(s, {"p1": act(start="drug_b", follow_up_weeks=26)}, sc)[0]
        while not s["done"] and s["clock"] < 30 * WEEK:
            s = core.step(s, {k: act(follow_up_weeks=26) for k in sc.observations(s)}, sc)[0]
        return s["patients"]["p1"]["exposure"]["drug_a"]
    assert drug_a_weeks(False) == drug_a_weeks(True)


def test_effects_do_not_depend_on_the_order_drugs_are_iterated():
    import subprocess
    import sys
    code = ("from planspiel import core; from planspiel.scenarios import long_term_monitoring as c; "
            "print(core.digest([core.run(c.initial_state(s, months=24, adherence=1.0), c.POLICIES[p], c)[0] "
            "for s in range(6) for p in c.POLICIES]))")
    outs = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                           env={**__import__("os").environ, "PYTHONHASHSEED": str(h)}).stdout for h in (0, 1, 7)}
    assert len(outs) == 1


def test_baseline_labs_at_the_start_are_not_follow_up_monitoring():
    s = sc.initial_state(3, adherence=1.0)
    s = core.step(s, {"p1": act(start="drug_a", labs=True, follow_up_weeks=26)}, sc)[0]   # baseline only
    s = advance_to(s, 10 * WEEK)
    assert s["patients"]["p1"]["tally"]["monitoring"] == 1
    s = sc.initial_state(3, adherence=1.0)
    s = core.step(s, {"p1": act(start="drug_a", labs=True, follow_up_weeks=2)}, sc)[0]
    s = advance_to(s, 10 * WEEK, lambda o: act(labs=True, follow_up_weeks=26))           # labs in week 2
    assert s["patients"]["p1"]["tally"]["monitoring"] == 0


def test_abnormal_results_call_back_at_most_once_in_14_days():
    """Every result abnormal (threshold 0) and labs at every contact: without
    the guard the patient was called back every two days."""
    params = copy.deepcopy(sc.SCENARIO)
    params["abnormal"]["level_2"] = 0.0
    s = sc.initial_state(1, scenario=params)
    calls = []
    while not s["done"] and s["clock"] < 20 * WEEK:
        obs = sc.observations(s)
        calls += [s["clock"] for o in obs.values() if o["contact"] == "abnormal result call"]
        s = core.step(s, {k: act(labs=True, follow_up_weeks=1) for k in obs}, sc)[0]
    assert len(calls) >= 2
    assert min(b - a for a, b in zip(calls, calls[1:])) >= 14 * 24 * 60


def test_the_range_invariant_reports_instead_of_raising():
    final, _ = core.run(sc.initial_state(2), sc.POLICIES["usual"], sc)
    broken = copy.deepcopy(final)
    broken["patients"]["p1"]["hidden"]["true_level_1"] = 500
    assert sc.invariants_always(broken) == ["p1: level 1 500 out of range"]


@pytest.mark.parametrize("world", [{"patients": 0}, {"months": -3}, {"adherence": 1.5}, {"adherence": -0.5}])
def test_world_values_outside_their_range_are_refused(world):
    with pytest.raises(ValueError):
        sc.initial_state(1, **world)
    from pydantic import ValidationError
    from planspiel.experiment import Experiment
    if "adherence" in world and world["adherence"] == -0.5:
        return                                       # inside [-1, 1]: only initial_state knows -1 is special
    with pytest.raises(ValidationError, match="outside"):
        Experiment.model_validate({"name": "x", "scenario": "long_term_monitoring", "seeds": [1], "agents": ["usual"],
                                   "worlds": {k: [v] for k, v in world.items()}})
