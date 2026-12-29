"""The batch runner's parts that need no Gleitzeit: the experiment description,
switching policies, the checks."""

import pytest
from pydantic import ValidationError

from planspiel import core
from planspiel.experiment import (Experiment, invariants_check, outcome_lines, outcomes, playback_check,
                                  world_id, world_of)
from planspiel.scenarios import illness_y, contract, load, policies
from planspiel.scenarios import illness_x as engine
from planspiel.scenarios.illness_x_policies import POLICIES, resolve

SCENARIOS = ["illness_x", "illness_y"]


def test_the_matrix():
    e = Experiment.model_validate({"name": "x", "seeds": {"start": 0, "stop": 2},
                                   "worlds": {"patients": [1, 2], "spacing_min": [30, 0], "scan_2_units": [1]},
                                   "agents": ["scan_now"]})
    configs = e.world_configs()
    assert len(configs) == 2 * 3                    # one patient: spacing 0 is left out
    # a file name in the archive - unchanged from before the runner knew WORLD
    assert world_id(configs[0], "ollama:qwen3.5:4b", engine.WORLD) == "s0-p1-sp30-u1-ollama_qwen3.5_4b"
    assert world_of(configs[0]) == {"patients": 1, "spacing_min": 30, "scan_2_units": 1}


def test_an_axis_left_out_takes_its_default():
    e = Experiment.model_validate({"name": "x", "seeds": [3], "agents": ["scan_now"]})
    assert e.scenario == "illness_x"
    assert e.world_configs() == [{"seed": 3, "patients": 1, "spacing_min": 30, "scan_2_units": 1}]


def test_another_scenario_gets_its_own_axes_and_agents():
    e = Experiment.model_validate({"name": "x", "scenario": "illness_y", "seeds": [0, 1],
                                   "worlds": {"patients": [2], "spacing_min": [0]},
                                   "agents": ["test_first", "scan_all"]})
    assert len(e.world_configs()) == 2 and e.engine() is illness_y


@pytest.mark.parametrize("bad", [
    {"worlds": {"scanners": [1]}},                                 # an axis the scenario lacks
    {"worlds": {"patients": ["two"]}},                             # wrong type
    {"worlds": {"patients": [True]}},                              # a bool is not an int here
    {"worlds": {"patients": []}},
    {"agents": ["scan_now"]},                                       # illness_x' policy, not this one's
    {"branching": {"of_agents": ["test_first"], "alternatives": ["guess"]}},
    {"scenario": "no_such_scenario"},
])
def test_an_experiment_the_scenario_cannot_run_is_refused(bad):
    with pytest.raises(ValidationError):
        Experiment.model_validate({"name": "x", "scenario": "illness_y", "seeds": [1], "agents": ["test_first"],
                                   **bad})


def test_a_scenario_without_the_batch_declarations_is_refused():
    import types
    bare = types.ModuleType("bare")
    assert "no WORLD (its world axes)" in contract(bare) and "no METRICS (the meaning of outcome()'s fields)" in contract(bare)
    bare.WORLD = {"seed": {"type": "int", "default": 0}, "n": {"type": "int", "default": "1"}}
    bare.METRICS = {"x": {"kind": "score", "better": "up"}}
    found = " | ".join(contract(bare))
    for part in ("axis 'seed'", "default '1' is not int", "kind 'score'", "better 'up'"):
        assert part in found


@pytest.mark.parametrize("name", SCENARIOS)
def test_every_packaged_scenario_declares_its_outcomes(name):
    """METRICS covers outcome() exactly - a new field cannot go unreported."""
    sc = load(name)
    assert contract(sc) == []
    for seed in range(15):
        final, _ = core.run(sc.initial_state(seed, patients=2, spacing_min=0), next(iter(policies(sc).values())), sc)
        for pid in final["patients"]:
            assert set(sc.outcome(final, pid)) == set(sc.METRICS)
            assert all(i["kind"] for i in sc.timeline(final, pid))


def _world(sc, seed, policy, **world):
    start = sc.initial_state(seed, **world)
    state, obs, steps = start, sc.observations(start), []
    while not state["done"]:
        state, obs, record = core.step(state, {p: policy(o) for p, o in obs.items()}, sc)
        steps.append({"record": record, "state": state})
    return {"id": f"s{seed}", "start": start, "steps": steps, "final_hash": core.digest(state),
            "method": "original", "ok": True}


