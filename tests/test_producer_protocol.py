"""Producer identity and compatibility (0.5.5).

The engine identity writes `sampling_protocol: 2` (the kernel of 0.5.5; 1 up to the sampling switch). In these tests
3 stands for a protocol no producer writes. A record's protocol is read by one rule: a field present is
its value - an exact integer, a known protocol, not on a verified release; a field absent is 1 only for a
verified release fingerprint (version, simulation digest and source digest together); anything else - a version
alone, a development producer calling itself 0.5.4, a Studio fixture, a wrong type - is refused with its reason.
`same_engine` and the frozen comparison take the protocol into account.

Every Planspiel task of a graph carries the client's compatibility triple (horizon contract, simulation digest,
sampling protocol) and checks the worker's own identity before it draws or does any work - a task that is reused
is not new work. A continuation needs the verified source of its checkpoint (a step record, or the recorded
start for zero steps) before anything is planned with it; a replay needs a verified original. The analysis and
the export take only homogeneous, readable producers."""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))

from planspiel import branch, core, identity, workflow  # noqa: E402
from planspiel.scenarios import load  # noqa: E402

V054 = {"version": "0.5.4", "fingerprint_schema": 2, "horizon_contract": 2,
        "simulation_digest": "sha256:04d645e63940d74899bbf421c5dd276f2c81842b1a8626e9c66edc8eb278a280",
        "source_digest": "sha256:67b84e56aee8cfffd88703d5d7e76312bf28224c4f540db56b53ab12b54151e7"}
V053 = {"version": "0.5.3", "fingerprint_schema": 2,
        "simulation_digest": "sha256:86ab613384d71c7c7aec8ff24db1c314fa50d18c6351c1c5295d310b4abb8183",
        "source_digest": "sha256:5ac2c4dde377a24d386a793dd1b32192a5cc974c7a4469cfc9e3f7385cc63ae8"}
# development producers that call themselves 0.5.4 (pre-field) and the Studio fixtures' identities
DEV = {"a99bd74": ("0.5.4", "sha256:3a94e24079f0d470339571afd8fa67b5c10f55fee103d34c280f959e80efd8e6",
                   "sha256:fb8e6374dae56c66728e8ea451c4d8752ba2d8cc1b928e67948514ae81fdfa03"),
       "ci-dataset-054": ("0.5.4", "sha256:0d31d11fb6acfe31b8d8b12d82a1909b2adf305f22bb5271ce1786618e58eb1a",
                          "sha256:79aac3f959197a7d6655caea8153836b1e90817ff97fc6f1ef5ebfee2f7d2eef"),
       "ci-dataset-052": ("0.5.2", None, "sha256:e2d899f3f93336b41efbf99fbfd0fb803c6fb83ed79a75bfeaabf67043716ef5"),
       "ci-dataset": (None, None, "sha256:1cff0b5e0fd324f80feb9762840cbe36d90482850d0a35bc921b6fb63d596998")}


def Refused():
    """identity.ProducerRefused - looked up when a test runs (absent before the change: that test fails)."""
    return identity.ProducerRefused


def here():
    return identity.engine_identity()


def other(**change):
    return {**here(), **change}


# ---------------------------------------------------------------- the field and its reading


def test_the_engine_writes_protocol_two():
    e = here()
    assert e["sampling_protocol"] == 2 and type(e["sampling_protocol"]) is int
    assert identity.protocol_of(e) == 2


@pytest.mark.parametrize("release", [V054, V053], ids=["0.5.4", "0.5.3"])
def test_a_verified_release_without_the_field_is_protocol_one(release):
    assert identity.protocol_of(release) == 1
    assert identity.protocol_of({**release, "commit": None, "dirty": False}) == 1   # an installed wheel, no git


def test_the_releases_are_listed_with_all_three_fields():
    got = {(r["version"], r["simulation_digest"], r["source_digest"]) for r in identity.RELEASES}
    assert (V054["version"], V054["simulation_digest"], V054["source_digest"]) in got
    assert (V053["version"], V053["simulation_digest"], V053["source_digest"]) in got


@pytest.mark.parametrize("name", DEV)
def test_development_producers_and_fixtures_are_refused(name):
    version, sim, src = DEV[name]
    record = {k: v for k, v in {"version": version, "simulation_digest": sim, "source_digest": src}.items()
              if v is not None}
    with pytest.raises(Refused(), match="sampling protocol"):
        identity.protocol_of(record)


