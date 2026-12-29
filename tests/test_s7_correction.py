"""S7 correction. Each family on genuine records acquired in an isolated stack (synthetic services), a copy
changed per case, beside its clean control. No request of any kind: sockets closed."""
import copy
import json
import os
import socket
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))

from planspiel import core, verify  # noqa: E402
from planspiel.experiment import Experiment  # noqa: E402

DATA = os.path.join(os.path.dirname(__file__), "data", "s7")
CROWD = "roles_world_crowd"


sys.path.insert(0, os.path.dirname(__file__))
from s7_records import load, raw, producer  # noqa: E402


WORKER_REFUSALS = "family_worker_refusals"
DELIBERATE_PRODUCER = "sha256:" + "1" * 64      # the producer case's own change, and only there


WORKER_CASES = ("checkpoint", "cut", "given state", "producer", "protocol")


def worker_refusal_problems(d, host):
    """The S9 worker-refusal fixture, case by case: exactly its five named cases, each with its own non-empty run id;
    exactly one manifest per run id and none other; in each, exactly one lineage and one resume input, both expecting
    this code's simulation - except the producer case, which expects exactly the deliberate other digest. Its runs
    were refused before any start step, so no producer is recorded; client expectations are what they carry.
    Malformed input is a named problem, never an exception."""
    problems: list = []
    facts = d.get("facts") if isinstance(d, dict) else None
    cases = (facts or {}).get("cases") if isinstance(facts, dict) else None
    manifests = d.get("manifests") if isinstance(d, dict) else None
    if not isinstance(cases, dict) or not isinstance(manifests, list):
        return ["the fixture has no case object or no list of manifests"]
    if sorted(cases) != sorted(WORKER_CASES):
        problems.append(f"the cases are {sorted(cases)}, not {sorted(WORKER_CASES)}")
    runs = {}
    for name, c in cases.items():
        rid = c.get("run") if isinstance(c, dict) else None
        if not isinstance(rid, str) or not rid:
            problems.append(f"{name}: no run id")
        elif rid in runs:
            problems.append(f"{name}: run {rid} is also case {runs[rid]}'s")
        else:
            runs[rid] = name
    raw_ids = [m.get("workflow_id") if isinstance(m, dict) else None for m in manifests]
    for n, rid in enumerate(raw_ids):
        if not isinstance(rid, str) or not rid:
            problems.append(f"manifest {n}: its run id is {type(rid).__name__} {str(rid)[:40]}, not a run id")
    ids = [i for i in raw_ids if isinstance(i, str) and i]
    for rid in sorted({i for i in ids if ids.count(i) > 1}, key=str):
        problems.append(f"run {rid}: {ids.count(rid)} manifests")
    for rid in sorted(set(ids) - set(runs), key=str):
        problems.append(f"run {rid}: a manifest of no case")
    for rid, name in sorted(runs.items(), key=lambda kv: kv[1]):
        found = [m for m in manifests if isinstance(m, dict) and isinstance(m.get("workflow_id"), str)
                 and m.get("workflow_id") == rid]
        if len(found) != 1:
            problems.append(f"{name}: {len(found)} manifests of run {rid}")
            continue
        definition = found[0].get("definition")
        tasks = definition.get("tasks") if isinstance(definition, dict) else None
        if not isinstance(tasks, list):
            problems.append(f"{name}: no definition tasks")
            continue
        want = DELIBERATE_PRODUCER if name == "producer" else host
        for key in ("lineage", "resume"):
            inputs = [t for t in tasks if isinstance(t, dict) and t.get("key") == key]
            if len(inputs) != 1:
                problems.append(f"{name}: {len(inputs)} {key} inputs")
                continue
            params = inputs[0].get("params")
            ins = params.get("inputs") if isinstance(params, dict) else None
            args = ins.get("__args__") if isinstance(ins, dict) else None
            if not isinstance(args, dict):
                problems.append(f"{name}: its {key} has no input arguments (params, inputs, __args__ objects)")
                continue
            got = args.get("expected")
            if not isinstance(got, dict) or got.get("simulation_digest") != want:
                problems.append(f"{name}: its {key} expects {str(got)[:80]}, not simulation {str(want)[:20]}")
    return problems


def test_the_fixtures_are_the_candidates_own():
    """At a candidate the committed fixtures were acquired from its own simulation: the tests play back the genuine
    records as recorded (s7_records stamps nothing). After a later change to simulation code this fails until the
    fixtures are acquired again."""
    from planspiel.identity import engine_identity
    host = engine_identity()["simulation_digest"]

    def made_by_host(case):
        d = raw(case)
        if case == WORKER_REFUSALS:            # no producer recorded: checked run by run (worker_refusal_problems)
            return not worker_refusal_problems(d, host)
        return (producer(d) or {}).get("simulation_digest") == host
    stale = sorted(f[:-8] for f in os.listdir(DATA) if f.endswith(".json.gz") and not made_by_host(f[:-8]))
    assert not stale, f"fixtures from another simulation - acquire them again: {stale}"


