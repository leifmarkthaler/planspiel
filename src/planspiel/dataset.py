#!/usr/bin/env python3
"""
Verified datasets from recorded worlds - for training and evaluating world
models, not for running worlds. A dataset is made by a Gleitzeit run of its
own: its inputs (the source runs) and its files (by digest) are recorded like
every other run.

    python -m planspiel.dataset export experiments/out/<experiment> [--split 0.7,0.15,0.15] [--format parquet]
    python -m planspiel.dataset download <export run id> --to DIR

Every world is replayed from its recorded actions (core.step with an
observer - nothing of the world changes) and checked step by step, failing
closed: the start state, every step's state hash and observation hashes must
equal the records, and the engine must be the one that recorded them.

Tables (long format - the same columns for every scenario; streamed world by
world, never held whole):

  observations   what the deciders were allowed to see (observe()), leaf by leaf
  truth          the hidden state after every action and every event (the
                 scenario's truth(state), else each patient's `hidden`)
  events         every event handled and every action applied, in causal order
  outcomes       each subject's outcome per world

Each row: experiment_id, world_id, seed, split, run_id (the Gleitzeit run its
step came from), branch_of, decision, time_min, event_index (the order of
everything that happened in the world - resolves equal times). manifest.json:
provenance, the worlds and their relations (branches, shared initial
conditions), whether counterfactual coupling is established or assumed, the
splits, per table its columns, rows and logical digest, and verification.

Splits are by seed: every world of a seed - every configuration, policy,
branch and rerun - lies in one partition, so near-identical trajectories are
never on both sides.
"""
import argparse
import asyncio
import hashlib
import json
import os
import sys
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

import gleitzeit as gz

from . import core
from .identity import engine_identity, same_engine
from .scenarios import load, subjects

SCHEMA_VERSION = 1
ID_COLUMNS = [("experiment_id", "str"), ("world_id", "str"), ("seed", "int"), ("split", "str"), ("run_id", "str"),
              ("branch_of", "str")]
TABLES = {
    "observations": ID_COLUMNS + [("decision", "int"), ("time_min", "int"), ("event_index", "int"), ("subject", "str"),
                                  ("path", "str"), ("value_num", "float"), ("value_text", "str"),
                                  ("verified", "bool")],
    "truth": ID_COLUMNS + [("decision", "int"), ("time_min", "int"), ("event_index", "int"), ("phase", "str"),
                           ("subject", "str"), ("variable", "str"), ("value_num", "float"), ("value_text", "str")],
    "events": ID_COLUMNS + [("decision", "int"), ("time_min", "int"), ("event_index", "int"), ("phase", "str"),
                            ("kind", "str"), ("subject", "str"), ("payload", "str")],
    "outcomes": ID_COLUMNS + [("subject", "str"), ("measure", "str"), ("value_num", "float"), ("value_text", "str")],
}


class ExportError(Exception):
    """A recorded world does not replay to its records - nothing is exported."""


# ---------------------------------------------------------------- values

def flatten(value: Any, path: str = "") -> Iterator[Tuple[str, Any]]:
    """(path, scalar) for every leaf - dict keys joined by ".", list positions [i]."""
    if isinstance(value, dict):
        for k in sorted(value):
            yield from flatten(value[k], f"{path}.{k}" if path else str(k))
    elif isinstance(value, list):
        if not value:
            yield path, None
        for i, v in enumerate(value):
            yield from flatten(v, f"{path}[{i}]")
    else:
        yield path, value


def encode(value: Any) -> Tuple[Optional[float], Optional[str]]:
    """A scalar as (value_num, value_text): numbers and booleans (0/1) as numbers, text as text."""
    if value is None:
        return None, None
    if isinstance(value, bool):
        return float(value), None
    if isinstance(value, (int, float)):
        return float(value), None
    return None, value if isinstance(value, str) else json.dumps(value, sort_keys=True)


def truth_of(engine, state: Dict) -> Dict[str, Dict]:
    """{subject: hidden values} - the scenario's truth(state), else each patient's `hidden`."""
    if hasattr(engine, "truth"):
        return engine.truth(state)
    return {pid: p["hidden"] for pid, p in sorted(state.get("patients", {}).items()) if isinstance(p, dict)
            and "hidden" in p}


