"""S7 correction 4: an offset on exactly one end of an attempt, the task state's attempt counter as an exact count, and
a supplied replay source with a malformed task list or task state - each a named, controlled failure in recovery, the
run verdict and ordinary verification, never an exception; legitimate records unchanged. On genuine records."""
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


def experiment_case(case):
    d = load(case)
    return d, Experiment.model_validate(d["plan"]), [json.loads(x) for x in d["facts"]["ledger"]]


def scripted_item(ms):
    return next(t for m in ms for t in m["tasks"] if t["key"].startswith("decide") and "[" in t["key"]
                and t.get("attempts"))


EXPERIMENTS = ["crowd_script-script", "crowd_script-local", "experiment_scripted_intervention", "pair_model_role"]


# ---- 1 · an offset on exactly one end --------------------------------------------------------------------------

def one_end(mark):
    def change(t):
        a = t["attempts"][-1]
        if mark in ("start", "both"):
            a["started_at"] += "Z"
        if mark in ("end", "both"):
            a["finished_at"] += "+00:00"
    return change


@pytest.mark.parametrize("mark", ["start", "end"])
@pytest.mark.parametrize("case", EXPERIMENTS)
def test_an_offset_on_one_end_of_an_attempt_is_a_named_failure_in_verification(case, mark):
    d, exp, lines = experiment_case(case)
    ms = copy.deepcopy(d["manifests"])
    one_end(mark)(scripted_item(ms))
    out = verify.verify(exp, lines, ms, collected=d["collected"])
    assert not out["verified"] and not any("not checkable" in p or "Error" in p for p in out["problems"])
    assert any("offset" in p for p in out["problems"]), out["problems"][:3]           # named by the evidence rule


@pytest.mark.parametrize("case", EXPERIMENTS)
def test_both_ends_with_an_offset_on_a_single_attempt_stay_comparable(case):
    d, exp, lines = experiment_case(case)
    ms = copy.deepcopy(d["manifests"])
    t = scripted_item(ms)
    if len(t["attempts"]) != 1:
        pytest.skip("not a single-attempt task")
    one_end("both")(t)
    assert verify.verify(exp, lines, ms, collected=d["collected"])["verified"]


@pytest.mark.parametrize("mark", ["start", "end"])
def test_an_offset_on_one_end_is_a_named_failure_in_recovery_and_the_run_verdict(mark):
    d = load("two_role_failure_retry")
    failed = d["manifests"][0]
    retried = copy.deepcopy(d["recovered"][failed["workflow_id"]])
    t = next(t for t in retried["tasks"] if "_model#" in t["key"] and len(t["attempts"]) > 1)
    one_end(mark)(t)
    rec = verify.recovery(failed, retried, "retry")
    assert rec["problems"]
    verdict, _ = verify.run_verdict(retried, {"run": retried["workflow_id"], "K": verify.recorded_k(retried),
                                              "entry": "initial"}, d["facts"]["cast"], d["facts"]["scenario"], {}, {})
    assert verdict["class"] == "failed" and any("offset" in p for p in verdict["problems"])
    assert not any("Error" in p for p in verdict["problems"])


def test_an_offset_between_attempts_is_a_named_failure():
    d = load("two_role_failure_retry")
    failed = d["manifests"][0]
    retried = copy.deepcopy(d["recovered"][failed["workflow_id"]])
    t = next(t for t in retried["tasks"] if "_model#" in t["key"] and len(t["attempts"]) > 1)
    one_end("both")(t)                                     # the last attempt aware, the earlier ones naive
    verdict, _ = verify.run_verdict(retried, {"run": retried["workflow_id"], "K": verify.recorded_k(retried),
                                              "entry": "initial"}, d["facts"]["cast"], d["facts"]["scenario"], {}, {})
    assert verdict["class"] == "failed" and any("offset" in p for p in verdict["problems"])
    assert not any("Error" in p for p in verdict["problems"])


def test_the_genuine_retry_histories_stay_valid():
    for case in ("fail_first_retry", "two_role_failure_retry"):
        d = load(case)
        failed = d["manifests"][0]
        assert not verify.recovery(failed, d["recovered"][failed["workflow_id"]], "retry")["problems"], case


