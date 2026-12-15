#!/usr/bin/env python3
"""
Verified datasets from recorded worlds - for training and evaluating world
models, not for running worlds. A dataset is made by a Gleitzeit run of its
own: its inputs (the source runs) and its files (by digest) are recorded like
every other run.

    python -m planspiel.dataset export experiments/out/<experiment> [--split 0.7,0.15,0.15] [--format parquet]
    python -m planspiel.dataset download <export run id> --to DIR
    python -m planspiel.dataset rows experiments/out/<experiment> --to DIR

`rows` (0.5.5, D14): the raw per-world results - each subject's outcomes and, for a model with declarative
pathways and requirements, every realized time per pathway and leg - read in THIS process from the configured
Gleitzeit (GLEITZEIT_API_URL and the client's own token), every source run verified, every world replayed and
checked as for `export`; written as JSON lines with a manifest naming the address and the runs. It is the path for
a Gleitzeit at any address: `export` runs inside a Gleitzeit task, where neither the address nor the token reaches
it, so it refuses to start unless the configured address is the default one (P11).

Every world is replayed from its recorded actions (core.step with an
observer - nothing of the world changes) and checked step by step, failing
closed: the start state; each step's recorded actions and inputs against
their hashes; and everything replay regenerates against the record - the
decision number, the clock, who decided, the inputs, every processed event,
the resource allocations, the scenario's hash and versions, the resulting
state and every observation; the engine (the package's source digest); the
end (the world must have ended, in its recorded final state). Not compared,
because replay uses the applied actions by design: the proposed actions and
their invalid-action diagnostics. A world's steps must have no gaps, and a
continuation run must start where the run before it ended.

Coverage: a world's export begins at its first recorded checkpoint - the
state after initial_state's first moment. Events before it are not exported;
the first deciders' view there is not covered by a record's hash and is
marked verified = false (counted in the manifest).

Tables (long format - the same columns for every scenario; streamed in
bounded batches, never held whole):

  observations   what the deciders were allowed to see (observe()), leaf by leaf
  truth          the hidden state after inputs, actions and every event (the
                 scenario's truth(state), else each patient's `hidden`):
                 "full" every value at every point (the reference), or
                 "changes" only what changed since the subject's last row
  events         inputs, actions (one batch per decision moment) and every
                 event handled, in causal order
  outcomes       each subject's outcome per world

Values keep their type: value_type (bool, int, float, str, null,
empty_object, empty_array; in the truth's "changes" mode also "deleted" - the
variable or subject is no longer there), value_int (bool and int exactly),
value_num (numbers), value_text (text). Paths are JSON Pointers (RFC 6901).
Deciders: decider (the key), role, actor and subject (core.who).

Each row: experiment_id, world_id, seed, split, run_id (the Gleitzeit run its
step came from), branch_of, decision, time_min, event_index (the order of
everything that happened in the world - resolves equal times). manifest.json:
provenance, the worlds and their relations, counterfactual coupling - for
each world the scenario's closed-form oracle run on it (only worlds that pass
are coupled; without an oracle coupling is assumed, never established by
replay), the experiment's E7 result - the splits, per table its columns,
rows and logical digest, the coverage, verification.

Splits are by seed - every world of a seed (configurations, policies,
branches, reruns) lies in one partition. "stable" (default): a seed's
partition is a hash fraction of (salt, seed) against the cumulative
fractions - adding seeds never moves an existing one; "exact": the seeds
ranked by that hash and cut at the fractions - exact counts, but adding
seeds can move seeds.
"""
import argparse
import asyncio
import hashlib
import json
import math
import os
import sys
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

try:                                    # only the export task and workflow need Gleitzeit: reading an
    import gleitzeit as gz              # archived experiment and exporting worlds work without it (an
except ModuleNotFoundError as e:        # archival environment - assessment revision 3, section 2.3)
    if e.name != "gleitzeit":           # Gleitzeit installed but broken (a missing dependency of its
        raise                           # own): an error, never a silent offline mode
    gz = None

from . import core
from .identity import engine_identity, horizon_contract, same_engine, scenario_identity
from .scenarios import load, subjects

SCHEMA_VERSION = 2
BATCH_ROWS = 20_000                  # rows buffered per table before they are written
ID_COLUMNS = [("experiment_id", "str"), ("world_id", "str"), ("seed", "int"), ("split", "str"), ("run_id", "str"),
              ("branch_of", "str")]
VALUE_COLUMNS = [("value_type", "str"), ("value_int", "int"), ("value_num", "float"), ("value_text", "str")]
WHO_COLUMNS = [("decider", "str"), ("role", "str"), ("actor", "str"), ("subject", "str")]
TABLES = {
    "observations": ID_COLUMNS + [("decision", "int"), ("time_min", "int"), ("event_index", "int")] + WHO_COLUMNS
    + [("path", "str")] + VALUE_COLUMNS + [("verified", "bool")],
    "truth": ID_COLUMNS + [("decision", "int"), ("time_min", "int"), ("event_index", "int"), ("phase", "str"),
                           ("subject", "str"), ("variable", "str")] + VALUE_COLUMNS,
    "events": ID_COLUMNS + [("decision", "int"), ("time_min", "int"), ("event_index", "int"), ("phase", "str"),
                            ("kind", "str")] + WHO_COLUMNS + [("payload", "str")],
    "outcomes": ID_COLUMNS + [("subject", "str"), ("measure", "str")] + VALUE_COLUMNS,
}
# replayed and compared with the record (fields an old record lacks are reported, not compared)
REPLAYED_FIELDS = ("decision", "clock", "decided", "inputs", "input_hash", "processed_events", "allocations",
                   "resource_ops", "scenario_hash", "scenario_version", "schema_version", "resulting_state_hash", "action_hash",
                   "observation_hashes")


