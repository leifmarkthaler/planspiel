#!/usr/bin/env python3
"""
Replay an archived world for inspection - without Gleitzeit.

    python -m planspiel.replay ARCHIVE                       # the worlds in the archive
    python -m planspiel.replay ARCHIVE WORLD                 # decision by decision
    python -m planspiel.replay ARCHIVE WORLD --hidden        # with the hidden truth
    python -m planspiel.replay ARCHIVE WORLD --at 7          # the full state after decision 7
    python -m planspiel.replay ARCHIVE WORLD --diff OTHER    # where two worlds part
    python -m planspiel.replay ARCHIVE WORLD --json          # the same as data

Runs are made in Gleitzeit; inspecting them needs only the archive and the
kernel. Every step is re-executed from the archived start state with the
recorded actions (the scenario module the manifest names) - only by the engine
code that recorded it (else refused; --allow-other-engine) - and checked on the
way: the resulting state must have the recorded hash, and what each agent saw
must hash to the recorded observation hash - the observations are not stored,
the replay recomputes them, the record proves they are the ones the agents got.
"""
import argparse
import importlib
import json
import os
import sys
from typing import Dict, List, Optional

from . import core
from .verify import scenario_module_name

QUIET_EVENTS = {"tick", "progress"}          # hourly course events - shown with --hidden only


def load_archive(path: str) -> Dict:
    with open(os.path.join(path, "manifest.json")) as f:
        manifest = json.load(f)
    return {"path": path, "manifest": manifest, "worlds": {w["id"]: w for w in manifest["worlds"]},
            "engine": importlib.import_module(scenario_module_name(manifest["scenario_module"]))}


def _state(archive: Dict, h: str) -> Dict:
    with open(os.path.join(archive["path"], "states", h.split(":", 1)[1] + ".json"), "rb") as f:
        return json.loads(f.read())


def _records(archive: Dict, wid: str) -> List[Dict]:
    with open(os.path.join(archive["path"], archive["worlds"][wid]["records"])) as f:
        return [json.loads(line) for line in f if line.strip()]


def replay(archive: Dict, wid: str, allow_other_engine: bool = False) -> List[Dict]:
    """Every decision of a world, re-executed and checked: what each agent saw,
    what was proposed and applied, what followed, the state after it. Refuses
    records made by other engine code than the installed one, unless
    `allow_other_engine` (a replay under other code is a different experiment)."""
    if wid not in archive["worlds"]:
        raise KeyError(f"no world {wid!r} - see the list without a world")
    if not allow_other_engine:
        from .identity import engine_identity, same_engine
        here = engine_identity()
        for r in _records(archive, wid):
            if not same_engine(r.get("engine"), here):
                raise ValueError(f"world {wid} decision {r['decision']} was recorded by engine "
                                 f"{(r.get('engine') or {}).get('commit')} "
                                 f"(dirty: {(r.get('engine') or {}).get('dirty')}), installed is "
                                 f"{here.get('commit')} (dirty: {here.get('dirty')}) - check out the "
                                 f"recorded commit, or --allow-other-engine")
    engine, w = archive["engine"], archive["worlds"][wid]
    state = _state(archive, w["start_state"])
    seen = engine.observations(state)
    seen_checked: Optional[bool] = None              # the first observations have no recorded hash
    steps = []
    for r in _records(archive, wid):
        before = state
        state, nxt, again = core.step(state, r["applied_actions"], engine)
        if again["resulting_state_hash"] != r["resulting_state_hash"]:
            raise AssertionError(f"world {wid} decision {r['decision']}: the replay leaves the recorded course")
        steps.append({"decision": r["decision"], "clock_min": before["clock"], "decided": r["decided"],
                      "observations": seen, "observations_verified": seen_checked,
                      "proposed": r["proposed_actions"], "applied": r["applied_actions"],
                      "invalid": r["invalid_actions"], "allocations": r["allocations"],
                      "events": r["processed_events"], "agents": r.get("agents"),
                      "state_before": before, "state_after": state})
        seen_checked = {pid: core.digest(o) for pid, o in nxt.items()} == r["observation_hashes"]
        if not seen_checked:
            raise AssertionError(f"world {wid} decision {r['decision']}: observations differ from the record")
        seen = nxt
    return steps


def _hours(minutes) -> str:
    return f"{minutes / 60:6.2f} h"


def _act(a: Optional[Dict]) -> str:
    if not isinstance(a, dict):
        return repr(a)
    return f"{a['action']} {a['hours']} h" if "hours" in a else str(a.get("action"))


