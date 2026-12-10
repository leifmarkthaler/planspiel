"""Verified dataset export (planspiel.dataset) - the acceptance criteria of
its design: hooks change nothing, intermediate states reconstructed exactly,
continuation runs and branches, corrupted records detected, observed and
hidden kept apart, no leakage between partitions, deterministic logical
content, streaming world by world. Worlds here are made by the kernel (a
test); real exports replay Gleitzeit runs."""

import copy
import hashlib
import json

import pytest

from planspiel import core, dataset
from planspiel.scenarios import causal_reference as ref, ckd_outpatient as ckd, effective


def record_world(engine, seed, agent, world=None, runs=("run-1",), split_at=None, world_id=None, branch_of=None):
    """A recorded world: its start and [(run_id, record)] - steps after
    `split_at` attributed to a continuation run."""
    start = engine.initial_state(seed, **(world or {}))
    state, steps, k = start, [], 0
    while not state["done"]:
        k += 1
        obs = engine.observations(state)
        pol = (lambda key: engine.POLICIES[effective(agent, k)]) if ">" in agent else \
            (lambda key: engine.POLICIES[agent])
        state, _, rec = core.step(state, {key: pol(key)(o) for key, o in obs.items()}, engine)
        run = runs[1] if split_at is not None and k > split_at else runs[0]
        steps.append((run, rec))
    return {"world_id": world_id or f"s{seed}-{agent}", "seed": seed, "start": start, "steps": steps,
            "agent": agent, "branch_of": branch_of, "final_hash": core.digest(state), "runs": list(runs)}


def run_export(engine, worlds, split=None):
    writer = dataset.MemoryWriter()
    splits = dataset.assign_splits([w["seed"] for w in worlds], split)
    manifest = dataset.export(iter(worlds), engine, writer, "exp", splits)
    return writer, manifest


