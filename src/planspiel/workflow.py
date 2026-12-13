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
import sys
import os

import gleitzeit as gz

from planspiel.scenarios import DEFAULT


def model_input(scenario):
    """A declarative scenario's canonical model (planspiel.model), else None - a
    declared input of the run's first task, so Gleitzeit records and archives the
    model itself, not only its digest (the declared-inputs principle)."""
    from planspiel.scenarios import load
    return getattr(load(scenario), "MODEL", None)


@gz.task(timeout=60)
def admit(seed, scenario, world, model=None, snapshot=None):
    """The world's start: state 0 and who decides first. `scenario`: the
    scenario module (scenarios.load); `world`: its initial_state's arguments;
    `model`: a declarative scenario's canonical model (checked against the module).
    `snapshot`: the hash of the Studio snapshot this run was approved for - carried only so the run
    names it in Gleitzeit (one of its recorded inputs); it changes nothing here.
    The scenario's name travels next to the state (not in it) to every step."""
    from planspiel import core
    from planspiel.model import check_run_model
    from planspiel.scenarios import load, pending_items
    engine = load(scenario)
    check_run_model(engine, model, scenario)
    state = engine.initial_state(seed, **world)
    # a world may end before anyone decides (initial_state already done)
    return {"state": state, "scenario": scenario, "record": None, "done": state["done"],
            "pending": pending_items(engine, {k: engine.observe(state, k) for k in state["pending"]}, state),
            "informants": core.informants(state, engine)}


@gz.task(timeout=60)
def decide(item, scenario="spondylodiscitis"):
    """A scripted agent - `item["agent"]`, the one deciding at this moment; it
    sees one decider's observation, nothing else. Its input is the item alone,
    so a replay that changes the agent only from decision k on finds decisions
    1..k with the same input - and Gleitzeit reuses them."""
    from planspiel.agents import scripted_provenance
    from planspiel.scenarios import load, resolve
    return {"actor": item["actor"],
            "action": resolve(load(scenario), item["agent"], item["decision"], item.get("role"),
                              item.get("actor"))(item["observation"]),
            "provenance": scripted_provenance(item["agent"])}


@gz.task(timeout=60)
def advance(previous, decisions):
    """The engine: one decision moment's consequences (pure - running it twice
    gives the same result, so a redelivered task changes nothing)."""
    from planspiel import core
    from planspiel.scenarios import load, pending_items
    scenario = previous.get("scenario", "spondylodiscitis")   # runs from before scenarios were selectable
    if previous["state"]["done"]:
        # a loop checks `until` after an iteration: a world that was over at its
        # start still gets one - it changes nothing and records no step
        return {**previous, "record": None, "done": True, "pending": [], "informants": {}}
    # one list per role (a cast), or one list: the decisions of this moment
    decisions = [d for x in decisions for d in (x if isinstance(x, list) else [x])]
    actions = {d["actor"]: d["action"] for d in decisions if d}
    # what came from outside at this moment (a conversation's transcript), next to the action
    inputs = {d["actor"]: d["input"] for d in decisions if d and "input" in d}
    engine = load(scenario)
    state, observations, record = core.step(previous["state"], actions, engine, inputs)
    # who decided, per decider: model, digest, settings, prompt and answer hashes - or the policy
    record["agents"] = {d["actor"]: d.get("provenance") for d in decisions if d}
    # the informants' views travel beside `pending`, not in it: an agent's task gets
    # its `pending` item and must never see what only the informant knows
    return {"state": state, "scenario": scenario, "record": record, "done": state["done"],
            "pending": pending_items(engine, observations, state),
            "informants": core.informants(state, engine)}


@gz.task(timeout=60)
def due(previous, role=None, agent=None):
    """Who decides at this moment (each pending item - of `role`, if given)
    with the number of this decision moment (a counter, not hidden state) and
    `agent`: the agent that decides now - a switching spec "A>B@k" resolved to
    A or B (scenarios.effective). A task of its own: a map's items are a task's
    result, so the run records who decided, and by whom."""
    from planspiel.scenarios import effective
    n = previous["state"]["decisions"] + 1
    return [{**item, "decision": n, **({"agent": effective(agent, n, item.get("actor"))} if agent is not None else {})}
            for item in previous["pending"] if role is None or item.get("role") == role]


