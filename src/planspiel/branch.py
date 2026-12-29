#!/usr/bin/env python3
"""
Branches and runs through Gleitzeit - Planspiel adds no branching of its own.

A counterfactual branch is a Gleitzeit replay of the original run with a
changed definition: the agent "A>B@k" (A for decision moments 1..k, B from
k+1 on). Every decision's input carries only the agent of its moment
(workflow.due), so decisions 1..k have the original's input and Gleitzeit
reuses them; from k+1 on the replay decides anew. Gleitzeit links the runs
(get_lineage) and compares them (diff_runs).

    python -m planspiel.branch                  # an original (scan_now, seed 7), branches after decision 2
    python -m planspiel.branch --seed 3 --after 4 --policies scan_12h no_scan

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
import re
import sys

from typing import Dict, List, Optional, Tuple

import gleitzeit as gz
from gleitzeit.client import GleitzeitClient, OutcomeUnknownError

from planspiel import core
from planspiel.scenarios import DEFAULT
from planspiel.workflow import course, encounter, model_input

API = os.environ.get("GLEITZEIT_API_URL", "http://localhost:8000")


@gz.task(timeout=60)
def lineage(branch_of, after_decision, checkpoint_hash, policy, kind="continuation", source=None, expected=None):
    """Where this run comes from - recorded as a task of the run: the same world,
    on after the previous run's loop limit (a branch is a Gleitzeit replay). `source`: the checkpoint's
    verified source (source_from) - the record or recorded start it was taken from, and its producer."""
    if expected is not None:                   # this worker's own code, before any work (planspiel.identity)
        from planspiel.identity import check_worker
        check_worker(expected)
    return {"kind": kind, "branch_of": branch_of, "after_decision": after_decision,
            "checkpoint_hash": checkpoint_hash, "policy": policy, "source": source}


@gz.task(timeout=60)
def resume(checkpoint, origin, scenario="illness_x", model=None, expected=None, decision=None, family=None):
    """The checkpoint as this run's starting point (after the lineage is recorded);
    `model`: a declarative scenario's canonical model, as in admit(); `family`: a continuation family's occurrence,
    only recorded."""
    if expected is not None:                   # this worker's own code, before any work (planspiel.identity)
        from planspiel.identity import check_worker
        check_worker(expected)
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
            "informants": core.informants(checkpoint, engine),
            "engine": core.engine_identity()}        # who made this start - beside the state (source_from)


@gz.workflow
def encounter_from(checkpoint, policy, branch_of, after_decision, checkpoint_hash, kind="continuation", options=None,
                   max_moments=90, scenario=DEFAULT, planned=None, keys=None, source=None, decision=None, family=None):
    """A world continued from `checkpoint`. `source`: its verified source (source_from, checkpoint_source) -
    required, and checked against the checkpoint and this code before anything is planned with it."""
    check_source(source, checkpoint, branch_of, after_decision, checkpoint_hash)   # first: before any planning
    from planspiel.identity import compatibility
    expected = compatibility()                # the client's code: every task checks its worker against it
    from planspiel.workflow import decision_policy, plain_agent, planned_casts
    policy = plain_agent(policy)              # before anything is built: a string or a dict
    planned = planned_casts(planned)          # read once, before anything is built
    decision = decision_policy(decision)      # the decision policy: checked before anything is built
    from planspiel.workflow import family_input
    family = family_input(family)             # a family's occurrence: checked before anything is built
    if family is not None:                    # bound to this run: a child; its first branch is its own cut
        if family["kind"] != "child":
            raise ValueError(f"family: {family} on a restored run - a restored run carries only a child occurrence")
        if kind not in ("branch", "continuation"):
            raise ValueError(f"family: {family} with lineage kind {kind!r} - a family child is a branch (its first "
                             "run) or a continuation (a later segment)")
        if kind == "branch" and (family["parent"] != branch_of or family["k"] != after_decision):
            raise ValueError(f"family: {family} on a branch from run {branch_of!r} after decision {after_decision!r} "
                             "- a child's first run branches from its own parent at its own cut")
        if kind == "continuation" and (type(after_decision) is not int or after_decision <= family["k"]
                                       or branch_of == family["parent"]):
            raise ValueError(f"family: {family} on a continuation of run {branch_of!r} after decision "
                             f"{after_decision!r} - a later segment begins after the child's cut, from the child's "
                             "own preceding segment, never from the prefix parent")
    from planspiel.capacity import graph_keys
    from planspiel.scenarios import load as load_scenario
    keys = graph_keys(load_scenario(scenario), checkpoint, keys)   # per role: the scenario's, unless overridden
    origin = lineage(branch_of, after_decision, checkpoint_hash, policy, kind, source, expected)
    start = resume(checkpoint, origin, scenario, model_input(scenario), expected, decision, family)   # recorded
    return gz.loop(lambda previous: course(previous, policy, options, scenario, planned, keys, expected, decision),
                   start=start, until="done == True", max_iterations=max_moments, name="course")


SOURCE_VIA = ("step record", "recorded start")


def check_source(source, checkpoint, branch_of=None, after_decision=None, checkpoint_hash=None,
                 lineage=True) -> None:
    """A checkpoint's source, as encounter_from receives it, and the lineage it is given with: the dict source_from
    gives - its run, decision, state hash, how it was taken (via), whether it was read back from the producer
    (read_back) and the producer - for this checkpoint, with the lineage's parent run, cut and checkpoint hash
    agreeing with it, and a readable producer compatible with this code. ProducerRefused otherwise, before
    anything is planned. A source built from supplied results is a declaration (read_back False): checked for
    shape, agreement and compatibility here, never taken for proof that the run exists."""
    from planspiel.identity import ProducerRefused, verify_producer
    if not isinstance(source, dict):
        raise ProducerRefused("a continuation needs the verified source of its checkpoint (branch.source_from, "
                              "branch.checkpoint_source) - none was given; an unverifiable checkpoint is refused")
    for field, kind in (("decision", int), ("state_hash", str), ("via", str), ("read_back", bool)):
        if field not in source or type(source[field]) is not kind:
            raise ProducerRefused(f"the source's {field}: {'missing' if field not in source else repr(source[field])}"
                                  f" - a source names its run, decision, state hash, how it was taken and whether it "
                                  "was read back")
    if source["via"] not in SOURCE_VIA:
        raise ProducerRefused(f"the source's via {source['via']!r}: a step record or the recorded start")
    if type(source.get("run")) is not str or not source["run"]:
        raise ProducerRefused(f"the source's run: {source.get('run')!r} - it names the run it was taken from")
    n = checkpoint.get("decisions") if isinstance(checkpoint, dict) else None
    if source.get("state_hash") != core.digest(checkpoint):
        raise ProducerRefused(f"the source names state {str(source.get('state_hash'))[:19]}, the checkpoint is "
                              f"{core.digest(checkpoint)[:19]} - not this checkpoint's source")
    if source.get("decision") != n:
        raise ProducerRefused(f"the source is at decision {source.get('decision')!r}, the checkpoint at {n!r}")
    if lineage:                               # the lineage the run will record: the same parent, cut and state
        if branch_of != source.get("run"):
            raise ProducerRefused(f"the lineage names parent run {branch_of!r}, its source run {source.get('run')!r}")
        if type(after_decision) is not int or after_decision != source["decision"]:
            raise ProducerRefused(f"the lineage cuts after decision {after_decision!r}, its source is at decision "
                                  f"{source['decision']}")
        if checkpoint_hash != source["state_hash"]:
            raise ProducerRefused(f"the lineage names checkpoint {str(checkpoint_hash)[:19]}, its source state "
                                  f"{source['state_hash'][:19]}")
    verify_producer(source.get("producer"), f"the checkpoint's producer (decision {n})")


def source_from(results, checkpoint, run_id, read_back: bool = False) -> Dict:
    """The verified source of `checkpoint` in run `run_id`'s task results: the step record whose resulting state it
    is, or - for zero steps - the run's recorded start (admit / resume: its "engine"); its producer readable and
    compatible with this code. {"run", "decision", "state_hash", "via", "read_back", "producer"}; ProducerRefused
    otherwise. `read_back` (an exact bool): the caller's assertion that the results were read from the producer
    (Gleitzeit) - checkpoint_source and the managed clients set it; False, the default: results the caller
    supplied (a declaration). It is an assertion, not a proof: publication evidence needs the named run's
    verified records whatever it says, and direct graph construction stays offline."""
    from planspiel.identity import ProducerRefused, verify_producer
    if type(read_back) is not bool:            # a caller's assertion: an exact bool, never converted
        raise ProducerRefused(f"read_back: True or False, not {read_back!r}")
    h, n = core.digest(checkpoint), checkpoint["decisions"]
    via = producer = None
    for record in reversed(records_of(results)):
        if record.get("resulting_state_hash") == h and record.get("decision") == n:
            via, producer = "step record", record.get("engine")
            break
    if via is None:
        start = results.get("admit") or results.get("resume") or {}
        if start.get("state") is not None and core.digest(start["state"]) == h:
            if "engine" not in start:
                raise ProducerRefused(f"run {run_id}: no recorded start producer for its checkpoint at decision {n} "
                                      "(a run from before the producer field) - it cannot be verified")
            via, producer = "recorded start", start["engine"]
    if via is None:
        raise ProducerRefused(f"run {run_id} has no record of this checkpoint (decision {n}, state {h[:19]})")
    verify_producer(producer, f"run {run_id}, the checkpoint's producer ({via})")
    return {"run": run_id, "decision": n, "state_hash": h, "via": via, "read_back": read_back,
            "producer": producer}


async def checkpoint_source(run_id, checkpoint) -> Dict:
    """source_from for run `run_id` as Gleitzeit holds it - read before anything is planned with the checkpoint."""
    return source_from(await task_results(run_id), checkpoint, run_id, read_back=True)


def original_problem(results, run_id) -> Optional[str]:
    """Why run `run_id` (its task results) cannot be the original of a replay, or None: its recorded start must
    name its producer, and that producer and every step record's must be readable and compatible with this code -
    a replay reuses them, and decides anew after them."""
    from planspiel.identity import ProducerRefused, verify_producer
    start = results.get("admit") or results.get("resume") or {}
    if "engine" not in start:
        return (f"run {run_id}: no recorded start producer (a run from before the producer field) - its reused "
                "start cannot be verified; a fresh run from the seed is a separate request")
    try:
        verify_producer(start["engine"], f"run {run_id}, its recorded start")
        for record in records_of(results):
            verify_producer(record.get("engine"), f"run {run_id}, decision {record.get('decision')}")
    except ProducerRefused as e:
        return str(e)
    return None


class BranchWithheld(ValueError):
    """A scientific branch that cannot be placed on a verified checkpoint - withheld with its reason before either
    side of the pair is submitted."""


ADVANCE = re.compile(r"^advance#(\d+)$")


def _producer(identity, where):
    from planspiel.identity import ProducerRefused, verify_producer
    try:
        verify_producer(identity, where)
    except ProducerRefused as e:
        raise BranchWithheld(str(e)) from None


_ITERATION = re.compile(r"#(\d+)\[\d+\]$")


KINDS = ("model", "scripted", "forced")
FOUR = ("proposal", "adjudication_input", "applied_action", "reason")


def _json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _record_evidence(results: Dict, local: int, record: Dict, engine, current: bool = False) -> Optional[str]:
    """Why a step record's own evidence is not complete and consistent, or None (0.5.5): its fields typed (decided
    a list of keys, proposed, applied and invalid actions mappings covering the decided keys); one provenance entry
    per decided key - a mapping with its actor the key, its role the key's, its moment the record's decision (an
    exact int), a kind of model, scripted or forced, an observation digest; the four adjudication fields, where
    recorded, all of them and agreeing with the record (the input its proposed action, the applied action its
    applied one, the scenario's reason its invalid one, a model decision's input its proposal or null); the moment's
    due results naming exactly the decided keys, each decision result and bound result at its due item's position."""
    from planspiel import core, names
    decided = record.get("decided")
    if not isinstance(decided, list) or not all(isinstance(k, str) for k in decided):
        return "its decided keys are not a list of keys"
    for field in ("proposed_actions", "applied_actions", "invalid_actions"):
        if not isinstance(record.get(field), dict):
            return f"its {field} are not recorded"
    for field in ("proposed_actions", "applied_actions"):
        if set(record[field]) != set(decided):
            return f"its {field} name {sorted(record[field])}, its decided keys are {sorted(decided)}"
    if not set(record["invalid_actions"]) <= set(decided):
        return f"its invalid_actions name keys that were not due: {sorted(set(record['invalid_actions']) - set(decided))}"
    agents = record.get("agents") or {}
    for key in decided:
        p = agents.get(key)
        if not isinstance(p, dict):
            return f"{key}: no provenance entry"
        role = core.who(key, engine)["role"] if engine is not None else p.get("role")
        if p.get("actor") != key or p.get("role") != role or type(p.get("moment")) is not int \
                or p["moment"] != record["decision"] or p.get("kind") not in KINDS \
                or not isinstance(p.get("observation_sha256"), str):
            return (f"{key}: its provenance entry (actor {p.get('actor')!r}, role {p.get('role')!r}, moment "
                    f"{p.get('moment')!r}, kind {p.get('kind')!r}) is not this key's at decision {record['decision']}")
        present = [f for f in FOUR if f in p]
        # the four adjudication fields: in a current run always all four; in a historical one, where recorded, all four
        if current or "adjudication_input" in p or "reason" in p:
            if len(present) != len(FOUR):
                return f"{key}: adjudication fields {sorted(set(FOUR) - set(present))} missing"
            if not isinstance(p["reason"], dict) or set(p["reason"]) != {"stage", "scenario", "rejection"}:
                return f"{key}: its reason is not a mapping of stage, scenario and rejection"
            reason = p["reason"]
            rejection, invalid = reason.get("rejection"), record["invalid_actions"].get(key)
            stage = rejection.get("stage") if isinstance(rejection, dict) else ("domain" if invalid is not None else None)
            if reason.get("stage") != stage:
                return f"{key}: its stage {reason.get('stage')!r} is not {stage!r}"
            model = p["kind"] == "model"
            want_input = (p.get("proposal") if p.get("status") == "accepted" else None) if model else None
            if _json(p["adjudication_input"]) != _json(record["proposed_actions"][key]) \
                    or (model and _json(p["adjudication_input"]) != _json(want_input)) \
                    or _json(p["applied_action"]) != _json(record["applied_actions"][key]) \
                    or _json(reason.get("scenario")) != _json(record["invalid_actions"].get(key)) \
                    or (model and _json(reason.get("rejection")) != _json(p.get("rejection"))):
                return f"{key}: its adjudication fields disagree with the record"
    dues, maps = {}, {}
    for name, value in results.items():
        m = re.match(r"^(due(?:-.+)?)#(\d+)$", name)
        if m and int(m.group(2)) == local:
            dues[m.group(1)] = value
    if decided:
        named = [i.get("actor") for v in dues.values() if isinstance(v, list) for i in v if isinstance(i, dict)]
        if sorted(named) != sorted(decided):
            return f"its due results name {sorted(named)}, its record decided {sorted(decided)}"
    # each decision instance and bound result at its due item's position (the due task's order is the map's order)
    from planspiel.scenarios import deciding
    roles = list(deciding(engine)) if engine is not None else []
    for due_name, items in dues.items():
        if not isinstance(items, list):
            return f"its due result {due_name} is not a list"
        # the map that owns this due list, and only its names: a cast role's due-<tok> list is its own scripted,
        # decision and bound instances; the shared due list is decide's - and, with a single deciding role, its model's
        if due_name == "due":
            bases = {"decide"}
            model_bases = {names.bind(roles[0]), names.decision(roles[0])} if len(roles) == 1 else set()
        else:
            owners = [r for r in roles if names.due(r, True) == due_name]
            bases = {names.scripted_map(owners[0], True)} if owners else set()
            model_bases = {names.bind(owners[0]), names.decision(owners[0])} if owners else set()
        for i, item in enumerate(items):
            actual = None
            for base in bases | model_bases:
                name = f"{base}#{local}[{i}]"
                v = results.get(name)
                if isinstance(v, dict) and "actor" in v and v.get("actor") != item.get("actor"):
                    return (f"{name} is bound to {v.get('actor')!r}, the due item at its position is "
                            f"{item.get('actor')!r}")
                if name in results:
                    actual = "model" if base in model_bases else (actual or "scripted")
            # a decision's kind is the collected instance's, not the record's label
            key = item.get("actor")
            if engine is None:                    # without the scenario the instances cannot be named
                continue
            if key in agents and actual is not None:
                claimed = "model" if agents[key].get("kind") == "model" else "scripted"
                if claimed != actual:
                    return (f"{key}: recorded as {agents[key].get('kind')!r}, its collected instance at position {i} is "
                            f"a {actual} decision")
            elif key in agents and actual is None and key in decided:
                return f"{key}: no decision instance at its due position {i}"
            # the producer of a script or a forced action is the assigned agent: the due item's effective agent
            assigned = item.get("agent")
            if current and key in agents and not isinstance(assigned, str):
                return f"{key}: its due item names no assigned agent ({assigned!r}) - the producer cannot be checked"
            if key in agents and isinstance(assigned, str):
                p = agents[key]
                if p.get("kind") == "model":
                    got = p.get("identity") or (p.get("model") or {}).get("identity")
                    if got != assigned:
                        return f"{key}: decided by model {got!r}, the assigned agent at its position is {assigned!r}"
                elif assigned.startswith("do:"):
                    if p.get("kind") != "forced" or _json(p.get("action")) != _json(json.loads(assigned[3:])):
                        return (f"{key}: recorded as {p.get('kind')!r} {p.get('policy') or p.get('action')!r}, the "
                                f"assigned agent at its position is the forced action {assigned[3:]}")
                elif p.get("kind") != "scripted" or p.get("policy") != assigned:
                    return (f"{key}: recorded as {p.get('kind')!r} {p.get('policy') or p.get('action')!r}, the "
                            f"assigned agent at its position is policy {assigned!r}")
    return None


