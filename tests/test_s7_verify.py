"""S7 · the offline verifier on genuine records. The fixtures in tests/data/s7 are Gleitzeit manifests acquired in an isolated
test stack (Gleitzeit feature/require-reuse 64ae62621, synthetic model services only) by the S7 harness, which has
the store access a manifest needs; each mutation below changes a copy. Verification makes no request of any kind:
every test runs with sockets closed."""
import copy
import json
import os
import socket
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))     # the fixtures' test scenarios

from planspiel import verify
from planspiel.experiment import Experiment

sys.path.insert(0, os.path.dirname(__file__))
from s7_records import load  # noqa: E402 - the genuine records; stamped to this host only between acquisitions


def flat():
    from planspiel.scenarios import load as scenario
    return scenario("adjudication_flat")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refused(*a, **k):
        raise AssertionError("the verifier opened a connection")
    monkeypatch.setattr(socket.socket, "connect", refused)
    monkeypatch.setattr(socket, "create_connection", refused)


def experiment_case(case):
    d = load(case)
    exp = Experiment.model_validate(d["plan"])
    lines = [json.loads(x) for x in d["facts"]["ledger"]]
    return d, exp, lines


def run_of(d, rid):
    return next(m for m in d["manifests"] if m["workflow_id"] == rid)


def task(m, name):
    return next(t for t in m["tasks"] if t["key"] == name)


# ---- V · inventory and whole experiments ----------------------------------------------------------------------------

@pytest.mark.parametrize("case", ["experiment_scripted_intervention", "experiment_model",
                                  "experiment_no_agent"])
def test_an_exact_inventory_and_its_records_verify(case):
    """Verified where this host can play the producer's simulation back; otherwise every other check passes and the
    chains are named "playback unavailable on this host" - never verified, never a mismatch."""
    d, exp, lines = experiment_case(case)
    out = verify.verify(exp, lines, copy.deepcopy(d["manifests"]), collected=d["collected"])
    assert out["traffic"].startswith("none")
    assert set(out["runs"]) == {m["workflow_id"] for m in d["manifests"]}
    if host_plays_back(d):
        assert out["verified"], out["problems"]
        assert out["inventory"]["pairs_checked"]
    else:
        assert not out["verified"]
        assert all("playback unavailable on this host" in p or "could not be played back on this host" in p
                   or "original's playback" in p for p in out["problems"]), out["problems"]


def host_plays_back(d) -> bool:
    from planspiel.identity import engine_identity
    m = d["manifests"][0]
    producer = verify.producer_of(verify.segment_of(m)["results"])
    return (producer or {}).get("simulation_digest") == engine_identity()["simulation_digest"]


def test_a_producer_this_host_cannot_play_back_is_unavailable_not_a_mismatch():
    d, m = one()
    host = dict(verify.producer_of(verify.segment_of(m)["results"]), simulation_digest="sha256:" + "1" * 64)
    rec, _ = verify.run_verdict(m, {"run": m["workflow_id"], "K": verify.recorded_k(m)}, d["facts"]["cast"],
                                d["facts"].get("scenario", "adjudication_flat"), {}, {}, host=host)
    # what needs the producer's simulation is unavailable here; the run is never called verified or failed for it
    assert rec["class"] == "unavailable on this host" and rec["playback"].startswith("unavailable on this host")
    assert not rec["problems"] and set(rec["unavailable"]) >= {"start", "scripted recomputation"}
    assert "simulation_digest" in rec["host"]["differs"]


def test_inputs_are_not_changed():
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    before = json.dumps([lines, d["manifests"]], sort_keys=True)
    verify.verify(exp, lines, d["manifests"])
    assert json.dumps([lines, d["manifests"]], sort_keys=True) == before


def test_an_absent_a_surplus_and_a_twice_supplied_run_are_each_named():
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    ms = copy.deepcopy(d["manifests"])
    gone = ms.pop(0)["workflow_id"]
    out = verify.verify(exp, lines, ms)
    assert not out["verified"] and gone in out["acquisition"]["unavailable"]
    other = load("scripted_split")["manifests"][0]
    out = verify.verify(exp, lines, copy.deepcopy(d["manifests"]) + [other])
    assert any("surplus" in p and other["workflow_id"] in p for p in out["problems"])
    twice = copy.deepcopy(d["manifests"]) + [copy.deepcopy(d["manifests"][0])]
    out = verify.verify(exp, lines, twice)
    assert any("supplied twice (equal content)" in p for p in out["problems"])
    changed = copy.deepcopy(d["manifests"][0])
    changed["tasks"][0]["state"]["completed_at"] = "2000-01-01T00:00:00"
    out = verify.verify(exp, lines, copy.deepcopy(d["manifests"]) + [changed])
    assert any("different content - neither used" in p for p in out["problems"]) and not out["verified"]


