"""S7 correction 3: execution evidence of scripted and other work, replay origins and their links (the legitimate
grandchild included), supplied accounts in every field and malformed helper input. Sockets closed. Records of
another producer are not kept in this suite; that they are unavailable here, not failed, is checked apart from it."""
import copy
import json
import os
import socket
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))

from planspiel import verify  # noqa: E402
from planspiel.experiment import Experiment  # noqa: E402
from s7_records import load  # noqa: E402


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refused(*a, **k):
        raise AssertionError("the verifier opened a connection")
    monkeypatch.setattr(socket.socket, "connect", refused)
    monkeypatch.setattr(socket, "create_connection", refused)


def task(m, key):
    return next(t for t in m["tasks"] if t["key"] == key)


def experiment_case(case):
    d = load(case)
    return d, Experiment.model_validate(d["plan"]), [json.loads(x) for x in d["facts"]["ledger"]]


def mixed():
    d = load("mixed_replay")
    failed = next(m for m in d["manifests"] if m["status"] == "failed")
    again = next(m for m in d["manifests"] if m["workflow_id"] == d["facts"]["replay"])
    return d, copy.deepcopy(failed), copy.deepcopy(again)


def counts(rec):
    return rec["counts"]["reused"], rec["counts"]["fresh"]


# ---- 1 · execution evidence --------------------------------------------------------------------------------------

def test_the_genuine_mixed_replay_two_reused_two_fresh_in_either_order():
    d, failed, again = mixed()
    for order in ("as recorded", "reversed"):
        a = copy.deepcopy(again)
        if order == "reversed":
            a["tasks"] = list(reversed(a["tasks"]))
        rec = verify.recovery(failed, a, "replay")
        assert not rec["problems"] and counts(rec) == (2, 2), (order, rec["problems"])
        by = {x["decision"]: (x["kind"], x["class"]) for x in rec["decisions"]}
        assert sorted(by.values()) == [("model", "fresh"), ("model", "reused"), ("scripted", "fresh"),
                                       ("scripted", "reused")]


def damage_mixed():
    def fresh(m):
        return task(m, "decide_doctor#4[0]")

    def reused(m):
        return task(m, "decide_doctor#2[0]")
    return {
        "reuse marker removed": lambda f, a: reused(a)["state"].pop("reused_from"),
        "fresh attempts deleted": lambda f, a: fresh(a).update(attempts=[]),
        "fresh ids both removed": lambda f, a: (fresh(a)["state"].pop("execution_id"),
                                               fresh(a)["attempts"][-1].pop("execution_id")),
        "fresh ids both empty": lambda f, a: (fresh(a)["state"].update(execution_id=""),
                                             fresh(a)["attempts"][-1].update(execution_id="")),
        "fresh final attempt repeated": lambda f, a: fresh(a)["attempts"].append(
            copy.deepcopy(fresh(a)["attempts"][-1])),
        "fresh attempt's worker and times removed": lambda f, a: [fresh(a)["attempts"][-1].pop(k, None) for k in
                                                                  ("worker_id", "started_at", "finished_at")],
        "an attempt inserted beside the reuse marker": lambda f, a: reused(a).update(
            attempts=[{**copy.deepcopy(fresh(a)["attempts"][-1]), "execution_id": "exec_inserted"}]),
        "an unrelated attempt copied in": lambda f, a: fresh(a).update(
            attempts=[copy.deepcopy(task(a, "admit")["attempts"][-1])]) or fresh(a)["state"].update(
            execution_id=task(a, "admit")["attempts"][-1]["execution_id"]),
        "the source's own attempts removed": lambda f, a: task(f, "decide_doctor#2[0]").update(attempts=[]),
        "the source's ids removed": lambda f, a: (task(f, "decide_doctor#2[0]")["state"].pop("execution_id"),
                                                 task(f, "decide_doctor#2[0]")["attempts"][-1].pop("execution_id")),
        "a conflicting duplicate before the genuine record": lambda f, a: a["tasks"].insert(0, {
            **copy.deepcopy(reused(a)), "state": {**copy.deepcopy(reused(a)["state"]),
                                                  "result": {"action": {"discharge": True}}}}),
        "two items sharing a task id": lambda f, a: fresh(a).update(task_id=reused(a)["task_id"]),
    }