def _decision_results(results: Dict, local: int, record: Dict) -> Optional[str]:
    """Why a moment's decision results are not the decisions its record applies, or None: one decision result per
    decided key at that iteration - a scripted decision instance (decide*, scripted-<tok>) or a model decision's
    bound result (bind-<tok>) - with exactly the record's actor and proposed action. A moment with no decider
    (an empty map) has none."""
    from planspiel import names
    got = []
    for name, value in results.items():
        m = _ITERATION.search(name)
        if not m or int(m.group(1)) != local:
            continue
        base = name[:m.start()]
        if names.decision_instance(name) == "scripted" or names._token_family(base) == ("bind", ""):
            got.append(value)
    decided = sorted(record.get("decided") or [])
    actors = sorted(v.get("actor") for v in got if isinstance(v, dict))
    if len(got) != len(decided) or actors != decided:
        return f"its decision results name {actors}, its record decided {decided}"
    proposed = record.get("proposed_actions") or {}
    wrong = sorted(v["actor"] for v in got if v.get("action") != proposed.get(v["actor"]))
    return f"the decision results of {wrong} are not the actions its record proposes" if wrong else None


def verify_chain(runs, engine=None, scenario=None, first=None, current: bool = False) -> Tuple[Dict, List[Dict]]:
    """Verify a chain of runs as the service holds them - [(run id, task results)], in order, empty runs included -
    and return (its start state, [{"run", "local", "record", "state"}] per decision). Every run is checked: its
    start (an original's admit with its producer; a restored start's resume with its producer and scenario); each
    continuation's lineage (kind "continuation", parent = the run before, cut = that run's last decision,
    checkpoint and source = its last state, the source's producer); `first`, for a chain that starts restored (a
    checkpoint branch): the lineage its first run must carry {"kind", "branch_of", "after_decision", "state"}; the
    advance results numbered 1..m without a gap or an extra; each record contiguous in the global decisions,
    starting where the step before ended, ending in the state it names, made by a compatible producer, with
    decision provenance for exactly its decided keys and the scenario hash of the state it started from; with
    `engine`, each transition again from its start and recorded decisions (core.replay_step - no agent, no
    model). BranchWithheld otherwise, with the reason."""
    if not runs:
        raise BranchWithheld("the chain has no runs")
    entries, state, previous_run, start = [], None, None, None
    for i, (rid, results) in enumerate(runs):
        if not isinstance(results, dict):
            raise BranchWithheld(f"run {rid}: its results are not available")
        restored = i > 0 or first is not None
        head = results.get("resume") if restored else results.get("admit")
        if not isinstance(head, dict) or not isinstance(head.get("state"), dict):
            raise BranchWithheld(f"run {rid}: no {'resume' if restored else 'admit'} start")
        if "engine" not in head:
            raise BranchWithheld(f"run {rid}: its {'restored' if restored else 'recorded'} start names no producer")
        _producer(head["engine"], f"run {rid}, its {'restored' if restored else 'recorded'} start")
        if scenario is not None and head.get("scenario") != scenario:
            raise BranchWithheld(f"run {rid}: its start is of scenario {head.get('scenario')!r}, not {scenario!r}")
        if restored:
            lineage = results.get("lineage")
            if not isinstance(lineage, dict):
                raise BranchWithheld(f"run {rid}: no lineage - not linked to the run before")
            source = lineage.get("source") if isinstance(lineage.get("source"), dict) else {}
            if i == 0:
                want = first
                parent, cut, at = want["branch_of"], want["after_decision"], want["state"]
            else:
                want = {"kind": "continuation"}
                parent, cut, at = previous_run, state["decisions"], state
            h = core.digest(at)
            got = {"kind": lineage.get("kind"), "branch_of": lineage.get("branch_of"),
                   "after_decision": lineage.get("after_decision"), "checkpoint_hash": lineage.get("checkpoint_hash"),
                   "source run": source.get("run"), "source decision": source.get("decision"),
                   "source state": source.get("state_hash")}
            expected = {"kind": want["kind"], "branch_of": parent, "after_decision": cut, "checkpoint_hash": h,
                        "source run": parent, "source decision": cut, "source state": h}
            wrong = {key: got[key] for key in expected if got[key] != expected[key]}
            if wrong:
                raise BranchWithheld(f"run {rid}: its lineage {wrong} is not {({key: expected[key] for key in wrong})}"
                                     f" - not linked to run {parent} after decision {cut}")
            _producer(source.get("producer"), f"run {rid}, its lineage's source")
            if core.digest(head["state"]) != h:
                raise BranchWithheld(f"run {rid}: its start is not the state its lineage names")
            if head.get("origin") != lineage.get("checkpoint_hash"):     # the start's own record of its lineage
                raise BranchWithheld(f"run {rid}: its start names origin {head.get('origin')!r}, its lineage "
                                     f"{lineage.get('checkpoint_hash')!r}")
        state = head["state"]
        if start is None:
            start = state
        numbers = sorted(int(m.group(1)) for m in map(ADVANCE.match, results) if m)
        if numbers != list(range(1, len(numbers) + 1)):
            raise BranchWithheld(f"run {rid}: its moments are numbered {numbers} - a gap or an extra transition")
        for local in numbers:
            step = results[f"advance#{local}"]
            record = step.get("record") if isinstance(step, dict) else None
            if record is None:
                if local != numbers[-1] or not state.get("done"):
                    raise BranchWithheld(f"run {rid}, moment {local}: no record before the world ended")
                continue
            n = record.get("decision")
            if type(n) is not int or n != state["decisions"] + 1:
                raise BranchWithheld(f"run {rid}: decision {n} follows decision {state['decisions']} - the "
                                     "decisions are not contiguous")
            if scenario is not None and step.get("scenario") != scenario:
                raise BranchWithheld(f"run {rid}, decision {n}: of scenario {step.get('scenario')!r}")
            if record.get("previous_state_hash") != core.digest(state):
                raise BranchWithheld(f"run {rid}, decision {n}: does not start where the step before ended")
            if core.digest(step.get("state")) != record.get("resulting_state_hash"):
                raise BranchWithheld(f"run {rid}, decision {n}: its state is not the one its record names")
            if record.get("scenario_hash") != core.digest(state.get("scenario")):
                raise BranchWithheld(f"run {rid}, decision {n}: its scenario hash is not the state's")
            _producer(record.get("engine"), f"run {rid}, decision {n}")
            agents = record.get("agents")
            if not isinstance(agents, dict) or sorted(agents) != sorted(record.get("decided") or []):
                raise BranchWithheld(f"run {rid}, decision {n}: its decision provenance does not name exactly its "
                                     f"decided keys {record.get('decided')}")
            problem = _record_evidence(results, local, record, engine, current) or _decision_results(results, local,
                                                                                                     record)
            if problem:
                raise BranchWithheld(f"run {rid}, decision {n}: {problem}")
            if engine is not None:
                again, _, _ = core.replay_step(state, record, engine)
                if core.digest(again) != record["resulting_state_hash"]:
                    raise BranchWithheld(f"run {rid}, decision {n}: the recorded decisions from its start do not "
                                         "give its recorded state")
            state = step["state"]
            entries.append({"run": rid, "local": local, "record": record, "state": state})
        previous_run = rid
    return start, entries