def test_a_manifest_under_another_runs_id_is_refused_by_id_not_content():
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    ms = copy.deepcopy(d["manifests"])
    a, b = ms[0]["workflow_id"], ms[1]["workflow_id"]
    ms[0]["workflow_id"], ms[1]["workflow_id"] = b, a
    out = verify.verify(exp, lines, ms)
    assert not out["verified"]


def test_the_live_records_and_the_archive_read_back_give_the_same_verdicts():
    live, back = load("clean_split"), load("clean_split_archived")
    assert [m["workflow_id"] for m in live["manifests"]] == [m["workflow_id"] for m in back["manifests"]]
    for a, b in zip(live["manifests"], back["manifests"]):
        ra, _ = verify.run_verdict(a, {"run": a["workflow_id"], "K": verify.recorded_k(a)},
                                   live["facts"]["cast"], live["facts"]["scenario"], {}, {})
        rb, _ = verify.run_verdict(b, {"run": b["workflow_id"], "K": verify.recorded_k(b)},
                                   live["facts"]["cast"], live["facts"]["scenario"], {}, {})
        assert ra["class"] == rb["class"] == "verified directly", (ra["problems"], rb["problems"])
        assert [x["class"] for x in ra["decisions"]] == [x["class"] for x in rb["decisions"]]


def test_gleitzeits_check_offline_agrees_with_the_stack():
    for case in ("clean_split", "protected_reuse", "fail_first_retry"):
        d = load(case)
        for m in d["manifests"]:
            assert verify._check(m)["verified"] == d["checks"][m["workflow_id"]]["verified"]


# ---- D · Gleitzeit's check, record forms and reuse ------------------------------------------------------------------

def test_a_task_recorded_twice_fails_the_run_though_every_decision_verifies():
    d = load("clean_split")
    m = copy.deepcopy(d["manifests"][0])
    m["tasks"].append(copy.deepcopy(task(m, "agent-s5-clerk_model#1[0]")))
    report = verify._check(m)
    assert not report["verified"] and all(x["verdict"] == "verified" for x in report["decisions"])
    rec, _ = verify.run_verdict(m, {"run": m["workflow_id"], "K": verify.recorded_k(m)}, d["facts"]["cast"],
                                d["facts"].get("scenario", "adjudication_flat"), {}, {})
    assert rec["class"] == "failed"
    assert any("recorded twice" in p or "recorded 2 times" in p for p in rec["problems"])


def reuse_case():
    d = load("protected_reuse")
    f = d["facts"]
    return d, {m["workflow_id"]: m for m in d["manifests"]}, f


def classes(rid, pool):
    reports = {}
    return [x["class"] for x in verify._decision_classes(rid, verify._check(pool[rid]), pool, reports)]


def test_reuse_is_followed_to_its_source_and_through_a_chain():
    d, pool, f = reuse_case()
    assert set(classes(f["original"], pool)) == {"verified directly"}
    assert set(classes(f["child"], pool)) == {"verified through source"}
    assert set(classes(f["grandchild"], pool)) == {"verified through source"}      # child, then its original
    assert set(classes(f["protected"], pool)) == {"verified through source"}


def test_a_missing_source_is_unavailable_never_verified():
    d, pool, f = reuse_case()
    without = {k: v for k, v in pool.items() if k != f["original"]}
    assert set(classes(f["child"], without)) == {"source unavailable"}
    assert set(classes(f["grandchild"], without)) == {"source unavailable"}


def _relink(m, change):
    for t in m["tasks"]:
        rf = (t.get("state") or {}).get("reused_from")
        if rf:
            t["state"]["reused_from"] = change(rf)