def test_the_recordings_are_one_folder_of_one_producer():
    """Records of an earlier producer and original archives are not kept in this suite: they are checked apart
    from it, as recorded. So every recording lies in tests/data/s7 and is a recorded case of this suite's form (a
    mapping with its manifests, not a bare list of archives), and those that name a producer name one and the same.
    Which producer it is, is the test above's matter."""
    top = os.path.dirname(DATA)
    elsewhere = sorted(os.path.relpath(os.path.join(folder, f), top) for folder, _, files in os.walk(top)
                       for f in files if f.endswith(".json.gz") and os.path.abspath(folder) != os.path.abspath(DATA))
    assert not elsewhere, f"recordings outside tests/data/s7: {elsewhere}"
    cases = [f[:-8] for f in sorted(os.listdir(DATA)) if f.endswith(".json.gz")]
    not_cases = [c for c in cases if not (isinstance(raw(c), dict) and isinstance(raw(c).get("manifests"), list))]
    assert not not_cases, f"files that are not recorded cases of this suite: {not_cases}"
    by_producer = {}
    for c in cases:
        p = producer(raw(c))
        if p is not None:
            by_producer.setdefault(p.get("simulation_digest"), []).append(c)
    assert len(by_producer) == 1, {k: v[:3] for k, v in by_producer.items()}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refused(*a, **k):
        raise AssertionError("the verifier opened a connection")
    monkeypatch.setattr(socket.socket, "connect", refused)
    monkeypatch.setattr(socket, "create_connection", refused)


def task(m, key):
    return next(t for t in m["tasks"] if t["key"] == key)


def result(m, key):
    return task(m, key)["state"]["result"]


def experiment_case(case):
    d = load(case)
    return d, Experiment.model_validate(d["plan"]), [json.loads(x) for x in d["facts"]["ledger"]]


def engine_of(scenario):
    from planspiel.scenarios import load as load_scenario
    return load_scenario(scenario)


def failed_case(case="fail_later_replay"):
    d = load(case)
    failed = next(m for m in d["manifests"] if m["status"] == "failed")
    return d, failed


def account(m, scenario="adjudication_flat"):
    seg = verify.segment_of(m)
    return verify.failure_accounting(m, verify._check(m), seg, None, engine=engine_of(scenario), scenario=scenario)


# ---- 1 · failed prefix and recovery (F1) ----------------------------------------------------------------------------

def test_a_clean_failed_prefix_is_proved_to_its_last_step():
    d, m = failed_case()
    acc = account(m)
    assert acc["last_verified"]["kind"] == "step" and acc["last_verified"]["decision"] == 1, acc["last_verified"]
    assert acc["prefix"] == "verified" and acc["counts"]["applied"] == 2 and acc["counts"]["unapplied"] == 1


@pytest.mark.parametrize("damage", ["predecessor", "state clock", "decided"])
def test_a_damaged_committed_step_gets_no_credit(damage):
    d, m = failed_case()
    m = copy.deepcopy(m)
    step = result(m, "advance#1")
    if damage == "predecessor":
        step["record"]["previous_state_hash"] = "sha256:" + "0" * 64
    elif damage == "state clock":
        step["state"]["clock"] = step["state"]["clock"] + 1          # under its unchanged hash
    else:
        step["record"]["decided"] = []
    acc = account(m)
    assert acc["prefix"] != "verified" and acc["last_verified"]["kind"] == "initial", acc["last_verified"]
    assert acc["counts"]["applied"] == 0                              # nothing applied by an unproved step
    assert any("advance#1" in p or "decision 1" in p for p in acc["problems"]), acc["problems"]


def test_an_unproved_start_is_unavailable_not_an_initial_boundary():
    d, m = failed_case("fail_first_retry")
    m = copy.deepcopy(m)
    result(m, "admit")["state"]["seq"] = 999
    acc = account(m)
    assert acc["last_verified"]["kind"] == "unavailable" and acc["prefix"] != "verified"


def recovered_replay():
    d, failed = failed_case()
    replay = next(m for m in d["manifests"] if m["workflow_id"] == d["facts"]["replay"])
    return d, failed, replay


def recover(failed, recovered, kind, scenario="adjudication_flat"):
    acc = account(failed, scenario)
    return verify.recovery(failed, recovered, kind, boundary=acc, engine=engine_of(scenario), scenario=scenario)


def test_a_clean_replay_recovery_is_proved_from_the_boundary():
    d, failed, replay = recovered_replay()
    rec = recover(failed, replay, "replay")
    assert not rec["problems"] and rec["boundary"] == "the recovered run reaches the last verified state", rec
    assert rec["first_transition"] == "verified"