@pytest.mark.parametrize("change, reason", [
    ({"simulation_digest": "sha256:" + "0" * 64}, "0.5.4"),          # the version contradicts its digests
    ({"source_digest": "sha256:" + "0" * 64}, "0.5.4"),
    ({"version": "0.5.3"}, "contradict"),                            # 0.5.4's digests under another version
])
def test_a_release_tuple_that_contradicts_itself_is_refused(change, reason):
    with pytest.raises(Refused(), match=reason):
        identity.protocol_of({**V054, **change})


def test_a_version_alone_is_not_a_producer():
    for record in ({"version": "0.5.4"}, {"version": "0.5.4", "commit": "6157168891f143cf650b823b14f0969eeacca4a0"}):
        with pytest.raises(Refused(), match="not a verified release"):
            identity.protocol_of(record)


def test_a_field_on_a_release_producer_is_a_contradiction():
    with pytest.raises(Refused(), match="contradict"):
        identity.protocol_of({**V054, "sampling_protocol": 1})


@pytest.mark.parametrize("value", [True, "1", 1.0, 0, -1, None, [1]], ids=repr)
def test_invalid_types_and_values_are_refused(value):
    with pytest.raises(Refused(), match="sampling_protocol"):
        identity.protocol_of(other(sampling_protocol=value))


def test_an_unknown_protocol_is_refused():
    with pytest.raises(Refused(), match="protocol 3"):
        identity.protocol_of(other(sampling_protocol=3))


def test_a_current_producer_without_the_field_is_refused():
    e = here()
    del e["sampling_protocol"]
    with pytest.raises(Refused(), match="no sampling protocol"):
        identity.protocol_of(e)


@pytest.mark.parametrize("record", [None, {}, "0.5.4", []], ids=repr)
def test_no_identity_is_refused(record):
    with pytest.raises(Refused()):
        identity.protocol_of(record)


def test_invalid_field_types_in_the_tuple_are_refused():
    with pytest.raises(Refused()):
        identity.protocol_of({**V054, "version": 0.54})
    with pytest.raises(Refused()):
        identity.protocol_of({**V054, "simulation_digest": ["sha256:x"]})


# ---------------------------------------------------------------- same_engine and the frozen comparison


def test_only_the_protocol_differs_and_the_engine_differs():
    a, b = here(), here()
    b["sampling_protocol"] = 3
    assert identity.same_engine(a, a) is True
    assert identity.same_engine(a, b) is False and identity.same_engine(b, a) is False


def test_a_missing_identity_never_stands_for_this_process():
    for missing in (None, {}):
        with pytest.raises(Refused()):
            identity.compatibility(missing)
        with pytest.raises(Refused()):
            identity.verify_producer(missing, "x")
    with pytest.raises(Refused(), match="no producer identity"):
        identity.homogeneous([("a", here()), ("b", None)], "intake")


def test_an_unreadable_producer_is_never_the_same_engine():
    e = here()
    del e["sampling_protocol"]
    assert identity.same_engine(e, here()) is False


def test_the_frozen_identity_names_the_protocol():
    frozen = identity.frozen_identity()
    assert frozen["sampling_protocol"] == 2
    changed = {**frozen, "sampling_protocol": 3}
    (difference,) = identity.frozen_differences(changed)
    assert difference.startswith("sampling_protocol") and "sampling protocol" in difference
    old = {k: v for k, v in frozen.items() if k != "sampling_protocol"}       # a snapshot from before the field
    assert [d.split(":")[0] for d in identity.frozen_differences(old)] == ["sampling_protocol"]


# ---------------------------------------------------------------- the carried triple and the worker check


def test_the_compatibility_triple():
    c = identity.compatibility()
    assert c == {"horizon_contract": 2, "simulation_digest": here()["simulation_digest"], "sampling_protocol": 2}


@pytest.mark.parametrize("field, value", [("horizon_contract", 1), ("simulation_digest", "sha256:" + "1" * 64),
                                          ("sampling_protocol", 3)])
def test_the_worker_check_names_the_difference(field, value):
    identity.check_worker(identity.compatibility())                       # the worker's own: passes
    with pytest.raises(Refused(), match=f"Planspiel compatibility refusal: {field}"):
        identity.check_worker({**identity.compatibility(), field: value})
    with pytest.raises(Refused(), match="Planspiel compatibility refusal"):
        identity.check_worker({k: v for k, v in identity.compatibility().items() if k != field})


def graph_tasks(definition):
    from test_decision_body import flat
    return {n: t for n, _m, t, _p in flat(definition["tasks"]) if t.get("type") == "python" or "code" in
            (t.get("params") or {})}


PLANSPIEL_TASKS = ("admit", "resume", "lineage", "advance", "due", "decide", "prompt", "form", "bind")