# ---------------------------------------------------------------- splits

def assign_splits(seeds: Iterable[int], fractions: Optional[Dict[str, float]], salt: str = "planspiel") -> Dict[int, str]:
    """seed -> partition: seeds ordered by a hash of (salt, seed), cut by the
    fractions (in their order). Deterministic; every world of a seed shares
    its partition."""
    seeds = sorted(set(seeds))
    if not fractions:
        return {s: "all" for s in seeds}
    total = sum(fractions.values())
    if not seeds or total <= 0 or any(v < 0 for v in fractions.values()):
        raise ValueError(f"split fractions {fractions}")
    order = sorted(seeds, key=lambda s: hashlib.sha256(f"{salt}|{s}".encode()).hexdigest())
    out, start, cum = {}, 0, 0.0
    names = list(fractions)
    for i, name in enumerate(names):
        cum += fractions[name] / total
        end = len(order) if i == len(names) - 1 else round(cum * len(order))
        for s in order[start:end]:
            out[s] = name
        start = end
    return out


# ---------------------------------------------------------------- writers (streamed, world by world)

class MemoryWriter:
    """For tests: keeps the rows and the size of every batch."""
    def __init__(self):
        self.rows = {t: [] for t in TABLES}
        self.batches: List[Tuple[str, int]] = []

    def write(self, table: str, rows: List[Dict]) -> None:
        self.batches.append((table, len(rows)))
        self.rows[table] += rows

    def close(self) -> Dict[str, str]:
        return {}


class JsonlWriter:
    """No dependency: one JSON object per line, per table."""
    def __init__(self, folder: str):
        self.folder, self.files = folder, {}

    def write(self, table: str, rows: List[Dict]) -> None:
        if table not in self.files:
            self.files[table] = open(os.path.join(self.folder, f"{table}.jsonl"), "w")
        for r in rows:
            self.files[table].write(json.dumps(r, sort_keys=True) + "\n")

    def close(self) -> Dict[str, str]:
        for f in self.files.values():
            f.close()
        return {t: os.path.join(self.folder, f"{t}.jsonl") for t in self.files}


class ParquetWriter:
    """pyarrow (pip install "planspiel[dataset]"): one file per table, a row group per world."""
    TYPES = {"str": "string", "int": "int64", "float": "float64", "bool": "bool_"}

    def __init__(self, folder: str):
        import pyarrow as pa
        self.pa, self.folder, self.writers = pa, folder, {}
        self.schemas = {t: pa.schema([(c, getattr(pa, self.TYPES[k])()) for c, k in cols])
                        for t, cols in TABLES.items()}

    def write(self, table: str, rows: List[Dict]) -> None:
        import pyarrow.parquet as pq
        if not rows:
            return
        if table not in self.writers:
            self.writers[table] = pq.ParquetWriter(os.path.join(self.folder, f"{table}.parquet"), self.schemas[table])
        self.writers[table].write_table(self.pa.Table.from_pylist(rows, schema=self.schemas[table]))

    def close(self) -> Dict[str, str]:
        for w in self.writers.values():
            w.close()
        return {t: os.path.join(self.folder, f"{t}.parquet") for t in self.writers}


# ---------------------------------------------------------------- one world