def checkpoint(runs, k: int, engine=None, row: Optional[Dict] = None, scenario=None) -> Dict:
    """The verified state after decision k of an original world, from its ordered runs as the service holds them -
    [(run id, task results)], the original first, each continuation after the run it continues, empty runs
    included. The chain is verified (verify_chain: starts, producers, lineage, moments, records, provenance and -
    with `engine` - every transition again from its start and recorded decisions); with `row`, the original's own
    row must agree with the service exactly: its start (and start hash), its number of decisions, every record and
    its final state - a valid world of another seed, or another record, is not this original. The state after k is
    located inside its own run, and the next ordered keys are the original's decision k + 1. {"state", "owner_run",
    "local", "n", "next": {"decision", "owner_run", "local", "decided"}, "history", "source"}; BranchWithheld
    otherwise. Seals are checked by the caller (Runner.pair); a seal says the service's history is intact, not that
    it is this world."""
    start, entries = verify_chain(runs, engine, scenario)
    n = len(entries)
    final = entries[-1]["state"] if entries else start
    if not final.get("done"):
        raise BranchWithheld(f"the original did not end ({n} decisions) - an incomplete original is not branched")
    if row is not None:
        if row.get("start") is None or core.digest(row["start"]) != row.get("start_hash") \
                or core.digest(start) != row.get("start_hash"):
            raise BranchWithheld("the service's start is not the original row's start")
        if n != row.get("moments") or len(row.get("steps") or []) != n:
            raise BranchWithheld(f"the service holds {n} decisions, the original's row {row.get('moments')}")
        for e, s in zip(entries, row["steps"]):
            if core.canonical(e["record"]) != core.canonical(s["record"]):
                raise BranchWithheld(f"the service's record of decision {e['record']['decision']} is not the "
                                     "original row's")
        if core.digest(final) != row.get("final_hash"):
            raise BranchWithheld("the service's final state is not the original row's")
    if type(k) is not int or not 1 <= k <= n - 1:
        raise BranchWithheld(f"the cut after decision {k!r} is outside the world's {n} decisions (1 to {n - 1})")
    at, nxt = entries[k - 1], entries[k]
    if sorted(at["state"]["pending"]) != sorted(nxt["record"]["decided"]):
        raise BranchWithheld(f"the state after decision {k} has pending {sorted(at['state']['pending'])}, the "
                             f"original decided {sorted(nxt['record']['decided'])} at {k + 1}")
    owner_results = dict(runs)[at["run"]]
    return {"state": at["state"], "owner_run": at["run"], "local": at["local"], "n": n,
            "next": {"decision": k + 1, "owner_run": nxt["run"], "local": nxt["local"],
                     "decided": list(nxt["record"]["decided"])},
            "history": entries[:k],
            "source": source_from(owner_results, at["state"], at["run"], read_back=True)}


