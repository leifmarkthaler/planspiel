"""S11b: two small examples for the package, written for it.

two_job_queue           two jobs, one server: when both wait at once a dispatcher chooses which is served first; the
                        other waits. Cost: each job's weight times its completion minute, summed.
information_acquisition a subject may carry Factor A (hidden). The decider may buy Test 1 (a cost, a delay; it
                        reveals Factor A), treat (a cost) or release (a larger cost if Factor A is present).

Everything is shown through the real kernel (core.step): states, legal decisions, contrasting actions and their cost
totals; what is hidden before Test 1 and revealed after it. Scripted policies reproduce each example; a model agent
builds the same graph shape. Nothing here says how well a real model chooses."""
import copy
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))

from planspiel import core, workflow  # noqa: E402
from planspiel.scenarios import deciding, load, policies, subjects  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
Q = load("two_job_queue")
I = load("information_acquisition")


def step(engine, state, actions):
    return core.step(copy.deepcopy(state), actions, engine)


def finish(engine, state, policy_name):
    role = deciding(engine)[0]
    pol = policies(engine, role)[policy_name]
    obs, records = engine.observations(state), []
    while not state["done"]:
        state, obs, rec = core.step(state, {k: pol(o) for k, o in obs.items()}, engine)
        records.append(rec)
    return state, records


def total(engine, final):
    return sum(engine.outcome(final, s)["cost"] for s in subjects(engine, final))


# ---- the two-job queue -----------------------------------------------------------------------------------------------

def test_the_queue_declares_one_dispatcher_choosing_a_waiting_job():
    assert deciding(Q) == ["dispatcher"]
    assert Q.ACTIONS == {"dispatcher": {"serve": {"enum": ["j1", "j2"]}}}
    assert Q.DISPLAY["label"] == "two-job queue" and Q.DISPLAY["label"] not in json.dumps(Q.initial_state(0))


def test_both_jobs_waiting_at_once_is_one_decision_seeing_both_jobs():
    state = Q.initial_state(0)
    assert state["pending"] == ["dispatcher:desk"] and state["clock"] == 0
    obs = Q.observe(state, "dispatcher:desk")
    assert {j["job"] for j in obs["waiting"]} == {"j1", "j2"}
    assert {(j["job"], j["minutes"], j["weight"]) for j in obs["waiting"]} == {("j1", 30, 1), ("j2", 10, 3)}


@pytest.mark.parametrize("first, order, completions, cost", [
    ("j1", ["j1", "j2"], {"j1": 30, "j2": 40}, 30 * 1 + 40 * 3),
    ("j2", ["j2", "j1"], {"j2": 10, "j1": 40}, 10 * 3 + 40 * 1),
])
def test_the_order_chosen_is_the_order_served_and_its_cost(first, order, completions, cost):
    state = Q.initial_state(0)
    final, _, rec = step(Q, state, {"dispatcher:desk": {"serve": first}})
    while not final["done"]:
        final, _, _ = core.step(final, {}, Q)
    assert [a["patient"] for a in rec["allocations"]] == order       # the step's record: the chosen job, then the other
    assert sorted(("j1", "j2"), key=lambda j: final["jobs"][j]["start"]) == order   # finished bookings leave the state
    assert {j: Q.outcome(final, j)["completion_min"] for j in ("j1", "j2")} == completions
    assert total(Q, final) == cost and sorted(subjects(Q, final)) == ["j1", "j2"]
    assert all(Q.outcome(final, j)["done"] for j in ("j1", "j2")) and Q.invariants(final) == []


def test_without_contention_nobody_decides_and_both_jobs_are_served_in_arrival_order():
    final = Q.initial_state(0, j2_arrival=20)
    while not final["done"]:
        final, _, _ = core.step(final, {}, Q)
    assert final["decisions"] == 0
    assert {j: Q.outcome(final, j)["completion_min"] for j in ("j1", "j2")} == {"j1": 30, "j2": 40}
    assert total(Q, final) == 30 + 3 * (40 - 0)


def test_a_rejected_answer_serves_the_first_job_by_id_and_is_recorded():
    state = Q.initial_state(0)
    final, _, rec = step(Q, state, {"dispatcher:desk": {"serve": "j9"}})
    assert "dispatcher:desk" in rec["invalid_actions"]
    assert [a["patient"] for a in rec["allocations"]] == ["j1", "j2"]


@pytest.mark.parametrize("policy, cost", [("first_come", 150), ("shortest_first", 70), ("weighted_shortest_first", 70)])
def test_the_scripted_policies_reproduce_their_costs(policy, cost):
    final, records = finish(Q, Q.initial_state(0), policy)
    assert total(Q, final) == cost and len(records) == 1