class ExportError(Exception):
    """A recorded world does not replay to its records - nothing is exported."""


# ---------------------------------------------------------------- values

def _pointer(path: str, key) -> str:
    return path + "/" + str(key).replace("~", "~0").replace("/", "~1")


def flatten(value: Any, path: str = "") -> Iterator[Tuple[str, Any]]:
    """(JSON Pointer, leaf) for every leaf; an empty dict or list is a leaf of its own."""
    if isinstance(value, dict):
        if not value:
            yield path, value
        for k in sorted(value):
            yield from flatten(value[k], _pointer(path, k))
    elif isinstance(value, list):
        if not value:
            yield path, value
        for i, v in enumerate(value):
            yield from flatten(v, _pointer(path, i))
    else:
        yield path, value


def unpointer(path: str) -> List[str]:
    """A JSON Pointer back into its keys."""
    return [p.replace("~1", "/").replace("~0", "~") for p in path.split("/")[1:]] if path else []


def encode(value: Any) -> Dict[str, Any]:
    """A leaf as value_type, value_int, value_num, value_text - its type kept, integers exact."""
    if value is None:
        return {"value_type": "null", "value_int": None, "value_num": None, "value_text": None}
    if isinstance(value, bool):
        return {"value_type": "bool", "value_int": int(value), "value_num": float(value), "value_text": None}
    if isinstance(value, int):
        exact = value if -2 ** 63 <= value < 2 ** 63 else None
        return {"value_type": "int", "value_int": exact, "value_num": float(value),
                "value_text": None if exact is not None else str(value)}
    if isinstance(value, float):
        return {"value_type": "float", "value_int": None, "value_num": value, "value_text": None}
    if isinstance(value, str):
        return {"value_type": "str", "value_int": None, "value_num": None, "value_text": value}
    if value == {}:
        return {"value_type": "empty_object", "value_int": None, "value_num": None, "value_text": None}
    if value == []:
        return {"value_type": "empty_array", "value_int": None, "value_num": None, "value_text": None}
    return {"value_type": "json", "value_int": None, "value_num": None, "value_text": json.dumps(value, sort_keys=True)}


def who_of(engine, key: str) -> Dict[str, Optional[str]]:
    w = core.who(key, engine)
    return {"decider": key, "role": w["role"], "actor": w["actor"], "subject": w["subject"]}


def truth_of(engine, state: Dict) -> Dict[str, Dict]:
    """{subject: hidden values} - the scenario's truth(state), else each patient's `hidden`."""
    if hasattr(engine, "truth"):
        return engine.truth(state)
    return {pid: p["hidden"] for pid, p in sorted(state.get("patients", {}).items()) if isinstance(p, dict)
            and "hidden" in p}


# ---------------------------------------------------------------- splits

def _fraction(salt: str, seed) -> float:
    return int(hashlib.sha256(f"{salt}|{seed}".encode()).hexdigest(), 16) / 2 ** 256


def assign_splits(seeds: Iterable[int], fractions: Optional[Dict[str, float]], salt: str = "planspiel",
                  mode: str = "stable") -> Dict[int, str]:
    """seed -> partition. stable: the seed's hash fraction against the
    cumulative fractions - a seed keeps its partition when seeds are added;
    exact: seeds ranked by hash, cut at the fractions - exact counts."""
    seeds = sorted(set(seeds))
    if not fractions:
        return {s: "all" for s in seeds}
    if any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v <= 0
           for v in fractions.values()):
        raise ValueError(f"split fractions must be finite and positive: {fractions}")
    if mode not in ("stable", "exact"):
        raise ValueError(f"split mode {mode!r} - stable or exact")
    total = sum(fractions.values())
    names, bounds, cum = list(fractions), [], 0.0
    for n in names:
        cum += fractions[n] / total
        bounds.append(cum)
    if mode == "stable":
        return {s: next((n for n, b in zip(names, bounds) if _fraction(salt, s) < b), names[-1]) for s in seeds}
    order = sorted(seeds, key=lambda s: _fraction(salt, s))
    out, start = {}, 0
    for i, n in enumerate(names):
        end = len(order) if i == len(names) - 1 else round(bounds[i] * len(order))
        out.update({s: n for s in order[start:end]})
        start = end
    return out


# ---------------------------------------------------------------- writers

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

    def abort(self) -> None:
        pass


class JsonlWriter:
    """No dependency: one JSON object per line, per table; every table's file exists, empty or not."""
    def __init__(self, folder: str):
        self.folder = folder
        self.files = {t: open(os.path.join(folder, f"{t}.jsonl"), "w") for t in TABLES}

    def write(self, table: str, rows: List[Dict]) -> None:
        for r in rows:
            self.files[table].write(json.dumps(r, sort_keys=True) + "\n")

    def close(self) -> Dict[str, str]:
        for f in self.files.values():
            f.close()
        return {t: os.path.join(self.folder, f"{t}.jsonl") for t in TABLES}

    def abort(self) -> None:
        for t, f in self.files.items():
            f.close()
            os.remove(os.path.join(self.folder, f"{t}.jsonl"))


