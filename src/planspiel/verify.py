#!/usr/bin/env python3
"""
Verify an archived experiment - independently.

    python verify.py ARCHIVE                 # level 1: integrity (standard library only)
    python verify.py ARCHIVE --replay        # level 2: also re-execute every world

Level 1 needs nothing but Python: copy this file next to an archive and run it.
No Gleitzeit, no Redis, no model, not even this package. It checks:
  - every state snapshot: its SHA-256 over canonical JSON equals its name, and
    the file is exactly that canonical JSON (a changed byte anywhere fails);
  - every world's chain: the first step starts in the world's start state, each
    step starts where the one before ended, the last ends in the final state;
  - every state a record names is in the archive;
  - every record's action hash matches its applied actions;
  - branch ancestry: a branch or continuation starts from a state of its
    parent world - the parent's state after the stated decision;
  - versions: every record names its engine (commit, dirty, diff hash) and its
    scenario; the scenario hash matches the snapshots' scenario;
  - agents: where a record names its agents, every deciding patient has one
    (a model with its digest and settings, or a scripted policy).
Level 2 (`--replay`) re-executes each world from its start snapshot with the
recorded applied actions - it needs the simulator kernel (no Gleitzeit) - and
requires every resulting hash to match. It refuses unless the installed engine
is the one that recorded the archive (same commit, same uncommitted changes;
`--allow-other-engine` replays anyway and says so in `replay_engine`).

Archive layout (written by planspiel.archive):
  manifest.json              format, scenario module, worlds (id, label, kind,
                             parent, start/final state hash, records file)
  states/<hex>.json          one snapshot per state, named by its SHA-256
  records/<world>.jsonl      the world's transition records, in order

Exit status 0: verified. 1: a check failed (each failure is listed).
"""
import argparse
import hashlib
import json
import os
import sys

FORMAT = "planspiel-archive/1"
# archives written before the rename (Gleitzeit Simulator -> Planspiel, 2026-12-09)
OLD_FORMATS = ("gleitzeit-simulator-archive/1",)
OLD_PACKAGE = "gleitzeit_simulator."


def scenario_module_name(name: str) -> str:
    """The scenario module an archive names - an old archive's under the new name."""
    return "planspiel." + name[len(OLD_PACKAGE):] if name.startswith(OLD_PACKAGE) else name


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def digest(value) -> str:
    return "sha256:" + hashlib.sha256(canonical(value)).hexdigest()


def state_file(archive: str, state_hash: str) -> str:
    return os.path.join(archive, "states", state_hash.split(":", 1)[1] + ".json")