def prefix_checkpoint(runs, k: int, run_id: str, engine=None, row: Optional[Dict] = None, scenario=None) -> Dict:
    """The verified checkpoint of a bounded parent: its one run as the service holds it - [(run id, task
    results)], read back by the run id the experiment submitted for this parent (`run_id`; another run's records,
    even with an equal state, are not this parent) - verified as a chain (verify_chain: start, producer, every
    record and transition again from its start), agreeing with the parent's row, holding exactly k transitions in
    its one run, unfinished at k, and without any model request (a scripted parent makes no inference).
    {"state", "owner_run", "local", "n", "history", "source"}; BranchWithheld otherwise."""
    if type(k) is not int or k < 1:
        raise BranchWithheld(f"the prefix k {k!r} is not a whole number of at least 1")
    if len(runs) != 1:
        raise BranchWithheld(f"the parent is one run; {len(runs)} were read back")
    rid, results = runs[0]
    if rid != run_id:
        raise BranchWithheld(f"the records read back are run {rid}, the parent is run {run_id}")
    inference = sorted(n for n in results if isinstance(n, str) and ("_model#" in n or "_request#" in n))
    if inference:
        raise BranchWithheld(f"the parent made model requests {inference[:3]} - a scripted parent makes none")
    start, entries = verify_chain(runs, engine, scenario)
    if row is not None:
        if row.get("start") is None or core.digest(start) != row.get("start_hash"):
            raise BranchWithheld("the service's start is not the parent row's start")
        own = [st["record"] for st in row.get("steps") or []]
        if [core.canonical(e["record"]) for e in entries] != [core.canonical(r) for r in own]:
            raise BranchWithheld(f"the service holds {len(entries)} decision record(s) of the parent, its row "
                                 f"{len(own)} - not the same records")
    if len(entries) != k:
        raise BranchWithheld(f"the parent's run holds {len(entries)} decision(s), the prefix k is {k}")
    for e in entries:                          # each step's recorded completion flag against its own state
        step = results.get(f"advance#{e['local']}")
        done = step.get("done", "absent") if isinstance(step, dict) else "absent"
        if type(done) is not bool:
            raise BranchWithheld(f"the parent's step {e['record']['decision']}: its recorded completion flag (done) "
                                 f"is {done!r}, not true or false")
        if done != bool(e["state"].get("done")):
            raise BranchWithheld(f"the parent's step {e['record']['decision']}: its recorded completion flag (done) "
                                 f"{done} contradicts its state ({e['state'].get('done')})")
    at = entries[-1]
    if at["run"] != rid:
        raise BranchWithheld(f"decision {k} is recorded in run {at['run']}, not the parent's run {rid}")
    if at["state"].get("done"):
        raise BranchWithheld(f"the parent's world ended at decision {k} - no suffix can start")
    return {"state": at["state"], "owner_run": rid, "local": at["local"], "n": k, "history": entries,
            "source": source_from(results, at["state"], rid, read_back=True)}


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
    """A submission whose outcome is not known (R2): Gleitzeit may have created the run, or not. Planspiel
    never sends it again: check Gleitzeit before resubmitting.
    Gleitzeit says so itself with gleitzeit.client.OutcomeUnknownError, recognised by its class: its client
    sends a write at most once and raises that error when the answer is lost (Gleitzeit 0.6.0,
    client/mixins/retry.py; docs/CLIENT_GUIDE.md "sent at most once"). Every other failure of a submission
    is treated as an unknown outcome too - Planspiel does not judge whether the request left."""

    def __init__(self, what: str, cause: BaseException):
        gz_says = isinstance(cause, OutcomeUnknownError)
        super().__init__(f"outcome unknown - {what} {'(Gleitzeit: ' if gz_says else '('}{type(cause).__name__}: "
                         f"{cause}) - Gleitzeit may have created the run; it is not sent again: check Gleitzeit "
                         "before resubmitting")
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


