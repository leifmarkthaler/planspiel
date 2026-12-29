"""Verified dataset export (planspiel.dataset, schema 2) - the design's
acceptance criteria and the findings of the 0.2.0 review: coupling only from
evidence, every replayed record field compared, complete worlds only, gaps
and broken continuations rejected, scenario provenance, coverage, bounded
batches, value types and paths, decider identities, inputs, stable splits.
Worlds here are made by the kernel (a test); real exports replay Gleitzeit
runs (CI's live job runs one)."""

import copy
import hashlib
import json
import os

import pytest

from planspiel import core, dataset
from planspiel.scenarios import causal_reference as ref, long_term_monitoring as monitoring, effective, policies
from planspiel.scenarios import illness_x as spondy, triage_desk as td


def record_world(engine, seed, agent, world=None, runs=("run-1",), split_at=None, world_id=None, branch_of=None,
                 inputs=None):
    """A recorded world: start, [(run_id, record)], its configuration and
    agent (so the oracle can run) - steps after `split_at` attributed to a
    continuation run; inputs(state) -> {key: input} per moment, if given."""
    start = engine.initial_state(seed, **(world or {}))
    state, steps, k = start, [], 0
    while not state["done"]:
        k += 1
        obs = engine.observations(state)
        known = policies(engine)
        acts = {key: known[effective(agent, k)](o) for key, o in obs.items()}
        state, _, rec = core.step(state, acts, engine, inputs(state) if inputs else None)
        steps.append((runs[1] if split_at is not None and k > split_at else runs[0], rec))
    return {"world_id": world_id or f"s{seed}-{agent}", "seed": seed, "start": start, "steps": steps,
            "agent": agent, "spec": agent, "config": {"seed": seed, **(world or {})}, "branch_of": branch_of,
            "final_hash": core.digest(state), "runs": list(runs)}


def run_export(engine, worlds, split=None, **kw):
    writer = dataset.MemoryWriter()
    splits = dataset.assign_splits([w["seed"] for w in worlds], split)
    manifest = dataset.export(iter(worlds), engine, writer, "exp", splits, **kw)
    return writer, manifest