def show(archive: Dict, wid: str, hidden: bool = False, allow_other_engine: bool = False) -> None:
    engine = archive["engine"]
    steps = replay(archive, wid, allow_other_engine)
    w = archive["worlds"][wid]
    print(f"{w['label']}  ({w['kind']}" + (f", from {w['parent']['world']} after decision "
                                         f"{w['parent']['after_decision']}" if w.get("parent") else "") + ")")
    for s in steps:
        print(f"\n#{s['decision']:<3} {_hours(s['clock_min'])}")
        for pid in s["decided"]:
            obs = s["observations"].get(pid, {})
            brief = {k: v for k, v in obs.items() if k not in ("patient", "time_h")}
            print(f"  {pid} saw      {json.dumps(brief, ensure_ascii=False)[:160]}")
            agent = (s["agents"] or {}).get(pid) or {}
            who = agent.get("policy") or agent.get("model") or "?"
            line = f"  {pid} decided  {_act(s['applied'].get(pid))}  ({who})"
            if pid in s["invalid"]:
                line += f"  - proposed {_act(s['proposed'].get(pid))}: {s['invalid'][pid]['category']}"
            print(line)
            if hidden:
                print(f"  {pid} truth    {json.dumps(s['state_before']['patients'][pid].get('hidden'))}")
        for a in s["allocations"]:          # scenarios name their fields differently - show them all
            rest = ", ".join(f"{k} {v}" for k, v in a.items() if k not in ("resource", "patient", "rule"))
            print(f"  {a.get('resource', 'allocation')} -> {a.get('patient')}: {rest}")
        for e in s["events"]:
            if e["kind"] not in QUIET_EVENTS or hidden:
                rest = {k: v for k, v in e.items() if k not in ("at", "kind")}
                print(f"    {_hours(e['at'])}  {e['kind']}  {json.dumps(rest) if rest else ''}")
    final = steps[-1]["state_after"] if steps else _state(archive, w["start_state"])
    print(f"\nend: {final.get('end')} at {_hours(final['clock']).strip()}")
    for pid in sorted(final["patients"]):
        print(f"  {pid} {json.dumps(engine.outcome(final, pid))}")
    print(f"\n{len(steps)} decisions replayed; every state and every observation matches the record"
          + (" - under OTHER engine code than recorded (--allow-other-engine)." if allow_other_engine else
             ", under the engine that recorded them."))


def diff(archive: Dict, a: str, b: str) -> Dict:
    """Where two worlds part, aligned by decision number (a branch starts after
    decision k of its parent): the last decision after which both are in the
    same state, the first decision with different actions, and how each ends."""
    def course(wid):
        records = _records(archive, wid)
        first = records[0]["decision"] if records else 1
        states = {first - 1: archive["worlds"][wid]["start_state"]}
        states.update({r["decision"]: r["resulting_state_hash"] for r in records})
        return states, {r["decision"]: r["applied_actions"] for r in records}
    sa, aa = course(a)
    sb, ab = course(b)
    shared = [d for d in sorted(set(sa) & set(sb)) if sa[d] == sb[d]]
    last = shared[-1] if shared else None
    first = next((d for d in sorted(set(aa) & set(ab)) if (last is None or d > last) and aa[d] != ab[d]), None)
    engine = archive["engine"]
    ends = {}
    for wid, states in ((a, sa), (b, sb)):
        final = _state(archive, states[max(states)])
        ends[wid] = {"decisions": max(states), "end": final.get("end"), "clock_h": round(final["clock"] / 60, 2),
                     "outcomes": {pid: engine.outcome(final, pid) for pid in sorted(final["patients"])}}
    return {"same_state_until_decision": last, "first_different_decision": first,
            "same_final_state": sa[max(sa)] == sb[max(sb)], "ends": ends}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Replay an archived world for inspection (no Gleitzeit).")
    parser.add_argument("archive")
    parser.add_argument("world", nargs="?")
    parser.add_argument("--hidden", action="store_true", help="also show the hidden truth and course events")
    parser.add_argument("--at", type=int, help="print the full state after this decision")
    parser.add_argument("--diff", metavar="OTHER", help="where this world and OTHER part")
    parser.add_argument("--json", action="store_true", help="the replay as JSON")
    parser.add_argument("--allow-other-engine", action="store_true",
                        help="replay records made by other engine code than the installed one")
    args = parser.parse_args()
    archive = load_archive(args.archive)
    if not args.world:
        for w in archive["manifest"]["worlds"]:
            print(f"{w['id']:50} {w['kind']:12} {w['steps']:4} decisions")
        sys.exit(0)
    if args.diff:
        print(json.dumps(diff(archive, args.world, args.diff), indent=1))
    elif args.at is not None:
        steps = replay(archive, args.world, args.allow_other_engine)
        match = [s for s in steps if s["decision"] == args.at]
        if not match:
            sys.exit(f"world {args.world} has no decision {args.at}")
        print(json.dumps(match[0]["state_after"], indent=1, sort_keys=True))
    elif args.json:
        steps = replay(archive, args.world, args.allow_other_engine)
        print(json.dumps([{k: v for k, v in s.items() if k not in ("state_before", "state_after")} for s in steps],
                         indent=1))
    else:
        show(archive, args.world, hidden=args.hidden, allow_other_engine=args.allow_other_engine)