def test_a_wrong_link_a_cycle_and_a_failing_source_are_failed():
    d, pool, f = reuse_case()
    other = copy.deepcopy(pool)                     # the right run, a task that is not the decision's
    some = task(other[f["original"]], "admit")["task_id"]
    _relink(other[f["child"]], lambda rf: rf.split("/")[0] + "/" + some)
    assert "failed" in classes(f["child"], other)
    wrong = copy.deepcopy(pool)                     # the right task id under another run
    _relink(wrong[f["child"]], lambda rf: f["protected"] + "/" + rf.split("/")[1])
    assert "verified through source" not in set(classes(f["child"], wrong))
    bad = copy.deepcopy(pool)                       # the source's own records fail Gleitzeit's check
    m = bad[f["original"]]
    model = next(t for t in m["tasks"] if "_model#" in t["key"])
    model["state"]["result"] = {**model["state"]["result"], "response": "changed"}
    got = classes(f["child"], bad)
    assert "failed" in got and len(got) == 2         # the decision on the changed source; its neighbour keeps its own
    pool2 = copy.deepcopy(pool)                     # a cycle: the original pointed at its own grandchild
    reports = {f["original"]: {"verified": True, "decisions": [
        {"task": "t", "verdict": "reused", "reused_steps": {"model": f"{f['grandchild']}/x"}}]}}
    cls, why = verify.traverse(f["original"], "t", pool2, reports, ((f["original"], "t"),))
    assert cls == "failed" and "cycle" in why


def test_a_forged_reuse_link_on_a_fresh_decision_is_not_accepted():
    d, pool, f = reuse_case()
    forged = copy.deepcopy(pool)
    m = forged[f["original"]]
    model = next(t for t in m["tasks"] if "_model#" in t["key"])
    model["state"]["reused_from"] = f"{f['child']}/{model['task_id']}"
    assert "verified directly" not in classes(f["original"], forged) or not verify._check(m)["verified"]


def test_the_0_5_4_decision_form_is_historical_playback():
    """Under a real earlier producer - the verified 0.5.4 release, in place of the stand-in {"sampling_protocol": 0}
    (S12 G5) - and a problem under a real current one (this process's engine, in place of {"sampling_protocol": 1}).
    The two stand-ins name no code: unreadable, a problem, and nothing historical - kept as negatives."""
    from planspiel import identity
    release = next({k: r[k] for k in ("version", "simulation_digest", "source_digest")}
                   for r in identity.RELEASES if r["version"] == "0.5.4")
    forms, problems = verify.decision_forms({"decisions": []}, {"agent#1[0]": {}, "read_action#1[0]": {}}, release)
    assert {x["inference"] for x in forms} == {"historical playback"} and not problems
    _, problems = verify.decision_forms({"decisions": []}, {"agent#1[0]": {}}, identity.engine_identity())
    assert problems
    for stand_in in ({"sampling_protocol": 0}, {"sampling_protocol": 1}):
        forms, problems = verify.decision_forms({"decisions": []}, {"agent#1[0]": {}}, stand_in)
        assert problems and all("unreadable producer" in p for p in problems)
        assert not [x for x in forms if x["inference"] == "historical playback"]


# ---- R · assignment, task inventory, scripted recomputation (G-2, H-2) ---------------------------------------------

def one(case="clean_split", i=0):
    d = load(case)
    m = copy.deepcopy(d["manifests"][i])
    return d, m


def verdict(d, m, cast=None):
    rec, _ = verify.run_verdict(m, {"run": m["workflow_id"], "K": verify.recorded_k(m)},
                                cast if cast is not None else d["facts"]["cast"], d["facts"].get("scenario", "adjudication_flat"), {}, {})
    return rec


def test_g2_a_surplus_producer_inside_a_recorded_moment_is_named():
    d, m = one()
    extra = copy.deepcopy(task(m, "prompt-s5-clerk#1[0]"))
    extra["key"], extra["task_id"] = "prompt-s5-clerk#1[7]", "surplus-task"
    m["tasks"].append(extra)
    rec = verdict(d, m)
    assert any("prompt-s5-clerk#1[7]" in p and "surplus" in p for p in rec["problems"])


def test_g2_a_model_decision_relabelled_scripted_with_its_tasks_left_is_named():
    d, m = one()
    due = task(m, "due#1")
    due["state"]["result"][0]["agent"] = "step"
    rec = verdict(d, m)
    assert any("under the model-s5-clerk map" in p for p in rec["problems"]), rec["problems"]


