"""S9b: two model dispatchers, one shared bay, a common objective (the packaged example `shared_bay`). Yielding the bay
can help the common objective - an older routine job held back so that a younger urgent one is served first - and
can hurt it - holding while nobody else needs the bay leaves it idle. Both shown by forcing legal actions through the
real advance from the same state, the other dispatcher and every later decision fixed. The allocation is the
longest wait, ties by a draw keyed on the job, never on a role; the order the answers arrive in changes nothing."""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))

from planspiel import core  # noqa: E402
from planspiel.experiment import Experiment, read_file  # noqa: E402
from planspiel.scenarios import deciding, load, policies  # noqa: E402

E = load("shared_bay")
HERE = os.path.dirname(__file__)


def cost(final):
    """The common objective: urgency-weighted turnaround over every job (lower is better)."""
    return sum(E.outcome(final, j)["weighted_min"] for j in E.subjects(final))


def finish(state, first, then="always"):
    """One moment with the given actions, then every later decision by `then` in both roles - the real advance."""
    state, obs, rec = core.step(copy.deepcopy(state), first, E)
    records = [rec]
    while not state["done"]:
        state, obs, rec = core.step(state, {k: policies(E, core.who(k, E)["role"])[then](o)
                                            for k, o in obs.items()}, E)
        records.append(rec)
    return state, records


def keys(state):
    by_role = {core.who(k, E)["role"]: k for k in state["pending"]}
    return by_role.get("north"), by_role.get("south")


# ---- the example declared ---------------------------------------------------------------------------------------------

def test_two_deciding_dispatchers_and_what_each_may_answer():
    assert deciding(E) == ["north", "south"]
    assert E.ACTIONS == {"north": {"choice": {"enum": ["dispatch", "hold"]}},
                         "south": {"choice": {"enum": ["dispatch", "hold"]}}}
    assert E.METRICS["weighted_min"]["better"] == "lower"


def test_a_dispatcher_sees_its_own_job_the_shared_board_and_the_objective_never_the_others_reply():
    state = E.initial_state(1, south_delay_min=10, bay_free_min=20)
    north, south = keys(state)
    obs = E.observe(state, north)
    assert set(obs) == {"time_min", "my_job", "other_job", "bay_free", "objective"}
    assert obs["my_job"]["urgency"] == "routine" and obs["other_job"]["urgency"] == "urgent"
    assert "choice" not in str(obs) and "dispatch" not in str({k: v for k, v in obs.items() if k != "objective"})


# ---- the trade-off: forced legal actions through the real advance ----------------------------------------------------

def test_yielding_helps_the_common_objective_when_an_older_routine_job_meets_a_younger_urgent_one():
    """At minute 20 the bay frees: north's routine job has waited 20, south's urgent one 10. Longest wait would serve
    the routine job first; north holding lets the urgent one go first."""
    state = E.initial_state(1, south_delay_min=10, bay_free_min=20)
    assert state["clock"] == 20
    north, south = keys(state)
    held, rec_h = finish(state, {north: {"choice": "hold"}, south: {"choice": "dispatch"}})
    sent, rec_d = finish(state, {north: {"choice": "dispatch"}, south: {"choice": "dispatch"}})
    assert rec_h[0]["allocations"][0]["patient"] == "s1" and rec_d[0]["allocations"][0]["patient"] == "n1"
    assert cost(held) < cost(sent)
    assert (cost(held), cost(sent)) == (130, 200)


def test_yielding_hurts_when_nobody_else_needs_the_bay():
    """At minute 0 only north's routine job is there; south's urgent job comes at 10. Holding leaves the bay idle."""
    state = E.initial_state(1, south_delay_min=10, bay_free_min=0)
    assert state["clock"] == 0
    north, south = keys(state)
    assert south is None
    held, _ = finish(state, {north: {"choice": "hold"}})
    sent, _ = finish(state, {north: {"choice": "dispatch"}})
    assert cost(held) > cost(sent)
    assert (cost(held), cost(sent)) == (150, 100)


def test_the_order_answers_arrive_in_changes_nothing():
    state = E.initial_state(1, south_delay_min=10, bay_free_min=20)
    north, south = keys(state)
    forward = {north: {"choice": "dispatch"}, south: {"choice": "dispatch"}}
    backward = {south: {"choice": "dispatch"}, north: {"choice": "dispatch"}}
    a, _, ra = core.step(copy.deepcopy(state), forward, E)
    b, _, rb = core.step(copy.deepcopy(state), backward, E)
    assert core.digest(a) == core.digest(b) and core.canonical(ra) == core.canonical(rb)


def test_a_tie_is_broken_by_a_draw_keyed_on_the_job_not_on_a_role():
    """Equal waits: the winner is the job with the lower keyed draw - the same whichever role owns it."""
    for seed in range(6):
        state = E.initial_state(seed, south_delay_min=0, bay_free_min=0)
        north, south = keys(state)
        out, _, rec = core.step(copy.deepcopy(state), {north: {"choice": "dispatch"},
                                                       south: {"choice": "dispatch"}}, E)
        want = min(("n1", "s1"), key=lambda j: core.keyed(state, "tie", j))
        assert rec["allocations"][0]["patient"] == want
    assert E.ALLOCATION_RULE.startswith("longest wait") and "role" in E.ALLOCATION_RULE