def test_the_weighted_rule_can_differ_from_shortest_first():
    world = {"j1_minutes": 20, "j1_weight": 4, "j2_minutes": 10, "j2_weight": 1}
    s, _ = finish(Q, Q.initial_state(0, **world), "shortest_first")
    w, _ = finish(Q, Q.initial_state(0, **world), "weighted_shortest_first")
    assert total(Q, w) < total(Q, s)


# ---- information acquisition -----------------------------------------------------------------------------------------

def seed_with(present):
    return next(s for s in range(200) if I.initial_state(s)["subjects"]["s1"]["hidden"]["factor_a"] is present)


def test_the_decider_sees_the_costs_and_the_prevalence_never_factor_a():
    for present in (True, False):
        state = I.initial_state(seed_with(present))
        obs = I.observe(state, "decider:desk/s1")
        assert set(obs) == {"subject", "time_min", "prevalence", "test_1", "costs"}
        assert obs["test_1"] == "not done" and "factor_a" not in json.dumps(obs)
    assert I.ACTIONS == {"decider": {"choice": {"enum": ["test", "treat", "release"]}}}


@pytest.mark.parametrize("present", [True, False])
def test_test_1_reveals_factor_a_after_its_delay_at_its_cost(present):
    state = I.initial_state(seed_with(present))
    state, obs, rec = step(I, state, {"decider:desk/s1": {"choice": "test"}})
    assert state["clock"] == 30 and rec["applied_actions"]["decider:desk/s1"] == {"choice": "test"}
    assert obs["decider:desk/s1"]["test_1"] == ("positive" if present else "negative")
    act = "treat" if present else "release"
    final, _, _ = step(I, state, {"decider:desk/s1": {"choice": act}})
    assert final["done"] and I.outcome(final, "s1")["cost"] == (1 + 3 if present else 1)


@pytest.mark.parametrize("present, choice, cost", [
    (True, "treat", 3), (True, "release", 10), (False, "treat", 3), (False, "release", 0)])
def test_skipping_test_1_costs_the_action_alone(present, choice, cost):
    final, _, _ = step(I, I.initial_state(seed_with(present)), {"decider:desk/s1": {"choice": choice}})
    assert final["done"] and I.outcome(final, "s1")["cost"] == cost and not I.outcome(final, "s1")["tested"]


def test_a_second_test_is_refused_and_not_charged():
    state = I.initial_state(seed_with(True))
    state, _, _ = step(I, state, {"decider:desk/s1": {"choice": "test"}})
    again, _, rec = step(I, state, {"decider:desk/s1": {"choice": "test"}})
    assert "decider:desk/s1" in rec["invalid_actions"] and not again["done"]
    final, _, _ = step(I, again, {"decider:desk/s1": {"choice": "treat"}})
    assert I.outcome(final, "s1")["cost"] == 4


@pytest.mark.parametrize("policy", ["treat_all", "release_all", "test_then_act"])
def test_the_scripted_policies_reproduce_and_end(policy):
    for present in (True, False):
        final, records = finish(I, I.initial_state(seed_with(present)), policy)
        want = {"treat_all": 3, "release_all": 10 if present else 0, "test_then_act": 4 if present else 1}[policy]
        assert final["done"] and total(I, final) == want


def test_factor_a_is_drawn_per_subject_and_seed_at_the_prevalence():
    shares = [I.initial_state(s, subjects=20)["subjects"] for s in range(20)]
    rate = sum(v["hidden"]["factor_a"] for sub in shares for v in sub.values()) / 400
    assert 0.2 < rate < 0.4
    a, b = I.initial_state(3, subjects=2), I.initial_state(3, subjects=2)
    assert a == b


# ---- model use, entry points and documentation -------------------------------------------------------------------------

@pytest.mark.parametrize("scenario, world", [("two_job_queue", {}), ("information_acquisition", {})])
def test_a_model_agent_builds_the_graph_with_the_declared_form(scenario, world):
    engine = load(scenario)
    role = deciding(engine)[0]
    d = workflow.encounter.to_dict(0, "ollama:qwen-synthetic:1b", scenario=scenario, world=world)
    text = json.dumps(d)
    assert f'"model-s{len(role)}-{role}"' in text and "qwen-synthetic:1b" in text
    state = engine.initial_state(0)
    key = state["pending"][0]
    assert engine.prompt(engine.observe(state, key), role)


def test_the_documented_offline_reproduction_runs():
    with open(os.path.join(ROOT, "docs", "examples.md")) as f:
        blocks = re.findall(r"```python\n(.*?)```", f.read(), flags=re.S)
    assert len(blocks) >= 2
    for code in blocks:
        exec(compile(code, "docs/examples.md", "exec"), {})


def test_the_example_experiment_files_validate():
    from planspiel.experiment import Experiment, read_file
    for name, scenario in (("two-job-queue.yaml", "two_job_queue"),
                           ("information-acquisition.yaml", "information_acquisition")):
        e = Experiment.model_validate(read_file(os.path.join(ROOT, "experiments", name)))
        assert e.scenario == scenario