def test_h2_a_due_assignment_and_its_record_changed_alike_are_found_from_the_submitted_cast():
    d, m = one()
    due = task(m, "due#1")
    due["state"]["result"][0]["agent"] = "ollama:another-model:1b"
    rec = verdict(d, m)
    assert any("the submitted cast gives" in p for p in rec["problems"]), rec["problems"]
    d2, m2 = one()
    rec = verdict(d2, m2, cast="ollama:another-model:1b")     # the records unchanged, another cast submitted
    assert any("the submitted cast gives" in p for p in rec["problems"])


def test_scripted_decisions_are_recomputed():
    d, m = one("scripted_split")
    name = next(t["key"] for t in m["tasks"] if t["key"].startswith("decide#") and "[" in t["key"])
    t = task(m, name)
    assert not verdict(d, m)["problems"]
    t["state"]["result"] = {**t["state"]["result"], "action": {"move": "stop"}}
    assert any(name in p and "recomputed" in p for p in verdict(d, m)["problems"])
    d, m = one("scripted_split")
    collector = task(m, name.split("[")[0])
    collector["state"]["result"] = list(reversed(collector["state"]["result"]))
    assert any("collector" in p for p in verdict(d, m)["problems"])


# ---- K · capacity -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("k", [None, True, "2", 0, -1, 2.0])
def test_k_unusable_cannot_prove_a_prefix_complete(k):
    d, m = one()
    rec, seg = verify.run_verdict(m, {"run": m["workflow_id"], "K": k}, d["facts"]["cast"], d["facts"].get("scenario", "adjudication_flat"),
                                  {}, {})
    assert seg["K"] is None and any("K" in p for p in rec["problems"])


def test_k_submitted_against_the_recorded_definition():
    d, m = one()
    k = verify.recorded_k(m)
    rec, seg = verify.run_verdict(m, {"run": m["workflow_id"], "K": k + 1}, d["facts"]["cast"],
                                  d["facts"].get("scenario", "adjudication_flat"), {}, {})
    assert any(f"recorded definition has {k}" in p for p in rec["problems"]) and seg["K"] is None
    loop = verify._loop(m["definition"])
    loop["max_iterations"] = None
    rec, seg = verify.run_verdict(m, {"run": m["workflow_id"], "K": k}, d["facts"]["cast"], d["facts"].get("scenario", "adjudication_flat"),
                                  {}, {})
    assert any("recorded K None unusable" in p for p in rec["problems"])


# ---- F · failure, orphans, delivery, recovery -----------------------------------------------------------------------

def failed_case(case):
    d = load(case)
    m = next(m for m in d["manifests"] if m["status"] == "failed")
    seg = verify.segment_of(m, verify.recorded_k(m))
    return d, m, verify.failure_accounting(m, verify._check(m), seg, None, engine=flat(), scenario="adjudication_flat")


def test_a_failure_at_the_first_moment_commits_no_step_and_its_siblings_are_verified_orphans():
    d, m, acc = failed_case("fail_first_retry")
    assert acc["committed_steps"] == 0 and acc["last_verified"]["kind"] == "initial"
    c = acc["counts"]
    assert c == {"attempted": 3, "completed": 2, "applied": 0, "unapplied": 2, "orphans_verified": 2}, c
    failed = [x for x in acc["decisions"] if not x["completed"]]
    assert len(failed) == 1 and [a["kind"] for a in failed[0]["transport"]] == ["http_error"] * 3
    assert all(a["delivery"] == "delivered" for a in failed[0]["transport"])


def test_a_failure_at_a_later_moment_names_the_previous_step():
    d, m, acc = failed_case("fail_later_replay")
    assert acc["committed_steps"] == 1 and acc["last_verified"]["kind"] == "step"
    assert acc["last_verified"]["decision"] == acc["last_state"]["decisions"]
    assert acc["counts"]["unapplied"] == len(acc["orphans"]) >= 1


