"""Corrections within the first S5 producer checkpoint (after 2016d05).

1. One intake rule for the analysis and the export: a recorded start producer, when present, is always compared
   with the steps; a world with steps whose start records no producer (a release, or a graph from a pre-field
   client) is read by its steps; a world without steps needs its recorded start; summaries and mixed producers
   are refused, with or without the engine override. The export is exercised through dataset.load_worlds.
2. The compatibility core is validated on its own: an identity with the field carries its simulation digest,
   source digest and horizon contract; a missing digest never makes two producers equal.
3. Exact types at the compatibility boundaries: the worker check, verify_producer and the reader take no
   True, 1.0, "2" or 2.99 for an integer, and no non-string digest.
4. A continuation's lineage agrees with its source before anything is planned: the parent run, the cut and the
   checkpoint hash; a source names its run and how it was taken, and whether it was read back from the producer
   (checkpoint_source and the managed clients) or declared (source_from on supplied results)."""
import asyncio
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))

from planspiel import branch, capacity, core, dataset, identity, workflow  # noqa: E402
from planspiel.analysis import producer_intake  # noqa: E402
from planspiel.scenarios import load  # noqa: E402
from test_producer_protocol import V054, here  # noqa: E402

SC = "roles_world_bare"
Refused = identity.ProducerRefused


def started():
    return workflow.admit.fn(1, SC, {"subjects": 2}, expected=identity.compatibility())


def stepped(start, engine=None):
    state, _, record = core.step(start["state"], {"s1": {"choice": "a"}}, load(SC))
    if engine is not None:
        record["engine"] = engine
    return state, record


# ---------------------------------------------------------------- 1. one intake rule, both paths


def worlds_via_loader(monkeypatch, start_result, records):
    """The export's own world iterator (dataset.load_worlds), with the run's results and its verification stood in
    offline."""
    results = {"admit": start_result}
    state = start_result["state"]
    for i, (s, r) in enumerate(records, 1):
        results[f"advance#{i}"] = {"state": s, "record": r}
        state = s

    async def verify(runs, deep=False, timeout_s=0):
        return {rid: {"verified": True, "graph": {"verified": True}, "evidence": {"status": "verified"}}
                for rid in runs}

    async def task_results(rid, with_ids=False):
        return results
    monkeypatch.setattr(branch, "verify_runs", verify)
    monkeypatch.setattr(branch, "task_results", task_results)
    world = {"world_id": "w", "seed": 1, "runs": ["r"], "final_hash": core.digest(state)}
    return list(dataset.load_worlds([world]))


def analysis_row(start_result, records):
    return ({"id": "w", "ok": True, "start": start_result["state"],
             "steps": [{"record": r, "state": s} for s, r in records]},
            {"w": start_result.get("engine")})


def both(monkeypatch, start_result, records):
    """(analysis outcome, export outcome): the protocol, or 'refused: <message>'."""
    def run(fn):
        try:
            return fn()
        except Refused as e:
            return f"refused: {e}"
    row, starts = analysis_row(start_result, records)
    worlds = worlds_via_loader(monkeypatch, start_result, records)
    return run(lambda: producer_intake([row], starts)), run(lambda: dataset.export_protocol(worlds))


def test_a_consistent_current_world_is_taken_by_both(monkeypatch):
    start = started()
    assert both(monkeypatch, start, [stepped(start)]) == (2, 2)


def test_a_release_world_with_steps_is_read_by_its_steps_on_both_paths(monkeypatch):
    start = started()
    release_start = {k: v for k, v in start.items() if k != "engine"}           # the release wrote no start producer
    assert both(monkeypatch, release_start, [stepped(start, dict(V054))]) == (1, 1)


def test_a_pre_field_client_start_with_current_steps_is_read_by_its_steps(monkeypatch):
    start = started()
    old_start = {k: v for k, v in start.items() if k != "engine"}
    assert both(monkeypatch, old_start, [stepped(start)]) == (2, 2)


@pytest.mark.parametrize("field, value", [("sampling_protocol", 3), ("simulation_digest", "sha256:" + "6" * 64),
                                          ("horizon_contract", 7)])
def test_an_incompatible_recorded_start_is_refused_by_both(monkeypatch, field, value):
    start = started()
    steps = [stepped(start)]
    bad = {**start, "engine": {**start["engine"], field: value}}
    a, e = both(monkeypatch, bad, steps)
    assert str(a).startswith("refused") and str(e).startswith("refused"), (a, e)


def test_a_world_without_steps_needs_its_start_on_both_paths(monkeypatch):
    start = started()
    assert both(monkeypatch, start, []) == (2, 2)
    old = {k: v for k, v in start.items() if k != "engine"}
    a, e = both(monkeypatch, old, [])
    assert "recorded start producer" in a and "recorded start producer" in e
    with pytest.raises(Refused, match="without steps or a start"):
        producer_intake([{"id": "s", "ok": True, "steps": []}], {"s": start["engine"]})


def test_mixed_producers_are_refused_even_with_the_override(monkeypatch):
    start = started()
    worlds = worlds_via_loader(monkeypatch, start, [stepped(start)])
    other = copy.deepcopy(worlds[0])
    other["world_id"] = "x"
    other["steps"] = [(rid, {**r, "engine": dict(V054)}) for rid, r in other["steps"]]
    other["start_producer"] = None
    writer = dataset.MemoryWriter()
    with pytest.raises(dataset.ExportError, match="mixed"):
        dataset.export(iter(worlds + [other]), load(SC), writer, "e", dataset.assign_splits([1], None),
                       allow_other_engine=True, allow_partial=True)      # one step: a partial world