def R(seed, var, key):
    payload = json.dumps([seed, var, key], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return int.from_bytes(hashlib.sha256(b"keyed|" + payload.encode()).digest()[:8], "big") / 2 ** 64


# ---------------------------------------------------------------- the design's acceptance criteria

def test_intermediate_states_are_reconstructed_exactly():
    w = record_world(ref, 4, "treat_high")
    writer, _ = run_export(ref, [w])
    truth, events = writer.rows["truth"], writer.rows["events"]
    outcome_events = [e for e in events if e["kind"] == "outcome"]
    assert len(outcome_events) == 10
    for e in outcome_events:
        pid = e["subject"]
        row = {t["variable"]: t for t in truth if t["event_index"] == e["event_index"] and t["subject"] == pid}
        assert row["/u"]["value_num"] == pytest.approx(R(4, "outcome_u", pid), abs=1e-11)
        high = R(4, "baseline_x", pid) < 0.5
        assert row["/y0"]["value_type"] == "bool" and bool(row["/y0"]["value_int"]) == (
            row["/u"]["value_num"] < (0.40 if high else 0.20))
    assert {e["event_index"] for e in events} <= {t["event_index"] for t in truth}
    assert [e["event_index"] for e in events] == sorted(e["event_index"] for e in events)


def test_continuation_runs_and_branches_are_verified_and_attributed():
    cont = record_world(monitoring, 3, "usual", {"months": 12}, runs=("run-a", "run-b"), split_at=2, world_id="w")
    writer, manifest = run_export(monitoring, [cont])
    assert {r["run_id"] for r in writer.rows["events"]} == {"run-a", "run-b"}
    branch = record_world(ref, 5, "treat_none>treat_all@4", world_id="w/k4-treat_all", branch_of="w0")
    writer, manifest = run_export(ref, [branch])
    assert manifest["worlds"][0]["branch_of"] == "w0" and writer.rows["truth"][0]["branch_of"] == "w0"
    assert {e["subject"] for e in writer.rows["events"] if e["kind"] == "monitoring"} == \
        {f"p{i:02d}" for i in range(5, 11)}


def test_observed_and_hidden_are_apart():
    writer, _ = run_export(monitoring, [record_world(monitoring, 1, "monitor_closely", {"months": 6})])
    hidden = set(monitoring.HIDDEN_KEYS)
    assert not [r for r in writer.rows["observations"] if set(dataset.unpointer(r["path"])) & hidden]
    assert {dataset.unpointer(r["variable"])[0] for r in writer.rows["truth"]} & hidden
    assert all(r["verified"] for r in writer.rows["observations"] if r["decision"] > 0)


def test_the_logical_content_is_deterministic():
    worlds = [record_world(monitoring, s, "usual", {"months": 6}) for s in range(3)]
    _, a = run_export(monitoring, copy.deepcopy(worlds))
    _, b = run_export(monitoring, copy.deepcopy(worlds))
    assert {t: v["logical_digest"] for t, v in a["tables"].items()} == \
        {t: v["logical_digest"] for t, v in b["tables"].items()}


# ---------------------------------------------------------------- review 1: coupling only from evidence

def test_within_world_correctness_is_verified_only_where_the_oracle_ran_and_passed():
    """Format 3 (0.5.5): no aggregate status - the statement `within_world`, with its reason when not verified."""
    keyed = [record_world(ref, s, a) for s in range(3) for a in ("treat_none", "treat_all")]
    _, m = run_export(ref, keyed)
    assert m["coupling"]["statements"]["within_world"] == "verified" and all(w["oracle"] == "passed" for w in m["worlds"])
    assert "status" not in m["coupling"] and m["schema_version"] == 3
    broken = [record_world(ref, s, "treat_all", {"noise": "sequential"}) for s in range(3)]
    _, m = run_export(ref, broken)
    assert m["coupling"]["statements"]["within_world"] == "not_verified" and m["coupling"]["oracle_failed"]
    unrun = [{**w, "config": None} for w in keyed]                         # no configuration: the oracle cannot run
    _, m = run_export(ref, unrun)
    assert m["coupling"]["statements"]["within_world"] == "not_verified" and m["coupling"]["oracle_ran"] == 0
    _, m = run_export(monitoring, [record_world(monitoring, 1, "usual", {"months": 3})])
    assert m["coupling"]["statements"]["within_world"] == "not_verified"
    assert m["coupling"]["within_world_reason"] == "the scenario has no closed-form oracle"
    _, m = run_export(ref, keyed, e7={"check": "E7 scenario oracle", "status": "passed", "n": 6, "passed": 6})
    assert m["coupling"]["experiment_e7"]["status"] == "passed"


# ---------------------------------------------------------------- review 2: every replayed field

def _mutations():
    return [
        ("decision", lambda r: r.update(decision=r["decision"] + 1)),
        ("clock", lambda r: r.update(clock=r["clock"] + 1)),
        ("decided", lambda r: r.update(decided=r["decided"] + ["ghost"])),
        ("processed_events", lambda r: r["processed_events"][0].update(at=r["processed_events"][0]["at"] + 999)),
        ("scenario_hash", lambda r: r.update(scenario_hash="sha256:0")),
        ("scenario_version", lambda r: r.update(scenario_version="other")),
        ("schema_version", lambda r: r.update(schema_version=99)),
    ]


@pytest.mark.parametrize("field,mutate", _mutations(), ids=[m[0] for m in _mutations()])
def test_each_replayed_field_is_compared(field, mutate):
    w = copy.deepcopy(record_world(ref, 2, "treat_all"))
    mutate(w["steps"][2][1])
    with pytest.raises(dataset.ExportError, match=f"another {field}"):
        run_export(ref, [w])


def test_allocations_are_compared():
    w = record_world(spondy, 3, "scan_now", {"patients": 2, "spacing_min": 0})
    i = next(i for i, (_, r) in enumerate(w["steps"]) if r["allocations"])
    w = copy.deepcopy(w)
    w["steps"][i][1]["allocations"][0]["start"] += 60
    with pytest.raises(dataset.ExportError, match="another allocations"):
        run_export(spondy, [w])


def _hearing():
    from test_inputs import hearing
    from planspiel.scenarios import illness_y
    m = hearing()
    m.POLICIES = illness_y.POLICIES
    return m


def test_inputs_are_exported_and_their_records_verified():
    sc = _hearing()
    said = lambda state: {pid: {"said": ["since this morning", state["decisions"]]} for pid in state["pending"]}  # noqa
    w = record_world(sc, 3, "test_first", {"patients": 2, "spacing_min": 0}, inputs=said)
    writer, m = run_export(sc, [w])
    inputs = [e for e in writer.rows["events"] if e["kind"] == "input"]
    assert inputs and inputs[0]["phase"] == "after_input" and "since this morning" in inputs[0]["payload"]
    actions = [e for e in writer.rows["events"] if e["kind"] == "action"]
    assert inputs[0]["event_index"] < next(a["event_index"] for a in actions if a["decision"] == inputs[0]["decision"])
    bad = copy.deepcopy(w)
    bad["steps"][1][1]["inputs"] = {k: {"said": ["changed"]} for k in bad["steps"][1][1]["inputs"]}
    with pytest.raises(dataset.ExportError, match="inputs do not match their hash"):
        run_export(sc, [bad])
    bad["steps"][1][1]["input_hash"] = core.digest(bad["steps"][1][1]["inputs"])
    with pytest.raises(dataset.ExportError, match="another"):
        run_export(sc, [bad])


@pytest.mark.parametrize("corrupt,message", [
    (lambda w: w["steps"][1][1]["applied_actions"].update(p01={"treat": True}), "do not match their hash"),
    (lambda w: w["steps"][2][1]["observation_hashes"].update(p04="sha256:0"), "another observation_hashes"),
    (lambda w: w["steps"][3][1].update(previous_state_hash="sha256:0"), "does not start where"),
    # 0.5.5 S5: a world with another producer in one record is mixed - named by the producer intake first
    (lambda w: w["steps"][0][1]["engine"].update(simulation_digest="sha256:other"), "mixed producers"),
    (lambda w: w.update(final_hash="sha256:0"), "final state differs"),
])
def test_a_corrupted_record_fails_the_export(corrupt, message):
    w = copy.deepcopy(record_world(ref, 2, "treat_none"))
    corrupt(w)
    with pytest.raises(dataset.ExportError, match=message):
        run_export(ref, [w])


# ---------------------------------------------------------------- review 3: complete worlds, gaps, continuations

def test_a_partial_world_is_refused_unless_asked_for():
    w = record_world(ref, 2, "treat_none")
    part = {**w, "steps": w["steps"][:3], "final_hash": None}
    with pytest.raises(dataset.ExportError, match="no recorded final state"):
        run_export(ref, [part])
    with pytest.raises(dataset.ExportError, match="did not end"):
        run_export(ref, [{**part, "final_hash": "sha256:x"}])
    _, m = run_export(ref, [part], allow_partial=True)
    assert m["coverage"]["partial_worlds"] == 1 and m["worlds"][0]["complete"] is False
    with pytest.raises(dataset.ExportError, match="no world"):
        run_export(ref, [])


def test_gaps_and_broken_continuations_are_rejected():
    w = record_world(ref, 6, "treat_all", runs=("r1", "r2"), split_at=4)
    first = {"admit": {"state": w["start"]}}
    first.update({f"advance#{i + 1}": {"record": rec} for i, (_, rec) in enumerate(s for s in w["steps"] if s[0] == "r1")})
    last = [rec for run, rec in w["steps"] if run == "r1"][-1]
    resumed = {"resume": {"state": None}}
    second = {f"advance#{i + 1}": {"record": rec} for i, (_, rec) in enumerate(s for s in w["steps"] if s[0] == "r2")}
    state = w["start"]
    for _, rec in w["steps"]:
        state = core.replay_step(state, rec, ref)[0]
        if rec is last:
            resumed["resume"]["state"] = state
            break
    start, steps = dataset.steps_from_results([("r1", first), ("r2", {**resumed, **second})])
    assert start == w["start"] and steps == w["steps"]
    gap = dict(first)
    del gap["advance#2"]
    with pytest.raises(dataset.ExportError, match="gap"):
        dataset.steps_from_results([("r1", gap)])
    elsewhere = {"resume": {"state": w["start"]}, **second}
    with pytest.raises(dataset.ExportError, match="does not start where"):
        dataset.steps_from_results([("r1", first), ("r2", elsewhere)])


# ---------------------------------------------------------------- review 4: coverage

def test_the_coverage_is_stated():
    _, m = run_export(ref, [record_world(ref, s, "treat_all") for s in range(3)])
    assert m["coverage"]["unverified_initial_observations"] == 3 and "first recorded checkpoint" in m["coverage"]["from"]


# ---------------------------------------------------------------- review 5: external scenario provenance

def test_an_external_scenario_is_identified_and_a_changed_truth_detected(tmp_path, monkeypatch):
    import importlib
    import sys
    from planspiel.identity import scenario_identity
    src = ("from planspiel.scenarios.causal_reference import *\n"
           "from planspiel.scenarios import causal_reference as _b\n"
           "POLICIES = _b.POLICIES\n"
           "def truth(state):\n    return _b.truth(state)\n")
    (tmp_path / "labext.py").write_text(src)
    monkeypatch.syspath_prepend(str(tmp_path))
    mod = importlib.import_module("labext")
    recorded = scenario_identity(mod)
    assert recorded["packaged"] is False and recorded["source_digest"].startswith("sha256:")
    assert dataset.scenario_provenance(mod, recorded)["status"] == "equal to the experiment's"
    (tmp_path / "labext.py").write_text(src.replace("return _b.truth(state)", "return {}"))
    sys.modules.pop("labext")
    mod = importlib.import_module("labext")
    with pytest.raises(dataset.ExportError, match="source changed"):
        dataset.scenario_provenance(mod, recorded)
    assert dataset.scenario_provenance(mod, None)["status"].startswith("not recorded")
    assert dataset.scenario_provenance(ref, None)["status"].startswith("covered by the package")


# ---------------------------------------------------------------- scalability

def test_batches_are_bounded_within_a_world():
    w = record_world(monitoring, 2, "monitor_closely", {"patients": 3, "months": 6})
    writer, m = run_export(monitoring, [w], batch_rows=500)
    assert max(n for _, n in writer.batches) <= 500
    assert sum(n for t, n in writer.batches if t == "truth") == m["tables"]["truth"]["rows"]


def test_the_export_streams_world_by_world():
    worlds = [record_world(ref, s, "treat_all") for s in range(4)]
    writer, seen = dataset.MemoryWriter(), []

    def source():
        for w in worlds:
            seen.append(len(writer.batches))
            yield w
    dataset.export(source(), ref, writer, "exp", dataset.assign_splits(range(4), None))
    assert seen == sorted(seen) and seen[0] == 0 and seen[1] > 0       # a world written before the next is read


def test_truth_changes_mode_reconstructs_the_full_truth():
    w = record_world(monitoring, 4, "usual", {"months": 6})
    full, mf = run_export(monitoring, [copy.deepcopy(w)])
    changes, mc = run_export(monitoring, [copy.deepcopy(w)], truth_mode="changes")
    assert mc["truth_mode"] == "changes" and len(changes.rows["truth"]) < len(full.rows["truth"])
    current, rebuilt = {}, {}
    rows_by_index = {}
    for r in changes.rows["truth"]:
        rows_by_index.setdefault(r["event_index"], []).append(r)
    for idx in sorted({r["event_index"] for r in full.rows["truth"]}):
        for r in rows_by_index.get(idx, []):
            current[(r["subject"], r["variable"])] = (r["value_type"], r["value_int"], r["value_num"], r["value_text"])
        rebuilt[idx] = dict(current)
    for r in full.rows["truth"]:
        assert rebuilt[r["event_index"]][(r["subject"], r["variable"])] == \
            (r["value_type"], r["value_int"], r["value_num"], r["value_text"])


# ---------------------------------------------------------------- schema fidelity

def test_values_keep_their_type_and_paths_are_reversible():
    value = {"a.b": {"c/d": [1, 2 ** 62, True, 0.5, None, "x"]}, "e~f": {}, "g": [], "big": 2 ** 70}
    rows = list(dataset.flatten(value))
    assert ("/a.b/c~1d/1", 2 ** 62) in rows and ("/e~0f", {}) in rows and ("/g", []) in rows
    assert dataset.unpointer("/a.b/c~1d/1") == ["a.b", "c/d", "1"] and dataset.unpointer("/e~0f") == ["e~f"]
    enc = {p: dataset.encode(v) for p, v in rows}
    assert enc["/a.b/c~1d/1"]["value_int"] == 2 ** 62 and enc["/a.b/c~1d/1"]["value_type"] == "int"
    assert enc["/a.b/c~1d/2"]["value_type"] == "bool" and enc["/a.b/c~1d/2"]["value_int"] == 1
    assert enc["/e~0f"]["value_type"] == "empty_object" and enc["/g"]["value_type"] == "empty_array"
    assert enc["/a.b/c~1d/4"]["value_type"] == "null"
    assert enc["/big"]["value_int"] is None and enc["/big"]["value_text"] == str(2 ** 70)


def test_deciders_are_split_into_role_actor_and_subject():
    from planspiel.checks import casts
    name, cast = next(iter(casts(td).items()))
    start = td.initial_state(1, patients=4)
    state, steps = start, []
    while not state["done"]:
        obs = td.observations(state)
        state, _, rec = core.step(state, {k: core.policy_for(cast, k, td)(o) for k, o in obs.items()}, td)
        steps.append(("r", rec))
    w = {"world_id": "td", "seed": 1, "start": start, "steps": steps, "final_hash": core.digest(state)}
    writer, _ = run_export(td, [w])
    row = next(r for r in writer.rows["observations"] if r["decider"].startswith("triage:"))
    assert (row["role"], row["actor"]) == ("triage", "desk") and row["subject"] == row["decider"].split("/")[1]


def test_every_table_exists_even_when_empty(tmp_path):
    pq = pytest.importorskip("pyarrow.parquet")
    w = dataset.ParquetWriter(str(tmp_path))
    paths = w.close()
    assert sorted(paths) == sorted(dataset.TABLES)
    for t, p in paths.items():
        tbl = pq.read_table(p)
        assert tbl.num_rows == 0 and tbl.column_names == [c for c, _ in dataset.TABLES[t]]
    j = dataset.JsonlWriter(str(tmp_path))
    assert all(os.path.exists(p) for p in j.close().values())


def test_a_failed_export_leaves_no_files(tmp_path):
    for writer in (dataset.JsonlWriter(str(tmp_path)),):
        writer.write("truth", [{"x": 1}])
        writer.abort()
    assert not [f for f in os.listdir(tmp_path) if f.endswith((".jsonl", ".parquet"))]


def test_parquet_round_trip(tmp_path):
    pq = pytest.importorskip("pyarrow.parquet")
    writer = dataset.ParquetWriter(str(tmp_path))
    manifest = dataset.export(iter([record_world(ref, s, "treat_high") for s in range(2)]), ref, writer, "exp",
                              dataset.assign_splits(range(2), None))
    for table, path in writer.close().items():
        t = pq.read_table(path)
        assert t.num_rows == manifest["tables"][table]["rows"] and t.column_names == manifest["tables"][table]["columns"]


# ---------------------------------------------------------------- splits

def test_related_worlds_share_a_partition():
    worlds = [record_world(ref, s, a, world_id=f"s{s}-{a}") for s in range(12) for a in ("treat_none", "treat_all")]
    worlds += [record_world(ref, s, "treat_none>treat_all@3", world_id=f"s{s}-branch", branch_of=f"s{s}-treat_none")
               for s in range(12)]
    writer, manifest = run_export(ref, worlds, {"train": 0.5, "validation": 0.25, "test": 0.25})
    by_seed = {}
    for r in writer.rows["outcomes"]:
        by_seed.setdefault(r["seed"], set()).add(r["split"])
    assert all(len(v) == 1 for v in by_seed.values())


def test_stable_splits_keep_a_seed_where_it_was_when_seeds_are_added():
    f = {"train": 0.7, "validation": 0.15, "test": 0.15}
    small, large = dataset.assign_splits(range(40), f), dataset.assign_splits(range(400), f)
    assert all(large[s] == small[s] for s in small)
    assert dataset.assign_splits(range(40), f, salt="other") != small
    exact = dataset.assign_splits(range(40), f, mode="exact")
    assert sum(1 for v in exact.values() if v == "train") == 28
    for bad in ({"train": float("nan")}, {"train": -1, "test": 1}, {"train": 0}):
        with pytest.raises(ValueError):
            dataset.assign_splits(range(4), bad)
    assert dataset.parse_split("0.7,0.15,0.15") == f
    for bad in ("0.5,0.2,0.2,0.1", "0.5,nan", "0,1"):
        with pytest.raises(ValueError):
            dataset.parse_split(bad)


# ---------------------------------------------------------------- the 0.2.1 release review

def _vanishing():
    """causal_reference whose truth drops 'flag' (and keeps 'u') once a patient's outcome is known."""
    import types
    m = types.ModuleType("vanishing")
    m.__dict__.update({k: v for k, v in vars(ref).items() if not k.startswith("__")})
    m.truth = lambda s: {pid: ({"u": p["hidden"].get("u")} if p["adverse"] is not None else {"u": None, "flag": True})
                         for pid, p in sorted(s["patients"].items())}
    return m


def _rebuild(rows):
    """Replay change rows into the state after every event index; 'deleted' removes."""
    current, by_index, out = {}, {}, {}
    for r in rows:
        by_index.setdefault(r["event_index"], []).append(r)
    for idx in sorted(by_index):
        for r in by_index[idx]:
            if r["value_type"] == "deleted":
                current.pop((r["subject"], r["variable"]), None)
            else:
                current[(r["subject"], r["variable"])] = (r["value_type"], r["value_int"], r["value_num"], r["value_text"])
        out[idx] = dict(current)
    return out


def test_changes_mode_records_deletions_and_rebuilds_every_snapshot_exactly():
    sc = _vanishing()
    w = record_world(sc, 1, "treat_all", {"patients": 3})
    full, _ = run_export(sc, [copy.deepcopy(w)])
    changes, _ = run_export(sc, [copy.deepcopy(w)], truth_mode="changes")
    assert any(r["value_type"] == "deleted" for r in changes.rows["truth"])
    rebuilt = _rebuild(changes.rows["truth"])
    snapshots = {}
    for r in full.rows["truth"]:
        snapshots.setdefault(r["event_index"], {})[(r["subject"], r["variable"])] = \
            (r["value_type"], r["value_int"], r["value_num"], r["value_text"])
    last = None
    for idx in sorted(snapshots):
        state = rebuilt.get(idx, last)
        assert state == snapshots[idx], idx                        # the same keys and values - nothing kept that vanished
        last = state


def test_source_histories_must_verify(monkeypatch):
    from planspiel import branch
    w = record_world(ref, 2, "treat_all", runs=("ra",))
    results = {"admit": {"state": w["start"]}, **{f"advance#{i + 1}": {"record": r} for i, (_, r) in enumerate(w["steps"])}}

    async def fake_results(rid):
        return results
    monkeypatch.setattr(branch, "task_results", fake_results)
    monkeypatch.setattr(dataset, "SOURCE_EVIDENCE_TIMEOUT_S", 0)
    good_evidence = {"verified": True, "version": 1, "state": "verified", "chain_verified": True, "anchored": True,
                     "deep": False}
    cases = [  # graph, evidence -> export, the reason it fails
        ({"verified": True, "evidence": good_evidence}, None),
        ({"verified": True, "evidence": {"verified": False, "changed": ["b"], "problems": []}}, "does not match its seal"),
        ({"verified": False, "problems": ["commit 3: hash"], "evidence": good_evidence}, "history \\(graph\\) not verified"),
        ({"verified": True, "evidence": {"verified": None, "reason": "not sealed yet"}}, "pending"),
        ({"verified": True}, "unavailable"),                                      # no evidence at all (legacy)
    ]
    meta = {k: w[k] for k in ("world_id", "seed", "runs", "final_hash", "config", "spec", "agent")}
    for response, failure in cases:
        async def fake_history(rid, deep=False, r=response):
            return branch.classify(r, deep)
        monkeypatch.setattr(branch, "history", fake_history)
        if failure is None:
            got = next(dataset.load_worlds([meta]))
            assert got["source_histories"] == {"ra": {"verified": True, "graph": True, "evidence": "verified",
                                                      "depth": "shallow"}} and got["steps"] == w["steps"]
        else:
            with pytest.raises(dataset.ExportError, match=failure):
                next(dataset.load_worlds([meta]))
    _, m = run_export(ref, [{**w, "source_histories": {"ra": {"verified": True, "depth": "shallow"}}}])
    assert m["verification"]["source_histories"]["status"].startswith("every source run")
    _, m = run_export(ref, [{**w, "source_histories": {"ra": True}}])                # a record of before 0.4.1
    assert m["verification"]["source_histories"]["verified"] == 1


def _export_to(tmp_path, monkeypatch, worlds, split=None, fail_at=None):
    def fake_load(ws, verify_sources=True, deep=False):
        for w in worlds:
            yield {**w, "source_histories": {r: True for r in w["runs"]}}
    monkeypatch.setattr(dataset, "load_worlds", fake_load)
    if fail_at:
        monkeypatch.setattr(dataset, fail_at, lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disk full")))
    return dataset.export_to(str(tmp_path), worlds, "causal_reference", "exp", split, fmt="jsonl")


def test_the_export_is_published_atomically(tmp_path, monkeypatch):
    worlds = [record_world(ref, s, "treat_all") for s in range(2)]
    with pytest.raises(RuntimeError, match="disk full"):
        _export_to(tmp_path, monkeypatch, worlds, fail_at="file_digest")     # after the tables, before the manifest
    assert os.listdir(tmp_path) == []                                        # nothing published, no staging left
    monkeypatch.undo()
    m = _export_to(tmp_path, monkeypatch, worlds)
    assert sorted(os.listdir(tmp_path)) == sorted([f"{t}.jsonl" for t in dataset.TABLES] + ["manifest.json"])
    assert m["files"].keys() == {f"{t}.jsonl" for t in dataset.TABLES}


def test_an_empty_requested_partition_is_reported(tmp_path, monkeypatch):
    worlds = [record_world(ref, s, "treat_all") for s in range(2)]
    m = _export_to(tmp_path, monkeypatch, worlds, split={"train": 0.7, "validation": 0.15, "test": 0.15})
    empty = [n for n in ("train", "validation", "test") if n not in m["splits"]]
    assert empty and all(any(f"'{n}'" in w for w in m["warnings"]) for n in empty)


def test_declared_scenario_dependencies_are_identified(tmp_path, monkeypatch):
    import importlib
    import sys
    from planspiel.identity import scenario_identity
    (tmp_path / "labhelpers.py").write_text("FACTOR = 1\n")
    (tmp_path / "labdep.py").write_text("from planspiel.scenarios.causal_reference import *\n"
                                        "SOURCE_MODULES = ['labhelpers']\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    first = scenario_identity(importlib.import_module("labdep"))
    assert "labhelpers" in first["modules"]
    (tmp_path / "labhelpers.py").write_text("FACTOR = 2\n")
    for name in ("labhelpers", "labdep"):
        sys.modules.pop(name)
    assert scenario_identity(importlib.import_module("labdep"))["source_digest"] != first["source_digest"]