@pytest.mark.parametrize("damage", sorted(damage_mixed()))
def test_scripted_work_without_its_proof_earns_no_credit(damage):
    d, failed, again = mixed()
    damage_mixed()[damage](failed, again)
    rec = verify.recovery(failed, again, "replay")
    assert rec["problems"], (damage, rec["counts"])
    assert sum(counts(rec)) < 4, (damage, rec["counts"])          # the disputed decision earns no credit
    assert counts(rec)[0] + counts(rec)[1] >= 2                   # independent valid decisions keep theirs


@pytest.mark.parametrize("damage", ["fresh ids both removed", "fresh ids both empty", "fresh final attempt repeated",
                                    "fresh attempt's worker and times removed", "an unrelated attempt copied in"])
def test_the_run_verdict_applies_the_same_evidence_rule(damage):
    d, failed, again = mixed()
    damage_mixed()[damage](failed, again)
    rid = again["workflow_id"]
    rec, _ = verify.run_verdict(again, {"run": rid, "K": verify.recorded_k(again), "entry": "initial"},
                                d["facts"]["cast"], "triage_desk", {failed["workflow_id"]: failed, rid: again}, {})
    assert rec["class"] == "failed", damage


def plain_damage():
    return {
        "both ids absent": lambda t: (t["state"].pop("execution_id"), t["attempts"][-1].pop("execution_id")),
        "both ids empty": lambda t: (t["state"].update(execution_id=""), t["attempts"][-1].update(execution_id="")),
        "both ids false": lambda t: (t["state"].update(execution_id=False),
                                     t["attempts"][-1].update(execution_id=False)),
        "both ids a list": lambda t: (t["state"].update(execution_id=["x"]),
                                      t["attempts"][-1].update(execution_id=["x"])),
        "both ids invented alike": lambda t: (t["state"].update(execution_id="exec_same"),
                                              t["attempts"][-1].update(execution_id="exec_same")),
        "final attempt repeated": lambda t: t["attempts"].append(copy.deepcopy(t["attempts"][-1])),
        "attempt's worker and times removed": lambda t: [t["attempts"][-1].pop(k) for k in
                                                         ("worker_id", "started_at", "finished_at")],
    }


@pytest.mark.parametrize("damage", sorted(plain_damage()))
@pytest.mark.parametrize("case", ["crowd_script-script", "experiment_scripted_intervention"])
def test_a_whole_experiment_refuses_scripted_work_without_one_consistent_execution(case, damage):
    d, exp, lines = experiment_case(case)
    ms = copy.deepcopy(d["manifests"])
    t = next(t for t in ms[0]["tasks"] if t["key"].startswith("decide") and "[" in t["key"])
    plain_damage()[damage](t)
    if damage == "both ids invented alike":
        # an invented id used twice in the run is refused; once, alone and consistent, it is beyond the trust claim
        t2 = next(x for x in ms[0]["tasks"] if x["key"].split("#")[0].startswith("due") and x["attempts"])
        t2["state"]["execution_id"] = t2["attempts"][-1]["execution_id"] = "exec_same"
    out = verify.verify(exp, lines, ms)
    assert not out["verified"], (case, damage)


def test_legitimate_failed_attempts_before_a_success_keep_their_credit():
    d = load("fail_first_retry")
    failed = d["manifests"][0]
    retried = d["recovered"][failed["workflow_id"]]
    rec = verify.recovery(failed, retried, "retry")
    assert not rec["problems"] and rec["counts"]["fresh"] == 1


# ---- 2 · replay origin -------------------------------------------------------------------------------------------

def origin_damage():
    return {
        "lineage names another run": lambda m: m["lineage"].update(replay_of="workflow-other"),
        "state names another run": lambda m: m["state"].update(replay_of="workflow-other"),
        "both name another run": lambda m: (m["lineage"].update(replay_of="workflow-other"),
                                            m["state"].update(replay_of="workflow-other")),
    }


