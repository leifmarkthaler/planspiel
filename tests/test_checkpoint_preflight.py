"""Checkpoint branches: every segment of a branch verified before anything depends on it. Offline, the stand-in service with the packaged task functions;
injected service answers are the tests' claims. Under loop cap 1 the branch of causal_reference (k = 2, target p03)
is two segments - a fault in the first must stop before its continuation is submitted; a fault in the later one
before the full rerun. A missing decision task is missing evidence; a scenario with an empty map at a moment
expects none there. A readback or verification that does not answer stops the pair, keeping the ids."""
import asyncio
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from service_stand_in import causal, original, triage  # noqa: E402

from planspiel.experiment import branch_jobs, intervention_jobs  # noqa: E402

FAULTS = {
    "reused": lambda r, run: run.tasks["advance#1"].__setitem__("reused_from", "earlier"),
    "unsealed": lambda r, run: r.block.add(run.workflow_id),
    "missing step": lambda r, run: run.tasks.pop("advance#1"),
    "missing decision": lambda r, run: [run.tasks.pop(n) for n in list(run.tasks)
                                        if __import__("planspiel.names", fromlist=["x"]).decision_instance(n)],
    "link": lambda r, run: run.results["advance#1"]["record"].__setitem__("previous_state_hash", "wrong"),
}
FIRST_ONLY = {"not forced": lambda r, run: run.results["advance#1"]["record"]["agents"]["p03"]
              .__setitem__("kind", "scripted")}


def pair_with(cap, fault, segment):
    r, o = original(causal(cap))
    (j,) = intervention_jobs([o], r.exp.interventions, [])
    branched = []

    def mutate(kind, run):
        if kind == "branch" or branched:
            branched.append(kind)
            if fault and len(branched) == segment:
                {**FAULTS, **FIRST_ONLY}[fault](r, run)
    r.mutate = mutate
    n = len(r.sent)
    br, full = asyncio.run(r.pair(j))
    return r, o, br, full, [k for _, k, _ in r.sent[n:]]


@pytest.mark.parametrize("cap", [1, 2])
def test_a_valid_branch_runs_every_segment_and_the_rerun(cap):
    r, o, br, full, kinds = pair_with(cap, None, 1)
    assert br["ok"] and full["ok"] and kinds[0] == "branch" and "initial" in kinds


@pytest.mark.parametrize("fault", list(FAULTS) + list(FIRST_ONLY))
@pytest.mark.parametrize("cap", [1, 2])
def test_a_fault_in_the_first_segment_stops_before_any_continuation(cap, fault):
    r, o, br, full, kinds = pair_with(cap, fault, 1)
    assert kinds == ["branch"], (fault, kinds, br.get("incomplete"))
    assert not br["ok"] and br["runs"] and "not started" in full["incomplete"]


@pytest.mark.parametrize("fault", list(FAULTS))
def test_a_fault_in_a_later_segment_stops_before_the_rerun(fault):
    r, o, br, full, kinds = pair_with(1, fault, 2)
    assert kinds == ["branch", "continuation"], (fault, kinds)
    assert not br["ok"] and len(br["runs"]) == 2 and "not started" in full["incomplete"]


@pytest.mark.parametrize("cap", [1, 8])
def test_an_empty_map_at_a_moment_expects_no_decision_task(cap):
    """triage_desk: at the doctor's moments the triage map is empty - no decision instance is missing there."""
    r, o = original(triage(cap, branching={"of_agents": ["all_urgent"], "depths": [0.5], "alternatives": ["by_pain"]}))
    for j in branch_jobs([o], r.exp.branching, []):
        br, full = asyncio.run(r.pair(j))
        assert br["ok"] and full["ok"], br.get("incomplete")


@pytest.mark.parametrize("where", ["readback", "verification"])
@pytest.mark.parametrize("cap", [1, 2])
def test_an_unanswered_readback_or_verification_stops_the_pair_and_keeps_the_ids(cap, where):
    r, o = original(causal(cap))
    (j,) = intervention_jobs([o], r.exp.interventions, [])
    read, seals = r._sources, r._seals

    async def sources(ids):
        if where == "readback" and any(i not in o["runs"] for i in ids):
            raise TimeoutError("no readback result")
        return await read(ids)

    async def verify(ids):
        if where == "verification" and any(i not in o["runs"] for i in ids):
            raise TimeoutError("no verification result")
        return await seals(ids)
    r._sources, r._seals = sources, verify
    n = len(r.sent)
    br, full = asyncio.run(r.pair(j))                     # returns: nothing escapes the pair
    kinds = [k for _, k, _ in r.sent[n:]]
    assert kinds == ["branch"] and not br["ok"] and br["runs"]
    assert "TimeoutError" in br["incomplete"] and "not started" in full["incomplete"]


# ---------------------------------------------------------------- the bound key set on both sides


