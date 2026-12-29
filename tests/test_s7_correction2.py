"""S7 correction 2: recovery evidence from the run's own finishes, recovery credit on the actual decisions and attempts,
a supplied account compared with the failed run, the plan against every request, mixed scripted and model replay.
On genuine records acquired in an isolated stack with synthetic services (the retries and replays, and a mixed
scripted and model replay, mixed_replay). Sockets closed."""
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


def result(m, key):
    return task(m, key)["state"]["result"]


def experiment_case(case):
    d = load(case)
    return d, Experiment.model_validate(d["plan"]), [json.loads(x) for x in d["facts"]["ledger"]]


RETRIES = {"fail_first_retry": "adjudication_flat", "two_role_failure_retry": "roles_world_crowd"}


def retry(case):
    d = load(case)
    failed = d["manifests"][0]
    return copy.deepcopy(failed), copy.deepcopy(d["recovered"][failed["workflow_id"]]), RETRIES[case]


def seals(m):
    return m["seals"]


def failed_model(m):
    return next(t for t in m["tasks"] if "_model#" in t["key"] and any(
        a.get("status") == "failed" for a in t["attempts"]))


# ---- R1 · recovery evidence: the finishes are this run's own and follow one another -------------------------------

@pytest.mark.parametrize("case", sorted(RETRIES))
def test_the_recorded_retry_is_evidenced(case):
    failed, retried, _ = retry(case)
    assert verify.recovery_evidence(retried)["kind"] == "in-place retry"
    assert verify.collected_status_problem("failed", retried) is None


def damage_r1():
    def second(f):
        return lambda m: f(seals(m)[1]["envelope"])
    return {
        "previous empty": second(lambda e: e.update(previous="")),
        "previous unrelated": second(lambda e: e.update(previous="sha256:" + "7" * 64)),
        "second finish of another run": second(lambda e: e.update(run="workflow-other")),
        "first finish of another run": lambda m: seals(m)[0]["envelope"].update(run="workflow-other"),
        "version 40": second(lambda e: e.update(version=40)),
        "finish generation text": second(lambda e: e.update(finish_generation="n/a")),
        "finish generation true": second(lambda e: e.update(finish_generation=True)),
        "second finish time missing": second(lambda e: e.update(sealed_at=None)),
        "second finish before the first": second(lambda e: e.update(sealed_at="1900-01-01T00:00:00")),
        "failed attempts' ends missing": lambda m: [a.pop("finished_at", None) for t in m["tasks"]
                                                     for a in t["attempts"] if a.get("status") == "failed"],
        "success after the last finish": lambda m: failed_model(m)["attempts"][-1].update(
            started_at="2099-01-01T00:00:00", finished_at="2099-01-01T00:00:01"),
        "only the later finish": lambda m: m.update(seals=seals(m)[1:]),
    }


@pytest.mark.parametrize("damage", sorted(damage_r1()))
@pytest.mark.parametrize("case", sorted(RETRIES))
def test_a_recovery_without_its_own_consistent_finishes_is_not_established(case, damage):
    failed, retried, _ = retry(case)
    damage_r1()[damage](retried)
    ev = verify.recovery_evidence(retried)
    assert ev["kind"] == "not established", (damage, ev)
    assert verify.collected_status_problem("failed", retried)            # a failed receipt stays unexplained


@pytest.mark.parametrize("case", ["http503_then_success", "delivery_uncertain"])
def test_an_ordinary_transport_retry_is_not_a_recovery(case):
    m = load(case)["manifests"][0]
    assert verify.recovery_evidence(m)["kind"] is None
    assert verify.collected_status_problem("failed", m)


def test_without_a_receipt_insufficient_evidence_is_reported_not_established():
    d, exp, lines = experiment_case("experiment_model")          # any completed experiment run
    failed, retried, _ = retry("fail_first_retry")
    lone = copy.deepcopy(retried)
    lone["seals"] = lone["seals"][1:]
    assert verify.recovery_evidence(lone)["kind"] == "not established"
    assert verify.collected_status_problem(None, lone) is None        # no receipt: nothing to explain
    rec, _ = verify.run_verdict(lone, {"run": lone["workflow_id"], "K": verify.recorded_k(lone), "entry": "initial"},
                                "ollama:qwen-synthetic:1b", "adjudication_flat", {}, {})
    assert rec.get("recovery", {}).get("kind") == "not established"


# ---- R2 · recovery decisions on their actual evidence ---------------------------------------------------------------

def recover(failed, recovered, kind, scenario, **kw):
    return verify.recovery(failed, recovered, kind, **kw)


@pytest.mark.parametrize("case", sorted(RETRIES))
def test_the_recorded_retry_is_credited(case):
    failed, retried, sc = retry(case)
    rec = recover(failed, retried, "retry", sc)
    assert not rec["problems"] and rec["first_transition"] == "verified" and rec["counts"]["fresh"] == 1