@pytest.mark.parametrize("damage", ["new predecessor", "missing transition"])
def test_the_first_recovered_transition_is_checked(damage):
    d, failed, replay = recovered_replay()
    replay = copy.deepcopy(replay)
    if damage == "new predecessor":
        result(replay, "advance#2")["record"]["previous_state_hash"] = "sha256:" + "0" * 64
    else:
        replay["tasks"] = [t for t in replay["tasks"] if t["key"] != "advance#2"]
    rec = recover(failed, replay, "replay")
    assert rec["problems"] and rec["first_transition"] != "verified", rec


def retry_case():
    d = load("fail_first_retry")
    failed = d["manifests"][0]
    return d, failed, d["recovered"][failed["workflow_id"]]


def test_a_clean_in_place_retry_is_proved_from_the_initial_boundary():
    d, failed, retried = retry_case()
    rec = recover(failed, retried, "retry")
    assert not rec["problems"], rec["problems"]
    assert rec["counts"]["retained"] == 2 and rec["counts"]["fresh"] == 1 and rec["first_transition"] == "verified"


def test_a_retrys_first_transition_from_the_initial_state_is_checked():
    d, failed, retried = retry_case()
    retried = copy.deepcopy(retried)
    result(retried, "advance#1")["record"]["previous_state_hash"] = "sha256:" + "0" * 64
    assert recover(failed, retried, "retry")["problems"]


# ---- 2 · recovery evidence (F2, M-5) ----------------------------------------------------------------------------------

def test_a_retry_whose_failed_attempts_were_replaced_is_refused():
    d, failed, retried = retry_case()
    retried = copy.deepcopy(retried)
    for t in retried["tasks"]:
        for a in t["attempts"]:
            if a.get("status") == "failed":
                a["execution_id"] = "exec_replaced" + a["execution_id"][-4:]
    assert any("failed attempt" in p for p in recover(failed, retried, "retry")["problems"])


def test_another_run_offered_as_the_retry_is_refused():
    d, failed, retried = retry_case()
    other = copy.deepcopy(retried)
    other["workflow_id"] = "workflow-another"
    assert any("not the failed run" in p for p in recover(failed, other, "retry")["problems"])
    assert any("retry" in p for p in recover(failed, retried, "replay")["problems"])   # a retry judged as a replay


def test_a_failed_run_offered_as_its_own_replay_is_refused():
    d, failed, replay = recovered_replay()
    assert any("replay of" in p for p in recover(failed, failed, "replay")["problems"])


def test_a_replay_link_to_an_absent_task_is_not_credited():
    d, failed, replay = recovered_replay()
    replay = copy.deepcopy(replay)
    t = task(replay, "agent-s5-clerk_model#1[0]")
    t["state"]["reused_from"] = failed["workflow_id"] + "/no-such-task"
    rec = recover(failed, replay, "replay")
    assert rec["problems"] and rec["counts"]["reused"] < 3


def test_a_replay_with_its_links_removed_or_forged_is_refused():
    d, failed, replay = recovered_replay()
    gone = copy.deepcopy(replay)
    for t in gone["tasks"]:
        t["state"].pop("reused_from", None)
    assert recover(failed, gone, "replay")["problems"]
    forged = copy.deepcopy(replay)
    t = task(forged, "agent-s5-clerk_model#2[1]")
    t["state"]["reused_from"] = failed["workflow_id"] + "/" + task(failed, "agent-s5-clerk_model#1[0]")["task_id"]
    assert recover(failed, forged, "replay")["problems"]


def test_an_empty_decision_inventory_earns_no_credit():
    d, failed, replay = recovered_replay()
    empty = copy.deepcopy(replay)
    empty["tasks"] = [t for t in empty["tasks"] if not t["key"].startswith(("agent-", "bind-", "prompt-", "form-"))]
    assert recover(failed, empty, "replay")["problems"]


def test_an_in_place_recovery_is_named_and_an_ordinary_transport_retry_is_not():
    d, failed, retried = retry_case()
    assert verify.recovery_evidence(retried)["kind"] == "in-place retry"
    assert verify.recovery_evidence(failed)["kind"] is None
    for case in ("http503_then_success", "delivery_uncertain"):
        m = load(case)["manifests"][0]
        assert verify.recovery_evidence(m)["kind"] is None
        assert verify.collected_status_problem("failed", m)            # no recovery to explain a failed receipt
    assert verify.collected_status_problem("failed", retried) is None


def test_recovery_without_its_seals_is_said_to_be_unestablished():
    d, failed, retried = retry_case()
    bare = copy.deepcopy(retried)
    bare["seals"] = []
    assert verify.recovery_evidence(bare)["kind"] == "not established"


# ---- 5 · status and inventory (V2) ----------------------------------------------------------------------------------

def test_an_embedded_final_status_contradiction_is_found():
    d, exp, lines = experiment_case("experiment_no_agent")
    ms = copy.deepcopy(d["manifests"])
    ms[0]["state"]["status"] = "failed"
    out = verify.verify(exp, lines, ms, collected=d["collected"])
    assert not out["verified"] and any("status" in p for p in out["problems"])