def reorder_case(rule, reverse, doctors):
    """triage_desk, two simultaneous arrivals, a model triage (its answers stood in by patient), the doctor's
    discharge_all intervened at depth 0.25 (k = 1) with admit. With `reverse`, the rerun's triage makes p2
    immediate: at decision 2 the rerun's due doctor keys differ from the original's."""
    from unittest.mock import patch
    from service_stand_in import experiment
    from planspiel.scenarios import resolve as real
    e = experiment(scenario="triage_desk", agents=["discharge_all"], role="doctor",
                   cast={"triage": "ollama:qwen-synthetic:1b"}, seeds=[0],
                   worlds={"patients": [2], "doctors": [doctors], "spacing_min": [0]}, max_moments=8, max_runs=6,
                   interventions={"of_agents": ["discharge_all"], "depths": [0.25],
                                  "actions": [{"disposition": "admit"}], "decider": rule})
    state = {"rerun": False}

    def answer(engine, spec, decision, role=None, actor=None):
        if role != "triage":
            return real(engine, spec, decision, role, actor)
        cat = "immediate" if reverse and state["rerun"] and actor.endswith("/p2") else "urgent"
        return lambda obs: {"category": cat}
    with patch("planspiel.scenarios.resolve", answer):
        r, o = original(e)
        (j,) = intervention_jobs([o], e.interventions, [])
        state["rerun"] = True
        br, full = asyncio.run(r.pair(j))
    return j, br, full


def forced(world, k):
    return sorted(a for a, p in world["steps"][k]["record"]["agents"].items() if p.get("kind") == "forced")


@pytest.mark.parametrize("doctors", [1, 2])
@pytest.mark.parametrize("rule", ["first", "all"])
@pytest.mark.parametrize("reverse", [False, True])
def test_the_rerun_forces_only_the_bound_keys(rule, reverse, doctors):
    j, br, full = reorder_case(rule, reverse, doctors)
    k = j["k"]
    assert br["ok"] and full["ok"], (br.get("incomplete"), full.get("incomplete"))
    assert forced(br, k) == sorted(j["targets"])
    due = full["steps"][k]["record"]["decided"]
    assert forced(full, k) == sorted(set(due) & set(j["targets"]))        # never a substitute
    out = full["intervention"]
    assert sorted(out["lost"]) == sorted(set(j["targets"]) - set(due))   # lost eligibility, kept visible
    assert not out["forced_elsewhere"]


def test_a_force_outside_the_bound_keys_is_reported():
    j, br, full = reorder_case("all", True, 1)
    from planspiel.analysis import intervention_outcome
    import copy
    fake = copy.deepcopy(full)
    rec = fake["steps"][j["k"]]["record"]
    for a in rec["agents"]:
        rec["agents"][a]["kind"] = "forced"
    out = intervention_outcome(fake, j)
    assert out["forced_elsewhere"] and out["status"] == "substituted"


# ---------------------------------------------------------------- the original's decision results, before spending

def _decision(r, o):
    wid = o["runs"][1]
    from planspiel import names
    (name,) = [n for n in r.store[wid] if names.decision_instance(n)]
    return wid, name


ORIGINAL_DECISIONS = {
    "missing": lambda r, o, wid, name: (r.store[wid].pop(name), r.tasks[wid].pop(name)),
    "wrong actor": lambda r, o, wid, name: r.store[wid][name].__setitem__("actor", "p04"),
    "wrong action": lambda r, o, wid, name: r.store[wid][name].__setitem__("action", {"treat": True}),
}


@pytest.mark.parametrize("fault", list(ORIGINAL_DECISIONS))
def test_the_originals_decision_results_must_be_its_advances(fault):
    r, o = original(causal(1))
    (j,) = intervention_jobs([o], r.exp.interventions, [])
    wid, name = _decision(r, o)
    ORIGINAL_DECISIONS[fault](r, o, wid, name)
    n = len(r.sent)
    br, full = asyncio.run(r.pair(j))
    assert len(r.sent) == n and "withheld" in br["incomplete"], br.get("incomplete")


# ---------------------------------------------------------------- a partial readback


@pytest.mark.parametrize("mode", ["complete", "missing step once", "empty once", "empty always"])
def test_a_partial_readback_of_a_segment_stops_before_its_continuation(mode):
    """The collected branch is complete; the service's readback of its first segment omits steps. The records read
    back must be the steps collected, per segment, before anything continues - a legitimately empty run aside."""
    r, o = original(causal(1))
    (j,) = intervention_jobs([o], r.exp.interventions, [])
    read, count = r._sources, {"n": 0}

    async def sources(ids):
        rows = await read(ids)
        if ids and ids[0] not in o["runs"]:
            count["n"] += 1
            if count["n"] == 1 or mode == "empty always":
                w = rows[0][1]
                if mode in ("empty once", "empty always"):
                    for name in [n for n in w if n not in ("resume", "lineage")]:
                        del w[name]
                elif mode == "missing step once":
                    del w["advance#1"]
        return rows
    r._sources = sources
    n = len(r.sent)
    br, full = asyncio.run(r.pair(j))
    kinds = [k for _, k, _ in r.sent[n:]]
    if mode == "complete":
        assert br["ok"] and full["ok"]
    else:
        assert kinds == ["branch"], (mode, kinds)
        assert not br["ok"] and "not started" in full["incomplete"]