def export_world(world: Dict, engine, experiment_id: str, split: str, allow_other_engine: bool = False) -> Dict:
    """Replay one recorded world with the observer, verify it, return its rows
    per table and its summary. world: {world_id, seed, start, steps: [(run_id,
    record)], branch_of, ...}. Raises ExportError on any mismatch."""
    ids = {"experiment_id": experiment_id, "world_id": world["world_id"], "seed": world["seed"], "split": split,
           "branch_of": world.get("branch_of")}
    rows = {t: [] for t in TABLES}
    here = engine_identity()
    state, counter = world["start"], {"i": 0}
    ctx = {"run_id": world["steps"][0][0] if world["steps"] else None, "decision": 0}

    def base():
        return {**ids, "run_id": ctx["run_id"], "decision": ctx["decision"]}

    def observe_rows(observations: Dict, clock: int, verified: bool):
        for key, obs in sorted(observations.items()):
            for path, v in flatten(obs):
                num, text = encode(v)
                rows["observations"].append({**base(), "time_min": clock, "event_index": counter["i"],
                                             "subject": key, "path": path, "value_num": num, "value_text": text,
                                             "verified": verified})

    def truth_rows(snapshot: Dict, phase: str):
        for subject, hidden in truth_of(engine, snapshot).items():
            for path, v in flatten(hidden):
                num, text = encode(v)
                rows["truth"].append({**base(), "time_min": snapshot["clock"], "event_index": counter["i"],
                                      "phase": phase, "subject": subject, "variable": path, "value_num": num,
                                      "value_text": text})

    def observer(phase: str, info: Dict, snapshot: Dict):
        counter["i"] += 1
        if phase == "after_action":
            for key, action in sorted(info["actions"].items()):
                rows["events"].append({**base(), "time_min": snapshot["clock"], "event_index": counter["i"],
                                       "phase": phase, "kind": "action", "subject": key,
                                       "payload": json.dumps(action, sort_keys=True)})
            truth_rows(snapshot, phase)
        elif phase == "after_event":
            ev = dict(info["event"])
            kind, at = ev.pop("kind"), ev.pop("at")
            subject = ev.get("patient") or ev.get("subject")
            rows["events"].append({**base(), "time_min": at, "event_index": counter["i"], "phase": phase,
                                   "kind": kind, "subject": subject, "payload": json.dumps(ev, sort_keys=True)})
            truth_rows(snapshot, phase)
        else:
            ctx["observations"] = info["observations"]

    truth_rows(state, "start")
    # the first deciders' view - before any record, so not covered by a record's hash
    observe_rows(engine.observations(state), state["clock"], verified=False)
    for n, (run_id, record) in enumerate(world["steps"], 1):
        ctx["run_id"], ctx["decision"] = run_id, record["decision"]
        if not allow_other_engine and not same_engine(record.get("engine"), here):
            raise ExportError(f"{world['world_id']} decision {record['decision']}: recorded by engine "
                              f"{(record.get('engine') or {}).get('source_digest')} - this is {here['source_digest']}")
        if core.digest(record["applied_actions"]) != record.get("action_hash"):
            raise ExportError(f"{world['world_id']} decision {record['decision']}: the recorded actions do not "
                              "match their hash")
        if record["previous_state_hash"] != core.digest(state):
            raise ExportError(f"{world['world_id']} decision {record['decision']}: does not start where the "
                              "step before ended")
        state, observations, again = core.replay_step(state, record, engine, observer)
        if again["resulting_state_hash"] != record["resulting_state_hash"]:
            raise ExportError(f"{world['world_id']} decision {record['decision']}: replays to another state")
        if again["action_hash"] != record["action_hash"]:
            raise ExportError(f"{world['world_id']} decision {record['decision']}: other actions applied than recorded")
        if again["observation_hashes"] != record["observation_hashes"]:
            raise ExportError(f"{world['world_id']} decision {record['decision']}: another observation than recorded")
        observe_rows(observations, state["clock"], verified=True)
    if world.get("final_hash") and core.digest(state) != world["final_hash"]:
        raise ExportError(f"{world['world_id']}: final state differs from the recorded one")
    for pid in subjects(engine, state):
        for measure, v in sorted(engine.outcome(state, pid).items()):
            num, text = encode(v)
            rows["outcomes"].append({**ids, "run_id": ctx["run_id"], "subject": pid, "measure": measure,
                                     "value_num": num, "value_text": text})
    summary = {"world_id": world["world_id"], "seed": world["seed"], "split": split, "config": world.get("config"),
               "method": world.get("method"), "agent": world.get("agent"), "spec": world.get("spec"),
               "branch_of": world.get("branch_of"), "after_decision": world.get("after_decision"),
               "runs": world.get("runs"), "start_hash": core.digest(world["start"]),
               "final_hash": core.digest(state), "steps": len(world["steps"]), "events": counter["i"]}
    return {"rows": rows, "summary": summary}