@pytest.mark.parametrize("order", ["success first", "failure first"])
def test_conflicting_receipts_are_found_in_every_order(order):
    d, exp, lines = experiment_case("experiment_no_agent")
    col = next(x for x in lines if x["event"] == "collected")
    extra = {**col, "status": "failed"}
    changed = lines + [extra] if order == "success first" else [extra] + lines
    out = verify.verify(exp, changed, d["manifests"])
    assert not out["verified"] and any("collected" in p for p in out["problems"]), out["problems"]


def test_an_exact_duplicate_receipt_does_not_mask_a_contradiction():
    d, exp, lines = experiment_case("experiment_no_agent")
    col = next(x for x in lines if x["event"] == "collected")
    out = verify.verify(exp, lines + [dict(col)], d["manifests"])
    assert out["verified"], out["problems"]
    bad = {**col, "status": "failed"}
    out = verify.verify(exp, lines + [dict(col), bad, dict(bad)], d["manifests"])
    assert not out["verified"]


def test_conflicting_copies_across_manifests_and_sources_are_found_in_every_order():
    d, exp, lines = experiment_case("experiment_no_agent")
    other = copy.deepcopy(d["manifests"][0])
    other["state"]["completed_at"] = "2000-01-01T00:00:00"
    for manifests, sources in ((d["manifests"], [other]), (d["manifests"], [other, d["manifests"][0]]),
                               (d["manifests"], [d["manifests"][0], other])):
        out = verify.verify(exp, lines, copy.deepcopy(manifests), sources=copy.deepcopy(sources))
        assert not out["verified"] and any("different content" in p for p in out["problems"]), out["problems"]


@pytest.mark.parametrize("reading", ["null", "extra", "missing"])
def test_supplied_readings_must_be_complete(reading):
    d, exp, lines = experiment_case("experiment_no_agent")
    col = copy.deepcopy(d["collected"])
    rid = next(iter(col))
    if reading == "null":
        col[rid] = None
    elif reading == "extra":
        col["workflow-not-in-the-inventory"] = col[rid]
    else:
        col.pop(rid)
    out = verify.verify(exp, lines, d["manifests"], collected=col)
    assert not out["verified"] and any("collected" in p for p in out["problems"]), out["problems"]
    assert verify.verify(exp, lines, d["manifests"])["verified"]          # readings omitted entirely: not required


def test_a_source_run_whose_records_name_another_run_is_not_a_source():
    d = load("protected_reuse")
    f = d["facts"]
    pool = {m["workflow_id"]: copy.deepcopy(m) for m in d["manifests"]}
    pool[f["original"]]["state"]["workflow_id"] = f["child"]
    got = [x["class"] for x in verify._decision_classes(f["child"], verify._check(pool[f["child"]]), pool, {})]
    assert "verified through source" not in got


# ---- 8 · legitimate reuse and reporting (M-4) -------------------------------------------------------------------------

def test_the_genuine_recovered_replay_passes_the_run_verdict():
    d, failed, replay = recovered_replay()
    pool = {failed["workflow_id"]: failed, replay["workflow_id"]: replay}
    rec, _ = verify.run_verdict(replay, {"run": replay["workflow_id"], "K": verify.recorded_k(replay),
                                         "entry": "initial"}, "ollama:qwen-synthetic:1b", "adjudication_flat",
                                pool, {})
    assert rec["class"] != "failed", rec["problems"]
    fresh = [x for x in rec["decisions"] if x["class"] == "verified directly"]
    assert len(fresh) == 1 and "request" in (fresh[0]["reason"] or ""), rec["decisions"]


def test_a_reused_request_linked_to_the_wrong_source_fails():
    d, failed, replay = recovered_replay()
    replay = copy.deepcopy(replay)
    t = task(replay, "agent-s5-clerk_request#2[1]")
    t["state"]["reused_from"] = failed["workflow_id"] + "/" + task(failed, "agent-s5-clerk_request#1[0]")["task_id"]
    pool = {failed["workflow_id"]: failed, replay["workflow_id"]: replay}
    rec, _ = verify.run_verdict(replay, {"run": replay["workflow_id"], "K": verify.recorded_k(replay),
                                         "entry": "initial"}, "ollama:qwen-synthetic:1b", "adjudication_flat",
                                pool, {})
    assert rec["class"] == "failed"


def test_a_failed_run_is_never_classed_verified_directly():
    d, failed = failed_case()
    rec, _ = verify.run_verdict(failed, {"run": failed["workflow_id"], "K": verify.recorded_k(failed),
                                         "entry": "initial"}, "ollama:qwen-synthetic:1b", "adjudication_flat", {}, {})
    assert rec["class"] == "failed run (records consistent)"


def test_observed_links_are_one_hop_to_the_original():
    d = load("protected_reuse")
    f = d["facts"]
    for rid in (f["child"], f["grandchild"], f["protected"]):
        m = next(x for x in d["manifests"] if x["workflow_id"] == rid)
        runs = {(t["state"].get("reused_from") or "/").split("/")[0] for t in m["tasks"] if "_model#" in t["key"]}
        assert runs == {f["original"]}