def test_a_503_then_success_is_one_decision_with_two_attempts():
    d = load("http503_then_success")
    m = d["manifests"][0]
    seg = verify.segment_of(m)
    acc = verify.failure_accounting(m, verify._check(m), seg, None, engine=flat(), scenario="adjudication_flat")
    (x,) = [x for x in acc["decisions"]]
    kinds = [a["kind"] for a in x["transport"]]
    assert x["completed"] and x["applied"] and kinds[0] == "http_error" and kinds[-1] == "completed"
    assert set(kinds[1:-1]) <= {"worker_refused"}        # a refusal before sending between them, when it occurred
    assert acc["transport"]["delivered"] == d["facts"]["requests"] == 2
    assert acc["transport"]["not delivered (refused before sending)"] == kinds.count("worker_refused")


def test_an_ambiguous_loss_is_unknown_delivery_never_not_sent():
    d = load("delivery_uncertain")
    m = d["manifests"][0]
    seg = verify.segment_of(m)
    acc = verify.failure_accounting(m, verify._check(m), seg, None, engine=flat(), scenario="adjudication_flat")
    (x,) = acc["decisions"]
    assert [a["delivery"] for a in x["transport"]] == ["unknown", "delivered"]
    assert acc["transport"]["unknown"] == 1 and acc["transport"]["not delivered"] == 0


def test_a_refusal_before_sending_is_kept_apart_from_unknown():
    assert verify.DELIVERY["worker_refused"].startswith("not delivered")
    assert verify.DELIVERY["delivery_uncertain"] == "unknown"
    assert verify.DELIVERY.get("unclassified", "unknown") == "unknown"


def test_recovery_in_place_retains_the_orphans_and_runs_the_failed_one_fresh():
    d = load("fail_first_retry")
    rid = d["manifests"][0]["workflow_id"]
    rec = verify.recovery(d["manifests"][0], d["recovered"][rid], "retry")
    assert rec["counts"]["retained"] == 2 and rec["counts"]["fresh"] == 1 and not rec["problems"], rec
    erased = copy.deepcopy(d["recovered"][rid])
    for t in erased["tasks"]:
        t["attempts"] = [a for a in t["attempts"] if a.get("status") != "failed"]
    assert verify.recovery(d["manifests"][0], erased, "retry")["problems"]


def test_recovery_by_replay_reuses_the_orphans_and_runs_the_failed_one_fresh():
    d = load("fail_later_replay")
    failed = next(m for m in d["manifests"] if m["status"] == "failed")
    replay = next(m for m in d["manifests"] if m["workflow_id"] == d["facts"]["replay"])
    rec = verify.recovery(failed, replay, "replay")
    assert rec["counts"]["fresh"] == 1 and rec["counts"]["reused"] >= 1, rec
    assert d["facts"]["requests_in_recovery"] == rec["counts"]["fresh"]


# ---- P · producer and host ------------------------------------------------------------------------------------------

def test_the_producer_is_verified_apart_from_the_verifying_host():
    d, m = one()
    host = dict(verify.producer_of(verify.segment_of(m)["results"]), platform="elsewhere", python="0.0")
    rec, _ = verify.run_verdict(m, {"run": m["workflow_id"], "K": verify.recorded_k(m)}, d["facts"]["cast"],
                                d["facts"].get("scenario", "adjudication_flat"), {}, {}, host=host)
    assert rec["class"] == "verified directly" and set(rec["host"]["differs"]) >= {"platform", "python"}


# ---- separately supplied readings, integrity apart from trust --------------------------------------------------------

def test_the_collected_results_and_ids_agree_with_the_manifest_of_the_same_run():
    d, m = one()
    got = copy.deepcopy(d["collected"][m["workflow_id"]])
    rec, _ = verify.run_verdict(m, {"run": m["workflow_id"], "K": verify.recorded_k(m)}, d["facts"]["cast"],
                                d["facts"].get("scenario", "adjudication_flat"), {}, {}, collected=got)
    assert rec["class"] == "verified directly" and not rec["checks"]["collected records"]
    changed = copy.deepcopy(got)
    changed["results"]["advance#1"] = {**changed["results"]["advance#1"], "note": "other"}
    swapped = copy.deepcopy(got)
    a, b = sorted(n for n in swapped["ids"] if "_model#" in n)[:2]
    swapped["ids"][a], swapped["ids"][b] = swapped["ids"][b], swapped["ids"][a]
    extra = copy.deepcopy(got)
    extra["results"]["prompt-s5-clerk#1[9]"] = "x"
    other_run = copy.deepcopy(d["collected"][d["manifests"][1]["workflow_id"]])
    for case in (changed, swapped, extra, other_run, None, {"results": []}):
        rec, _ = verify.run_verdict(m, {"run": m["workflow_id"], "K": verify.recorded_k(m)}, d["facts"]["cast"],
                                    d["facts"].get("scenario", "adjudication_flat"), {}, {}, collected=case if case is not None else {})
        assert rec["checks"]["collected records"] and rec["class"] == "failed"


