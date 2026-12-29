"""Checkpoint branches (0.5.5, before S6). A scientific branch
starts fresh from the original's verified state after decision k: the cut is global, k = max(1, min(n - 1,
round(d * n))) on the original's n actual moments, whatever its runs' lengths; the original is read from the
service and its ordered runs verified before anything is spent; the branch submits no replay and no inference for
the prefix, but a fresh continuation from the state after k with its exact source; the paired full rerun starts only
after the branch succeeded; E2 checks the shared history, the fresh suffix and the applied intervention; requests
that cannot be placed are visible, never skipped. Offline: Gleitzeit is stood in by the kernel."""
import asyncio
import copy
import itertools
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))

from forced_provenance import annotate  # noqa: E402
from planspiel import branch, core, dataset  # noqa: E402
from planspiel.experiment import requested_branches  # noqa: E402
from planspiel.experiment import (Experiment, Runner, branch_jobs, evaluate, execution_bound,  # noqa: E402
                                  intervention_jobs)
from planspiel.identity import engine_identity  # noqa: E402
from planspiel.scenarios import load, resolve  # noqa: E402

_ids = itertools.count(1)


def Withheld():
    """branch.BranchWithheld - looked up when a test runs (absent before the change: that test fails)."""
    return branch.BranchWithheld


class FakeRun:
    def __init__(self, status, results):
        self.workflow_id = f"wf-{next(_ids)}"
        self.status, self.results = status, results
        self.tasks = {n: {"task_id": f"{self.workflow_id}-{n}", "status": "completed"} for n in results}

    @property
    def ok(self):
        return self.status in ("completed", "completed_with_warnings")


def simulate(engine, start, agent, max_moments, first="admit", lineage=None, scenario=None):
    results, state = {first: {"state": start, "scenario": scenario, "engine": engine_identity()}}, start
    if lineage is not None:
        results["lineage"] = lineage
        results[first]["origin"] = lineage["checkpoint_hash"]       # as resume records it
    for i in range(1, max_moments + 1):
        if state["done"]:
            break
        obs = engine.observations(state)
        n = state["decisions"] + 1
        state, _, record = core.step(state, {p: resolve(engine, agent, n, core.who(p, engine)["role"], p)(o)
                                             for p, o in obs.items()}, engine)
        annotate(record, agent, None, engine)                     # the provenance advance records
        results[f"due#{i}"] = __import__("forced_provenance").due_list(record)   # the due list, as due records it
        for j, actor in enumerate(record["decided"]):        # the decision results, as decide records them
            results[f"decide#{i}[{j}]"] = {"actor": actor, "action": record["proposed_actions"][actor]}
        results[f"advance#{i}"] = {"state": state, "record": record, "done": state["done"], "scenario": scenario}
    return FakeRun("completed" if state["done"] else "completed_with_warnings", results)


class CheckpointRunner(Runner):
    """Runner with Gleitzeit replaced by the kernel: every run's results kept as the service would hold them."""

    def __init__(self, exp, unsealed=(), fail_branch=False):
        super().__init__(exp)
        self.store, self.submitted, self.unsealed, self.fail_branch = {}, [], set(unsealed), fail_branch

        async def no_replay(of, definition):
            raise AssertionError("a checkpoint branch never replays")
        self.replay = no_replay

    async def _submit(self, fn, *args, keys=None, source=None):
        engine = self.engine
        if fn is self.encounter:
            seed, agent, *_, max_moments, scenario, world = args
            run = simulate(engine, engine.initial_state(seed, **world), agent, max_moments, scenario=scenario)
            self.submitted.append(("encounter", None))
        else:
            state, agent, branch_of, after, cp_hash, kind, options, max_moments, scenario = args[:9]
            self.submitted.append(("encounter_from", kind))
            if self.fail_branch and kind == "branch":
                run = FakeRun("failed", {})
            else:
                run = simulate(engine, state, agent, max_moments, first="resume", scenario=scenario,
                               lineage={"kind": kind, "branch_of": branch_of, "after_decision": after,
                                        "checkpoint_hash": cp_hash, "source": source})
        self.store[run.workflow_id] = run.results
        return run, 0.01

    async def _sources(self, run_ids):
        return [(rid, self.store[rid]) for rid in run_ids]

    async def _seals(self, run_ids):
        return {rid: {"verified": rid not in self.unsealed, "graph": {"verified": True},
                      "evidence": {"status": "verified" if rid not in self.unsealed else "mismatch"}}
                for rid in run_ids}