def coupling(engine) -> Dict:
    """Established only by a closed-form model the worlds are checked against
    (oracle - experiment check E7); otherwise assumed. Replay alone never
    establishes it."""
    if hasattr(engine, "oracle"):
        return {"status": "established", "by": "the scenario's closed-form oracle (experiment check E7)"}
    return {"status": "assumed",
            "note": "deterministic replay does not establish counterfactual coupling - see docs/random-streams.md "
                    "for which disturbances of this scenario are shared across policies"}


def export(worlds: Iterable[Dict], engine, writer, experiment_id: str, splits: Dict[int, str],
           allow_other_engine: bool = False) -> Dict:
    """Every world replayed, verified and written - streamed: one world's rows
    at a time. Returns the manifest (without file digests)."""
    digests = {t: hashlib.sha256() for t in TABLES}
    counts = {t: 0 for t in TABLES}
    summaries = []
    for world in worlds:
        res = export_world(world, engine, experiment_id, splits[world["seed"]], allow_other_engine)
        for t, rows in res["rows"].items():
            for r in rows:
                digests[t].update(core.canonical(r) + b"\n")
            counts[t] += len(rows)
            writer.write(t, rows)
        summaries.append(res["summary"])
    shared: Dict[str, List[str]] = {}
    for s in summaries:
        shared.setdefault(s["start_hash"], []).append(s["world_id"])
    return {
        "schema_version": SCHEMA_VERSION, "experiment_id": experiment_id, "exporter": engine_identity(),
        "scenario": {"module": engine.__name__, "name": engine.SCENARIO.get("name"),
                     "version": engine.SCENARIO.get("version")},
        "worlds": summaries,
        "shared_initial_conditions": [ws for ws in shared.values() if len(ws) > 1],
        "coupling": coupling(engine),
        "splits": {name: sorted(s for s, n in splits.items() if n == name) for name in sorted(set(splits.values()))},
        "tables": {t: {"columns": [c for c, _ in TABLES[t]], "rows": counts[t],
                       "logical_digest": "sha256:" + digests[t].hexdigest()} for t in TABLES},
        "verification": {"worlds": len(summaries), "steps": sum(s["steps"] for s in summaries),
                         "result": "every step replayed to its recorded state and observation hashes"},
    }


# ---------------------------------------------------------------- from Gleitzeit

def steps_from_results(run_results: List[Tuple[str, Dict]]) -> Tuple[Dict, List[Tuple[str, Dict]]]:
    """A world's start state and [(run_id, record)] from its runs' task results
    (an original and its continuations, or a branch), in order."""
    start, steps = None, []
    for run_id, results in run_results:
        if start is None:
            start = (results.get("admit") or results.get("resume"))["state"]
        i = 1
        while f"advance#{i}" in results:
            if results[f"advance#{i}"].get("record") is not None:
                steps.append((run_id, results[f"advance#{i}"]["record"]))
            i += 1
    return start, steps


def worlds_of_experiment(out_dir: str) -> Tuple[List[Dict], List[Dict]]:
    """The complete worlds of an experiment's output (runs.jsonl) - and the
    incomplete ones, left out (listed in the manifest)."""
    worlds, left = [], []
    with open(os.path.join(out_dir, "runs.jsonl")) as f:
        for line in f:
            r = json.loads(line)
            w = {"world_id": r["id"], "seed": r["config"]["seed"], "config": r["config"], "method": r["method"],
                 "agent": r["agent"], "spec": r.get("spec"), "branch_of": r.get("parent"),
                 "after_decision": r.get("after_decision"), "runs": r["runs"], "final_hash": r.get("final_hash")}
            (worlds if r["ok"] else left).append(w if r["ok"] else {**w, "incomplete": r.get("incomplete")})
    return worlds, left


def load_worlds(worlds: List[Dict]) -> Iterator[Dict]:
    """Each world with its start and steps, read from Gleitzeit one world at a time."""
    from .branch import task_results
    for w in worlds:
        results = [(rid, asyncio.run(task_results(rid))) for rid in w["runs"]]
        start, steps = steps_from_results(results)
        yield {**w, "start": start, "steps": steps}