def damage_r2():
    def fresh_answer(f, r):
        t = next(t for t in r["tasks"] if "_model#" in t["key"] and len(t["attempts"]) > 1)
        res = t["state"]["result"]
        res["response"] = '{"choice": "b"}' if "choice" in str(res.get("response")) else '{"move": "stop"}'
    return {
        "changed fresh model response": fresh_answer,
        "a fresh task's id changed": lambda f, r: failed_model(r).update(task_id="task-other"),
        "an earlier attempt repeated": lambda f, r: failed_model(r)["attempts"].insert(
            1, copy.deepcopy(failed_model(r)["attempts"][0])),
        "earlier attempts reordered": lambda f, r: failed_model(r)["attempts"][:2].reverse() or
        failed_model(r).update(attempts=[failed_model(r)["attempts"][1], failed_model(r)["attempts"][0]] +
                               failed_model(r)["attempts"][2:]),
        "an earlier attempt's delivery changed": lambda f, r: failed_model(r)["attempts"][0]["failure"].update(
            kind="worker_refused", status=None),
        "a completed world offered as its own retry": lambda f, r: f.update(copy.deepcopy(r)),
        "the recovery still failed": lambda f, r: (r.update(status="failed"), r["state"].update(status="failed")),
        "the failed run's state says completed": lambda f, r: f["state"].update(status="completed"),
    }


@pytest.mark.parametrize("damage", sorted(damage_r2()))
@pytest.mark.parametrize("case", sorted(RETRIES))
def test_disputed_recovery_credit_is_denied(case, damage):
    failed, retried, sc = retry(case)
    damage_r2()[damage](failed, retried)
    rec = recover(failed, retried, "retry", sc)
    assert rec["problems"], (case, damage, rec["counts"])


# ---- R3 · a supplied account is a claim, compared with the failed run ----------------------------------------------

@pytest.mark.parametrize("case", sorted(RETRIES))
def test_a_stale_good_account_does_not_cover_a_damaged_start(case):
    failed, retried, sc = retry(case)
    good = verify.failure_accounting(failed, verify._check(failed), verify.segment_of(failed), None)
    damaged = copy.deepcopy(failed)
    result(damaged, "admit")["state"]["clock"] += 1
    rec = recover(damaged, retried, "retry", sc, boundary=good)
    assert rec["problems"]


@pytest.mark.parametrize("case", sorted(RETRIES))
def test_an_account_of_another_run_or_decision_is_refused(case):
    failed, retried, sc = retry(case)
    good = verify.failure_accounting(failed, verify._check(failed), verify.segment_of(failed), None)
    other = copy.deepcopy(good)
    other["last_verified"] = {"kind": "step", "run": "workflow-other", "decision": 79}
    rec = recover(failed, retried, "retry", sc, boundary=other)
    assert any("account" in p for p in rec["problems"]), rec["problems"]
    assert not recover(failed, retried, "retry", sc, boundary=good)["problems"]


@pytest.mark.parametrize("bad", [0, "x", [], {"last_verified": 3}, {"last_state": "x", "last_verified": {}}])
def test_a_malformed_account_is_a_controlled_refusal(bad):
    failed, retried, sc = retry("fail_first_retry")
    rec = recover(failed, retried, "retry", sc, boundary=bad)
    assert rec["problems"]


def test_a_later_failure_and_its_replay_with_and_without_an_account():
    d = load("fail_later_replay")
    failed = next(m for m in d["manifests"] if m["status"] == "failed")
    replay = next(m for m in d["manifests"] if m["workflow_id"] == d["facts"]["replay"])
    assert not verify.recovery(failed, replay, "replay")["problems"]
    acc = verify.failure_accounting(failed, verify._check(failed), verify.segment_of(failed), None)
    assert not verify.recovery(failed, replay, "replay", boundary=acc)["problems"]
    stale = copy.deepcopy(acc)
    stale["last_verified"]["decision"] = 0
    assert verify.recovery(failed, replay, "replay", boundary=stale)["problems"]


# ---- R4 · plan versus requests, independent of the recorded method ---------------------------------------------------

def requests(m):
    loop = verify._loop(m["definition"])
    return [s for t in loop["tasks"] for s in (t.get("tasks") or []) if s.get("key", "").endswith("_request")]