class ParquetWriter:
    """pyarrow (pip install "planspiel[dataset]"): one file per table - created with its schema even when empty."""
    TYPES = {"str": "string", "int": "int64", "float": "float64", "bool": "bool_"}

    def __init__(self, folder: str):
        import pyarrow as pa
        import pyarrow.parquet as pq
        self.pa, self.folder = pa, folder
        self.schemas = {t: pa.schema([(c, getattr(pa, self.TYPES[k])()) for c, k in cols])
                        for t, cols in TABLES.items()}
        self.writers = {t: pq.ParquetWriter(os.path.join(folder, f"{t}.parquet"), self.schemas[t]) for t in TABLES}

    def write(self, table: str, rows: List[Dict]) -> None:
        if rows:
            self.writers[table].write_table(self.pa.Table.from_pylist(rows, schema=self.schemas[table]))

    def close(self) -> Dict[str, str]:
        for w in self.writers.values():
            w.close()
        return {t: os.path.join(self.folder, f"{t}.parquet") for t in TABLES}

    def abort(self) -> None:
        for t, w in self.writers.items():
            try:
                w.close()
            finally:
                path = os.path.join(self.folder, f"{t}.parquet")
                if os.path.exists(path):
                    os.remove(path)


# ---------------------------------------------------------------- one world