def experiment(**extra):
    base = {"name": "t", "scenario": "illness_x", "seeds": [4], "agents": ["scan_now", "no_scan"],
            "branching": {"of_agents": ["scan_now"], "depths": [0.5], "alternatives": ["no_scan"]}}
    return Experiment.model_validate({**base, **extra})


def original_of(runner, exp, agent="scan_now"):
    (cfg,) = exp.world_configs()
    return asyncio.run(runner.world(cfg, agent))


# ---------------------------------------------------------------- 1. placement: one global cut


def _row(id_, n, first=None, ok=True, agent="scan_now"):
    return {"id": id_, "agent": agent, "ok": ok, "moments": n, "first_run_moments": first or n, "steps": [],
            "incomplete": None if ok else "the world did not end", "runs": ["r"]}


@pytest.mark.parametrize("first", [10, 4, 1], ids=["unsplit", "first run 4", "first run 1"])
def test_the_cut_is_global_whatever_the_first_runs_length(first):
    b = experiment(branching={"of_agents": ["scan_now"], "depths": [0.2, 0.25, 0.8], "alternatives": ["no_scan"]}).branching
    jobs = branch_jobs([_row("w", 10, first)], b)
    ks = {(j["k"], j["alt"]): j["depths"] for j in jobs}
    assert ks[(2, "scan_now")] == [0.2, 0.25] and ks[(8, "no_scan")] == [0.8]          # 0.8 -> 8, not clipped
    assert all(j["placement"]["n"] == 10 and j["placement"]["next"] == j["k"] + 1 for j in jobs)


def test_the_cut_never_reaches_the_last_moment():
    b = experiment(branching={"of_agents": ["scan_now"], "depths": [0.99, 0.01], "alternatives": []}).branching
    assert sorted(j["k"] for j in branch_jobs([_row("w", 4)], b)) == [1, 3]


@pytest.mark.parametrize("row, reason", [(_row("w", 10, ok=False), "incomplete"), (_row("w", 1), "fewer than 2")])
def test_an_original_that_cannot_be_branched_is_withheld_visibly(row, reason):
    b = experiment().branching
    withheld = []
    assert branch_jobs([row], b, withheld) == []
    assert withheld and all(w["original"] == "w" and w["depths"] == [0.5] and reason in w["reason"] for w in withheld)


def test_an_intervention_without_a_decider_at_k_plus_1_is_withheld():
    exp = Experiment.model_validate({"name": "t", "scenario": "causal_reference", "seeds": [0],
                                     "worlds": {"patients": [3]}, "agents": ["treat_none"],
                                     "interventions": {"of_agents": ["treat_none"], "depths": [0.5],
                                                       "actions": [{"treat": True}], "decider": "first"}})
    row = {**_row("w", 4, agent="treat_none"), "steps": [{"record": {"decided": []}} for _ in range(4)]}
    withheld = []
    assert intervention_jobs([row], exp.interventions, withheld) == []
    assert withheld and "no decision of role" in withheld[0]["reason"]


# ---------------------------------------------------------------- 2. the checkpoint, verified from the service


def chain(moments_per_run, agent="scan_now", seed=4):
    """An original world split into runs of `moments_per_run`, as the service holds them."""
    exp = experiment(max_moments=moments_per_run, max_runs=20)
    r = CheckpointRunner(exp)
    o = original_of(r, exp, agent)
    assert o["ok"]
    return r, o, [(rid, r.store[rid]) for rid in o["runs"]]