@pytest.mark.parametrize("damage", sorted(origin_damage()))
def test_conflicting_or_foreign_origins_are_refused_by_helper_and_run_verdict(damage):
    d, failed, again = mixed()
    origin_damage()[damage](again)
    assert verify.recovery(failed, again, "replay")["problems"]
    rid = again["workflow_id"]
    rec, _ = verify.run_verdict(again, {"run": rid, "K": verify.recorded_k(again), "entry": "initial"},
                                d["facts"]["cast"], "triage_desk", {failed["workflow_id"]: failed, rid: again}, {})
    assert rec["class"] != "verified through source", damage


def grandchild():
    d = load("protected_reuse")
    f = d["facts"]
    pool = {m["workflow_id"]: copy.deepcopy(m) for m in d["manifests"]}
    return f, pool


def verdict_of(pool, rid):
    m = pool[rid]
    cast = verify.segment_of(m)["results"]["due#1"][0]["agent"]
    sc = verify._inputs(m, "admit")["scenario"]
    rec, _ = verify.run_verdict(m, {"run": rid, "K": verify.recorded_k(m), "entry": "initial"}, cast, sc, pool, {})
    return rec


def test_the_legitimate_grandchild_verifies_through_its_chain():
    f, pool = grandchild()
    rec = verdict_of(pool, f["grandchild"])
    assert rec["class"] == "verified through source", rec["problems"]
    assert verdict_of(pool, f["child"])["class"] == "verified through source"


def via_damage(f, pool):
    g = pool[f["grandchild"]]
    s = next(t["state"] for t in g["tasks"] if "_model#" in t["key"])
    c = f["child"]
    return {
        "via names another run": lambda: s.update(reused_via="workflow-other/" + s["reused_via"].split("/")[1]),
        "via names an absent task": lambda: s.update(reused_via=c + "/not-a-task"),
        "via names another task of the parent": lambda: s.update(
            reused_via=c + "/" + next(t["task_id"] for t in pool[c]["tasks"] if t["key"] == "admit")),
        "origin claims the original directly": lambda: (g["lineage"].update(replay_of=f["original"]),
                                                       g["state"].update(replay_of=f["original"])),
    }


@pytest.mark.parametrize("damage", ["via names another run", "via names an absent task",
                                    "via names another task of the parent", "origin claims the original directly"])
def test_a_wrong_immediate_parent_is_refused(damage):
    f, pool = grandchild()
    via_damage(f, pool)[damage]()
    assert verdict_of(pool, f["grandchild"])["class"] == "failed", damage


def test_a_chain_with_its_parent_or_origin_unsupplied_is_unavailable_not_verified():
    f, pool = grandchild()
    for missing in (f["child"], f["original"]):
        p = {k: v for k, v in pool.items() if k != missing}
        rec = verdict_of(p, f["grandchild"])
        assert rec["class"] == "failed" and any("unavailable" in x for x in rec["problems"]), (missing, rec["problems"])


# ---- 3 · account and inventory -------------------------------------------------------------------------------------

def accounts():
    d = load("fail_later_replay")
    failed = next(m for m in d["manifests"] if m["status"] == "failed")
    replay = next(m for m in d["manifests"] if m["workflow_id"] == d["facts"]["replay"])
    acc = verify.failure_accounting(failed, verify._check(failed), verify.segment_of(failed), None)
    return failed, replay, acc


@pytest.mark.parametrize("field, value", [("run", "workflow-other"), ("status", "completed"), ("prefix", "partial"),
                                          ("committed_steps", 9), ("recorded_steps", 9)])
def test_a_supplied_accounts_own_fields_are_compared(field, value):
    failed, replay, acc = accounts()
    assert not verify.recovery(failed, replay, "replay", boundary=acc)["problems"]
    bad = copy.deepcopy(acc)
    bad[field] = value
    assert verify.recovery(failed, replay, "replay", boundary=bad)["problems"], field


@pytest.mark.parametrize("damage", ["tasks an integer", "definition tasks an integer", "a task a list"])
def test_malformed_helper_input_is_a_named_problem(damage):
    failed, replay, acc = accounts()
    f = copy.deepcopy(failed)
    if damage == "tasks an integer":
        f["tasks"] = 3
    elif damage == "definition tasks an integer":
        f["definition"]["tasks"] = 3
    else:
        f["tasks"].append(["x"])
    rec = verify.recovery(f, replay, "replay")
    assert rec["problems"]