class HistoricalReplayRefused(ValueError):
    """A replay of a run whose model decisions the 0.5.4 decision form made: refused before submission."""


async def decision_form_0_5_4(c, run_id: str) -> list:
    """The tasks of run `run_id` that the 0.5.4 decision form made (gz.ollama `agent`, `read_action`)."""
    from planspiel.names import DECISION_FORM_0_5_4
    found = [t.get("name") if isinstance(t, dict) else getattr(t, "name", None)
             for t in await c.get_workflow_tasks(run_id)]
    return sorted(n for n in found if n and DECISION_FORM_0_5_4.match(n))


async def replay(of: str, definition: Dict, timeout: int = 3600, submitted=None, collected=None) -> gz.Run:
    """A Gleitzeit replay of run `of` with `definition`, waited for, as a Run
    with its tasks (each says whether it was reused: `reused_from`) and results.
    (Gleitzeit 0.6.0 has no Workflow.replay returning a Run: its builder has no replay, and the client's
    replay_workflow returns the new run's id - on Gleitzeit's list.)
    `submitted(workflow_id)`: told the new run's id as soon as Gleitzeit gives it.

    A run whose model decisions the 0.5.4 decision form made is never replayed: its decisions cannot be
    played back by today's body, and a replay would make fresh inferences in their place. Refused before
    submission (HistoricalReplayRefused); the run's records stay readable and play back offline."""
    async with GleitzeitClient(API) as c:
        old = await decision_form_0_5_4(c, of)
        if old:
            raise HistoricalReplayRefused(
                f"run {of}: its model decisions were made by the 0.5.4 decision form ({old[0]}, {len(old)} tasks) "
                "- a replay would infer anew instead of playing them back; refused before submission (the run "
                "is read and played back offline)")
        problem = original_problem(await task_results(of), of)
        if problem:                            # before submission: a replay reuses the original's producers
            from planspiel.identity import ProducerRefused
            raise ProducerRefused(f"replay of {of} refused before submission: {problem}")
        plan = await _send(f"the replay of {of}", c.replay_workflow(of, workflow=definition))
        if submitted:
            submitted(plan["workflow_id"])
        run = await _collect(c, plan["workflow_id"], timeout)
    if collected:
        collected(run.workflow_id, run.status)
    run.plan = plan
    return run