def export_world(world: Dict, engine, experiment_id: str, split: str, emit, allow_other_engine: bool = False,
                 allow_partial: bool = False, truth_mode: str = "full", batch_rows: int = BATCH_ROWS,
                 on_final=None) -> Dict:
    """Replay one recorded world with the observer, verify it, hand its rows
    to emit(table, rows) in batches of at most `batch_rows`, return its
    summary. world: {world_id, seed, start, steps: [(run_id, record)],
    final_hash, branch_of, ...}. Raises ExportError on any mismatch - rows
    already emitted belong to a failed export (export_to removes its files)."""
    if truth_mode not in ("full", "changes"):
        raise ValueError(f"truth_mode {truth_mode!r} - full or changes")
    wid = world["world_id"]
    if not allow_partial and not world.get("final_hash"):
        raise ExportError(f"{wid}: no recorded final state - a world is exported complete (allow_partial for "
                          "a partial one)")
    ids = {"experiment_id": experiment_id, "world_id": wid, "seed": world["seed"], "split": split,
           "branch_of": world.get("branch_of")}
    buf = {t: [] for t in TABLES}
    here = engine_identity()
    state, counter = world["start"], {"i": 0}
    ctx = {"run_id": world["steps"][0][0] if world["steps"] else None, "decision": 0}
    last_truth: Dict[Tuple[str, str], Any] = {}
    unverified = {"n": 0}
    missing_fields = set()

    def add(table, row):
        buf[table].append(row)
        if len(buf[table]) >= batch_rows:
            emit(table, buf[table])
            buf[table] = []

    def base():
        return {**ids, "run_id": ctx["run_id"], "decision": ctx["decision"]}

    def observe_rows(observations: Dict, clock: int, verified: bool):
        for key, obs in sorted(observations.items()):
            if not verified:
                unverified["n"] += 1
            for path, v in flatten(obs):
                add("observations", {**base(), "time_min": clock, "event_index": counter["i"], **who_of(engine, key),
                                     "path": path, **encode(v), "verified": verified})

    def truth_rows(snapshot: Dict, phase: str):
        present = set()
        for subject, hidden in truth_of(engine, snapshot).items():
            for path, v in flatten(hidden):
                present.add((subject, path))
                if truth_mode == "changes":
                    marker = core.canonical(v)
                    if last_truth.get((subject, path)) == marker:
                        continue
                    last_truth[(subject, path)] = marker
                add("truth", {**base(), "time_min": snapshot["clock"], "event_index": counter["i"], "phase": phase,
                              "subject": subject, "variable": path, **encode(v)})
        if truth_mode == "changes":
            # a variable (or a whole subject) that is no longer there: an explicit deletion
            for subject, path in sorted(set(last_truth) - present):
                del last_truth[(subject, path)]
                add("truth", {**base(), "time_min": snapshot["clock"], "event_index": counter["i"], "phase": phase,
                              "subject": subject, "variable": path, "value_type": "deleted", "value_int": None,
                              "value_num": None, "value_text": None})

    def observer(phase: str, info: Dict, snapshot: Dict):
        counter["i"] += 1
        if phase in ("after_input", "after_action"):
            items = info["inputs"] if phase == "after_input" else info["actions"]
            for key, item in sorted(items.items()):
                add("events", {**base(), "time_min": snapshot["clock"], "event_index": counter["i"], "phase": phase,
                               "kind": "input" if phase == "after_input" else "action", **who_of(engine, key),
                               "payload": json.dumps(item, sort_keys=True)})
            truth_rows(snapshot, phase)
        elif phase == "after_event":
            ev = dict(info["event"])
            kind, at = ev.pop("kind"), ev.pop("at")
            subject = ev.get("patient") or ev.get("subject")
            add("events", {**base(), "time_min": at, "event_index": counter["i"], "phase": phase, "kind": kind,
                           "decider": None, "role": None, "actor": None, "subject": subject,
                           "payload": json.dumps(ev, sort_keys=True)})
            truth_rows(snapshot, phase)

    def fail(record, what):
        raise ExportError(f"{wid} decision {record.get('decision')}: {what}")

    truth_rows(state, "start")
    observe_rows(engine.observations(state), state["clock"], verified=False)     # before any record's hash
    for run_id, record in world["steps"]:
        ctx["run_id"], ctx["decision"] = run_id, record["decision"]
        if not allow_other_engine and horizon_contract(record.get("engine")) != horizon_contract(here):
            fail(record, f"recorded under horizon contract {horizon_contract(record.get('engine'))} (the legacy "
                         f"semantics of Planspiel 0.5.3 and earlier) - this is contract {horizon_contract(here)}")
        if not allow_other_engine and not same_engine(record.get("engine"), here):
            fail(record, f"recorded by engine {(record.get('engine') or {}).get('source_digest')} - this is "
                         f"{here['source_digest']}")
        if core.digest(record["applied_actions"]) != record.get("action_hash"):
            fail(record, "the recorded actions do not match their hash")
        if "input_hash" in record and core.digest(record.get("inputs") or {}) != record["input_hash"]:
            fail(record, "the recorded inputs do not match their hash")
        if record["previous_state_hash"] != core.digest(state):
            fail(record, "does not start where the step before ended")
        state, observations, again = core.replay_step(state, record, engine, observer)
        for field in REPLAYED_FIELDS:
            if field not in record:
                missing_fields.add(field)
            elif again[field] != record[field]:
                fail(record, f"replays to another {field} than recorded")
        observe_rows(observations, state["clock"], verified=True)
    if not allow_partial and not state["done"]:
        raise ExportError(f"{wid}: the world did not end - a world is exported complete")
    if world.get("final_hash") and core.digest(state) != world["final_hash"]:
        raise ExportError(f"{wid}: final state differs from the recorded one")
    for pid in subjects(engine, state):
        for measure, v in sorted(engine.outcome(state, pid).items()):
            add("outcomes", {**ids, "run_id": ctx["run_id"], "subject": pid, "measure": measure, **encode(v)})
    if on_final is not None:
        on_final(state)                                    # the replayed, verified final state (rows, D14)
    for t, rows in buf.items():
        if rows:
            emit(t, rows)
    oracle = None
    if hasattr(engine, "oracle") and world.get("config") is not None and (world.get("spec") or world.get("agent")):
        from .experiment import world_of
        problems = engine.oracle(state, world.get("spec") or world["agent"], world_of(world["config"]))
        oracle = "passed" if not problems else f"failed: {problems[0]}"
    return {"world_id": wid, "seed": world["seed"], "split": split, "config": world.get("config"),
            # the horizon semantics the world was recorded under (F9): 1 = legacy (0.5.3 and earlier)
            "horizon_contract": min((horizon_contract(r.get("engine")) for _, r in world["steps"]),
                                    default=horizon_contract(here)),
            "method": world.get("method"), "agent": world.get("agent"), "spec": world.get("spec"),
            "branch_of": world.get("branch_of"), "after_decision": world.get("after_decision"),
            "runs": world.get("runs"), "start_hash": core.digest(world["start"]), "final_hash": core.digest(state),
            "complete": bool(state["done"]), "steps": len(world["steps"]), "events": counter["i"],
            "unverified_initial_observations": unverified["n"], "oracle": oracle,
            "source_histories": world.get("source_histories"),
            "record_fields_not_recorded": sorted(missing_fields)}


def coupling(engine, summaries: List[Dict], e7: Optional[Dict] = None) -> Dict:
    """From evidence, never from replay: established only when the scenario's
    closed-form oracle ran on every exported world and passed (with the
    experiment's E7 result beside it); otherwise not established (an oracle
    failed or did not run) or assumed (no oracle)."""
    e7_note = ({"check": e7.get("check"), "status": e7.get("status"), "n": e7.get("n"), "passed": e7.get("passed")}
               if e7 else None)
    if not hasattr(engine, "oracle"):
        return {"status": "assumed", "experiment_e7": e7_note,
                "note": "no closed-form oracle - deterministic replay does not establish counterfactual coupling; see "
                        "docs/random-streams.md for which disturbances of this scenario are shared across policies"}
    ran = [s for s in summaries if s["oracle"] is not None]
    failed = [s["world_id"] for s in ran if s["oracle"] != "passed"]
    if len(ran) == len(summaries) and not failed and summaries:
        return {"status": "established", "by": f"the scenario's closed-form oracle - passed for every exported world "
                                               f"({len(ran)})", "experiment_e7": e7_note}
    return {"status": "not established", "oracle_ran": len(ran), "oracle_failed": failed[:50],
            "worlds": len(summaries), "experiment_e7": e7_note,
            "note": "the oracle failed for some worlds or did not run (no configuration or agent given)"}


