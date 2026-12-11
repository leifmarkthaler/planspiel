#!/usr/bin/env python3
"""
Branches and runs through Gleitzeit - Planspiel adds no branching of its own.

A counterfactual branch is a Gleitzeit replay of the original run with a
changed definition: the agent "A>B@k" (A for decision moments 1..k, B from
k+1 on). Every decision's input carries only the agent of its moment
(workflow.due), so decisions 1..k have the original's input and Gleitzeit
reuses them; from k+1 on the replay decides anew. Gleitzeit links the runs
(get_lineage) and compares them (diff_runs).

    python -m planspiel.branch                  # an original (mri_now, seed 7), branches after decision 2
    python -m planspiel.branch --seed 3 --after 4 --policies mri_12h no_mri

    replay(of, definition) -> Run               a replay, waited for, with its results
    reused(run, "advance") -> n                 how many decisions Gleitzeit reused

encounter_from: a world continued from a state in a new run - only for a
world longer than a run may be (Gleitzeit's loop and commit limits: a
workaround until they are lifted, see CLAUDE.md), recorded with its lineage.

Common random numbers: the course draws from keyed streams whose counters are
in the state - a branch sees the same course until its decisions make it differ.
"""
import argparse
import asyncio
import json
import os
import sys

from typing import Dict

import gleitzeit as gz
from gleitzeit.client import GleitzeitClient

from planspiel.scenarios import DEFAULT
from planspiel.workflow import course, encounter, model_input

API = os.environ.get("GLEITZEIT_API_URL", "http://localhost:8000")


@gz.task(timeout=60)
def lineage(branch_of, after_decision, checkpoint_hash, policy, kind="continuation"):
    """Where this run comes from - recorded as a task of the run: the same world,
    on after the previous run's loop limit (a branch is a Gleitzeit replay)."""
    return {"kind": kind, "branch_of": branch_of, "after_decision": after_decision,
            "checkpoint_hash": checkpoint_hash, "policy": policy}


@gz.task(timeout=60)
def resume(checkpoint, origin, scenario="spondylodiscitis", model=None):
    """The checkpoint as this run's starting point (after the lineage is recorded);
    `model`: a declarative scenario's canonical model, as in admit()."""
    from planspiel import core
    from planspiel.scenarios import load, pending_items
    from planspiel.model import check_run_model
    # the run continues the state its lineage names - not another one
    if core.digest(checkpoint) != origin["checkpoint_hash"]:
        raise ValueError(f"the checkpoint's hash {core.digest(checkpoint)} is not the one its lineage records "
                         f"({origin['checkpoint_hash']})")
    if origin.get("after_decision") is not None and checkpoint["decisions"] != origin["after_decision"]:
        raise ValueError(f"the checkpoint is after decision {checkpoint['decisions']}, its lineage says "
                         f"{origin['after_decision']}")
    engine = load(scenario)
    check_run_model(engine, model, scenario)
    return {"state": checkpoint, "scenario": scenario, "record": None, "done": checkpoint["done"],
            "origin": origin["checkpoint_hash"],
            "pending": pending_items(engine, {k: engine.observe(checkpoint, k) for k in checkpoint["pending"]},
                                     checkpoint),
            "informants": core.informants(checkpoint, engine)}


@gz.workflow
def encounter_from(checkpoint, policy, branch_of, after_decision, checkpoint_hash, kind="continuation", options=None,
                   max_moments=90, scenario=DEFAULT):
    origin = lineage(branch_of, after_decision, checkpoint_hash, policy, kind)
    start = resume(checkpoint, origin, scenario, model_input(scenario))
    return gz.loop(lambda previous: course(previous, policy, options, scenario),
                   start=start, until="done == True", max_iterations=max_moments, name="course")


async def task_results(workflow_id, with_ids=False):
    """{task name: result} of a run's completed tasks (live or archived); with
    `with_ids` also {task name: Gleitzeit task id}."""
    async with GleitzeitClient(API) as c:
        out, ids = {}, {}
        for t in await c.get_workflow_tasks(workflow_id):
            if t.get("status") == "completed":
                out[t["name"]] = await c.get_task_result(t["task_id"], workflow_id)
                ids[t["name"]] = t["task_id"]
        return (out, ids) if with_ids else out