async def submit_and_collect(definition: Dict, timeout: int = 3600, submitted=None, collected=None) -> gz.Run:
    """Submit `definition` to the configured Gleitzeit (API - explicitly, so that the address never depends on
    a default: Gleitzeit's builder ignored GLEITZEIT_API_URL before 0.5.9, F12) and wait for it, as a Run with its tasks and results - what the builder's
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
    """How many of the run's logical decisions Gleitzeit reused - each once, whatever made it: a model decision
    (agent-<tok>#k[i], 0.5.4's agent#k[i]) or a scripted one (decide#k[i], decide_<role>#k[i],
    scripted-<tok>#k[i]). The steps inside a model decision and the maps' collectors are not decisions
    (planspiel.names.decision_instance). Both name generations are read."""
    from planspiel.names import decision_instance
    return sum(1 for n, t in run.tasks.items() if decision_instance(n) and t.get("reused_from"))


def reused(run: gz.Run, prefix: str) -> int:
    """How many of the run's tasks named prefix#... Gleitzeit reused from another run."""
    return sum(1 for name, t in run.tasks.items() if name.startswith(prefix + "#") and t.get("reused_from"))


if __name__ == "__main__":
    from planspiel import core
    from planspiel.scenarios import illness_x as engine, subjects

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--policy", default="scan_now", help="the original's policy")
    parser.add_argument("--after", type=int, default=2, help="branch after this decision")
    parser.add_argument("--policies", nargs="+", default=["scan_12h", "no_scan"])
    args = parser.parse_args()

    original = encounter.run(args.seed, args.policy, None, None, None, None, 90, "illness_x", None, timeout=600,
                             api_url=API)
    assert original.ok, original.status
    out = {"original": original.workflow_id, "branched_after_decision": args.after, "branches": {}}
    for policy in args.policies:
        definition = encounter.to_dict(args.seed, f"{args.policy}>{policy}@{args.after}", None, None, None, None, 90,
                                       "illness_x", None)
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