def _sources_summary(summaries: List[Dict]) -> Dict:
    runs = {rid: v for s in summaries for rid, v in (s.get("source_histories") or {}).items()}
    if not runs:
        return {"status": "not checked (worlds not read from Gleitzeit)"}

    def ok(v):                                     # a record of before 0.4.1: a bare True / False
        return v.get("verified") is True if isinstance(v, dict) else v is True
    bad = sorted(r for r, v in runs.items() if not ok(v))
    depths = sorted({v.get("depth") or "unknown" for v in runs.values() if isinstance(v, dict)})
    return {"runs": len(runs), "verified": len(runs) - len(bad), "not_verified": bad[:50], "depth": depths,
            "status": "every source run verified by Gleitzeit - its history (graph) and its evidence against its "
                      "seals" if not bad else "NOT every source run verified"}


def export(worlds: Iterable[Dict], engine, writer, experiment_id: str, splits: Dict[int, str],
           allow_other_engine: bool = False, allow_partial: bool = False, truth_mode: str = "full",
           e7: Optional[Dict] = None, batch_rows: int = BATCH_ROWS) -> Dict:
    """Every world replayed, verified and written in bounded batches. Returns
    the manifest (without file digests). No world: an error, not an empty
    dataset presented as evidence."""
    digests = {t: hashlib.sha256() for t in TABLES}
    counts = {t: 0 for t in TABLES}

    def emit(table, rows):
        for r in rows:
            digests[table].update(core.canonical(r) + b"\n")
        counts[table] += len(rows)
        writer.write(table, rows)
    summaries = [export_world(w, engine, experiment_id, splits[w["seed"]], emit, allow_other_engine, allow_partial,
                              truth_mode, batch_rows) for w in worlds]
    if not summaries:
        raise ExportError("no world to export")
    shared: Dict[str, List[str]] = {}
    for s in summaries:
        shared.setdefault(s["start_hash"], []).append(s["world_id"])
    return {
        "schema_version": SCHEMA_VERSION, "experiment_id": experiment_id, "exporter": engine_identity(),
        "scenario": {"module": engine.__name__, "name": engine.SCENARIO.get("name"),
                     "version": engine.SCENARIO.get("version"), "identity": scenario_identity(engine),
                     # a declarative scenario: the canonical model itself and its digest (planspiel.model)
                     **({"model": engine.MODEL, "model_digest": engine.MODEL_DIGEST}
                        if hasattr(engine, "MODEL") else {})},
        "worlds": summaries,
        "shared_initial_conditions": [ws for ws in shared.values() if len(ws) > 1],
        "coupling": coupling(engine, summaries, e7),
        "splits": {name: sorted(s for s, n in splits.items() if n == name) for name in sorted(set(splits.values()))},
        "truth_mode": truth_mode,
        "coverage": {"from": "each world's first recorded checkpoint (the state after initial_state's first moment); "
                             "events before it are not exported",
                     "unverified_initial_observations": sum(s["unverified_initial_observations"] for s in summaries),
                     "partial_worlds": sum(1 for s in summaries if not s["complete"])},
        "tables": {t: {"columns": [c for c, _ in TABLES[t]], "rows": counts[t],
                       "logical_digest": "sha256:" + digests[t].hexdigest()} for t in TABLES},
        "verification": {"worlds": len(summaries), "steps": sum(s["steps"] for s in summaries),
                         "compared": list(REPLAYED_FIELDS) + ["engine", "start", "final state"],
                         "not_compared": "proposed actions and invalid-action diagnostics (replay applies the "
                                         "applied actions by design)",
                         "fields_not_recorded": sorted({f for s in summaries for f in s["record_fields_not_recorded"]}),
                         "source_histories": _sources_summary(summaries),
                         "result": "every step replayed to its record"},
    }


# ---------------------------------------------------------------- from Gleitzeit

def steps_from_results(run_results: List[Tuple[str, Dict]]) -> Tuple[Dict, List[Tuple[str, Dict]]]:
    """A world's start state and [(run_id, record)] from its runs' task results
    (an original and its continuations, or a branch), in order - a gap in a
    run's steps, or a continuation that does not start where the run before
    ended, is an error."""
    start, steps = None, []
    for k, (run_id, results) in enumerate(run_results):
        first = results.get("admit") if k == 0 else results.get("resume")
        if first is None:
            raise ExportError(f"run {run_id}: no {'admit' if k == 0 else 'resume'} task - not the start or "
                              "continuation of a world")
        if k == 0:
            start = first["state"]
        elif steps and core.digest(first["state"]) != steps[-1][1]["resulting_state_hash"]:
            raise ExportError(f"run {run_id}: the continuation does not start where run {steps[-1][0]} ended")
        numbers = sorted(int(n.split("#")[1]) for n in results if n.startswith("advance#"))
        if numbers and numbers != list(range(1, numbers[-1] + 1)):
            raise ExportError(f"run {run_id}: its steps have a gap ({sorted(set(range(1, numbers[-1] + 1)) - set(numbers))})")
        for i in numbers:
            if results[f"advance#{i}"].get("record") is not None:
                steps.append((run_id, results[f"advance#{i}"]["record"]))
    return start, steps