# ---- 9 · transition records and collectors (N-1, N-2, N-3) ------------------------------------------------------------

FIELDS = ["allocations", "clock", "resource_ops", "processed_events", "observation_hashes", "action_hash",
          "input_hash", "invalid_inputs", "scenario_version", "schema_version"]


@pytest.mark.parametrize("field", FIELDS)
def test_every_replayed_record_field_is_compared(field):
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    ms = copy.deepcopy(d["manifests"])
    m = next(x for x in ms if any(t["key"] == "advance#1" for t in x["tasks"]) and
             any(t["key"] == "advance#2" for t in x["tasks"]))
    rec = result(m, "advance#1")["record"]
    v = rec.get(field)
    rec[field] = (v + 1) if isinstance(v, int) and not isinstance(v, bool) else (
        {"changed": 1} if isinstance(v, dict) else (["changed"] if isinstance(v, list) else "changed"))
    out = verify.verify(exp, lines, ms)
    assert not out["verified"], field


def test_a_model_collector_must_hold_its_items_in_order():
    d = load("clean_split")
    m = copy.deepcopy(next(x for x in d["manifests"] if any(t["key"] == "admit" for t in x["tasks"])))
    col = result(m, "model-s5-clerk#1")
    task(m, "model-s5-clerk#1")["state"]["result"] = [col[1], col[0]]
    rec, _ = verify.run_verdict(m, {"run": m["workflow_id"], "K": verify.recorded_k(m), "entry": "initial"},
                                "ollama:qwen-synthetic:1b", "adjudication_flat", {}, {})
    assert any("collector" in p for p in rec["problems"])
    task(m, "model-s5-clerk#1")["state"]["result"] = []
    rec, _ = verify.run_verdict(m, {"run": m["workflow_id"], "K": verify.recorded_k(m), "entry": "initial"},
                                "ollama:qwen-synthetic:1b", "adjudication_flat", {}, {})
    assert any("collector" in p for p in rec["problems"])


def test_a_scripted_collector_emptied_is_found():
    d = load("scripted_split")
    m = copy.deepcopy(d["manifests"][0])
    name = next(t["key"] for t in m["tasks"] if t["key"].startswith("decide#") and "[" not in t["key"])
    task(m, name)["state"]["result"] = []
    rec, _ = verify.run_verdict(m, {"run": m["workflow_id"], "K": verify.recorded_k(m), "entry": "initial"},
                                "step", "adjudication_flat", {}, {})
    assert any("collector" in p for p in rec["problems"])


@pytest.mark.parametrize("key", ["course", "decide#1"])
def test_an_expected_completed_task_without_a_usable_state_is_found(key):
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    ms = copy.deepcopy(d["manifests"])
    m = next(x for x in ms if any(t["key"] == key for t in x["tasks"]))
    task(m, key)["state"] = {}
    out = verify.verify(exp, lines, ms)
    assert not out["verified"]


# ---- 4 · plan versus execution (V1, M-1, M-2, N-3) ---------------------------------------------------------------------

def test_a_plan_with_a_seed_the_requests_never_sent_is_found():
    d, exp, lines = experiment_case("experiment_model")
    ms = copy.deepcopy(d["manifests"])
    for m in ms:
        loop = verify._loop(m["definition"])
        for t in loop["tasks"]:
            for s in t.get("tasks") or []:
                if s.get("method") == "json/model_request":
                    s["params"]["options"] = {"seed": 333, "think": False}
    other = Experiment.model_validate({**d["plan"], "options": {"seed": 333}})
    out = verify.verify(other, lines, ms)
    assert not out["verified"] and any("sent" in p for p in out["problems"]), out["problems"]


def test_admitted_states_bound_to_the_planned_seeds():
    d, exp, lines = experiment_case("experiment_no_agent")
    plan = copy.deepcopy(d["plan"])
    plan["seeds"] = [31, 32]
    other = Experiment.model_validate(plan)
    ms, ln = copy.deepcopy(d["manifests"]), copy.deepcopy(lines)
    rename = {}
    for x in ln:
        if x.get("place"):
            w = x["place"]["world"]
            rename[w] = w.replace("s1-", "s31-", 1).replace("s2-", "s32-", 1)
            x["place"]["world"] = rename[w]
    for m in ms:
        args = verify._inputs(m, "admit")
        args["seed"] = {1: 31, 2: 32}[args["seed"]]
    out = verify.verify(other, ln, ms)
    assert not out["verified"] and any("admitted" in p for p in out["problems"]), out["problems"]


def test_a_changed_resume_checkpoint_is_found():
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    ms = copy.deepcopy(d["manifests"])
    m = next(x for x in ms if any(t["key"] == "resume" for t in x["tasks"]))
    verify._inputs(m, "resume")["checkpoint"]["clock"] += 1
    out = verify.verify(exp, lines, ms)
    assert not out["verified"] and any("resume" in p for p in out["problems"]), out["problems"]


