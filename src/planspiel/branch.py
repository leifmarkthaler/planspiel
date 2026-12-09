#!/usr/bin/env python3
"""
Counterfactual branches through Gleitzeit - from one recorded decision of a run,
alternative courses as new runs. The original run is not touched.

    python branch.py                       # an original run (mri_now, seed 7), then branches after decision 2
    python branch.py --of <workflow-id> --after 2 --policies mri_now mri_12h no_mri

1. The checkpoint: the state after decision k - the result of the original's
   task `advance#k`, read through the API (live or archived run).
2. One new run per alternative policy, starting from that state (`encounter_from`);
   its lineage - original run, decision, checkpoint hash - is an input of the run
   (`lineage` task), so it is in the branch's record.
3. Checks: the original's history verifies and its checkpoint is unchanged
   after the branches; each branch starts from the same hash; exact playback
   of each branch from the checkpoint (no agent) ends in its final hash.
4. The comparison: outcomes per branch, and the first decision where they differ.

Common random numbers: the disease course draws from keyed streams whose
counters are in the state - the branches see the same course until their
decisions make it differ.
"""
import argparse
import asyncio
import json
import os
import sys

import gleitzeit as gz
from gleitzeit.client import GleitzeitClient

from planspiel.scenarios import DEFAULT
from planspiel.workflow import course, encounter

API = os.environ.get("GLEITZEIT_API_URL", "http://localhost:8000")


@gz.task(timeout=60)
def lineage(branch_of, after_decision, checkpoint_hash, policy, kind="branch"):
    """Where this run comes from - recorded as a task of the run. kind: "branch"
    (another course from a decision) or "continuation" (the same world, on
    after the previous run's loop limit)."""
    return {"kind": kind, "branch_of": branch_of, "after_decision": after_decision,
            "checkpoint_hash": checkpoint_hash, "policy": policy}


@gz.task(timeout=60)
def resume(checkpoint, origin, scenario="spondylodiscitis"):
    """The checkpoint as this run's starting point (after the lineage is recorded)."""
    from planspiel import core
    from planspiel.scenarios import load, pending_items
    engine = load(scenario)
    return {"state": checkpoint, "scenario": scenario, "record": None, "done": checkpoint["done"],
            "origin": origin["checkpoint_hash"],
            "pending": pending_items(engine, {k: engine.observe(checkpoint, k) for k in checkpoint["pending"]},
                                     checkpoint),
            "informants": core.informants(checkpoint, engine)}


@gz.workflow
def encounter_from(checkpoint, policy, branch_of, after_decision, checkpoint_hash, kind="branch", options=None,
                   max_moments=90, scenario=DEFAULT):
    origin = lineage(branch_of, after_decision, checkpoint_hash, policy, kind)
    start = resume(checkpoint, origin, scenario)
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
            steps.append((results[f"advance#{i}"]["record"], results[f"advance#{i}"]["state"]))
            i += 1
    return start, steps


def archive_runs(path, worlds, scenario=DEFAULT, note=""):
    """Write Gleitzeit runs as an archive (archive.py's format - verify.py and
    replay.py read it without Gleitzeit). worlds: [{"id", "runs": [workflow
    ids], "kind": "original" | "branch", "parent": None | {"world", "after_decision"}}]."""
    from planspiel.archive import write_archive
    from planspiel.scenarios import load
    built = []
    for w in worlds:
        start, steps = asyncio.run(world_steps(w["runs"]))
        built.append({**w, "label": w.get("label", w["id"]), "start_state": start, "steps": steps})
    return write_archive(path, built, load(scenario).__name__, note=note)


def records_of(results):
    """The transition records in decision order."""
    out, i = [], 1
    while f"advance#{i}" in results:
        out.append(results[f"advance#{i}"]["record"])
        i += 1
    return out


if __name__ == "__main__":
    from planspiel import core
    from planspiel.scenarios import spondylodiscitis as engine, subjects

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--of", help="the original run (default: run one now)")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--policy", default="mri_now", help="the original's policy")
    parser.add_argument("--after", type=int, default=2, help="branch after this decision")
    parser.add_argument("--policies", nargs="+", default=["mri_now", "mri_12h", "no_mri"])
    args = parser.parse_args()

    original = args.of
    if not original:
        run = encounter.run(args.seed, args.policy, timeout=600)
        assert run.status == "completed", run.status
        original = run.workflow_id
    before = asyncio.run(task_results(original))
    history_before = asyncio.run(history(original))
    checkpoint = before[f"advance#{args.after}"]["state"]
    checkpoint_hash = core.digest(checkpoint)
    assert before[f"advance#{args.after}"]["record"]["resulting_state_hash"] == checkpoint_hash

    branches = {}
    for policy in args.policies:
        r = encounter_from.run(checkpoint, policy, original, args.after, checkpoint_hash, timeout=600)
        assert r.status == "completed", (policy, r.status)
        results = asyncio.run(task_results(r.workflow_id))
        records = records_of(results)
        final = r.result["state"]
        replayed = core.playback(checkpoint, records, engine)
        branches[policy] = {
            "run": r.workflow_id,
            "lineage": results["lineage"],
            "starts_from_checkpoint": results["resume"]["origin"] == checkpoint_hash
            and records[0]["previous_state_hash"] == checkpoint_hash,
            "playback_matches": core.digest(replayed) == core.digest(final),
            "actions": [" ".join(f"{p}:{a['action']}" for p, a in sorted(rec["applied_actions"].items()))
                        for rec in records],
            "outcomes": {pid: engine.outcome(final, pid) for pid in subjects(engine, final)},
        }

    after = asyncio.run(task_results(original))
    history_after = asyncio.run(history(original))
    untouched = (after == before and history_after == history_before and history_after["verified"])

    # where the branches part: the first decision index with different actions
    seqs = [b["actions"] for b in branches.values()]
    first_difference = next((i + 1 for i in range(min(map(len, seqs))) if len({s[i] for s in seqs}) > 1), None)

    print(json.dumps({
        "original": original, "branched_after_decision": args.after, "checkpoint_hash": checkpoint_hash,
        "original_untouched": untouched, "original_history": history_after,
        "first_differing_decision_after_checkpoint": first_difference,
        "branches": {p: {k: v for k, v in b.items() if k != "actions"} | {"actions": b["actions"][:5]}
                     for p, b in branches.items()},
    }, indent=1))