@pytest.mark.parametrize("change", ["method removed", "method other", "protocol other"])
@pytest.mark.parametrize("damaged", ["all", "one"])
def test_a_plan_the_requests_did_not_follow_is_found_whatever_the_method(change, damaged):
    d, exp, lines = experiment_case("experiment_model")
    ms = copy.deepcopy(d["manifests"])
    for i, m in enumerate(ms):
        if damaged == "one" and i:
            continue
        for s in requests(m):
            if change == "method removed":
                s.pop("method", None)
            elif change == "method other":
                s["method"] = "python/execute"
            else:
                s["protocol"] = "python/v1"
    out = verify.verify(exp, lines, ms)
    assert not out["verified"]                                          # the damaged template itself
    other = Experiment.model_validate({**d["plan"], "options": {"seed": 333}})
    out = verify.verify(other, lines, ms)
    sent = [p for p in out["problems"] if "sent" in p or "settings" in p]
    assert len({p.split(":")[0] for p in sent}) == len(ms), out["problems"][:6]     # every run, not only the intact


@pytest.mark.parametrize("value", [False, 0, [], ""])
def test_a_hosted_template_with_a_wrong_type_empty_setting_is_found(value):
    d, exp, lines = experiment_case("crowd_script-hosted")
    ms = copy.deepcopy(d["manifests"])
    for s in requests(ms[0]):
        s["params"]["options"] = value
    assert not verify.verify(exp, lines, ms)["verified"]
    clean = copy.deepcopy(d["manifests"])
    for s in requests(clean[0]):
        s["params"]["options"] = None                                   # the other legitimate empty form
    assert verify.verify(exp, lines, clean)["verified"]


@pytest.mark.parametrize("temperature", [0.0, 0.7])
def test_a_hosted_plan_with_another_temperature_is_found_without_methods(temperature):
    d, exp, lines = experiment_case("crowd_script-hosted-set")
    ms = copy.deepcopy(d["manifests"])
    for m in ms:
        for s in requests(m):
            s.pop("method", None)
    plan = copy.deepcopy(d["plan"])
    plan["options"] = {"roles": {"doctor": {"temperature": 0.5 if temperature == 0.0 else 0.0}}}
    out = verify.verify(Experiment.model_validate(plan), lines, ms)
    assert not out["verified"]
    plan2 = copy.deepcopy(d["plan"])
    plan2.pop("options")
    assert not verify.verify(Experiment.model_validate(plan2), lines, ms)["verified"]


# ---- R5 · mixed scripted and model replay -------------------------------------------------------------------------

def mixed():
    d = load("mixed_replay")
    failed = next(m for m in d["manifests"] if m["status"] == "failed")
    again = next(m for m in d["manifests"] if m["workflow_id"] == d["facts"]["replay"])
    return d, copy.deepcopy(failed), copy.deepcopy(again)


def test_a_mixed_replay_counts_two_reused_and_two_fresh():
    d, failed, again = mixed()
    rec = verify.recovery(failed, again, "replay")
    assert not rec["problems"], rec["problems"]
    by = {x["decision"]: x["class"] for x in rec["decisions"]}
    assert rec["counts"]["reused"] == 2 and rec["counts"]["fresh"] == 2, by
    assert by["decide_doctor#2[0]"] == "reused" and by["decide_doctor#4[0]"] == "fresh"
    assert not any(k.split("[")[0] == k for k in by)                        # no collector counted


@pytest.mark.parametrize("damage", ["absent source", "another task", "changed result", "recomputation"])
def test_a_damaged_scripted_reuse_gets_no_credit(damage):
    d, failed, again = mixed()
    t = task(again, "decide_doctor#2[0]")
    if damage == "absent source":
        t["state"]["reused_from"] = failed["workflow_id"] + "/absent"
    elif damage == "another task":
        t["state"]["reused_from"] = failed["workflow_id"] + "/" + task(failed, "admit")["task_id"]
    elif damage == "changed result":
        task(failed, "decide_doctor#2[0]")["state"]["result"]["action"] = {"discharge": True}
        t["state"]["result"]["action"] = {"discharge": True}
    else:
        t["state"]["result"]["action"] = {"discharge": True}
        t["state"].pop("reused_from")
    rec = verify.recovery(failed, again, "replay")
    assert rec["problems"] and rec["counts"]["reused"] + rec["counts"]["fresh"] < 4, rec["counts"]


def test_the_run_verdict_of_a_replay_checks_its_scripted_links():
    d, failed, again = mixed()
    cast, rid = d["facts"]["cast"], again["workflow_id"]
    entry = {"run": rid, "K": verify.recorded_k(again), "entry": "initial"}
    clean, _ = verify.run_verdict(again, entry, cast, "triage_desk", {failed["workflow_id"]: failed, rid: again}, {})
    assert clean["class"] == "verified through source", clean["problems"]
    task(again, "decide_doctor#2[0]")["state"]["reused_from"] = failed["workflow_id"] + "/absent"
    bad, _ = verify.run_verdict(again, entry, cast, "triage_desk", {failed["workflow_id"]: failed, rid: again}, {})
    assert bad["class"] == "failed" and any("decide_doctor#2[0]" in p for p in bad["problems"])
    alone, _ = verify.run_verdict(mixed()[2], entry, cast, "triage_desk", {rid: again}, {})
    assert alone["class"] == "failed" and any("unavailable" in p for p in alone["problems"])