def read_experiment(out_dir: str) -> Tuple[List[Dict], List[Dict], Dict]:
    """The complete worlds of an experiment's output (runs.jsonl), the
    incomplete ones (left out, listed in the manifest), and its summary
    (checks.json) - the E7 result and the scenario's identity at run time."""
    worlds, left = [], []
    with open(os.path.join(out_dir, "runs.jsonl")) as f:
        for line in f:
            r = json.loads(line)
            w = {"world_id": r["id"], "seed": r["config"]["seed"], "config": r["config"], "method": r["method"],
                 "agent": r["agent"], "spec": r.get("spec"), "branch_of": r.get("parent"),
                 "after_decision": r.get("after_decision"), "runs": r["runs"], "final_hash": r.get("final_hash")}
            (worlds if r["ok"] else left).append(w if r["ok"] else {**w, "incomplete": r.get("incomplete")})
    summary = {}
    path = os.path.join(out_dir, "checks.json")
    if os.path.exists(path):
        with open(path) as f:
            summary = json.load(f)
    return worlds, left, summary


def worlds_of_experiment(out_dir: str) -> Tuple[List[Dict], List[Dict]]:
    worlds, left, _ = read_experiment(out_dir)
    return worlds, left


SOURCE_EVIDENCE_TIMEOUT_S = 150.0      # how long a source run's evidence may still be pending (not sealed)


def load_worlds(worlds: List[Dict], verify_sources: bool = True, deep: bool = False) -> Iterator[Dict]:
    """Each world with its start and steps, read from Gleitzeit one world at a
    time - and every source run verified by Gleitzeit (branch.verify_runs): its
    history (graph) AND its evidence against its seals, shallow (the records'
    digests) or `deep` (every value and file behind them re-hashed). A run that
    does not verify - a mismatch, still pending, unavailable - fails the export
    (verify_sources=False records it as unverified instead)."""
    from .branch import task_results, verification_problem, verify_runs
    for w in worlds:
        checked = asyncio.run(verify_runs(w["runs"], deep=deep, timeout_s=SOURCE_EVIDENCE_TIMEOUT_S))
        sources = {rid: {"verified": v["verified"], "graph": v["graph"]["verified"],
                         "evidence": v["evidence"]["status"], "depth": v["evidence"].get("depth")}
                   for rid, v in checked.items()}
        for rid, v in checked.items():
            if verify_sources and not v["verified"]:
                raise ExportError(f"{w['world_id']}: source run {verification_problem(rid, v)}")
        results = [(rid, asyncio.run(task_results(rid))) for rid in w["runs"]]
        start, steps = steps_from_results(results)
        yield {**w, "start": start, "steps": steps, "source_histories": sources}


def scenario_provenance(engine, recorded: Optional[Dict]) -> Dict:
    """The scenario's source now against what the experiment recorded: equal,
    different (an error), or not recorded (said so, never certified)."""
    now = scenario_identity(engine)
    if now.get("packaged"):
        return {**now, "status": "covered by the package's source digest"}
    if not now.get("source_digest"):
        return {**now, "status": "no source to identify - unverified"}
    if not recorded:
        return {**now, "status": "not recorded at run time - unverified"}
    if recorded.get("source_digest") != now.get("source_digest"):
        raise ExportError(f"scenario {engine.__name__}: its source changed since the experiment "
                          f"({recorded.get('source_digest')} -> {now.get('source_digest')})")
    return {**now, "status": "equal to the experiment's"}