def R(seed, var, key):
    """The keyed uniform from its definition (docs/validation/causal-reference-spec.md)."""
    payload = json.dumps([seed, var, key], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return int.from_bytes(hashlib.sha256(b"keyed|" + payload.encode()).digest()[:8], "big") / 2 ** 64


def test_intermediate_states_are_reconstructed_exactly():
    """causal_reference: after each patient's outcome event, the truth table
    holds U and both potential outcomes exactly as the structural equations
    give them - between decisions, not only at them."""
    w = record_world(ref, 4, "treat_high")
    writer, manifest = run_export(ref, [w])
    truth, events = writer.rows["truth"], writer.rows["events"]
    outcome_events = [e for e in events if e["kind"] == "outcome"]
    assert len(outcome_events) == 10
    for e in outcome_events:
        pid = e["subject"]
        u = next(t["value_num"] for t in truth if t["event_index"] == e["event_index"] and t["subject"] == pid
                 and t["variable"] == "u")
        assert u == pytest.approx(R(4, "outcome_u", pid), abs=1e-11)
        high = R(4, "baseline_x", pid) < 0.5
        y0 = next(t["value_num"] for t in truth if t["event_index"] == e["event_index"] and t["subject"] == pid
                  and t["variable"] == "y0")
        assert bool(y0) == (u < (0.40 if high else 0.20))
    # every event and every action has its truth snapshot, in causal order
    assert {e["event_index"] for e in events} <= {t["event_index"] for t in truth}
    assert [e["event_index"] for e in events] == sorted(e["event_index"] for e in events)


def test_continuation_runs_and_branches_are_verified_and_attributed():
    cont = record_world(ckd, 3, "usual", {"months": 12}, runs=("run-a", "run-b"), split_at=2, world_id="w")
    branch = record_world(ref, 5, "treat_none>treat_all@4", world_id="w/k4-treat_all", branch_of="w0")
    writer, manifest = run_export(ckd, [cont])
    assert {r["run_id"] for r in writer.rows["events"]} == {"run-a", "run-b"}
    assert manifest["verification"]["steps"] == len(cont["steps"])
    writer, manifest = run_export(ref, [branch])
    assert manifest["worlds"][0]["branch_of"] == "w0" and writer.rows["truth"][0]["branch_of"] == "w0"
    treated = {e["subject"] for e in writer.rows["events"] if e["kind"] == "monitoring"}
    assert treated == {f"p{i:02d}" for i in range(5, 11)}            # treat_all after decision 4


@pytest.mark.parametrize("corrupt,message", [
    (lambda w: w["steps"][1][1]["applied_actions"].update(p01={"treat": True}), "do not match their hash"),
    (lambda w: (w["steps"][1][1]["applied_actions"].update(p02={"treat": True}),
                w["steps"][1][1].update(action_hash=core.digest(w["steps"][1][1]["applied_actions"]))),
     "replays to another state"),
    (lambda w: w["steps"][2][1]["observation_hashes"].update(p04="sha256:0"), "another observation"),
    (lambda w: w["steps"][3][1].update(previous_state_hash="sha256:0"), "does not start where"),
    (lambda w: w["steps"][0][1]["engine"].update(source_digest="sha256:other"), "recorded by engine"),
    (lambda w: w.update(final_hash="sha256:0"), "final state differs"),
])
def test_a_corrupted_record_fails_the_export(corrupt, message):
    w = copy.deepcopy(record_world(ref, 2, "treat_none"))
    corrupt(w)
    with pytest.raises(dataset.ExportError, match=message):
        run_export(ref, [w])


def test_observed_and_hidden_are_apart():
    writer, _ = run_export(ckd, [record_world(ckd, 1, "monitor_closely", {"months": 6})])
    hidden = set(ckd.HIDDEN_KEYS)
    assert not [r for r in writer.rows["observations"] if set(r["path"].replace("[", ".").split(".")) & hidden]
    assert {r["variable"] for r in writer.rows["truth"]} & hidden
    # every observation after the first moment is verified against its record's hash
    assert all(r["verified"] for r in writer.rows["observations"] if r["decision"] > 0)


def test_related_worlds_share_a_partition():
    worlds = [record_world(ref, s, a, world_id=f"s{s}-{a}") for s in range(12) for a in ("treat_none", "treat_all")]
    worlds += [record_world(ref, s, "treat_none>treat_all@3", world_id=f"s{s}-branch", branch_of=f"s{s}-treat_none")
               for s in range(12)]
    writer, manifest = run_export(ref, worlds, {"train": 0.5, "validation": 0.25, "test": 0.25})
    by_seed = {}
    for r in writer.rows["outcomes"]:
        by_seed.setdefault(r["seed"], set()).add(r["split"])
    assert all(len(v) == 1 for v in by_seed.values())
    assert {k: len(v) for k, v in manifest["splits"].items()} == {"test": 3, "train": 6, "validation": 3}
    assert dataset.assign_splits(range(12), {"train": 0.5, "validation": 0.25, "test": 0.25}) == \
        dataset.assign_splits(reversed(range(12)), {"train": 0.5, "validation": 0.25, "test": 0.25})


def test_the_logical_content_is_deterministic():
    worlds = [record_world(ckd, s, "usual", {"months": 6}) for s in range(3)]
    _, a = run_export(ckd, copy.deepcopy(worlds))
    _, b = run_export(ckd, copy.deepcopy(worlds))
    assert {t: v["logical_digest"] for t, v in a["tables"].items()} == \
        {t: v["logical_digest"] for t, v in b["tables"].items()}


def test_the_export_streams_world_by_world():
    """A world is read from the source only after the one before was written."""
    worlds = [record_world(ref, s, "treat_all") for s in range(4)]
    writer = dataset.MemoryWriter()
    written_before = []

    def source():
        for w in worlds:
            written_before.append(len(writer.batches))
            yield w
    dataset.export(source(), ref, writer, "exp", dataset.assign_splits(range(4), None))
    assert written_before == [0, 4, 8, 12]                       # 4 tables per world, written before the next
    per_world = max(n for _, n in writer.batches)
    assert per_world <= max(len(w["steps"]) for w in worlds) * 200


def test_the_manifest_states_coupling_and_shared_initial_conditions():
    worlds = [record_world(ref, 1, a, world_id=a) for a in ("treat_none", "treat_all")]
    _, m = run_export(ref, worlds)
    assert m["coupling"]["status"] == "established" and m["shared_initial_conditions"] == [["treat_none", "treat_all"]]
    _, m = run_export(ckd, [record_world(ckd, 1, "usual", {"months": 3})])
    assert m["coupling"]["status"] == "assumed" and "does not establish" in m["coupling"]["note"]


def test_steps_from_gleitzeit_results_across_a_continuation():
    w = record_world(ref, 6, "treat_all", runs=("r1", "r2"), split_at=4)
    first = {"admit": {"state": w["start"]}}
    second = {"resume": {"state": "ignored"}}
    for i, (run, rec) in enumerate(s for s in w["steps"] if s[0] == "r1"):
        first[f"advance#{i + 1}"] = {"record": rec}
    first[f"advance#{len(first)}"] = {"record": None}             # an advance that recorded nothing
    for i, (run, rec) in enumerate(s for s in w["steps"] if s[0] == "r2"):
        second[f"advance#{i + 1}"] = {"record": rec}
    start, steps = dataset.steps_from_results([("r1", first), ("r2", second)])
    assert start == w["start"] and steps == w["steps"]


def test_parquet_round_trip(tmp_path):
    pq = pytest.importorskip("pyarrow.parquet")
    writer = dataset.ParquetWriter(str(tmp_path))
    worlds = [record_world(ref, s, "treat_high") for s in range(2)]
    manifest = dataset.export(iter(worlds), ref, writer, "exp", dataset.assign_splits(range(2), None))
    paths = writer.close()
    for table, path in paths.items():
        t = pq.read_table(path)
        assert t.num_rows == manifest["tables"][table]["rows"]
        assert t.column_names == manifest["tables"][table]["columns"]