def export_to(folder: str, worlds: List[Dict], scenario: str, experiment_id: str,
              split: Optional[Dict[str, float]], fmt: str = "parquet", left_out: Optional[List[Dict]] = None) -> Dict:
    engine = load(scenario)
    writer = ParquetWriter(folder) if fmt == "parquet" else JsonlWriter(folder)
    splits = assign_splits([w["seed"] for w in worlds], split)
    manifest = export(load_worlds(worlds), engine, writer, experiment_id, splits)
    paths = writer.close()
    manifest["format"] = fmt
    manifest["left_out"] = left_out or []
    manifest["files"] = {}
    for t, p in sorted(paths.items()):
        with open(p, "rb") as f:
            manifest["files"][os.path.basename(p)] = "sha256:" + hashlib.sha256(f.read()).hexdigest()
    manifest["files_note"] = ("file digests identify these bytes; the logical digests (tables) identify the content - "
                              "Parquet bytes may differ between pyarrow versions, the logical content does not")
    with open(os.path.join(folder, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1, sort_keys=True)
    return manifest


@gz.task(timeout=3600)          # Gleitzeit's maximum for one task - a larger export: several tasks (not built)
def export_worlds(worlds, scenario, experiment_id, split, fmt, left_out):
    """The export as a task: its files go to the task's output folder -
    Gleitzeit stores them by content and records them with the run."""
    from planspiel.dataset import export_to
    m = export_to(output_dir, worlds, scenario, experiment_id, split, fmt, left_out)  # noqa: F821 - Gleitzeit's
    return {"tables": m["tables"], "files": m["files"], "verification": m["verification"],
            "coupling": m["coupling"], "worlds": len(m["worlds"]), "left_out": len(m["left_out"])}


@gz.workflow
def export_dataset(worlds, scenario, experiment_id, split=None, fmt="parquet", left_out=None):
    return export_worlds(worlds, scenario, experiment_id, split, fmt, left_out or [])


async def download(run_id: str, to: str) -> List[str]:
    """The files of an export run, checked against their recorded SHA-256."""
    import urllib.request
    from gleitzeit.client import GleitzeitClient
    from .branch import API
    async with GleitzeitClient(API) as c:                 # Gleitzeit's own client finds the API key
        headers = {"X-API-Key": c.api_key} if c.api_key else {}

    def get(url):
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers)) as r:
            return r.read()
    os.makedirs(to, exist_ok=True)
    listing = json.loads(get(f"{API}/workflows/{run_id}/files"))
    files = listing.get("files", listing) if isinstance(listing, dict) else listing
    out = []
    for f in files:
        sha, name = f["sha256"], os.path.basename(f["name"])
        data = get(f"{API}/files/{sha}?download=true")
        if hashlib.sha256(data).hexdigest() != sha.split(":")[-1]:
            raise ExportError(f"{name}: content does not match its recorded digest")
        with open(os.path.join(to, name), "wb") as fh:
            fh.write(data)
        out.append(name)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verified datasets from recorded Planspiel worlds.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export", help="export an experiment's complete worlds as a Gleitzeit run")
    e.add_argument("experiment_out", help="the experiment's output folder (runs.jsonl, experiment.yaml)")
    e.add_argument("--split", default=None, help="fractions, e.g. 0.7,0.15,0.15 (train, validation, test)")
    e.add_argument("--format", default="parquet", choices=["parquet", "jsonl"])
    d = sub.add_parser("download", help="the files of an export run, checked against their digests")
    d.add_argument("run_id")
    d.add_argument("--to", required=True)
    args = parser.parse_args()
    if args.cmd == "download":
        print("\n".join(asyncio.run(download(args.run_id, args.to))))
        sys.exit(0)
    import yaml
    with open(os.path.join(args.experiment_out, "experiment.yaml")) as f:
        exp = yaml.safe_load(f)
    worlds, left = worlds_of_experiment(args.experiment_out)
    split = None
    if args.split:
        parts = [float(x) for x in args.split.split(",")]
        split = dict(zip(["train", "validation", "test"][:len(parts)], parts))
    run = export_dataset.run(worlds, exp.get("scenario", "spondylodiscitis"), exp["name"], split, args.format, left,
                             timeout=3600)
    out = {"run": run.workflow_id, "status": run.status}
    out.update({"result": run.result} if run.ok else {"errors": run.errors})
    print(json.dumps(out, indent=1, default=str))
    sys.exit(0 if run.ok else 1)