def test_integrity_is_reported_by_check_apart_from_the_trust_limits():
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    out = verify.verify(exp, lines, d["manifests"], collected=d["collected"])
    assert set(out["integrity"]) >= set(verify.CHECKS) | {"chains", "inventory"}
    assert all(v["failed"] == 0 for c, v in out["integrity"].items() if c not in ("chains", "inventory"))
    assert out["verified"] == host_plays_back(d), out["problems"]
    assert out["trust"] and all(isinstance(t, str) for t in out["trust"])
    bad = copy.deepcopy(d["collected"])
    rid = next(iter(bad))
    bad[rid]["ids"] = {n: "x" for n in bad[rid]["ids"]}
    out = verify.verify(exp, lines, d["manifests"], collected=bad)
    assert not out["verified"] and out["integrity"]["collected records"]["failed"] == 1


# ---- F10 · the recovery's boundary; Z · the verifier itself ---------------------------------------------------------

def test_the_first_recovered_transition_starts_from_the_last_verified_state():
    d = load("fail_later_replay")
    failed = next(m for m in d["manifests"] if m["status"] == "failed")
    replay = next(m for m in d["manifests"] if m["workflow_id"] == d["facts"]["replay"])
    seg = verify.segment_of(failed)
    acc = verify.failure_accounting(failed, verify._check(failed), seg, None, engine=flat(),
                                    scenario="adjudication_flat")
    rec = verify.recovery(failed, replay, "replay", boundary=acc, engine=flat(), scenario="adjudication_flat")
    assert rec["boundary"] == "the recovered run reaches the last verified state" and not rec["problems"], rec
    moved = copy.deepcopy(replay)
    step = task(moved, "advance#1")
    step["state"]["result"] = {**step["state"]["result"], "state": {**step["state"]["result"]["state"], "decisions": 9}}
    assert verify.recovery(failed, moved, "replay", boundary=acc, engine=flat(),
                           scenario="adjudication_flat")["problems"]


def test_a_recovery_with_a_changed_cast_is_named():
    d = load("fail_later_replay")
    failed = next(m for m in d["manifests"] if m["status"] == "failed")
    replay = copy.deepcopy(next(m for m in d["manifests"] if m["workflow_id"] == d["facts"]["replay"]))
    for t in replay["tasks"]:
        if t["key"].startswith("due#") and isinstance(t["state"].get("result"), list):
            for item in t["state"]["result"]:
                item["agent"] = "ollama:another-model:1b"
    assert any("assignment" in p for p in verify.recovery(failed, replay, "replay")["problems"])


@pytest.mark.parametrize("manifests", [None, "x", [1, None, "y"], [{"workflow_id": 3}], [{}]])
def test_malformed_records_get_a_reason_never_an_exception_or_a_verified_default(manifests):
    d, exp, lines = experiment_case("experiment_scripted_intervention")
    out = verify.verify(exp, lines, manifests)
    assert not out["verified"] and out["problems"]


@pytest.mark.parametrize("lines", [None, "x", [1, None], [{"event": "submitting", "seq": True}]])
def test_a_malformed_submission_record_gets_a_reason(lines):
    d, exp, _ = experiment_case("experiment_scripted_intervention")
    out = verify.verify(exp, lines, d["manifests"])
    assert not out["verified"] and out["problems"]


