"""Checkpoint branches: the named regressions (the minimum set). Offline, the kernel
standing in for Gleitzeit (test_checkpoint_branches.CheckpointRunner): the placement and the target do not move
with a run's capacity; an intervention is applied to its target at decision k + 1, or the pair says it was not;
early, late and tied cuts; a cut inside a restored run; casts with several roles."""
import asyncio
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import test_checkpoint_branches as tcb  # noqa: E402

from forced_provenance import annotate  # noqa: E402
from planspiel import core  # noqa: E402
from planspiel.experiment import Experiment, branch_jobs, evaluate, intervention_jobs, requested_branches  # noqa: E402
from planspiel.scenarios import resolve  # noqa: E402


def _simulate(engine, start, agent, max_moments, first="admit", lineage=None, scenario=None):
    """test_checkpoint_branches.simulate, a cast (role -> agent) resolved per role."""
    results, state = {first: {"state": start, "scenario": scenario, "engine": tcb.engine_identity()}}, start
    if lineage is not None:
        results["lineage"] = lineage
        results[first]["origin"] = lineage["checkpoint_hash"]       # as resume records it
    for i in range(1, max_moments + 1):
        if state["done"]:
            break
        obs = engine.observations(state)
        n = state["decisions"] + 1
        actions = {}
        for p, o in obs.items():
            role = core.who(p, engine)["role"]
            a = agent[role] if isinstance(agent, dict) else agent
            actions[p] = resolve(engine, a, n, role, p)(o)
        state, _, record = core.step(state, actions, engine)
        annotate(record, agent, actions, engine)   # the provenance advance records
        results[f"due#{i}"] = __import__("forced_provenance").due_list(record)   # the due list, as due records it
        for j, actor in enumerate(record["decided"]):        # the decision results, as decide records them
            results[f"decide#{i}[{j}]"] = {"actor": actor, "action": record["proposed_actions"][actor]}
        results[f"advance#{i}"] = {"state": state, "record": record, "done": state["done"], "scenario": scenario}
    return tcb.FakeRun("completed" if state["done"] else "completed_with_warnings", results)


@pytest.fixture(autouse=True)
def cast_aware(monkeypatch):
    monkeypatch.setattr(tcb, "simulate", _simulate)


def run_pairs(exp, interventions=False):
    r = tcb.CheckpointRunner(exp)
    originals = [asyncio.run(r.world(c, a)) for c in exp.world_configs() for a in exp.agents_or_none()]
    jobs = (intervention_jobs(originals, exp.interventions) if interventions
            else branch_jobs(originals, exp.branching))
    pairs = []
    for j in jobs:
        br, full = asyncio.run(r.pair(j))
        pairs.append({**j, "branch": br, "full": full, "deterministic": True})
    return r, originals, pairs


def triage(**extra):
    return Experiment.model_validate({
        "name": "t", "scenario": "triage_desk", "seeds": [0], "worlds": {"patients": [2], "spacing_min": [0]},
        "agents": ["all_urgent"], "cast": {"doctor": "by_exam"}, "role": "triage",
        "branching": {"of_agents": ["all_urgent"], "depths": [0.5], "alternatives": ["by_pain"]}, **extra})


@pytest.mark.parametrize("limits", [None, {"run_tasks": 60}, {"run_tasks": 44}], ids=["default", "cap 60", "cap 44"])
def test_triage_desk_keeps_d_half_at_k_2_whatever_the_cap(limits):
    exp = triage(**({"limits": limits} if limits else {}), max_runs=20)
    r, (o,), pairs = run_pairs(exp)
    assert o["ok"] and o["moments"] == 3                    # round(0.5 * 3) = 2
    assert {p["k"] for p in pairs} == {2} and all(p["placement"]["depths"] == [0.5] for p in pairs)
    for p in pairs:
        assert p["branch"]["ok"] and p["full"]["ok"], (p["branch"]["incomplete"], p["full"]["incomplete"])
        assert p["branch"]["inherited_moments"] == 2 and p["branch"]["fresh_suffix"]
    ev = evaluate(r.rows, pairs, r.engine, True, {}, {}, requested=requested_branches(exp))
    # policy switches were requested, no intervention; the scenario has no oracle: exactly these two do not apply
    assert {c["id"] for c in ev["checks"] if c["status"] == "not applicable"} == {"e2_intervention_applied", "e7_oracle"}
    assert all(c["status"] == "passed" for c in ev["checks"]
               if c["check"].startswith("E2") and c["id"] != "e2_intervention_applied"), ev["checks"]


