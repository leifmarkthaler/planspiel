#!/usr/bin/env python3
"""
One synthetic world (one or more patients, one MRI) as a Gleitzeit run - one
loop iteration per decision moment.

    python workflow.py --policy mri_now --seed 7
    python workflow.py --policy mri_now --seed 9 --patients 2

Per iteration:
  decide   a map over the patients who decide now - each agent gets ONLY its
           patient's observation (`item`: {patient, observation}), never the
           state, never another patient; here a scripted policy, later a model
  advance  the engine: step(state, {patient: action}) - applies the actions
           (shared resources by the hospital's rule), runs the events up to the
           next decision moment; returns the new state, who decides next with
           their observations, and the transition record. The loop's final
           task: its result is the next iteration's `previous`.
The loop ends with the world (`done == True`) or after 90 decision moments.

At the end the trajectory is checked against the engine itself: the records
chain, and exact playback of the applied actions - without Gleitzeit, without
agents - ends in the same final state hash.
"""
import argparse
import json
import os

import gleitzeit as gz

CES = os.path.dirname(os.path.abspath(__file__))


@gz.task(timeout=60)
def admit(seed, patients, ces_path, spacing_min=30, mri_units=None):
    """The world's start: state 0 and who decides first."""
    import sys
    sys.path.insert(0, ces_path)
    from ces import engine
    state = engine.initial_state(seed, patients=patients, spacing_min=spacing_min, mri_units=mri_units)
    return {"state": state, "pending": [{"patient": pid, "observation": engine.observe(state, pid)}
                                        for pid in state["pending"]], "record": None, "done": False}


@gz.task(timeout=60)
def decide(item, policy, ces_path):
    """An agent - it sees one patient's observation, nothing else."""
    import sys
    sys.path.insert(0, ces_path)
    from ces.policies import POLICIES
    return {"patient": item["patient"], "action": POLICIES[policy](item["observation"])}


@gz.task(timeout=60)
def advance(previous, decisions, ces_path):
    """The engine: one decision moment's consequences (pure - running it twice
    gives the same result, so a redelivered task changes nothing)."""
    import sys
    sys.path.insert(0, ces_path)
    from ces import core, engine
    actions = {d["patient"]: d["action"] for d in decisions if d}
    state, observations, record = core.step(previous["state"], actions, engine)
    return {"state": state, "pending": [{"patient": pid, "observation": o} for pid, o in observations.items()],
            "record": record, "done": state["done"]}


@gz.task(timeout=60)
def due(previous):
    """Who decides at this moment ({patient, observation} each) - a task of its
    own: a map's items are a task's result (and so the run records who decided)."""
    return previous["pending"]


@gz.task(timeout=60)
def prompt(item):
    """The model agent's request - built from one patient's observation only."""
    import json
    obs = item["observation"]
    return ("You are the physician responsible for this patient in the emergency department. "
            "Decide the single next action.\n\n"
            f"Observation:\n{json.dumps(obs, indent=1)}\n\n"
            "Possible actions: order_labs, order_mri, start_antibiotics, consult_surgery, "
            "wait (with hours 1-12), discharge.\n"
            "Answer with JSON only, e.g. {\"action\": \"order_labs\"} or {\"action\": \"wait\", \"hours\": 4}.")


@gz.task(timeout=60)
def read_action(item, reply):
    """The model's answer as an action. Not repaired into something else: an
    answer that is not a known action goes to the engine as it is - the engine
    records it as invalid and lets the patient wait an hour."""
    import json
    import re
    text = (reply or {}).get("response", "") if isinstance(reply, dict) else str(reply)
    try:
        found = re.search(r"\{.*\}", text, re.S)
        action = json.loads(found.group(0)) if found else {"action": None}
        if not isinstance(action, dict):
            action = {"action": None}
    except ValueError:
        action = {"action": None}
    action = {k: v for k, v in action.items() if k in ("action", "hours")}
    return {"patient": item["patient"], "action": action, "raw": text[:500]}


def model_decision(item, model):
    reply = gz.ollama(prompt(item), model, format="json", think=False, timeout=300, name="agent")
    return read_action(item, reply)