def carried(definition):
    out = {}
    for name, t in graph_tasks(definition).items():
        args = ((t.get("params") or {}).get("inputs") or {}).get("__args__") or {}
        out[name] = args.get("expected")
    return out


def test_every_planspiel_task_of_a_graph_carries_the_triple():
    expected = identity.compatibility()
    start = workflow.admit.fn(1, "roles_world_together", {"subjects": 1}, expected=expected)
    st = start["state"]
    source = branch.source_from({"admit": start}, st, "p")                    # a zero-step start, verified
    graphs = [workflow.encounter.to_dict(1, {"triage": "first", "doctor": "ollama:m"}, scenario="roles_world_together",
                                         world={"subjects": 1}),
              branch.encounter_from.to_dict(st, {"triage": "first", "doctor": "ollama:m"}, "p", 0, core.digest(st),
                                            scenario="roles_world_together", source=source)]
    for d in graphs:
        got = carried(d)
        names = {n.split("#")[0].split("[")[0] for n in got}
        assert any(n.endswith("advance") or n == "advance" for n in names)
        for name, value in got.items():
            if name.split("#")[0].rsplit("_", 1)[-1] in PLANSPIEL_TASKS or name.split("#")[0] in PLANSPIEL_TASKS:
                assert value == expected, name


class Spy:
    def __init__(self):
        self.calls = 0


def test_admit_refuses_before_its_draw(monkeypatch):
    engine = load("roles_world_bare")
    spy = Spy()
    real = engine.initial_state

    def counted(*a, **k):
        spy.calls += 1
        return real(*a, **k)
    monkeypatch.setattr(engine, "initial_state", counted)
    bad = {**identity.compatibility(), "sampling_protocol": 3}
    with pytest.raises(Refused(), match="sampling_protocol"):
        workflow.admit.fn(1, "roles_world_bare", {"subjects": 1}, expected=bad)
    assert spy.calls == 0
    start = workflow.admit.fn(1, "roles_world_bare", {"subjects": 1}, expected=identity.compatibility())
    assert spy.calls == 1


def test_the_start_records_its_producer_beside_the_state():
    start = workflow.admit.fn(1, "roles_world_bare", {"subjects": 1}, expected=identity.compatibility())
    assert start["engine"] == here() and "engine" not in start["state"]
    assert core.digest(start["state"]) == core.digest(load("roles_world_bare").initial_state(1, subjects=1))
    st = start["state"]
    origin = branch.lineage.fn("p", 0, core.digest(st), "first", expected=identity.compatibility())
    resumed = branch.resume.fn(st, origin, "roles_world_bare", expected=identity.compatibility())
    assert resumed["engine"] == here()


def test_advance_refuses_before_the_step(monkeypatch):
    start = workflow.admit.fn(1, "roles_world_bare", {"subjects": 1}, expected=identity.compatibility())
    spy = Spy()
    real = core.step

    def counted(*a, **k):
        spy.calls += 1
        return real(*a, **k)
    monkeypatch.setattr(core, "step", counted)
    bad = {**identity.compatibility(), "simulation_digest": "sha256:" + "2" * 64}
    with pytest.raises(Refused(), match="simulation_digest"):
        workflow.advance.fn(start, [], expected=bad)
    assert spy.calls == 0


@pytest.mark.parametrize("task", ["decide", "prompt", "form", "due"])
def test_the_other_operations_refuse_first(task):
    bad = {**identity.compatibility(), "sampling_protocol": 3}
    start = workflow.admit.fn(1, "roles_world_bare", {"subjects": 1}, expected=identity.compatibility())
    item = start["pending"][0]
    call = {"decide": lambda: workflow.decide.fn({**item, "agent": "first"}, "roles_world_bare", expected=bad),
            "prompt": lambda: workflow.prompt.fn(item, "roles_world_bare", expected=bad),
            "form": lambda: workflow.form.fn(item, "roles_world_bare", expected=bad),
            "due": lambda: workflow.due.fn(start, None, "first", None, expected=bad)}[task]
    with pytest.raises(Refused(), match="Planspiel compatibility refusal"):
        call()


def test_bind_refuses_too():
    bad = {**identity.compatibility(), "sampling_protocol": 3}
    with pytest.raises(Refused()):
        workflow.bind.fn({"actor": "s1"}, {"status": "accepted", "proposal": {"choice": "a"}}, expected=bad)


# ---------------------------------------------------------------- continuations: the verified source first


def checkpoint():
    start = workflow.admit.fn(1, "roles_world_bare", {"subjects": 2}, expected=identity.compatibility())
    state, _, record = core.step(start["state"], {"s1": {"choice": "a"}}, load("roles_world_bare"))
    return start, state, record