@pytest.mark.parametrize("field, value", [("k", 99), ("checkpoint", "sha256:" + "5" * 64)])
def test_a_continuations_recorded_cut_and_checkpoint_are_checked(field, value):
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    ln = copy.deepcopy(lines)
    cont = next(x for x in ln if (x.get("place") or {}).get("entry") == "continuation")
    cont["place"][field] = value
    out = verify.verify(exp, ln, d["manifests"])
    assert not out["verified"], field


def test_a_continuation_under_a_cast_the_plan_does_not_give_is_found():
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    ln = copy.deepcopy(lines)
    cont = next(x for x in ln if (x.get("place") or {}).get("entry") == "continuation"
                and x["place"]["method"] == "original")
    cont["place"]["cast"] = "treat_all"
    out = verify.verify(exp, ln, d["manifests"])
    assert not out["verified"] and any("cast" in p for p in out["problems"]), out["problems"]


# ---- 6 · malformed records (N-4) --------------------------------------------------------------------------------------

def damage_cases():
    return {
        "tasks not a list": lambda m: m.update(tasks="x"),
        "a task not an object": lambda m: m["tasks"].append("x"),
        "a null task": lambda m: m["tasks"].append(None),
        "a task without its key": lambda m: m["tasks"][0].pop("key"),
        "a task key not text": lambda m: m["tasks"][0].update(key=["x"]),
        "a task without its state": lambda m: m["tasks"][0].pop("state"),
        "a task without its id": lambda m: m["tasks"][0].pop("task_id"),
        "definition a list": lambda m: m.update(definition=[]),
        "state a list": lambda m: m.update(state=[]),
        "run id a list": lambda m: m.update(workflow_id=["x"]),
        "a due item not an object": lambda m: next(t for t in m["tasks"] if t["key"].startswith("due#"))[
            "state"].update(result=["x"]),
        "a result not an object": lambda m: next(t for t in m["tasks"] if t["key"] == "admit")["state"].update(
            result="x"),
    }


@pytest.mark.parametrize("damage", sorted(damage_cases()))
def test_a_damaged_record_names_its_run_and_keeps_the_neighbours(damage):
    d, exp, lines = experiment_case("experiment_no_agent")
    ms = copy.deepcopy(d["manifests"])
    rid = ms[0]["workflow_id"]
    damage_cases()[damage](ms[0])
    out = verify.verify(exp, lines, ms)
    assert not out["verified"]
    others = [m["workflow_id"] for m in d["manifests"][1:]]
    assert all(out["runs"][r]["class"] == "verified directly" for r in others), damage
    assert any(rid in p or "manifest" in p for p in out["problems"])


def test_the_command_answers_a_damaged_record_with_a_result(tmp_path):
    import yaml
    d, exp, lines = experiment_case("experiment_no_agent")
    plan = tmp_path / "experiment.yaml"
    plan.write_text(yaml.safe_dump(d["plan"]))
    record = tmp_path / "submissions.jsonl"
    record.write_text("\n".join(d["facts"]["ledger"]) + "\n")
    ms = tmp_path / "manifests"
    ms.mkdir()
    for i, m in enumerate(d["manifests"]):
        m = copy.deepcopy(m)
        if i == 0:
            m["tasks"][0].pop("key")
        (ms / f"{m['workflow_id']}.json").write_text(json.dumps(m))
    out = tmp_path / "out.json"
    assert verify.main([str(plan), "--submissions", str(record), "--manifests", str(ms), "--out", str(out)]) == 1
    assert json.loads(out.read_text())["verified"] is False


# ---- 6 · task records and the remaining malformed inputs (a systematic sweep of malformed inputs) -----------------------------

def task_damage():
    return {
        "a reuse marker in a run that is no replay": lambda t: t["state"].update(reused_from="workflow-x/task-y"),
        "an execution id not its last attempt's": lambda t: t["state"].update(execution_id="exec_other"),
        "a completed task without attempts": lambda t: t.update(attempts=[]),
    }


@pytest.mark.parametrize("damage", sorted(task_damage()))
@pytest.mark.parametrize("key", ["advance#1", "due#1", "decide#1[0]"])
def test_a_task_record_contradicting_its_run_is_found(damage, key):
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    ms = copy.deepcopy(d["manifests"])
    m = next(x for x in ms if any(t["key"] == key for t in x["tasks"]))
    task_damage()[damage](task(m, key))
    out = verify.verify(exp, lines, ms)
    assert not out["verified"], (damage, key)


@pytest.mark.parametrize("field, value", [("lineage", "x"), ("lineage", {"replay_of": "workflow-x"}), ("seals", "x"),
                                          ("seals", ["x"])])
def test_a_runs_lineage_and_seals_are_read_as_what_they_are(field, value):
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    ms = copy.deepcopy(d["manifests"])
    ms[0][field] = value
    assert not verify.verify(exp, lines, ms)["verified"]