def course(previous, agent, ces_path):
    """agent: a scripted policy (mri_now, mri_12h, no_mri) or "ollama:<model>"."""
    if agent.startswith("ollama:"):
        model = agent.split(":", 1)[1]
        decisions = gz.map(lambda item: model_decision(item, model), due(previous), name="decide")
    else:
        decisions = gz.map(lambda item: decide(item, agent, ces_path), due(previous), name="decide")
    return advance(previous, decisions, ces_path)


@gz.workflow
def encounter(seed, policy, ces_path, patients=1, spacing_min=30, mri_units=None):
    start = admit(seed, patients, ces_path, spacing_min, mri_units)
    return gz.loop(lambda previous: course(previous, policy, ces_path),
                   start=start, until="done == True", max_iterations=90, name="course")


def records_of(results):
    """The transition records in decision order, from {task name: result}."""
    out, i = [], 1
    while f"advance#{i}" in results:
        out.append(results[f"advance#{i}"]["record"])
        i += 1
    return out


def run_world(seed, agent, patients=1, max_runs=10, spacing_min=30, mri_units=None):
    """A whole world - in one run, or several: a Gleitzeit run holds at most
    90 decision moments here (a loop: at most 100 iterations, a run at most
    200 graph commits - each moment is two: the iteration and its map). When
    a run's loop ends before the world, the next run continues from its last
    state (lineage kind "continuation": the run before, the decision moment,
    the state's hash). Returns (the runs' ids, all records in order, the
    final state)."""
    import asyncio
    import sys
    sys.path.insert(0, CES)
    from ces import core
    from branch import encounter_from, task_results

    run = encounter.run(seed, agent, CES, patients, spacing_min, mri_units, timeout=1800)
    runs, records = [run.workflow_id], []
    while True:
        if run.status != "completed":
            raise RuntimeError(f"run {run.workflow_id}: {run.status}")
        part = records_of(asyncio.run(task_results(run.workflow_id)))
        records += part
        state = run.result["state"]
        if state["done"] or len(runs) >= max_runs:
            return runs, records, state
        run = encounter_from.run(state, agent, CES, run.workflow_id, state["decisions"], core.digest(state),
                                 "continuation", timeout=1800)
        runs.append(run.workflow_id)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, CES)
    from ces import core, engine

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--policy", "--agent", dest="policy", default="mri_now",
                        help="a scripted policy (mri_now, mri_12h, no_mri) or ollama:<model>")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--patients", type=int, default=1)
    parser.add_argument("--together", action="store_true", help="the patients arrive at the same time")
    parser.add_argument("--mri-units", type=int, default=None, help="scanners (default: the scenario's 1)")
    args = parser.parse_args()
    spacing = 0 if args.together else 30

    runs, records, final = run_world(args.seed, args.policy, args.patients, spacing_min=spacing, mri_units=args.mri_units)
    chain = all(b["previous_state_hash"] == a["resulting_state_hash"] for a, b in zip(records, records[1:]))
    replayed = core.playback(engine.initial_state(args.seed, patients=args.patients, spacing_min=spacing,
                                                  mri_units=args.mri_units), records, engine)
    print(json.dumps({
        "runs": runs,
        "world_ended": final["done"], "end": final["end"], "clock_h": round(final["clock"] / 60, 2),
        "decision_moments": len(records),
        "outcomes": {pid: engine.outcome(final, pid) for pid in sorted(final["patients"])},
        "mri_allocations": [a for r in records for a in r["allocations"]],
        "actions": [" ".join(f"{p}:{a['action']}" + (f"({a['hours']}h)" if "hours" in a else "")
                             for p, a in sorted(r["applied_actions"].items())) for r in records],
        "invalid_actions": [{"decision": r["decision"], **r["invalid_actions"]} for r in records if r["invalid_actions"]],
        "records_chain": chain,
        "final_hash": core.digest(final),
        "playback_hash_matches": core.digest(replayed) == core.digest(final),
    }, indent=1))
    if not final["done"]:
        sys.exit(f"the world did not end within {len(runs)} runs - stopped at {final['clock'] / 60:.1f} h")