def verify(archive: str, replay: bool = False, allow_other_engine: bool = False) -> dict:
    failures, checked = [], {"states": 0, "worlds": 0, "records": 0, "replayed_steps": 0}

    def fail(msg):
        failures.append(msg)

    with open(os.path.join(archive, "manifest.json")) as f:
        manifest = json.load(f)
    if manifest.get("format") not in (FORMAT,) + OLD_FORMATS:
        fail(f"unknown archive format {manifest.get('format')!r}")

    # snapshots: content matches name
    states = {}
    for name in sorted(os.listdir(os.path.join(archive, "states"))):
        with open(os.path.join(archive, "states", name), "rb") as f:
            raw = f.read()
        try:
            value = json.loads(raw)
        except ValueError:
            fail(f"states/{name}: not JSON")
            continue
        h = digest(value)
        if h.split(":", 1)[1] + ".json" != name:
            fail(f"states/{name}: content hashes to {h}")
            continue
        if raw != canonical(value):        # written canonically: any other byte is a change
            fail(f"states/{name}: not in canonical form - the file was changed")
            continue
        states[h] = value
        checked["states"] += 1

    worlds = {w["id"]: w for w in manifest["worlds"]}
    trajectories = {}
    for wid, w in worlds.items():
        checked["worlds"] += 1
        with open(os.path.join(archive, w["records"])) as f:
            records = [json.loads(line) for line in f if line.strip()]
        checked["records"] += len(records)
        hashes = [w["start_state"]]
        expected = w["start_state"]
        for i, r in enumerate(records):
            where = f"world {wid} step {i + 1}"
            if r["previous_state_hash"] != expected:
                fail(f"{where}: starts in {r['previous_state_hash'][:19]}, the chain is at {expected[:19]}")
            for key in ("previous_state_hash", "resulting_state_hash"):
                if r[key] not in states:
                    fail(f"{where}: {key} {r[key][:19]} has no snapshot")
            if r.get("action_hash") != digest(r.get("applied_actions")):
                fail(f"{where}: action hash does not match the applied actions")
            agents = r.get("agents")
            if agents is not None and any(not (agents.get(p) or {}).get("agent") for p in r.get("decided", [])):
                fail(f"{where}: a deciding patient has no recorded agent")
            engine = r.get("engine") or {}
            if "commit" not in engine or "dirty" not in engine or (engine.get("dirty") and not engine.get("diff_hash")):
                fail(f"{where}: engine identity incomplete")
            snap = states.get(r["resulting_state_hash"])
            if snap is not None and r.get("scenario_hash") != digest(snap.get("scenario")):
                fail(f"{where}: scenario hash does not match the state's scenario")
            expected = r["resulting_state_hash"]
            hashes.append(expected)
        if expected != w["final_state"]:
            fail(f"world {wid}: ends in {expected[:19]}, manifest says {w['final_state'][:19]}")
        if w["start_state"] not in states:
            fail(f"world {wid}: start state has no snapshot")
        trajectories[wid] = (hashes, records)

    # ancestry: a branch starts from its parent's state after the stated decision
    for wid, w in worlds.items():
        parent = w.get("parent")
        if not parent:
            continue
        if parent["world"] not in trajectories:
            fail(f"world {wid}: parent world {parent['world']} not in the archive")
            continue
        p_hashes, p_records = trajectories[parent["world"]]
        at = [i for i, r in enumerate(p_records) if r["decision"] == parent["after_decision"]]
        if not at:
            fail(f"world {wid}: parent has no decision {parent['after_decision']}")
        elif p_hashes[at[0] + 1] != w["start_state"]:
            fail(f"world {wid}: starts in {w['start_state'][:19]}, the parent's state after decision "
                 f"{parent['after_decision']} is {p_hashes[at[0] + 1][:19]}")

    engine_check = None
    if replay and not failures:
        import importlib
        from planspiel import core
        from planspiel.identity import engine_identity, same_engine
        # the replay runs the INSTALLED engine - it proves the archive only if that is the
        # engine that recorded it (same commit, same uncommitted changes)
        here = engine_identity()
        recorded = []
        for _, records in trajectories.values():
            for r in records:
                e = {k: (r.get("engine") or {}).get(k) for k in ("commit", "dirty", "diff_hash")}
                if e not in recorded:
                    recorded.append(e)
        same = all(same_engine(e, here) for e in recorded)
        engine_check = {"installed": {k: here.get(k) for k in ("commit", "dirty", "diff_hash")},
                        "recorded": recorded, "same": same, "allowed_other": bool(allow_other_engine and not same)}
        if not same and not allow_other_engine:
            fail(f"replay refused: the archive was recorded by engine {[e['commit'] for e in recorded]} "
                 f"(dirty: {[e['dirty'] for e in recorded]}), the installed engine is {here.get('commit')} "
                 f"(dirty: {here.get('dirty')}) - check out the recorded commit, or pass --allow-other-engine "
                 f"(a replay under other code is a different experiment)")
            replay = False
    if replay and not failures:
        import importlib
        from planspiel import core
        scenario = importlib.import_module(scenario_module_name(manifest["scenario_module"]))
        for wid, (hashes, records) in trajectories.items():
            state = states[worlds[wid]["start_state"]]
            for i, r in enumerate(records):
                state, _, again = core.step(state, r["applied_actions"], scenario)
                checked["replayed_steps"] += 1
                if again["resulting_state_hash"] != r["resulting_state_hash"]:
                    fail(f"world {wid} step {i + 1}: replay gives {again['resulting_state_hash'][:19]}, "
                         f"recorded {r['resulting_state_hash'][:19]}")
                    break
    result = {"verified": not failures, "failures": failures, "checked": checked}
    if engine_check is not None:
        result["replay_engine"] = engine_check
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verify an archived Planspiel experiment.")
    parser.add_argument("archive")
    parser.add_argument("--replay", action="store_true", help="also re-execute every world (needs the kernel)")
    parser.add_argument("--allow-other-engine", action="store_true",
                        help="replay even if the installed engine is not the one that recorded the archive")
    args = parser.parse_args()
    result = verify(args.archive, replay=args.replay, allow_other_engine=args.allow_other_engine)
    print(json.dumps(result, indent=1))
    sys.exit(0 if result["verified"] else 1)