@pytest.mark.parametrize("value", [True, 0, "x", {"a": 1}])
def test_sources_that_are_not_a_list_are_named(value):
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    out = verify.verify(exp, lines, d["manifests"], sources=value)
    assert not out["verified"] and any("sources" in p for p in out["problems"])


@pytest.mark.parametrize("field, value", [("workflow_id", []), ("workflow_id", {})])
def test_a_receipt_with_a_run_id_that_is_not_text_is_named(field, value):
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    ln = copy.deepcopy(lines)
    next(x for x in ln if x["event"] == "submitted")[field] = value
    out = verify.verify(exp, ln, d["manifests"])
    assert not out["verified"]


@pytest.mark.parametrize("value", [True, -1, 1.5, "x", ["x"]])
def test_a_job_that_is_not_an_object_is_named(value):
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    ln = copy.deepcopy(lines)
    next(x for x in ln if (x.get("place") or {}).get("method") == "full_rerun")["place"]["job"] = value
    out = verify.verify(exp, ln, d["manifests"])
    assert not out["verified"]


def test_an_empty_bind_result_fails_its_world_and_keeps_the_others():
    d, exp, lines = experiment_case("experiment_model")
    ms = copy.deepcopy(d["manifests"])
    task(ms[0], "bind-s5-clerk#1[0]")["state"]["result"] = {}
    out = verify.verify(exp, lines, ms)
    assert not out["verified"]
    rid = ms[0]["workflow_id"]
    other = [w for w, x in out["worlds"].items() if rid not in x["runs"]]
    assert other and all(not out["worlds"][w]["problems"] for w in other), out["problems"]


@pytest.mark.parametrize("key", ["course", "decide#1"])
def test_a_loop_or_collector_naming_an_execution_is_found(key):
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    ms = copy.deepcopy(d["manifests"])
    m = next(x for x in ms if any(t["key"] == key for t in x["tasks"]))
    task(m, key)["state"]["execution_id"] = "exec_none_ran"
    assert not verify.verify(exp, lines, ms)["verified"]


@pytest.mark.parametrize("value", [0, [], {}, False, ""])
def test_a_reuse_marker_that_is_not_a_link_is_malformed(value):
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    ms = copy.deepcopy(d["manifests"])
    task(ms[0], "due#1")["state"]["reused_from"] = value
    assert not verify.verify(exp, lines, ms)["verified"]


@pytest.mark.parametrize("value", [{}, {"a": 1}, {"key": 3}])
def test_a_definition_task_without_a_name_is_malformed(value):
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    ms = copy.deepcopy(d["manifests"])
    ms[0]["definition"]["tasks"].append(value)
    assert not verify.verify(exp, lines, ms)["verified"]


# ---- 3, 4, 7 · live controls from the correction's acquisition (two roles together, hosted, a pair beside a model
# role, a continuation under another cast, a two-role failure and its retry) ---------------------------------------

CLEAN_CROWDS = ["crowd_script-local", "crowd_local-hosted", "crowd_hosted-hosted", "crowd_script-script",
                "crowd_script-hosted", "crowd_script-hosted-set", "crowd_local-hosted-set"]


@pytest.mark.parametrize("case", CLEAN_CROWDS + ["pair_model_role"])
def test_clean_worlds_with_two_roles_hosted_and_mixed_verify(case):
    d, exp, lines = experiment_case(case)
    out = verify.verify(exp, lines, copy.deepcopy(d["manifests"]), collected=d["collected"])
    assert out["verified"], out["problems"][:6]
    if case == "pair_model_role":
        assert len(out["runs"]) == 10 and out["inventory"]["pairs_checked"]


def test_a_hosted_world_with_settings_the_plan_does_not_give_is_found():
    d, exp, lines = experiment_case("crowd_script-hosted-set")
    plan = copy.deepcopy(d["plan"])
    plan.pop("options")
    out = verify.verify(Experiment.model_validate(plan), lines, d["manifests"])
    assert not out["verified"] and any("sent" in p or "settings" in p for p in out["problems"]), out["problems"][:4]


def test_a_continuation_submitted_under_another_cast_is_found():
    """Every continuation submitted with the doctor's policy discharge_all - records, submission record
    and runner's row agree with each other; the plan gives by_exam."""
    d, exp, lines = experiment_case("continuation_other_cast")
    conts = [x for x in lines if (x.get("place") or {}).get("entry") == "continuation"]
    assert conts and all(x["place"]["cast"].get("doctor") == "discharge_all" for x in conts)
    out = verify.verify(exp, lines, d["manifests"], collected=d["collected"])
    assert not out["verified"] and any("cast" in p and "discharge_all" in p for p in out["problems"]), out["problems"]


def two_role():
    d = load("two_role_failure_retry")
    failed = d["manifests"][0]
    return d, failed, d["recovered"][failed["workflow_id"]]