@pytest.mark.parametrize("per_run", [90, 2, 1], ids=["one run", "runs of 2", "a run per moment"])
def test_the_state_after_k_is_found_in_its_own_run(per_run):
    r, o, runs = chain(per_run)
    n = o["moments"]
    for k in range(1, n):
        cp = branch.checkpoint(runs, k)
        assert cp["state"]["decisions"] == k and core.digest(cp["state"]) == o["steps"][k - 1]["record"]["resulting_state_hash"]
        assert cp["n"] == n and cp["next"]["decision"] == k + 1
        owner = next(i for i, (rid, _) in enumerate(runs) if rid == cp["owner_run"])
        assert cp["source"]["run"] == cp["owner_run"] and cp["source"]["read_back"] is True
        assert cp["source"]["decision"] == k and 1 <= cp["local"]
        assert sorted(cp["next"]["decided"]) == sorted(cp["state"]["pending"])
        assert [h["record"]["decision"] for h in cp["history"]] == list(range(1, k + 1))


DAMAGE = {
    "a state hash": lambda runs: runs[0][1]["advance#1"]["state"].__setitem__("clock", -1),
    "a gap in the decisions": lambda runs: runs[1][1].pop("advance#1"),      # a run per moment: run 2's step
    "the start's producer": lambda runs: runs[0][1]["admit"].pop("engine"),
    "a record's producer": lambda runs: runs[0][1]["advance#1"]["record"]["engine"].__setitem__("sampling_protocol", 3),
    "a continuation's lineage": lambda runs: runs[1][1].pop("lineage") if len(runs) > 1 else None,
    "a continuation from elsewhere": lambda runs: runs[1][1]["lineage"]["source"].__setitem__("run", "wf-x")
    if len(runs) > 1 else None,
}


@pytest.mark.parametrize("damage", DAMAGE)
def test_a_damaged_original_is_withheld_before_anything_is_spent(damage):
    r, o, runs = chain(1)
    runs = copy.deepcopy(runs)
    DAMAGE[damage](runs)
    with pytest.raises(Withheld()):
        branch.checkpoint(runs, 2)


@pytest.mark.parametrize("k", [0, 99])
def test_a_cut_outside_the_world_is_withheld(k):
    r, o, runs = chain(2)
    with pytest.raises(Withheld(), match="cut"):
        branch.checkpoint(runs, k)


# ---------------------------------------------------------------- 3. the pair: a fresh suffix, gated


@pytest.mark.parametrize("per_run", [90, 1], ids=["unsplit", "split"])
def test_a_pair_starts_fresh_from_the_checkpoint_and_then_reruns(per_run):
    exp = experiment(max_moments=per_run, max_runs=20)
    r = CheckpointRunner(exp)
    o = original_of(r, exp)
    (job,) = [j for j in branch_jobs([o], exp.branching) if j["alt"] == "no_scan"]
    r.submitted.clear()
    br, full = asyncio.run(r.pair(job))
    assert r.submitted[0] == ("encounter_from", "branch")                   # no replay, no prefix
    assert ("encounter", None) in r.submitted and r.submitted.index(("encounter", None)) > 0   # rerun after it
    k = job["k"]
    assert br["ok"] and br["method"] == "checkpoint_branch" and br["branch_method"] == "checkpoint"
    assert br["inherited_moments"] == k and br["executed_moments"] == br["moments"] - k
    assert [s["record"]["resulting_state_hash"] for s in br["steps"][:k]] == \
        [s["record"]["resulting_state_hash"] for s in o["steps"][:k]]
    assert br["placement"]["k"] == k and br["placement"]["owner_run"] in o["runs"]
    assert br["inherited"]["through_decision"] == k and set(br["inherited"]["runs"]) <= set(o["runs"])
    assert br["fresh_suffix"] is True and br["runs"] and not set(br["runs"]) & set(o["runs"])
    lineage = r.store[br["runs"][0]]["lineage"]
    assert lineage["kind"] == "branch" and lineage["after_decision"] == k and lineage["source"]["decision"] == k
    assert full["ok"] and full["method"] == "full_rerun"


def test_a_failed_branch_starts_no_rerun():
    exp = experiment()
    r = CheckpointRunner(exp, fail_branch=True)
    o = original_of(r, exp)
    job = branch_jobs([o], exp.branching)[0]
    r.submitted.clear()
    br, full = asyncio.run(r.pair(job))
    assert not br["ok"] and not full["ok"] and "not started" in full["incomplete"]
    assert ("encounter", None) not in r.submitted