# ---- the attempts' own chronology; denied credit -------------------------------------------------------------------

def recovered_attempts(m):
    return next(t["attempts"] for t in m["tasks"] if "_model#" in t["key"] and len(t["attempts"]) > 1)


def damage_time():
    return {
        "success starts in 2099": lambda m: recovered_attempts(m)[-1].update(started_at="2099-12-01T00:00:00"),
        "success ends in 2000": lambda m: recovered_attempts(m)[-1].update(finished_at="2000-12-01T00:00:00"),
        "an earlier start missing": lambda m: recovered_attempts(m)[0].pop("started_at"),
        "an earlier start after its end": lambda m: recovered_attempts(m)[0].update(
            started_at="2099-12-01T00:00:00"),
        "an aware finish beside naive times": lambda m: m["seals"][-1]["envelope"].update(
            sealed_at=m["seals"][-1]["envelope"]["sealed_at"] + "+00:00"),
        "an aware attempt beside naive times": lambda m: recovered_attempts(m)[-1].update(
            started_at=recovered_attempts(m)[-1]["started_at"] + "Z"),
        "a non-record among the finishes": lambda m: m["seals"].insert(0, None),
        "earlier ends swapped": lambda m: recovered_attempts(m).__setitem__(slice(0, 2), [
            {**recovered_attempts(m)[0], "finished_at": recovered_attempts(m)[1]["finished_at"]},
            {**recovered_attempts(m)[1], "finished_at": recovered_attempts(m)[0]["finished_at"]}]),
    }


@pytest.mark.parametrize("damage", sorted(damage_time()))
@pytest.mark.parametrize("case", sorted(RETRIES))
def test_attempts_out_of_their_own_order_establish_no_recovery(case, damage):
    failed, retried, _ = retry(case)
    damage_time()[damage](retried)
    ev = verify.recovery_evidence(retried)
    assert ev["kind"] == "not established", (damage, ev)
    assert verify.collected_status_problem("failed", retried)


@pytest.mark.parametrize("damage", ["an earlier attempt repeated", "earlier attempts reordered",
                                    "an earlier attempt's delivery changed"])
@pytest.mark.parametrize("case", sorted(RETRIES))
def test_a_changed_attempt_history_denies_that_decisions_credit(case, damage):
    failed, retried, sc = retry(case)
    clean = recover(failed, retried, "retry", sc)
    damage_r2()[damage](failed, retried)
    rec = recover(failed, retried, "retry", sc)
    assert rec["counts"]["fresh"] == clean["counts"]["fresh"] - 1, rec["counts"]
    assert any(d["class"] == "not credited" for d in rec["decisions"])
    assert rec["counts"]["retained"] == clean["counts"]["retained"]     # the neighbours keep their credit


def damage_kept():
    def model_task(m):
        return next(t for t in m["tasks"] if "_model#" in t["key"] and len(t["attempts"]) > 1)
    return {
        "a retained step's execution changed": lambda m: task(m, "admit")["state"].update(execution_id="exec_other"),
        "a retained model response changed": lambda m: next(
            t for t in m["tasks"] if "_model#" in t["key"] and len(t["attempts"]) == 1)["state"]["result"].update(
            response="other"),
        "the earlier finish changed on the retry": lambda m: m["seals"][0]["envelope"].update(
            sealed_at=model_task(m)["attempts"][-2]["finished_at"]),
        "an execution id that is a list": lambda m: model_task(m)["attempts"][0].update(execution_id=[]),
        "all earlier attempts removed": lambda m: model_task(m).update(attempts=model_task(m)["attempts"][-1:]),
    }


@pytest.mark.parametrize("damage", sorted(damage_kept()))
@pytest.mark.parametrize("case", sorted(RETRIES))
def test_a_retry_keeps_the_failed_runs_work_and_finishes(case, damage):
    failed, retried, sc = retry(case)
    damage_kept()[damage](retried)
    rec = recover(failed, retried, "retry", sc)
    assert rec["problems"], (damage, rec["counts"])


def test_a_failed_record_without_the_seal_of_its_finish_cannot_support_a_retry():
    """A failed run without the seal of its finish: the retry's earlier finish has nothing to be compared with -
    the recovery is refused as unproved, never assumed. Here the seals are removed from a copy of a record. The
    same on a run that was captured before Gleitzeit wrote that seal is checked apart from this suite, where that
    record is kept as it was recorded."""
    failed2, retried2, sc = retry("two_role_failure_retry")
    failed2["seals"] = []
    assert any("seal of its finish" in p for p in recover(failed2, retried2, "retry", sc)["problems"])