@pytest.mark.parametrize("order", ["as recorded", "reversed"])
def test_each_decision_is_attributed_to_its_own_role_and_item(order):
    d, failed, _ = two_role()
    m = copy.deepcopy(failed)
    if order == "reversed":
        m["tasks"] = list(reversed(m["tasks"]))
    acc = account(m, CROWD)
    for x in acc["decisions"]:
        role = "doctor" if "-doctor" in x["decision"] else "triage"
        assert x["role"] == role and x["key"].startswith(role + ":"), x
    failed_ones = [x for x in acc["decisions"] if not x["completed"]]
    assert len(failed_ones) == 1 and acc["counts"]["applied"] == 0
    assert acc["counts"]["unapplied"] == acc["counts"]["completed"] == acc["counts"]["attempted"] - 1


def test_the_two_role_failure_retry_is_proved():
    d, failed, retried = two_role()
    rec = recover(failed, retried, "retry", CROWD)
    assert not rec["problems"] and rec["first_transition"] == "verified", rec["problems"]
    assert rec["counts"]["fresh"] == 1 and rec["counts"]["retained"] == 3
    assert verify.recovery_evidence(retried)["kind"] == "in-place retry"


# ---- the public calls without an engine or a boundary prove themselves -------------------------------------------

def test_recovery_without_engine_or_boundary_still_proves_the_first_transition():
    d, failed, replay = recovered_replay()
    clean = verify.recovery(failed, replay, "replay")
    assert not clean["problems"] and clean["first_transition"] == "verified", clean["problems"]
    bad = copy.deepcopy(replay)
    result(bad, "advance#2")["record"]["previous_state_hash"] = "sha256:" + "0" * 64
    assert verify.recovery(failed, bad, "replay")["problems"]
    gone = copy.deepcopy(replay)
    gone["tasks"] = [t for t in gone["tasks"] if t["key"] != "advance#2"]
    assert verify.recovery(failed, gone, "replay")["problems"]


def test_failure_accounting_without_an_engine_proves_from_the_runs_own_scenario():
    d, m = failed_case()
    seg = verify.segment_of(m)
    acc = verify.failure_accounting(m, verify._check(m), seg, None)
    assert acc["prefix"] == "verified" and acc["last_verified"]["kind"] == "step"


def test_without_a_stored_definition_decisions_are_attributed_by_their_own_role():
    from planspiel import names
    import roles_world_together as scenario
    state = scenario.initial_state(1, subjects=1)
    tasks, expected = [], {}
    for r in ("triage", "doctor"):
        tok = names.tok(r)
        item = {"actor": r + ":desk/s1", "agent": "ollama:example"}
        key = "agent-" + tok + "#1[0]"
        tasks += [dict(key="due-" + tok + "#1", state=dict(status="completed", result=[item])),
                  dict(key="agent-" + tok + "_model#1[0]", state=dict(status="failed"),
                       attempts=[{"attempt": 1, "status": "failed", "failure": {"kind": "http_error"}}]),
                  dict(key=key, state=dict(status="blocked"))]
        expected[key] = item["actor"]
    for t in tasks:
        t["task_id"] = "stand-in-" + t["key"]
    for order in (tasks, list(reversed(tasks))):
        m = {"workflow_id": "stand-in", "status": "failed", "tasks": order}
        got = {x["decision"]: x["key"] for x in verify.failure_accounting(m, {}, verify.segment_of(m), state)
               ["decisions"]}
        assert got == expected


def test_a_step_record_with_a_field_beyond_its_contract_is_found():
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    ms = copy.deepcopy(d["manifests"])
    m = next(x for x in ms if any(t["key"] == "advance#1" for t in x["tasks"]))
    result(m, "advance#1")["record"]["a1"] = 1
    assert not verify.verify(exp, lines, ms)["verified"]


@pytest.mark.parametrize("key", ["course", "decide#1", "due#1"])
def test_attempts_that_are_not_records_are_malformed(key):
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    ms = copy.deepcopy(d["manifests"])
    m = next(x for x in ms if any(t["key"] == key for t in x["tasks"]))
    task(m, key)["attempts"] = ["x"]
    assert not verify.verify(exp, lines, ms)["verified"]


@pytest.mark.parametrize("case", ["refused_then_503", "refused_then_uncertain"])
def test_a_refusal_before_sending_is_kept_apart_from_unknown_on_genuine_records(case):
    """Genuine records in which a worker refused attempts before sending: each refusal is kept as not delivered,
    never delivered or unknown, and the requests the service itself counted are those of the answered attempts."""
    d = load(case)
    m = d["manifests"][0]
    acc = account(m)
    (x,) = acc["decisions"]
    kinds = [a["kind"] for a in x["transport"]]
    assert kinds and set(kinds) <= {"worker_refused", "http_error", "delivery_uncertain"} and "worker_refused" in kinds
    want = {"worker_refused": "not delivered (refused before sending)", "http_error": "delivered",
            "delivery_uncertain": "unknown"}
    assert [a["delivery"] for a in x["transport"]] == [want[k] for k in kinds]
    assert acc["transport"]["delivered"] == d["facts"]["requests"] == kinds.count("http_error")
    assert not x["completed"] and acc["counts"]["applied"] == 0