def file_digest(path: str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return "sha256:" + h.hexdigest()


def export_to(folder: str, worlds: List[Dict], scenario: str, experiment_id: str,
              split: Optional[Dict[str, float]], fmt: str = "parquet", left_out: Optional[List[Dict]] = None,
              experiment_summary: Optional[Dict] = None, truth_mode: str = "full", split_mode: str = "stable",
              split_salt: str = "planspiel", verify_sources: bool = True, deep: bool = False) -> Dict:
    """The export, published atomically: everything is written to a private
    staging folder inside `folder` and moved into place only when the tables,
    their digests and the manifest are complete - a failure at any point
    leaves no dataset files behind."""
    import shutil
    import tempfile
    engine = load(scenario)
    summary = experiment_summary or {}
    provenance = scenario_provenance(engine, summary.get("scenario_identity"))
    e7 = next((c for c in summary.get("checks", []) if c.get("check", "").startswith("E7")), None)
    splits = assign_splits([w["seed"] for w in worlds], split, split_salt, split_mode)
    staging = tempfile.mkdtemp(prefix=".export-", dir=folder)
    try:
        writer = ParquetWriter(staging) if fmt == "parquet" else JsonlWriter(staging)
        try:
            manifest = export(load_worlds(worlds, verify_sources, deep), engine, writer, experiment_id, splits,
                              truth_mode=truth_mode, e7=e7)
        except BaseException:
            writer.abort()
            raise
        paths = writer.close()
        empty = [name for name in (split or {}) if name not in manifest["splits"]]
        manifest.update(format=fmt, left_out=left_out or [], split={"fractions": split, "mode": split_mode,
                                                                    "salt": split_salt})
        manifest["warnings"] = [f"partition {name!r} was requested but received no seed - "
                                f"{len(set(splits))} seeds" for name in empty]
        manifest["scenario"]["provenance"] = provenance
        manifest["files"] = {os.path.basename(p): file_digest(p) for _, p in sorted(paths.items())}
        manifest["files_note"] = ("file digests identify these bytes; the logical digests (tables) identify the "
                                  "content - Parquet bytes may differ between pyarrow versions, the logical content "
                                  "does not")
        with open(os.path.join(staging, "manifest.json"), "w") as f:
            json.dump(manifest, f, indent=1, sort_keys=True)
        for name in sorted(os.listdir(staging)):            # published only now, complete
            os.replace(os.path.join(staging, name), os.path.join(folder, name))
        return manifest
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def export_worlds(worlds, scenario, experiment_id, split, fmt, left_out, experiment_summary, truth_mode, split_mode,
                  split_salt, deep=False):
    """The export as a task: its files go to the task's output folder -
    Gleitzeit stores them by content and records them with the run (a failed
    attempt's files are not kept)."""
    from planspiel.dataset import export_to
    m = export_to(output_dir, worlds, scenario, experiment_id, split, fmt, left_out,  # noqa: F821 - Gleitzeit's
                  experiment_summary, truth_mode, split_mode, split_salt, deep=deep)
    return {"tables": m["tables"], "files": m["files"], "verification": m["verification"],
            "coupling": m["coupling"], "coverage": m["coverage"], "worlds": len(m["worlds"]),
            "left_out": len(m["left_out"]), "warnings": m["warnings"]}


def export_dataset(worlds, scenario, experiment_id, split=None, fmt="parquet", left_out=None, experiment_summary=None,
                   truth_mode="full", split_mode="stable", split_salt="planspiel", deep=False):
    return export_worlds(worlds, scenario, experiment_id, split, fmt, left_out or [], experiment_summary or {},
                         truth_mode, split_mode, split_salt, deep)


if gz is not None:                      # the same decorators as before, applied when Gleitzeit is there
    export_worlds = gz.task(timeout=3600)(export_worlds)     # Gleitzeit's maximum for one task
    export_dataset = gz.workflow(export_dataset)


DEFAULT_API = "http://localhost:8000"


def configured_api() -> str:
    """The Gleitzeit this process is configured for (branch.API: GLEITZEIT_API_URL, else the default)."""
    from .branch import API
    return API


def export_problem(api: str) -> Optional[str]:
    """Why `export` cannot run against `api` (P11): its task runs inside Gleitzeit, where neither
    GLEITZEIT_API_URL nor the token reaches it - it would read localhost:8000 with that server's token."""
    if api.rstrip("/") != DEFAULT_API:
        return (f"dataset export reads its source runs inside a Gleitzeit task, which cannot reach {api} (it would "
                f"read {DEFAULT_API}) - use `python -m planspiel.dataset rows` for a Gleitzeit at another address")
    return None


def path_rows(engine, state: Dict, ids: Dict) -> List[Dict]:
    """Every realized requirement and pathway of every subject (a model with declarative resources, 0.5.5): one
    row per requirement, and one per pathway leg, with the pathway's own times on each of its rows."""
    out = []
    for sid in subjects(engine, state):
        for name, rec in sorted((state["patients"][sid].get("paths") or {}).items()):
            base = {**ids, "subject": sid, "name": name, "failed": rec.get("failed")}
            if "legs" not in rec:
                out.append({**base, "kind": "requirement", "leg": None, "requested": rec.get("requested"),
                            "access": rec.get("access"), "combination": rec.get("combination")})
                continue
            for n, leg in enumerate(rec["legs"], 1):
                out.append({**base, "kind": "pathway", "departure": rec.get("departure"), "ready": rec.get("ready"),
                            "leg": n, "depart": leg.get("depart"), "arrive": leg.get("arrive"),
                            "access": leg.get("access"), "combination": leg.get("combination"),
                            "leaves": leg.get("leaves"), "reason": leg.get("reason")})
    return out


def rows(out_dir: str, to: str, scenario: Optional[str] = None, deep: bool = False) -> Dict:
    """D14 (P11): the raw rows of an experiment's complete worlds, read in this process from the configured
    Gleitzeit (configured_api() and the client's token) - each source run verified, each world replayed and
    checked (export_world); written to `to` as outcomes.jsonl and paths.jsonl with manifest.json."""
    import yaml
    worlds, left, summary = read_experiment(out_dir)
    with open(os.path.join(out_dir, "experiment.yaml")) as f:
        exp = yaml.safe_load(f)
    scenario = scenario or exp.get("scenario", "spondylodiscitis")
    engine = load(scenario)
    api = configured_api()
    os.makedirs(to, exist_ok=True)
    tables: Dict[str, List[Dict]] = {"outcomes": [], "paths": []}
    summaries = []
    for w in load_worlds(worlds, verify_sources=True, deep=deep):
        kept: Dict[str, List[Dict]] = {"outcomes": []}

        def emit(table, batch, kept=kept):
            if table == "outcomes":
                kept["outcomes"] += batch
        final: Dict[str, Any] = {}
        s = export_world(w, engine, exp["name"], "all", emit, on_final=lambda st: final.update(state=st))
        summaries.append(s)
        tables["outcomes"] += kept["outcomes"]
        ids = {"world_id": w["world_id"], "seed": w["seed"], "run_id": (w.get("runs") or [None])[-1],
               "config": w.get("config")}
        tables["paths"] += path_rows(engine, final["state"], ids)
    files = {}
    for name, table in tables.items():
        path = os.path.join(to, f"{name}.jsonl")
        with open(path, "w") as f:
            for r in table:
                f.write(json.dumps(r, sort_keys=True, default=str) + "\n")
        files[os.path.basename(path)] = file_digest(path)
    manifest = {"gleitzeit": api, "scenario": scenario if isinstance(scenario, str) else engine.SCENARIO["name"],
                "worlds": [{"world_id": s["world_id"], "seed": s["seed"], "runs": s["runs"],
                            "final_hash": s["final_hash"], "source_histories": s["source_histories"]}
                           for s in summaries],
                "left_out": [w["world_id"] for w in left], "rows": {k: len(v) for k, v in tables.items()},
                "files": files}
    with open(os.path.join(to, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1, sort_keys=True, default=str)
    return manifest


async def download(run_id: str, to: str, chunk: int = 1 << 20) -> List[str]:
    """The files of an export run, streamed to disk and checked against their recorded SHA-256."""
    import urllib.request
    from gleitzeit.client import GleitzeitClient
    from .branch import API
    async with GleitzeitClient(API) as c:                 # Gleitzeit's own client finds the API key
        headers = {"X-API-Key": c.api_key} if c.api_key else {}
    req = urllib.request.Request(f"{API}/workflows/{run_id}/files", headers=headers)
    with urllib.request.urlopen(req) as r:
        listing = json.load(r)
    files = listing.get("files", listing) if isinstance(listing, dict) else listing
    os.makedirs(to, exist_ok=True)
    out = []
    for f in files:
        sha, name = f["sha256"], os.path.basename(f["name"])
        target, h = os.path.join(to, name), hashlib.sha256()
        req = urllib.request.Request(f"{API}/files/{sha}?download=true", headers=headers)
        with urllib.request.urlopen(req) as r, open(target + ".part", "wb") as fh:
            for block in iter(lambda: r.read(chunk), b""):
                h.update(block)
                fh.write(block)
        if h.hexdigest() != sha.split(":")[-1]:
            os.remove(target + ".part")
            raise ExportError(f"{name}: content does not match its recorded digest")
        os.replace(target + ".part", target)
        out.append(name)
    return out


def parse_split(text: Optional[str]) -> Optional[Dict[str, float]]:
    """'0.7,0.15,0.15' -> {train, validation, test}; one to three positive finite fractions."""
    if not text:
        return None
    parts = [float(x) for x in text.split(",")]
    if not 1 <= len(parts) <= 3 or any(not math.isfinite(p) or p <= 0 for p in parts):
        raise ValueError(f"--split: one to three positive fractions, got {text!r}")
    return dict(zip(["train", "validation", "test"], parts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verified datasets from recorded Planspiel worlds.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export", help="export an experiment's complete worlds as a Gleitzeit run")
    e.add_argument("experiment_out", help="the experiment's output folder (runs.jsonl, checks.json, experiment.yaml)")
    e.add_argument("--split", default=None, help="fractions, e.g. 0.7,0.15,0.15 (train, validation, test)")
    e.add_argument("--split-mode", default="stable", choices=["stable", "exact"])
    e.add_argument("--split-salt", default="planspiel")
    e.add_argument("--truth", default="full", choices=["full", "changes"], help="truth rows: every value, or changes")
    e.add_argument("--format", default="parquet", choices=["parquet", "jsonl"])
    e.add_argument("--deep", action="store_true",
                   help="verify every source run's evidence deep (every value and file re-hashed), not only the "
                        "records' digests - needs a Gleitzeit client that offers it")
    d = sub.add_parser("download", help="the files of an export run, checked against their digests")
    d.add_argument("run_id")
    d.add_argument("--to", required=True)
    r = sub.add_parser("rows", help="the raw per-world rows (outcomes, realized pathway times), read in this process "
                                    "from the configured Gleitzeit - any address (D14)")
    r.add_argument("experiment_out")
    r.add_argument("--to", required=True)
    r.add_argument("--scenario", default=None, help="the scenario, if not the one in experiment.yaml")
    r.add_argument("--deep", action="store_true")
    args = parser.parse_args()
    if args.cmd == "download":
        print("\n".join(asyncio.run(download(args.run_id, args.to))))
        sys.exit(0)
    if args.cmd == "rows":
        print(json.dumps(rows(args.experiment_out, args.to, args.scenario, args.deep)["rows"]))
        sys.exit(0)
    refused = export_problem(configured_api())
    if refused:
        print(refused, file=sys.stderr)
        sys.exit(2)
    import yaml
    with open(os.path.join(args.experiment_out, "experiment.yaml")) as f:
        exp = yaml.safe_load(f)
    worlds, left, summary = read_experiment(args.experiment_out)
    keep = {k: summary.get(k) for k in ("checks", "scenario_identity", "engine")}
    from .branch import API              # the configured Gleitzeit explicitly - 0.5.8's builder ignores it (F12)
    run = export_dataset.run(worlds, exp.get("scenario", "spondylodiscitis"), exp["name"], parse_split(args.split),
                             args.format, left, keep, args.truth, args.split_mode, args.split_salt, args.deep,
                             timeout=3600, api_url=API)
    out = {"run": run.workflow_id, "status": run.status}
    out.update({"result": run.result} if run.ok else {"errors": run.errors})
    print(json.dumps(out, indent=1, default=str))
    sys.exit(0 if run.ok else 1)