def test_the_command_exits_as_its_result_says(tmp_path, monkeypatch):
    import yaml
    d, exp, lines = experiment_case("experiment_no_agent")
    plan = tmp_path / "experiment.yaml"
    plan.write_text(yaml.safe_dump(d["plan"]))
    record = tmp_path / "submissions.jsonl"
    record.write_text("\n".join(d["facts"]["ledger"]) + "\n")
    ms = tmp_path / "manifests"
    ms.mkdir()
    for m in d["manifests"]:
        (ms / f"{m['workflow_id']}.json").write_text(json.dumps(m))
    report = tmp_path / "report.json"
    code = verify.main([str(plan), "--submissions", str(record), "--manifests", str(ms), "--out", str(report)])
    got = json.loads(report.read_text())
    assert code == (0 if got["verified"] else 1)
    (ms / f"{d['manifests'][0]['workflow_id']}.json").unlink()
    code = verify.main([str(plan), "--submissions", str(record), "--manifests", str(ms), "--out", str(report)])
    assert code == 1 and not json.loads(report.read_text())["verified"]
    assert verify.main([str(plan), "--submissions", str(tmp_path / "absent.jsonl"), "--manifests", str(ms)]) == 2


# ---- the plan bound to each run's recorded inputs ---------------------------------------------------------------

def binding(out):
    return [p for p in out["problems"] if "planned inputs" in p or "run limit" in p or "collected status" in p]


@pytest.mark.parametrize("case", ["experiment_no_agent", "experiment_model", "experiment_scripted_intervention"])
def test_clean_records_have_no_binding_problem(case):
    d, exp, lines = experiment_case(case)
    out = verify.verify(exp, lines, d["manifests"], collected=d["collected"])
    assert not binding(out), binding(out)


def swap_worlds(lines, a, b):
    out = copy.deepcopy(lines)
    for x in out:
        w = (x.get("place") or {}).get("world")
        if w in (a, b):
            x["place"]["world"] = b if w == a else a
    return out


@pytest.mark.parametrize("other", [1, 2, 3])
def test_whole_world_labels_swapped_between_planned_worlds_are_found(other):
    d, exp, lines = experiment_case("experiment_no_agent")
    worlds = sorted({x["place"]["world"] for x in lines if x.get("place")})
    out = verify.verify(exp, swap_worlds(lines, worlds[0], worlds[other]), d["manifests"])
    assert any("planned inputs" in p for p in out["problems"]), out["problems"]


def test_model_worlds_swapped_between_seeds_are_found():
    d, exp, lines = experiment_case("experiment_model")
    worlds = sorted({x["place"]["world"] for x in lines if x.get("place")})
    out = verify.verify(exp, swap_worlds(lines, worlds[0], worlds[1]), d["manifests"])
    assert any("planned inputs" in p and "seed" in p for p in out["problems"]), out["problems"]


def test_a_plan_with_other_model_settings_is_found():
    d, exp, lines = experiment_case("experiment_model")
    other = Experiment.model_validate({**d["plan"], "options": {"temperature": 0.718, "seed": 333}})
    out = verify.verify(other, lines, d["manifests"])
    assert any("planned inputs" in p and "settings" in p for p in out["problems"]), out["problems"]


def test_a_plan_whose_run_limit_the_worlds_exceed_is_found():
    d, exp, lines = experiment_case("experiment_model")
    assert max(len(r["runs"]) for r in d["facts"]["rows"]) == 2
    other = Experiment.model_validate({**d["plan"], "max_runs": 1})
    out = verify.verify(other, lines, d["manifests"])
    assert any("run limit" in p for p in out["problems"]), out["problems"]


def test_a_collected_status_contradicting_the_runs_final_status_is_found():
    d, exp, lines = experiment_case("experiment_no_agent")
    failed = copy.deepcopy(lines)
    for x in failed:
        if x["event"] == "collected":
            x["status"] = "failed"
    out = verify.verify(exp, failed, d["manifests"])
    assert sum("collected status" in p for p in out["problems"]) == 4, out["problems"]


def test_an_interrupted_collection_is_not_a_contradiction():
    d, exp, lines = experiment_case("experiment_no_agent")
    timed = copy.deepcopy(lines)
    for x in timed:
        if x["event"] == "collected":
            x["status"] = "timeout"            # the runner gave up waiting; the run went on to its end
    out = verify.verify(exp, timed, d["manifests"])
    assert not any("collected status" in p for p in out["problems"]), out["problems"]


def test_a_failure_collected_then_recovered_in_place_is_explained_not_contradicted():
    d = load("fail_first_retry")
    rid = d["manifests"][0]["workflow_id"]
    note = verify.collected_status_problem("failed", d["recovered"][rid])
    assert note is None
    assert verify.collected_status_problem("failed", load("clean_split")["manifests"][0])