@pytest.mark.parametrize("name", SCENARIOS)
def test_the_checks_and_the_outcome_table_for_every_scenario(name):
    """The runner's checks and its report, without Gleitzeit, for each scenario."""
    sc = load(name)
    rows = []
    for agent, policy in policies(sc).items():
        for seed in range(6):
            row = _world(sc, seed, policy, patients=2, spacing_min=0)
            assert playback_check(row, sc) is None and invariants_check(row, sc) is None
            rows.append({"config": {}, **row, "agent": agent})     # a configuration, empty as before (S12 G6)
    table = outcomes(rows, sc)
    assert {t["agent"] for t in table} == set(policies(sc))
    reported = {t["metric"] for t in table}
    assert reported == {k for k, m in sc.METRICS.items() if m["kind"] != "label"}
    first = [t["safety"] for t in table if t["agent"] == table[0]["agent"]]
    assert first == sorted(first, reverse=True)                    # safety measures first
    assert all(t["patients"] == 12 for t in table)
    assert "| Agent | Measure |" in "\n".join(outcome_lines(table))


def test_a_broken_invariant_is_reported():
    """In a recorded state (the runtime invariant) and in the records only - a
    double booking whose bookings have long left the state (the history)."""
    row = _world(engine, 5, POLICIES["scan_now"], patients=2, spacing_min=0)
    with_booking = next(s for s in row["steps"] if s["state"]["resources"]["scan_2"]["bookings"])
    bookings = with_booking["state"]["resources"]["scan_2"]["bookings"]
    bookings.append(dict(bookings[0]))                             # a second scan in the same slot
    assert "booked twice at once" in invariants_check(row, engine)
    row = _world(engine, 5, POLICIES["scan_now"], patients=2, spacing_min=0)
    allocs = [a for s in row["steps"] for a in s["record"]["allocations"]]
    assert all(not s["state"]["resources"]["scan_2"]["bookings"] for s in row["steps"][-1:])   # pruned at the end
    first = next(s["record"] for s in row["steps"] if s["record"]["allocations"])
    first["allocations"].append({**allocs[0], "booking": "scan_2:99", "patient": "x"})   # same unit, same slot
    found = invariants_check(row, engine)
    assert "resource history" in found and "booked twice at once (history)" in found


@pytest.mark.parametrize("bad", [{"agents": ["guess"]}, {"agents": []},
                                 {"branching": {"of_agents": ["scan_now"], "depths": [1.5]}}])
def test_a_wrong_experiment_is_refused(bad):
    with pytest.raises(ValidationError):
        Experiment.model_validate({"name": "x", "seeds": [1], "agents": ["scan_now"], **bad})


def test_a_switching_policy_equals_a_branch():
    """A>B@k from the start = the original up to k, then a branch with B."""
    start = engine.initial_state(4)
    state, obs, n = start, engine.observations(start), 0
    while not state["done"]:
        n += 1
        state, obs, _ = core.step(state, {p: resolve("scan_now>no_scan@3", n)(o) for p, o in obs.items()}, engine)
    original = engine.initial_state(4)
    o_obs = engine.observations(original)
    for _ in range(3):
        original, o_obs, _ = core.step(original, {p: POLICIES["scan_now"](x) for p, x in o_obs.items()}, engine)
    branched, _ = core.run(original, POLICIES["no_scan"], engine)
    assert core.digest(branched) == core.digest(state)


def test_the_checks_on_a_recorded_world():
    start = engine.initial_state(5, patients=2, spacing_min=0)
    state, obs, steps = start, engine.observations(start), []
    while not state["done"]:
        state, obs, record = core.step(state, {p: POLICIES["scan_now"](o) for p, o in obs.items()}, engine)
        steps.append({"record": record, "state": state})
    row = {"id": "w", "start": start, "steps": steps, "final_hash": core.digest(state), "config": {"patients": 2}}
    assert playback_check(row, engine) is None and invariants_check(row, engine) is None
    steps[2]["record"]["applied_actions"] = {"p1": {"action": "discharge"}, "p2": {"action": "discharge"}}
    assert "replays to another state" in playback_check(row, engine)


def test_both_moment_caps_only_tighten():
    """Superseded 0.5.4 rule (max_moments above gleitzeit_max_moments refused): since 0.5.5 a run holds the capacity
    computed for its cast and world (planspiel.capacity), and both fields are caps that only tighten it - a
    max_moments of 200 is accepted and the run holds at most 90 (MAX_MOMENTS), a secondary cap of 2 holds 2."""
    e = Experiment.model_validate({"name": "x", "seeds": [1], "agents": ["scan_now"], "max_moments": 200})
    assert e.capacity_world("scan_now", 1, {})["K"] == 90
    e = Experiment.model_validate({"name": "x", "seeds": [1], "agents": ["scan_now"], "gleitzeit_max_moments": 2})
    assert e.capacity_world("scan_now", 1, {})["K"] == 2
