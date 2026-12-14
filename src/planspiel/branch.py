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

from typing import Dict, Optional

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


EVIDENCE_STATUSES = ("verified", "mismatch", "pending", "unavailable")


def classify(response: Dict, deep: bool) -> Dict:
    """One run's verification from Gleitzeit's history endpoint (verify=true), with
    its two parts kept apart (docs/validation/README.md, "What E6 verifies"):

    graph     the history's commits re-hashed, the parent chain, the backed-up head
              (response "verified" / "problems" / "backup")
    evidence  the run's records against its seals (response "evidence",
              gleitzeit.core.evidence.verify): status verified (records match the
              latest seal), mismatch (they do not - `changed`, `problems`), pending
              (not sealed yet - a run seals once it has settled), unavailable (no
              evidence in the response); plus the seal count, the chain, whether the
              seals are anchored in the archive, and the depth (shallow: the records'
              digests; deep: every value and file behind them re-hashed)

    `verified` is True only when both are: a graph that verifies says nothing about
    the records, and a seal is not a signature - it detects inconsistencies against
    a trusted copy, it does not prove who wrote the records or that nothing was
    edited before sealing, nor resist replacing every record and hash together."""
    graph = {"verified": bool(response.get("verified")), "problems": list(response.get("problems") or []),
             "backup": (response.get("backup") or {}).get("state")}
    e = response.get("evidence")
    if not isinstance(e, dict):
        evidence = {"status": "unavailable", "reason": "no evidence in Gleitzeit's answer (before 0.5.5?)"}
    elif e.get("verified") is True:
        evidence = {"status": "verified"}
    elif e.get("verified") is False:
        evidence = {"status": "mismatch", "changed": e.get("changed") or [], "problems": e.get("problems") or []}
    else:
        evidence = {"status": "pending", "reason": e.get("reason") or e.get("state") or "not sealed yet"}
    if isinstance(e, dict):
        evidence.update(seals=e.get("version"), state=e.get("state"), chain_verified=e.get("chain_verified"),
                        anchored=e.get("anchored"), depth="deep" if e.get("deep") else "shallow")
    if deep and evidence.get("depth") == "shallow" and evidence["status"] == "verified":
        evidence["status"], evidence["reason"] = "unavailable", "deep verification asked for, shallow answered"
    return {"graph": graph, "evidence": evidence, "versions": len(response.get("versions") or []),
            "verified": graph["verified"] and evidence["status"] == "verified"}


VERIFY_REQUEST_TIMEOUT_S = 300   # one history verification: Gleitzeit 0.5.7 re-reads every record - about
                                 # 10 s for a 180-version history, longer with several at once


async def history(workflow_id, deep: bool = False) -> Dict:
    """A run's history and its verification (classify). `deep`: re-hash every value
    and file behind the evidence's digests - needs a client that offers it
    (GleitzeitClient.get_workflow_history(..., deep=...)); without, the evidence is
    reported unavailable rather than silently checked shallow."""
    import inspect
    async with GleitzeitClient(API, timeout=VERIFY_REQUEST_TIMEOUT_S) as c:
        supports_deep = "deep" in inspect.signature(c.get_workflow_history).parameters
        if deep and not supports_deep:
            out = classify(await c.get_workflow_history(workflow_id, verify=True), deep=False)
            if out["evidence"]["status"] == "verified":        # a mismatch stays a mismatch
                out["evidence"] = {**out["evidence"], "status": "unavailable",
                                   "reason": "deep verification needs a Gleitzeit client with "
                                             "get_workflow_history(deep=) - only shallow was possible"}
                out["verified"] = False
            return out
        h = await (c.get_workflow_history(workflow_id, verify=True, deep=True) if deep
                   else c.get_workflow_history(workflow_id, verify=True))
        return classify(h, deep)


async def verify_runs(workflow_ids, deep: bool = False, timeout_s: float = 150.0, every_s: float = 5.0,
                      concurrency: int = 8) -> Dict[str, Dict]:
    """Every run's verification (history), concurrently (at most `concurrency` at
    once). A run whose evidence is pending - not sealed yet, Gleitzeit seals a
    run once it has settled (up to about a minute) - is asked again every
    `every_s` seconds, all of them together, until `timeout_s`; still pending
    then: reported pending, with `timeout`. An error reading a run (a request
    timeout under load) is asked again the same way; still failing then:
    unavailable, with the error - never taken for verified."""
    import time
    gate = asyncio.Semaphore(concurrency)

    async def one(wid):
        async with gate:
            try:
                return await history(wid, deep)
            except Exception as e:  # noqa: BLE001 - reported, never taken for verified
                return {"graph": {"verified": False, "problems": []}, "versions": 0, "verified": False,
                        "read_error": True,
                        "evidence": {"status": "unavailable",
                                     "reason": f"reading the history failed: {type(e).__name__}: {e}".rstrip(": ")}}

    ids = list(dict.fromkeys(workflow_ids))
    out = dict(zip(ids, await asyncio.gather(*(one(w) for w in ids))))
    end = time.monotonic() + timeout_s
    while True:
        waiting = [w for w, r in out.items() if r["evidence"]["status"] == "pending" or r.get("read_error")]
        if not waiting or time.monotonic() >= end:
            break
        await asyncio.sleep(min(every_s, max(0.0, end - time.monotonic())))
        out.update(zip(waiting, await asyncio.gather(*(one(w) for w in waiting))))
    for r in out.values():
        if r["evidence"]["status"] == "pending":
            r["evidence"]["timeout"] = timeout_s
    return out