# ---------------------------------------------------------------- 2. the compatibility core on its own


@pytest.mark.parametrize("drop", ["simulation_digest", "source_digest", "horizon_contract"])
def test_an_identity_with_the_field_needs_its_core(drop):
    e = here()
    del e[drop]
    with pytest.raises(Refused, match=drop):
        identity.protocol_of(e)


def test_the_field_alone_is_not_a_producer():
    with pytest.raises(Refused):
        identity.protocol_of({"sampling_protocol": 1})
    with pytest.raises(Refused):
        producer_intake([{"id": "a", "ok": True, "steps": [{"record": {"decision": 1,
                                                                        "engine": {"sampling_protocol": 1}}}]}])
    with pytest.raises(Refused):
        dataset.export_protocol([{"world_id": "a", "steps": [("r", {"decision": 1, "engine": {"sampling_protocol": 1}})]}])


# ---------------------------------------------------------------- 3. exact types at the boundaries


@pytest.mark.parametrize("field, value", [("sampling_protocol", True), ("sampling_protocol", 1.0),
                                          ("sampling_protocol", "1"), ("horizon_contract", True),
                                          ("horizon_contract", 2.0), ("horizon_contract", "2"),
                                          ("simulation_digest", None), ("simulation_digest", 7)], ids=repr)
def test_the_worker_check_takes_exact_types(field, value):
    bad = {**identity.compatibility(), field: value}
    with pytest.raises(Refused, match="Planspiel compatibility refusal"):
        identity.check_worker(bad)
    with pytest.raises(Refused, match="Planspiel compatibility refusal"):
        workflow.admit.fn(1, SC, {"subjects": 1}, expected=bad)


@pytest.mark.parametrize("value", [True, 2.0, 2.99, "2"], ids=repr)
def test_a_producer_horizon_takes_an_exact_integer(value):
    with pytest.raises(Refused, match="horizon_contract"):
        identity.verify_producer({**here(), "horizon_contract": value}, "x")
    with pytest.raises(Refused, match="horizon_contract"):
        identity.protocol_of({**here(), "horizon_contract": value})


def test_a_release_without_a_horizon_field_keeps_its_default():
    release = {k: v for k, v in V054.items() if k != "horizon_contract"}
    assert identity.protocol_of(release) == 1
    assert identity.compatibility(release)["horizon_contract"] == 1


# ---------------------------------------------------------------- 4. the lineage agrees with its source


def checkpoint():
    start = started()
    state, record = stepped(start)
    return state, branch.source_from({"admit": start, "advance#1": {"record": record}}, state, "run-1")


def spy_declarations(monkeypatch):
    engine, calls = load(SC), []
    real = engine.MAX_PENDING
    monkeypatch.setattr(engine, "MAX_PENDING", lambda s: (calls.append(1), real(s))[1])
    return calls


@pytest.mark.parametrize("branch_of, after, hash_", [("run-2", 1, None), ("run-1", 0, None), ("run-1", 1, "bad")],
                         ids=["other-parent", "other-cut", "other-hash"])
def test_lineage_statements_must_agree_with_the_source(monkeypatch, branch_of, after, hash_):
    state, source = checkpoint()
    calls = spy_declarations(monkeypatch)
    h = "sha256:" + "7" * 64 if hash_ else core.digest(state)
    with pytest.raises(Refused):
        branch.encounter_from.to_dict(state, "first", branch_of, after, h, scenario=SC, source=source)
    assert calls == []                                             # nothing planned with the checkpoint


@pytest.mark.parametrize("drop", ["run", "via", "read_back", "decision", "state_hash"])
def test_a_source_names_its_run_and_how_it_was_taken(monkeypatch, drop):
    state, source = checkpoint()
    bad = {k: v for k, v in source.items() if k != drop}
    with pytest.raises(Refused):
        branch.encounter_from.to_dict(state, "first", "run-1", 1, core.digest(state), scenario=SC, source=bad)


@pytest.mark.parametrize("field, value", [("decision", True), ("decision", 1.0), ("read_back", 1), ("via", "made up"),
                                          ("run", 7)], ids=repr)
def test_a_source_has_exact_types(field, value):
    state, source = checkpoint()
    with pytest.raises(Refused):
        branch.encounter_from.to_dict(state, "first", source["run"] if field != "run" else 7, 1, core.digest(state),
                                      scenario=SC, source={**source, field: value})


def test_declared_and_read_back_sources_are_told_apart(monkeypatch):
    state, declared = checkpoint()
    assert declared["read_back"] is False
    start = started()
    st, record = stepped(start)

    async def task_results(rid, with_ids=False):
        return {"admit": start, "advance#1": {"record": record}}
    monkeypatch.setattr(branch, "task_results", task_results)
    read = asyncio.run(branch.checkpoint_source("run-1", st))
    assert read["read_back"] is True
    d = branch.encounter_from.to_dict(st, "first", "run-1", 1, core.digest(st), scenario=SC, source=read)
    from test_producer_protocol import graph_tasks
    (lineage,) = [t for n, t in graph_tasks(d).items() if n == "lineage"]
    assert lineage["params"]["inputs"]["__args__"]["source"]["read_back"] is True


def test_the_planner_derives_its_parent_from_the_source():
    state, source = checkpoint()
    r = capacity.plan("restored", "first", SC, state=state, source=source)
    assert r["K"] >= 1