def results_of(start, *records):
    out = {"admit": start}
    for i, r in enumerate(records, 1):
        out[f"advance#{i}"] = {"record": r}
    return out


def test_a_continuation_without_its_source_is_refused_before_planning(monkeypatch):
    engine = load("roles_world_bare")
    _, state, _ = checkpoint()
    spy = Spy()
    monkeypatch.setattr(engine, "MAX_PENDING", lambda s: (setattr(spy, "calls", spy.calls + 1), {"patient": 1})[1],
                        raising=False)
    with pytest.raises(Refused(), match="verified source"):
        branch.encounter_from.to_dict(state, "first", "p", 1, core.digest(state), scenario="roles_world_bare")
    assert spy.calls == 0


def test_the_source_from_a_step_record():
    start, state, record = checkpoint()
    source = branch.source_from(results_of(start, record), state, "run-1")
    assert source["via"] == "step record" and source["state_hash"] == core.digest(state)
    assert source["producer"] == record["engine"] and source["run"] == "run-1" and source["decision"] == 1
    d = branch.encounter_from.to_dict(state, "first", "run-1", 1, core.digest(state), scenario="roles_world_bare",
                                      source=source)
    assert d


def test_the_source_of_a_zero_step_start():
    start, _, _ = checkpoint()
    source = branch.source_from(results_of(start), start["state"], "run-0")
    assert source["via"] == "recorded start" and source["decision"] == 0 and source["producer"] == start["engine"]
    old = {k: v for k, v in start.items() if k != "engine"}                 # a start from before the field
    with pytest.raises(Refused(), match="recorded start"):
        branch.source_from(results_of(old), start["state"], "run-0")


@pytest.mark.parametrize("damage", ["other-state", "old-producer", "protocol-2", "other-digest"])
def test_an_unverifiable_or_incompatible_source_is_refused(damage):
    start, state, record = checkpoint()
    record = copy.deepcopy(record)
    if damage == "other-state":
        with pytest.raises(Refused(), match="no record"):
            branch.source_from(results_of(start, record), {**state, "clock": state["clock"] + 1}, "r")
        return
    if damage == "old-producer":
        record["engine"] = dict(V054)
    elif damage == "protocol-2":
        record["engine"]["sampling_protocol"] = 3
    else:
        record["engine"]["simulation_digest"] = "sha256:" + "3" * 64
    with pytest.raises(Refused()):
        branch.source_from(results_of(start, record), state, "r")


def test_a_supplied_source_must_match_its_checkpoint():
    start, state, record = checkpoint()
    source = branch.source_from(results_of(start, record), state, "run-1")
    for bad in ({**source, "state_hash": "sha256:" + "4" * 64}, {**source, "decision": 7},
                {**source, "producer": dict(V054)}, {k: v for k, v in source.items() if k != "producer"}):
        with pytest.raises(Refused()):
            branch.encounter_from.to_dict(state, "first", "run-1", 1, core.digest(state),
                                          scenario="roles_world_bare", source=bad)


def test_the_lineage_records_the_source():
    start, state, record = checkpoint()
    source = branch.source_from(results_of(start, record), state, "run-1")
    d = branch.encounter_from.to_dict(state, "first", "run-1", 1, core.digest(state), scenario="roles_world_bare",
                                      source=source)
    (lineage,) = [t for n, t in graph_tasks(d).items() if n == "lineage"]
    assert lineage["params"]["inputs"]["__args__"]["source"] == source


# ---------------------------------------------------------------- replays: a verified original first


class FakeClient:
    def __init__(self, results):
        self.results, self.replayed = results, []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get_workflow_tasks(self, run_id):
        return [{"name": n} for n in self.results]

    async def replay_workflow(self, of, workflow=None):
        self.replayed.append(of)
        raise AssertionError("submitted")


@pytest.mark.parametrize("original", ["no-start-producer", "old-record", "protocol-2"])
def test_a_replay_of_an_unverifiable_original_is_refused_before_submission(monkeypatch, original):
    import asyncio
    start, state, record = checkpoint()
    record = copy.deepcopy(record)
    if original == "no-start-producer":
        start = {k: v for k, v in start.items() if k != "engine"}
    elif original == "old-record":
        record["engine"] = dict(V054)
    else:
        record["engine"]["sampling_protocol"] = 3
    results = results_of(start, record)
    client = FakeClient(results)
    monkeypatch.setattr(branch, "GleitzeitClient", lambda api: client)

    async def task_results(wid, with_ids=False):
        return results
    monkeypatch.setattr(branch, "task_results", task_results)
    with pytest.raises(Refused()):
        asyncio.run(branch.replay("orig", {"name": "x", "tasks": []}))
    assert client.replayed == []