# ---- 2 · the task state's attempt counter --------------------------------------------------------------------------

@pytest.mark.parametrize("value", [1.5, 1.0, True, "1.0", " 1", "x", [1], {"n": 1}, -1, "２"])
@pytest.mark.parametrize("case", EXPERIMENTS)
def test_a_counter_that_is_not_an_exact_count_is_refused(case, value):
    d, exp, lines = experiment_case(case)
    ms = copy.deepcopy(d["manifests"])
    t = scripted_item(ms)
    t["state"]["attempts"] = value
    out = verify.verify(exp, lines, ms, collected=d["collected"])
    assert not out["verified"], (case, value)


@pytest.mark.parametrize("form", ["text", "integer", "absent"])
@pytest.mark.parametrize("case", EXPERIMENTS)
def test_legitimate_counter_forms_stay_valid(case, form):
    d, exp, lines = experiment_case(case)
    ms = copy.deepcopy(d["manifests"])
    t = scripted_item(ms)
    n = len(t["attempts"])
    if form == "text":
        t["state"]["attempts"] = str(n)                  # the engine's own decimal text
    elif form == "integer":
        t["state"]["attempts"] = n
    else:
        t["state"].pop("attempts", None)
    assert verify.verify(exp, lines, ms, collected=d["collected"])["verified"], (case, form)


# ---- 3 · a malformed replay source ---------------------------------------------------------------------------------

def mixed():
    d = load("mixed_replay")
    failed = next(m for m in d["manifests"] if m["status"] == "failed")
    again = next(m for m in d["manifests"] if m["workflow_id"] == d["facts"]["replay"])
    return d, copy.deepcopy(failed), copy.deepcopy(again)


@pytest.mark.parametrize("kind, value", [("tasks", 7), ("tasks", True)] +
                         [("state", v) for v in (7, True, "x", None, [1])])
def test_a_malformed_source_fails_by_name_in_the_run_verdict(kind, value):
    d, failed, again = mixed()
    if kind == "tasks":
        failed["tasks"] = value
    else:
        next(t for t in failed["tasks"] if t["key"] == "decide_doctor#2[0]")["state"] = value
    rid = again["workflow_id"]
    rec, _ = verify.run_verdict(again, {"run": rid, "K": verify.recorded_k(again), "status": "completed"},
                                d["facts"]["cast"], d["facts"]["scenario"],
                                {failed["workflow_id"]: failed, rid: again}, {})
    assert rec["class"] == "failed" and any("malformed" in p for p in rec["problems"]), rec["problems"][:3]
    assert not any("not readable as a run" in p for p in rec["problems"])              # named, not a generic catch
    helper = verify.recovery(failed, again, "replay")
    assert helper["problems"]


def test_the_genuine_chain_and_the_unavailable_source_are_unchanged():
    d, failed, again = mixed()
    rid = again["workflow_id"]
    ok, _ = verify.run_verdict(again, {"run": rid, "K": verify.recorded_k(again), "status": "completed"},
                               d["facts"]["cast"], d["facts"]["scenario"], {failed["workflow_id"]: failed, rid: again},
                               {})
    assert ok["class"] == "verified through source"
    alone, _ = verify.run_verdict(again, {"run": rid, "K": verify.recorded_k(again), "status": "completed"},
                                  d["facts"]["cast"], d["facts"]["scenario"], {rid: again}, {})
    assert alone["class"] == "failed" and any("unavailable" in p for p in alone["problems"])


@pytest.mark.parametrize("value", ["1" * 5000, "01", "0" * 4999 + "1"])
def test_a_counter_text_is_compared_as_text_never_converted(value):
    d, failed, again = mixed()
    t = next(t for t in again["tasks"] if t["key"] == "decide_doctor#4[0]")
    t["state"]["attempts"] = value
    rid = again["workflow_id"]
    rec, _ = verify.run_verdict(again, {"run": rid, "K": verify.recorded_k(again), "status": "completed"},
                                d["facts"]["cast"], d["facts"]["scenario"],
                                {failed["workflow_id"]: failed, rid: again}, {})
    assert rec["class"] == "failed" and any("attempts" in p for p in rec["problems"])
    assert verify.recovery(failed, again, "replay")["problems"]