@gz.task(timeout=60)
def prompt(item, scenario="spondylodiscitis"):
    """The model agent's request - the scenario's prompt(), from one decider's
    observation only (with ROLES: prompt(observation, role))."""
    from planspiel.scenarios import load
    engine = load(scenario)
    if not hasattr(engine, "prompt"):
        raise TypeError(f"scenario {scenario} has no prompt(observation) - it has no model agents yet")
    situation = (engine.prompt(item["observation"], item["role"]) if hasattr(engine, "ROLES")
                 else engine.prompt(item["observation"]))
    # with ACTIONS the answer format comes from the declaration the kernel checks against
    return situation + ("\n\n" + item["answer"]["format"] if item.get("answer") else "")


@gz.task(timeout=60)
def read_action(item, request, reply):
    """The model's answer as an action - not repaired into something else: an
    answer that is not a known action goes to the engine as it is (recorded
    as invalid, the patient waits an hour) - with its provenance."""
    from planspiel.agents import model_provenance, parse_action
    text = (reply or {}).get("response", "") if isinstance(reply, dict) else str(reply)
    return {"actor": item["actor"], "action": parse_action(text, declared=bool(item.get("answer"))),
            "provenance": model_provenance(reply, request)}


def model_decision(item, model, options=None, scenario=DEFAULT):
    request = prompt(item, scenario)
    extra = {"options": options} if options else {}
    reply = gz.ollama(request, model, format="json", think=False, timeout=300, name="agent", **extra)
    return read_action(item, request, reply)


def decisions_of(previous, agent, options, scenario, role=None, name="decide"):
    """A map over the deciders due now (of `role`, if given), each decided by the
    agent of this moment (`agent`, a switching spec resolved per moment by due)."""
    from planspiel.scenarios import switch_problem
    problem = switch_problem(agent)
    if problem:
        raise ValueError(problem)
    first = agent.split(">", 1)[0]
    if first.startswith("ollama:"):
        return gz.map(lambda item: model_decision(item, first.split(":", 1)[1], options, scenario),
                      due(previous, role, agent),
                      name=name)
    return gz.map(lambda item: decide(item, scenario), due(previous, role, agent), name=name)


def course(previous, agent, options=None, scenario=DEFAULT):
    """agent: who decides - a scripted policy of the scenario (spondylodiscitis:
    mri_now, mri_12h, no_mri) or "ollama:<model>"; or a cast {role: agent} -
    every role its own agent, one map per role (a role with nobody due at a
    moment: an empty map). options: the model's sampling settings
    (temperature, seed, ...) - given explicitly for experiments, else the
    model's own defaults apply (recorded)."""
    if isinstance(agent, str):
        return advance(previous, decisions_of(previous, agent, options, scenario))
    parts = [decisions_of(previous, spec, options, scenario, role, f"decide_{role}")
             for role, spec in sorted(agent.items())]
    return advance(previous, parts)


MAX_MOMENTS = 90     # per run: Gleitzeit's defaults allow 100 loop iterations, 200 graph versions
                     # (two per moment) - raise with GLEITZEIT_MAX_LOOP_ITERATIONS and
                     # GLEITZEIT_MAX_COMMITS_PER_RUN on the server, then pass max_moments


def world_args(patients=1, spacing_min=30, mri_units=None, world=None):
    """initial_state's arguments: `world` if given, else the spondylodiscitis
    shorthand (patients, spacing, scanners)."""
    if world is not None:
        return dict(world)
    return {k: v for k, v in {"patients": patients, "spacing_min": spacing_min, "mri_units": mri_units}.items()
            if v is not None}


@gz.workflow
def encounter(seed, policy, patients=1, spacing_min=30, mri_units=None, options=None, max_moments=MAX_MOMENTS,
              scenario=DEFAULT, world=None, snapshot=None):
    """One world. scenario: a module name (scenarios.load); world: its
    initial_state's arguments (default: patients / spacing_min / mri_units); snapshot: a Studio
    snapshot's hash - an input of the first task, so Gleitzeit shows which snapshot a run belongs to."""
    start = admit(seed, scenario, world_args(patients, spacing_min, mri_units, world), model_input(scenario),
                  snapshot)
    return gz.loop(lambda previous: course(previous, policy, options, scenario),
                   start=start, until="done == True", max_iterations=max_moments, name="course")


def records_of(results):
    """The transition records in decision order, from {task name: result}."""
    out, i = [], 1
    while f"advance#{i}" in results:
        if results[f"advance#{i}"]["record"] is not None:      # None: the world was over already
            out.append(results[f"advance#{i}"]["record"])
        i += 1
    return out