def test_a_verified_original_goes_on_to_its_replay(monkeypatch):
    import asyncio
    start, state, record = checkpoint()
    results = results_of(start, record)
    client = FakeClient(results)
    monkeypatch.setattr(branch, "GleitzeitClient", lambda api: client)

    async def task_results(wid, with_ids=False):
        return results
    monkeypatch.setattr(branch, "task_results", task_results)
    with pytest.raises(branch.SubmissionOutcomeUnknown, match="submitted"):     # the fake's replay request
        asyncio.run(branch.replay("orig", {"name": "x", "tasks": []}))
    assert client.replayed == ["orig"]


def test_the_experiment_checks_an_original_before_planning_its_pair():
    from planspiel.experiment import original_problem
    start, state, record = checkpoint()
    row = {"id": "w", "start": start["state"], "steps": [{"record": record, "state": state}]}
    assert original_problem(row, start["engine"]) is None
    assert "recorded start" in original_problem(row, None)
    bad = copy.deepcopy(row)
    bad["steps"][0]["record"]["engine"]["sampling_protocol"] = 3
    assert "sampling protocol" in original_problem(bad, start["engine"]) or \
        "protocol" in original_problem(bad, start["engine"])


# ---------------------------------------------------------------- intake: analysis and export


def row_with(*engines, ok=True):
    return {"id": "w", "ok": ok, "steps": [{"record": {"decision": i, "engine": e}} for i, e in enumerate(engines, 1)]}


def test_the_analysis_takes_one_homogeneous_producer():
    from planspiel.analysis import producer_intake
    assert producer_intake([row_with(here(), here()), row_with(here())]) == 2
    assert producer_intake([row_with(here()), {"id": "x", "ok": False, "steps": []}]) == 2   # incomplete: not data
    assert producer_intake([row_with(dict(V054)), row_with(dict(V054))]) == 1   # one verified release: eligible
    for rows, reason in (([row_with(here()), row_with(other(sampling_protocol=3))], "protocol"),
                         ([row_with(here(), other(simulation_digest="sha256:" + "5" * 64))], "mixed"),
                         ([row_with(here()), row_with(dict(V054))], "mixed"),
                         ([row_with({"version": "0.5.4"})], "not a verified release"),
                         ([{"id": "s", "ok": True, "steps": []}], "without steps"),
                         ([{"id": "s", "ok": True, "wall_s": 1.0}], "without steps")):
        with pytest.raises(Refused(), match=reason):
            producer_intake(rows)


def test_a_world_without_steps_needs_its_recorded_start():
    from planspiel.analysis import producer_intake
    from planspiel.dataset import export_protocol
    start = workflow.admit.fn(1, "roles_world_bare", {"subjects": 1}, expected=identity.compatibility())
    row = {"id": "a", "ok": True, "steps": [], "start": start["state"]}
    assert producer_intake([row], {"a": start["engine"]}) == 2              # an agentless world, identified
    with pytest.raises(Refused(), match="recorded start producer"):
        producer_intake([row])
    with pytest.raises(Refused(), match="without steps or a start"):
        producer_intake([{"id": "s", "ok": True, "steps": []}], {"s": start["engine"]})   # a summary: never
    assert export_protocol([{"world_id": "a", "steps": [], "start_producer": start["engine"]}]) == 2
    with pytest.raises(Refused(), match="recorded start producer"):
        export_protocol([{"world_id": "a", "steps": []}])
    with pytest.raises(Refused(), match="mixed"):
        export_protocol([{"world_id": "a", "steps": [("r", {"decision": 1, "engine": here()})],
                          "start_producer": dict(V054)}])


def test_the_export_refuses_mixed_producers_even_with_the_override():
    from planspiel.dataset import export_protocol
    worlds = [{"world_id": "a", "steps": [("r", {"decision": 1, "engine": here()})]},
              {"world_id": "b", "steps": [("r", {"decision": 1, "engine": here()})]}]
    assert export_protocol(worlds) == 2
    mixed = worlds + [{"world_id": "c", "steps": [("r", {"decision": 1, "engine": dict(V054)})]}]
    assert export_protocol([w for w in mixed if w["world_id"] == "c"]) == 1        # a release alone: protocol 1
    with pytest.raises(Refused(), match="mixed"):
        export_protocol(mixed)
    with pytest.raises(Refused(), match="not a verified release"):
        export_protocol([{"world_id": "d", "steps": [("r", {"decision": 1, "engine": {"version": "0.5.4"}})]}])