def test_a_supplied_accounts_nested_decision_is_compared_by_type():
    failed, replay, acc = accounts()
    bad = copy.deepcopy(acc)
    bad["last_verified"]["decision"] = float(bad["last_verified"]["decision"])
    assert verify.recovery(failed, replay, "replay", boundary=bad)["problems"]


@pytest.mark.parametrize("side", ["lineage", "state"])
def test_an_origin_that_is_not_a_run_id_is_malformed(side):
    d, failed, again = mixed()
    again[side]["replay_of"] = []
    assert verify.recovery(failed, again, "replay")["problems"]
    rid = again["workflow_id"]
    rec, _ = verify.run_verdict(again, {"run": rid, "K": verify.recorded_k(again), "entry": "initial"},
                                d["facts"]["cast"], "triage_desk", {failed["workflow_id"]: failed, rid: again}, {})
    assert rec["class"] == "failed"


def test_a_malformed_source_run_is_a_named_problem_in_the_run_verdict():
    d, failed, again = mixed()
    failed["definition"]["tasks"] = 1
    rid = again["workflow_id"]
    rec, _ = verify.run_verdict(again, {"run": rid, "K": verify.recorded_k(again), "entry": "initial"},
                                d["facts"]["cast"], "triage_desk", {failed["workflow_id"]: failed, rid: again}, {})
    assert rec["class"] == "failed"


# ---- precheck on b1a612e: referenced sources, the chain agreeing at every hop, attempt records ----------------------

@pytest.mark.parametrize("field", ["definition tasks", "attempts"])
def test_a_malformed_referenced_source_is_a_named_problem(field):
    d, failed, again = mixed()
    if field == "definition tasks":
        failed["definition"]["tasks"] = 3
    else:
        task(failed, "decide_doctor#2[0]")["attempts"] = 3
    rid = again["workflow_id"]
    rec, _ = verify.run_verdict(again, {"run": rid, "K": verify.recorded_k(again), "entry": "initial"},
                                d["facts"]["cast"], "triage_desk", {failed["workflow_id"]: failed, rid: again}, {})
    assert rec["class"] == "failed"


def test_the_immediate_parents_own_link_must_agree_with_the_supplier():
    f, pool = grandchild()
    g = pool[f["grandchild"]]
    t = next(x for x in g["tasks"] if (x["state"].get("reused_via") or "").startswith(f["child"]))
    parent_task = next(x for x in pool[f["child"]]["tasks"] if x["key"] == t["key"])
    parent_task["state"]["reused_from"] = f["original"] + "/absent-task"
    assert verdict_of(pool, f["grandchild"])["class"] == "failed"


def test_the_ultimate_supplier_must_have_run_itself():
    f, pool = grandchild()
    g = pool[f["grandchild"]]
    t = next(x for x in g["tasks"] if (x["state"].get("reused_from") or "").startswith(f["original"]))
    src_id = t["state"]["reused_from"].split("/")[1]
    src = next(x for x in pool[f["original"]]["tasks"] if x["task_id"] == src_id)
    src["state"]["reused_from"] = f["original"] + "/" + src_id
    src["attempts"] = []
    src["state"]["execution_id"] = None
    assert verdict_of(pool, f["grandchild"])["class"] == "failed"


def attempt_damage():
    def t(m):
        return next(x for x in m["tasks"] if x["key"].startswith("decide") and "[" in x["key"])
    return {
        "an attempt numbered true": lambda m: t(m)["attempts"][0].update(attempt=True),
        "an earlier invented attempt without a status": lambda m: t(m).update(attempts=[
            {**copy.deepcopy(t(m)["attempts"][0]), "attempt": 1, "execution_id": "exec_invented", "status": None},
            {**copy.deepcopy(t(m)["attempts"][0]), "attempt": 2}]),
        "a counter of 99 with one attempt listed": lambda m: t(m)["state"].update(attempts="99"),
    }


@pytest.mark.parametrize("damage", sorted(attempt_damage()))
def test_attempt_records_are_typed_and_counted(damage):
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    ms = copy.deepcopy(d["manifests"])
    attempt_damage()[damage](ms[0])
    assert not verify.verify(exp, lines, ms)["verified"], damage