def run_world(seed, agent, patients=1, max_runs=10, spacing_min=30, mri_units=None, options=None,
              max_moments=MAX_MOMENTS, statuses=None, scenario=DEFAULT, world=None):
    """A whole world - in one run, or several: a Gleitzeit run holds at most
    90 decision moments here (a loop: at most 100 iterations, a run at most
    200 graph commits - each moment is two: the iteration and its map). When
    a run's loop ends before the world, the next run continues from its last
    state (lineage kind "continuation": the run before, the decision moment,
    the state's hash). Returns (the runs' ids, all records in order, the
    final state)."""
    import asyncio
    from planspiel import core
    from planspiel.branch import encounter_from, task_results

    from planspiel import branch
    # the configured Gleitzeit (GLEITZEIT_API_URL) explicitly: Gleitzeit 0.5.8's builder ignores it (F12)
    run = encounter.run(seed, agent, patients, spacing_min, mri_units, options, max_moments, scenario, world,
                        timeout=1800, api_url=branch.API)
    runs, records = [run.workflow_id], []
    while True:
        # completed_with_warnings: the loop reached max_moments before the world
        # ended (Gleitzeit says so since 0.5.1) - the next run continues it
        if statuses is not None:
            statuses.append(run.status)
        if run.status not in ("completed", "completed_with_warnings"):
            raise RuntimeError(f"run {run.workflow_id}: {run.status}")
        part = records_of(asyncio.run(task_results(run.workflow_id)))
        records += part
        state = run.result["state"]
        if state["done"] or len(runs) >= max_runs:
            return runs, records, state
        run = encounter_from.run(state, agent, run.workflow_id, state["decisions"], core.digest(state),
                                 "continuation", options, max_moments, scenario, timeout=1800,
                                 api_url=branch.API)
        runs.append(run.workflow_id)


if __name__ == "__main__":
    from planspiel import core
    from planspiel.scenarios import load

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--scenario", default=DEFAULT, help="a scenario module (default: spondylodiscitis)")
    parser.add_argument("--world", default=None,
                        help="initial_state's arguments as JSON (instead of --patients/--together/--mri-units)")
    parser.add_argument("--policy", "--agent", dest="policy", default="mri_now",
                        help="a scripted policy (mri_now, mri_12h, no_mri) or ollama:<model>")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--patients", type=int, default=1)
    parser.add_argument("--together", action="store_true", help="the patients arrive at the same time")
    parser.add_argument("--mri-units", type=int, default=None, help="scanners (default: the scenario's 1)")
    parser.add_argument("--max-moments", type=int, default=MAX_MOMENTS,
                        help="decision moments per run (more needs raised Gleitzeit limits on the server)")
    parser.add_argument("--options", default=None,
                        help='a model agent\'s sampling settings as JSON, e.g. \'{"temperature": 0, "seed": 1}\'')
    args = parser.parse_args()
    spacing = 0 if args.together else 30

    options = json.loads(args.options) if args.options else None
    engine = load(args.scenario)
    world = world_args(args.patients, spacing, args.mri_units, json.loads(args.world) if args.world else None)
    statuses = []
    runs, records, final = run_world(args.seed, args.policy, options=options, max_moments=args.max_moments,
                                     statuses=statuses, scenario=args.scenario, world=world)
    chain = all(b["previous_state_hash"] == a["resulting_state_hash"] for a, b in zip(records, records[1:]))
    replayed = core.playback(engine.initial_state(args.seed, **world), records, engine)
    print(json.dumps({
        "runs": runs, "run_statuses": statuses,
        "world_ended": final["done"], "end": final["end"], "clock_h": round(final["clock"] / 60, 2),
        "decision_moments": len(records),
        "outcomes": {pid: engine.outcome(final, pid) for pid in sorted(final["patients"])},
        "allocations": [a for r in records for a in r["allocations"]],
        "actions": [" ".join(f"{p}:{a['action']}" + (f"({a['hours']}h)" if "hours" in a else "")
                             for p, a in sorted(r["applied_actions"].items())) for r in records],
        "invalid_actions": [{"decision": r["decision"], **r["invalid_actions"]} for r in records if r["invalid_actions"]],
        "records_chain": chain,
        "final_hash": core.digest(final),
        "playback_hash_matches": core.digest(replayed) == core.digest(final),
    }, indent=1))
    if not final["done"]:
        sys.exit(f"the world did not end within {len(runs)} runs - stopped at {final['clock'] / 60:.1f} h")