def test_an_unsealed_original_withholds_both_sides_before_any_submission():
    exp = experiment()
    r = CheckpointRunner(exp)
    o = original_of(r, exp)
    r.unsealed = {o["runs"][0]}
    job = branch_jobs([o], exp.branching)[0]
    r.submitted.clear()
    br, full = asyncio.run(r.pair(job))
    assert r.submitted == [] and not br["ok"] and not full["ok"]
    assert "withheld" in br["incomplete"] and "withheld" in full["incomplete"]


def test_e2_checks_shared_history_and_a_fresh_suffix():
    exp = experiment(max_moments=1, max_runs=20)
    r = CheckpointRunner(exp)
    o = original_of(r, exp)
    jobs = branch_jobs([o], exp.branching)
    pairs = []
    for j in jobs:
        br, full = asyncio.run(r.pair(j))
        pairs.append({**j, "branch": br, "full": full, "deterministic": True})
    ev = evaluate(r.rows, pairs, r.engine, True, {}, {}, requested=requested_branches(exp))
    names = {c["check"]: c["status"] for c in ev["checks"]}
    fresh = next(n for n in names if n.startswith("E2 the branch started fresh"))
    assert names[fresh] == "passed"
    assert not any("reused exactly" in n for n in names)                    # no claim the engine replayed the prefix
    # policy switches were requested, no intervention; the scenario has no oracle: exactly these two do not apply
    assert {c["id"] for c in ev["checks"] if c["status"] == "not applicable"} == {"e2_intervention_applied", "e7_oracle"}
    assert all(c["status"] == "passed" for c in ev["checks"]
               if c["check"].startswith(("E1", "E2")) and c["id"] != "e2_intervention_applied")
    bad = copy.deepcopy(pairs)
    bad[0]["branch"]["fresh_suffix"] = False
    ev = evaluate(r.rows, bad, r.engine, True, {}, {})
    assert next(c for c in ev["checks"] if c["check"].startswith("E2 the branch started fresh"))["status"] == "failed"


def test_withheld_requests_fail_e2_visibly():
    ev = evaluate([], [], load("illness_x"), True, {}, {},
                  withheld=[{"original": "w", "alt": "no_scan", "depths": [0.5], "reason": "fewer than 2 moments"}])
    placed = next(c for c in ev["checks"] if c["check"].startswith("E2 every requested branch was placed"))
    assert placed["status"] == "failed" and "fewer than 2" in placed["failures"][0]


def test_the_plan_names_the_method_and_its_jobs():
    b = execution_bound(experiment())
    assert b["jobs"]["branch_checkpoints"] == 2 and b["jobs"]["branch_reruns"] == 2
    assert "branch_replays" not in b["jobs"] and "checkpoint" in b["branch_method"]
    assert "no prefix" in b["branch_method"]


# ---------------------------------------------------------------- 4. consumers: the branch world with its prefix


def test_a_checkpoint_branch_world_is_assembled_with_its_inherited_prefix():
    exp = experiment(max_moments=1, max_runs=20)
    r = CheckpointRunner(exp)
    o = original_of(r, exp)
    job = [j for j in branch_jobs([o], exp.branching) if j["alt"] == "no_scan"][0]
    br, _ = asyncio.run(r.pair(job))
    inherited = [(rid, r.store[rid]) for rid in br["inherited"]["runs"]]
    suffix = [(rid, r.store[rid]) for rid in br["runs"]]
    start, steps = dataset.assemble(inherited, br["inherited"]["through_decision"], suffix)
    assert core.digest(start) == o["start_hash"]
    assert [rec["resulting_state_hash"] for _, rec in steps] == \
        [s["record"]["resulting_state_hash"] for s in br["steps"]]
    assert [rid for rid, _ in steps[:job["k"]]] == [rid for rid, _ in steps[:job["k"]]]
    assert {rid for rid, _ in steps[job["k"]:]} <= set(br["runs"])
