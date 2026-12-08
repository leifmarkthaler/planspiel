#!/usr/bin/env python3
"""
Check a scenario against the kernel's rules - before it runs in Gleitzeit.

    python -m gleitzeit_simulator.checks cauda_equina --seeds 20
    python -m gleitzeit_simulator.checks mylab.scenarios.sepsis --world '{"patients": 2, "spacing_min": 0}'

Kernel only (no Gleitzeit): the scripted policies drive the worlds here, as a
test - experiments run in Gleitzeit (workflow.py, experiment.py). Checks:

  interface      the functions and SCENARIO (with a version) are there
  plain JSON     every state survives canonical JSON unchanged (no tuples, sets, objects)
  determinism    the same seed and policy twice: the same records, the same final state
  playback       the recorded actions alone reproduce every step (core.playback)
  ends           every world ends (done) within the decision budget
  no leak        no observation contains a hidden key (HIDDEN_KEYS) or "hidden"
  invalid        unparseable / unknown / malformed actions are recorded as invalid, not raised
  branching      from a checkpoint, the same policy ends in the original's final state

`observe` must not change the state - core.step checks that on every step.
"""
import argparse
import json
import sys
from typing import Dict, Iterable, List, Optional

from . import core
from .scenarios import REQUIRED, load, policies as policies_of

BAD_ACTIONS = [None, {"action": None}, {"action": "teleport"}, {"action": "wait", "hours": 99}, "not a dict"]


def _keys(value) -> Iterable[str]:
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from _keys(v)


def _drive(engine, start: Dict, policy, budget: int):
    """Like core.run, but keeps the observations and every state."""
    state, obs, steps = start, engine.observations(start), []
    seen = [obs]
    for _ in range(budget):
        if state["done"]:
            break
        state, obs, record = core.step(state, {p: policy(o) for p, o in obs.items()}, engine)
        steps.append((record, state))
        seen.append(obs)
    return state, steps, seen


def check_scenario(engine, seeds: Iterable[int] = range(10), worlds: Optional[List[Dict]] = None,
                   policies: Optional[Dict] = None, budget: int = 500) -> Dict[str, List[str]]:
    """{check: [failures]} - every list empty means the scenario passes."""
    failures: Dict[str, List[str]] = {k: [] for k in
                                      ("interface", "plain JSON", "determinism", "playback", "ends", "no leak",
                                       "invalid", "branching")}
    missing = [f for f in REQUIRED if not hasattr(engine, f)]
    if missing or "version" not in getattr(engine, "SCENARIO", {}):
        failures["interface"].append(f"missing: {missing or ['SCENARIO version']}")
        return failures
    policies = policies or policies_of(engine)
    hidden = set(getattr(engine, "HIDDEN_KEYS", ())) | {"hidden"}
    for world in worlds or [{}]:
        for seed in seeds:
            for name, policy in policies.items():
                where = f"seed {seed} world {world} policy {name}"
                start = engine.initial_state(seed, **world)
                final, steps, seen = _drive(engine, start, policy, budget)
                for state in [start] + [s for _, s in steps]:
                    if json.loads(core.canonical(state)) != state:
                        failures["plain JSON"].append(f"{where}: decision {state['decisions']}")
                        break
                again, steps2, _ = _drive(engine, engine.initial_state(seed, **world), policy, budget)
                if core.digest(again) != core.digest(final) or [r["resulting_state_hash"] for r, _ in steps] != \
                        [r["resulting_state_hash"] for r, _ in steps2]:
                    failures["determinism"].append(where)
                try:
                    if core.digest(core.playback(start, [r for r, _ in steps], engine)) != core.digest(final):
                        failures["playback"].append(where)
                except AssertionError as e:
                    failures["playback"].append(f"{where}: {e}")
                if not final["done"]:
                    failures["ends"].append(f"{where}: still running after {budget} decisions")
                leaked = sorted({k for obs in seen for k in _keys(obs) if k in hidden})
                if leaked:
                    failures["no leak"].append(f"{where}: observation has {leaked}")
                if len(steps) >= 2:
                    k = len(steps) // 2
                    checkpoint = steps[k - 1][1]
                    branched, _ = core.run(checkpoint, policy, engine, max_decisions=budget)
                    if core.digest(branched) != core.digest(final):
                        failures["branching"].append(f"{where}: branch after decision {k} differs")
            # malformed actions at the first moment: recorded, never raised
            start = engine.initial_state(seed, **world)
            for bad in BAD_ACTIONS:
                try:
                    _, _, record = core.step(start, {p: bad for p in start["pending"]}, engine)
                except Exception as e:          # noqa: BLE001 - the point is that nothing raises
                    failures["invalid"].append(f"seed {seed} action {bad!r}: raised {type(e).__name__}: {e}")
                    continue
                if start["pending"] and not record["invalid_actions"]:
                    failures["invalid"].append(f"seed {seed} action {bad!r}: accepted as valid")
    return failures


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check a scenario against the kernel's rules.")
    parser.add_argument("scenario", help="a scenario module (e.g. cauda_equina, mylab.scenarios.sepsis)")
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--world", action="append", default=None,
                        help="initial_state's arguments as JSON - repeat for several worlds")
    args = parser.parse_args()
    worlds = [json.loads(w) for w in args.world] if args.world else None
    result = check_scenario(load(args.scenario), range(args.seeds), worlds)
    for check, problems in result.items():
        print(f"{'ok  ' if not problems else 'FAIL'} {check}" + (f" ({len(problems)})" if problems else ""))
        for p in problems[:5]:
            print(f"       {p}")
    sys.exit(0 if not any(result.values()) else 1)