def test_a_rejected_answer_is_a_hold():
    state = E.initial_state(1, south_delay_min=10, bay_free_min=20)
    north, south = keys(state)
    none, _, rec = core.step(copy.deepcopy(state), {north: None, south: {"choice": "dispatch"}}, E)
    hold, _, rec2 = core.step(copy.deepcopy(state), {north: {"choice": "hold"}, south: {"choice": "dispatch"}}, E)
    assert rec["allocations"] == rec2["allocations"]


# ---- the scenario's contract and the experiment file -----------------------------------------------------------------

@pytest.mark.parametrize("policy", ["always", "yield_to_urgent"])
def test_every_world_ends_with_every_job_served(policy):
    for seed in range(3):
        for world in ({}, {"south_delay_min": 0, "bay_free_min": 0}, {"jobs": 3}):
            state = E.initial_state(seed, **world)
            obs = E.observations(state)
            while not state["done"]:
                state, obs, _ = core.step(state, {k: policies(E, core.who(k, E)["role"])[policy](o)
                                                  for k, o in obs.items()}, E)
            final = state
            assert final["done"] and all(E.outcome(final, j)["served"] for j in E.subjects(final))
            assert E.invariants(final) == []


def test_the_example_experiment_runs_two_model_dispatchers():
    exp = Experiment.model_validate(read_file(os.path.join(HERE, "..", "experiments", "shared-bay.yaml")))
    assert exp.scenario == "shared_bay" and exp.role == "north"
    cast = exp.cast_of(exp.agents[0])
    assert all(":" in agent for agent in cast.values())          # both dispatchers are models


# ---- the objective through the horizon (S9b correction) -------------------------------------------------------------

H = 480


def terms(final):
    return {j: (E.outcome(final, j)["weighted_min"], E.outcome(final, j)["served"]) for j in E.subjects(final)}


def run_cast(world, north, south, seed=1):
    """Every decision by the given functions (an observation -> an answer, or None for a rejected answer)."""
    state = E.initial_state(seed, **world)
    obs = E.observations(state)
    while not state["done"]:
        state, obs, _ = core.step(state, {k: (north if core.who(k, E)["role"] == "north" else south)(o)
                                          for k, o in obs.items()}, E)
    return state


HOLD = lambda o: {"choice": "hold"}          # noqa: E731
SEND = lambda o: {"choice": "dispatch"}      # noqa: E731
REJECT = lambda o: None                      # noqa: E731


@pytest.mark.parametrize("north, south", [(HOLD, HOLD), (REJECT, REJECT), (HOLD, REJECT)])
def test_nobody_dispatching_counts_every_job_through_the_horizon(north, south):
    final = run_cast({}, north, south)
    assert final["clock"] == H
    assert terms(final) == {"n1": (480, False), "s1": (4 * 470, False)}
    assert cost(final) == 2360
    assert all(E.outcome(final, j)["wait_min"] is None for j in ("n1", "s1"))


def test_one_holding_for_ever_against_both_dispatching():
    world = {"bay_free_min": 0}
    held = run_cast(world, HOLD, SEND)
    sent = run_cast(world, SEND, SEND)
    assert terms(held) == {"n1": (480, False), "s1": (40, True)} and cost(held) == 520
    assert terms(sent) == {"n1": (20, True), "s1": (80, True)} and cost(sent) == 100


def test_a_service_crossing_the_horizon_counts_through_it_and_stays_unfinished():
    final = run_cast({"bay_free_min": 455}, SEND, SEND)
    assert terms(final) == {"n1": (475, True), "s1": (4 * 470, False)} and cost(final) == 2355
    s1 = final["jobs"]["s1"]
    assert s1["start"] == 475 and s1["end"] is None                 # never a completion time it did not have
    assert E.outcome(final, "s1")["wait_min"] == 465


def test_a_completion_exactly_at_the_horizon_is_a_completion():
    final = run_cast({"bay_free_min": 460}, SEND, SEND)
    assert final["jobs"]["n1"]["end"] == H
    assert terms(final)["n1"] == (480, True)
    assert terms(final)["s1"] == (4 * 470, False)


@pytest.mark.parametrize("delay", [480, 490])
def test_a_job_arriving_at_or_after_the_horizon_contributes_nothing(delay):
    final = run_cast({"south_delay_min": delay, "bay_free_min": 0}, SEND, SEND)
    assert terms(final) == {"n1": (20, True), "s1": (0, False)}
    assert E.outcome(final, "s1")["wait_min"] is None


def test_the_objective_and_its_cutoff_are_in_every_dispatchers_instructions():
    state = E.initial_state(1)
    for key in state["pending"]:
        role = core.who(key, E)["role"]
        obs = E.observe(state, key)
        text = E.prompt(obs, role)
        for words in ("minute 480", "until the end of service", "4 for an urgent job"):
            assert words in obs["objective"] and words in text
    assert "480" in E.METRICS["weighted_min"]["doc"]