async def history(workflow_id):
    async with GleitzeitClient(API) as c:
        h = await c.get_workflow_history(workflow_id, verify=True)
        return {"verified": h.get("verified"), "versions": len(h.get("versions") or [])}


async def world_steps(workflow_ids):
    """A world's start state and [(record, resulting state)] from its runs (an
    original and its continuations, or a branch), in order."""
    start, steps = None, []
    for wid in workflow_ids:
        results = await task_results(wid)
        if start is None:
            start = (results.get("admit") or results.get("resume"))["state"]
        i = 1
        while f"advance#{i}" in results:
            if results[f"advance#{i}"]["record"] is not None:  # None: the world was over already
                steps.append((results[f"advance#{i}"]["record"], results[f"advance#{i}"]["state"]))
            i += 1
    return start, steps


def records_of(results):
    """The transition records in decision order."""
    out, i = [], 1
    while f"advance#{i}" in results:
        if results[f"advance#{i}"]["record"] is not None:
            out.append(results[f"advance#{i}"]["record"])
        i += 1
    return out


async def replay(of: str, definition: Dict, timeout: int = 3600) -> gz.Run:
    """A Gleitzeit replay of run `of` with `definition`, waited for, as a Run
    with its tasks (each says whether it was reused: `reused_from`) and results.
    (Gleitzeit has no Workflow.replay returning a Run yet - on its list.)"""
    async with GleitzeitClient(API) as c:
        plan = await c.replay_workflow(of, workflow=definition)
        wid = plan["workflow_id"]
        try:
            status = (await c.wait_for_workflow(wid, timeout=timeout)).status
        except TimeoutError:
            status = "timeout"
        tasks, results = {}, {}
        for t in await c.get_workflow_tasks(wid):
            t = t if isinstance(t, dict) else t.__dict__
            tasks[t["name"]] = t
            if t.get("status") == "completed":
                results[t["name"]] = await c.get_task_result(t["task_id"], wid)
    run = gz.Run(wid, status, tasks, results)
    run.plan = plan
    return run


def reused_calls(run: gz.Run) -> int:
    """How many agent decisions Gleitzeit reused: model calls (agent#k[i]), or -
    where no model was asked - scripted decisions (decide#k[i], decide_<role>#k[i])."""
    import re
    model = [n for n in run.tasks if re.match(r"^agent#\d+\[\d+\]$", n)]
    names = model or [n for n in run.tasks if re.match(r"^decide(_\w+)?#\d+\[\d+\]$", n)]
    return sum(1 for n in names if run.tasks[n].get("reused_from"))


def reused(run: gz.Run, prefix: str) -> int:
    """How many of the run's tasks named prefix#... Gleitzeit reused from another run."""
    return sum(1 for name, t in run.tasks.items() if name.startswith(prefix + "#") and t.get("reused_from"))


if __name__ == "__main__":
    from planspiel import core
    from planspiel.scenarios import spondylodiscitis as engine, subjects

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--policy", default="mri_now", help="the original's policy")
    parser.add_argument("--after", type=int, default=2, help="branch after this decision")
    parser.add_argument("--policies", nargs="+", default=["mri_12h", "no_mri"])
    args = parser.parse_args()

    original = encounter.run(args.seed, args.policy, None, None, None, None, 90, "spondylodiscitis", None, timeout=600)
    assert original.ok, original.status
    out = {"original": original.workflow_id, "branched_after_decision": args.after, "branches": {}}
    for policy in args.policies:
        definition = encounter.to_dict(args.seed, f"{args.policy}>{policy}@{args.after}", None, None, None, None, 90,
                                       "spondylodiscitis", None)
        run = asyncio.run(replay(original.workflow_id, definition))
        final = run.results[max((n for n in run.results if n.startswith("advance#")),
                                key=lambda n: int(n.split("#")[1]))]["state"]
        out["branches"][policy] = {
            "run": run.workflow_id, "status": run.status,
            "decisions_reused": reused(run, "advance"),
            "outcomes": {pid: engine.outcome(final, pid) for pid in subjects(engine, final)}}

    async def links():
        async with GleitzeitClient(API) as c:
            return await c.get_lineage(original.workflow_id)
    out["lineage_replays"] = [r.get("workflow_id", r) if isinstance(r, dict) else r
                              for r in asyncio.run(links()).get("replays", [])]
    print(json.dumps(out, indent=1))