def causal(max_moments):
    return Experiment.model_validate({
        "name": "c", "scenario": "causal_reference", "seeds": [0], "worlds": {"patients": [4]},
        "agents": ["treat_none"], "max_moments": max_moments, "max_runs": 20,
        "interventions": {"of_agents": ["treat_none"], "depths": [0.5], "actions": [{"treat": True}],
                          "decider": "first"}})


@pytest.mark.parametrize("cap", [2, 1])
def test_causal_reference_keeps_k_2_and_target_p03_under_any_loop_cap(cap):
    r, (o,), pairs = run_pairs(causal(cap), interventions=True)
    (p,) = pairs
    assert p["k"] == 2 and p["decider"] == "p03" and p["placement"]["target"] == "p03"
    assert p["branch"]["ok"] and p["full"]["ok"]
    rec = p["branch"]["steps"][2]["record"]
    assert rec["decided"][0] == "p03" and rec["applied_actions"]["p03"] == {"treat": True}
    if cap == 1:                                   # the cut inside the original's chain of one-moment runs
        assert len(o["runs"]) == o["moments"] and p["branch"]["placement"]["owner_run"] == o["runs"][1]
    ev = evaluate(r.rows, pairs, r.engine, True, {}, {})
    applied = next(c for c in ev["checks"] if c["check"].startswith("E2 the intervention was applied"))
    assert applied["status"] == "passed"


def test_an_intervention_not_applied_is_never_reported_as_applied():
    r, (o,), pairs = run_pairs(causal(2), interventions=True)
    (p,) = pairs
    p["branch"]["steps"][2]["record"]["applied_actions"]["p03"] = {"treat": False}
    ev = evaluate(r.rows, pairs, r.engine, True, {}, {})
    applied = next(c for c in ev["checks"] if c["check"].startswith("E2 the intervention was applied"))
    assert applied["status"] == "failed" and "p03" in applied["failures"][0]


@pytest.mark.parametrize("per_run", [90, 3, 1])
def test_early_late_and_tied_cuts(per_run):
    exp = tcb.experiment(max_moments=per_run, max_runs=20,
                         branching={"of_agents": ["scan_now"], "depths": [0.01, 0.5, 0.51, 0.99],
                                    "alternatives": ["no_scan"]})
    r, (o, _), pairs = run_pairs(exp)
    n = o["moments"]
    ks = sorted({p["k"] for p in pairs})
    assert ks[0] == 1 and ks[-1] == n - 1                 # earliest and latest cut, never 0 or n
    tied = [p for p in pairs if 0.5 in p["depths"]]
    assert tied and all(0.51 in p["depths"] for p in tied) or round(0.51 * n) != round(0.5 * n)
    for p in pairs:
        assert p["branch"]["ok"] and p["full"]["ok"], p["branch"]["incomplete"]
        assert [s["record"]["resulting_state_hash"] for s in p["branch"]["steps"][:p["k"]]] == \
            [s["record"]["resulting_state_hash"] for s in o["steps"][:p["k"]]]
    ev = evaluate(r.rows, pairs, r.engine, True, {}, {}, requested=requested_branches(exp))
    assert {c["id"] for c in ev["checks"] if c["status"] == "not applicable"} == {"e2_intervention_applied", "e7_oracle"}
    assert all(c["status"] == "passed" for c in ev["checks"]
               if c["check"].startswith(("E1", "E2")) and c["id"] != "e2_intervention_applied"), \
        [c for c in ev["checks"] if c["status"] != "passed"]


def test_the_original_is_unchanged_by_its_branches():
    exp = tcb.experiment(max_moments=2, max_runs=20)
    r = tcb.CheckpointRunner(exp)
    o = tcb.original_of(r, exp)
    before = {rid: core.digest(r.store[rid]) for rid in o["runs"]}
    for j in branch_jobs([o], exp.branching):
        asyncio.run(r.pair(j))
    assert {rid: core.digest(r.store[rid]) for rid in o["runs"]} == before