def verification_problem(wid: str, r: Dict) -> Optional[str]:
    """E6's verdict for one run: None if graph and evidence verified, else why."""
    if r.get("verified"):
        return None
    if r.get("read_error"):
        return f"{wid}: not verified - {r['evidence']['reason']}"
    if not r["graph"]["verified"]:
        return f"{wid}: history (graph) not verified - {'; '.join(r['graph']['problems']) or 'no detail'}"
    e = r["evidence"]
    if e["status"] == "mismatch":
        what = ", ".join(e.get("changed") or []) or "; ".join(e.get("problems") or []) or "no detail"
        return f"{wid}: evidence does not match its seal - {what}"
    if e["status"] == "pending":
        return f"{wid}: evidence pending - not sealed within {e.get('timeout', '?')} s"
    return f"{wid}: evidence unavailable - {e.get('reason')}"


def verification_counts(results: Dict[str, Dict]) -> Dict[str, int]:
    """How many runs: verified, graph not verified, and per evidence status."""
    counts = {"runs": len(results), "verified": 0, "graph_not_verified": 0,
              **{f"evidence_{s}": 0 for s in EVIDENCE_STATUSES}}
    for r in results.values():
        counts["verified"] += bool(r.get("verified"))
        counts["graph_not_verified"] += not r["graph"]["verified"]
        counts[f"evidence_{r['evidence']['status']}"] += 1
    return counts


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


class SubmissionOutcomeUnknown(RuntimeError):
    """A submission whose outcome is not known (R2): Gleitzeit may have created the run - with Gleitzeit
    0.5.8, whose client sends a request again after a timeout, a connection error or a server error, even
    more than once - or not. Planspiel never sends it again: check Gleitzeit before resubmitting.
    Gleitzeit 0.5.9 says so itself (its OutcomeUnknownError); with 0.5.8 every failed submission is one."""

    def __init__(self, what: str, cause: BaseException):
        gz_says = type(cause).__name__ == "OutcomeUnknownError"
        super().__init__(f"outcome unknown - {what} {'(Gleitzeit: ' if gz_says else '('}{type(cause).__name__}: "
                         f"{cause}) - Gleitzeit may have created the run, possibly more than once; it is not sent "
                         "again: check Gleitzeit before resubmitting")
        self.cause = cause


async def _send(what: str, call):
    """A request that creates a run: its failure is an unknown outcome, never a 'not created' (R2)."""
    try:
        return await call
    except Exception as exc:                        # noqa: BLE001 - whatever it was, the outcome is not known
        raise SubmissionOutcomeUnknown(what, exc) from exc


async def _collect(c, wid: str, timeout: int) -> gz.Run:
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
    return gz.Run(wid, status, tasks, results)


async def replay(of: str, definition: Dict, timeout: int = 3600, submitted=None, collected=None) -> gz.Run:
    """A Gleitzeit replay of run `of` with `definition`, waited for, as a Run
    with its tasks (each says whether it was reused: `reused_from`) and results.
    (Gleitzeit has no Workflow.replay returning a Run yet - on its list.)
    `submitted(workflow_id)`: told the new run's id as soon as Gleitzeit gives it."""
    async with GleitzeitClient(API) as c:
        plan = await _send(f"the replay of {of}", c.replay_workflow(of, workflow=definition))
        if submitted:
            submitted(plan["workflow_id"])
        run = await _collect(c, plan["workflow_id"], timeout)
    if collected:
        collected(run.workflow_id, run.status)
    run.plan = plan
    return run


async def submit_and_collect(definition: Dict, timeout: int = 3600, submitted=None, collected=None) -> gz.Run:
    """Submit `definition` to the configured Gleitzeit (API - explicitly: Gleitzeit 0.5.8's builder would go
    to localhost:8000, F12) and wait for it, as a Run with its tasks and results - what the builder's
    run_async does, with `submitted(workflow_id)` told the run's id as soon as Gleitzeit gives it (so a
    run can be cancelled before it ends - F6)."""
    async with GleitzeitClient(API) as c:
        wid = (await _send(f"the submission of {definition.get('name', 'a workflow')}",
                           c.submit_workflow(definition))).workflow_id
        if submitted:
            submitted(wid)
        run = await _collect(c, wid, timeout)
    if collected:                     # the waiting ended - "timeout": given up, the run may still be going
        collected(run.workflow_id, run.status)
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

    original = encounter.run(args.seed, args.policy, None, None, None, None, 90, "spondylodiscitis", None, timeout=600,
                             api_url=API)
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
