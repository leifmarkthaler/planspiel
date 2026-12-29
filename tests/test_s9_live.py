"""S9, on genuine records: a bounded scripted parent and its model children as they ran against synthetic Ollama
and OpenAI-compatible services in an isolated stack - both routes and a mixed cast, per-child settings, two
identical repetitions, continued children, the S8 policy choices; a parent whose world ended at k; two identical
families; a parent proved from the archive; children refused at the worker before any inference. Read offline,
nothing sent."""
import copy
import json
import os
import socket
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))

from planspiel import core, verify  # noqa: E402
from planspiel.experiment import Experiment  # noqa: E402
from s7_records import load  # noqa: E402


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refused(*a, **k):
        raise AssertionError("opened a connection")
    monkeypatch.setattr(socket.socket, "connect", refused)
    monkeypatch.setattr(socket, "create_connection", refused)


def verified(d, plan=None, lines=None, collected=True):
    exp = Experiment.model_validate(plan or d["plan"])
    lines = lines if lines is not None else [json.loads(x) for x in d["facts"]["ledger"]]
    return verify.verify(exp, lines, copy.deepcopy(d["manifests"]), collected=d["collected"] if collected else None)


def ledger(d):
    return [json.loads(x) for x in d["facts"]["ledger"]]


def worlds(d):
    """{world id: {"method", "runs": [run ids in order], "job"}} from the submission record."""
    out = {}
    lines = ledger(d)
    run_of = {x["seq"]: x["workflow_id"] for x in lines if x.get("event") == "submitted"}
    for x in lines:
        if x.get("event") == "submitting":
            p = x["place"]
            w = out.setdefault(p["world"], {"method": p["method"], "job": p.get("job"), "runs": []})
            w["runs"].append(run_of[x["seq"]])
    return out


def manifest(d, rid):
    (m,) = [m for m in d["manifests"] if m["workflow_id"] == rid]
    return m


FAMILY_CASES = ["family_main", "family_policy", "family_ended", "family_twin_a", "family_twin_b",
                "family_archived_parent", "family_archived_parent_archived", "family_main_archived"]


@pytest.mark.parametrize("collected", [True, False])
@pytest.mark.parametrize("case", FAMILY_CASES)
def test_verified_live_archived_and_offline_without_traffic(case, collected):
    d = load(case)
    for k in ("verify_live", "verify_archived"):
        if k in d["facts"]:                 # the fully archived copy of the archived-parent case has one readback
            assert d["facts"][k]["verified"] and d["facts"][k]["traffic"] == [0, 0], (k, d["facts"][k]["problems"][:3])
    out = verified(d, collected=collected)
    assert out["verified"], out["problems"][:4]


def test_one_parent_and_every_planned_child_occurrence():
    d = load("family_main")
    ws = worlds(d)
    parents = [w for w in ws.values() if w["method"] == "prefix_parent"]
    children = {wid: w for wid, w in ws.items() if w["method"] == "continuation_child"}
    assert len(parents) == 1 and len(parents[0]["runs"]) == 1
    assert sorted(wid.rsplit("/", 1)[1] for wid in children) == ["c1r1", "c1r2", "c2r1", "c3r1"]
    assert any(len(w["runs"]) > 1 for w in children.values())                    # continued children
    assert d["facts"]["family"]["children"] == {"planned": 4, "complete": 4, "withheld": []}


def test_the_parent_made_no_request_and_every_child_starts_from_its_checkpoint():
    d = load("family_main")
    ws = worlds(d)
    (parent,) = [w for w in ws.values() if w["method"] == "prefix_parent"]
    prun = parent["runs"][0]
    assert d["facts"]["requests_by_run"].get(prun, 0) == 0
    assert "unattributed" not in d["facts"]["requests_by_run"]
    pm = manifest(d, prun)
    k = parent["job"]["k"]
    adv = next(t for t in pm["tasks"] if t["key"] == f"advance#{k}")
    state_k = adv["state"]["result"]["state"]
    for wid, w in ws.items():
        if w["method"] != "continuation_child":
            continue
        first = manifest(d, w["runs"][0])
        lineage = next(t for t in first["tasks"] if t["key"] == "lineage")["state"]["result"]
        assert lineage["kind"] == "branch" and lineage["branch_of"] == prun and lineage["after_decision"] == k
        assert lineage["checkpoint_hash"] == core.digest(state_k) and lineage["source"]["run"] == prun


def first_request(d, w):
    return d["facts"]["first_request_by_run"].get(w["runs"][0])


def test_identical_repetitions_send_byte_identical_first_prompts_and_others_differ_where_they_should():
    d = load("family_main")
    ws = {wid.rsplit("/", 1)[1]: w for wid, w in worlds(d).items() if w["method"] == "continuation_child"}
    r1, r2 = first_request(d, ws["c1r1"]), first_request(d, ws["c1r2"])
    assert r1 and r2 and r1["raw"] == r2["raw"] and r1["sha256"] == r2["sha256"]      # matched: same everything
    hosted = first_request(d, ws["c2r1"])
    assert hosted and hosted["path"] != r1["path"]                                   # the other route's dialect


def test_each_child_sent_its_own_settings():
    d = load("family_main")
    ws = {wid.rsplit("/", 1)[1]: w for wid, w in worlds(d).items() if w["method"] == "continuation_child"}
    local = json.loads(first_request(d, ws["c1r1"])["raw"])
    hosted = json.loads(first_request(d, ws["c2r1"])["raw"])
    assert local["options"]["temperature"] == 0
    assert hosted["temperature"] == 0.5
    mixed = first_request(d, ws["c3r1"])
    assert mixed is None or "category" in mixed["raw"]                 # the mixed cast: only triage asks a model


def test_requests_at_the_service_are_the_child_attempts_and_nothing_else():
    d = load("family_main")
    attempts = sum(len(t.get("attempts") or []) for m in d["manifests"] for t in m["tasks"]
                   if "_model#" in str(t.get("key")))
    assert d["facts"]["requests"] == attempts == sum(d["facts"]["requests_by_run"].values())


def test_the_s8_policy_choices_on_a_family():
    d = load("family_policy")
    reqs = [json.loads(r["raw"]) for r in d["facts"]["first_request_by_run"].values()]
    assert reqs and all(r.get("format") is None and r.get("response_format") is None for r in reqs)   # omit
    import re
    readers = [((t.get("state") or {}).get("result") or {}).get("reader") for m in d["manifests"] for t in m["tasks"]
               if re.fullmatch(r"agent-[a-z0-9-]+#\d+\[\d+\]", str(t.get("key")))]      # each decision step
    assert readers and set(readers) == {"compat-v0"}


def test_a_parent_whose_world_ends_at_k_has_no_child_and_no_request():
    d = load("family_ended")
    ws = worlds(d)
    assert [w["method"] for w in ws.values()] == ["prefix_parent"]
    assert d["facts"]["requests"] == 0
    assert d["facts"]["family"]["ended_before_k"] and d["facts"]["family"]["children"]["complete"] == 0


def test_two_identical_parents_cannot_stand_in_for_each_other():
    a, b = load("family_twin_a"), load("family_twin_b")
    (pa,) = [w for w in worlds(a).values() if w["method"] == "prefix_parent"]
    (pb,) = [w for w in worlds(b).values() if w["method"] == "prefix_parent"]
    k = pa["job"]["k"]

    def state_k(d, w):
        m = manifest(d, w["runs"][0])
        return next(t for t in m["tasks"] if t["key"] == f"advance#{k}")["state"]["result"]["state"]
    assert core.digest(state_k(a, pa)) == core.digest(state_k(b, pb))             # the same state after k
    lines = ledger(b)
    for x in lines:                                       # b's child recorded as a child of a's parent
        if x.get("event") == "submitting" and x["place"]["method"] == "continuation_child":
            x["place"]["parent"] = pa["runs"][0]
    out = verified(b, lines=lines)
    assert not out["verified"] and any("not the run of its own parent" in p for p in out["problems"]), \
        out["problems"][:4]


def complete_and_accepted(d):
    fam = d["facts"]["family"]
    assert fam["children"]["complete"] == fam["children"]["planned"] and not fam["children"]["withheld"]
    statuses = [r["decision"].get("status") for c in d["collected"].values()
                for n, r in (c["results"] or {}).items()
                if n.startswith("bind-") and isinstance(r, dict) and isinstance(r.get("decision"), dict)]
    assert statuses and set(statuses) == {"accepted"}, statuses


@pytest.mark.parametrize("case", ["family_main", "family_policy", "family_twin_a", "family_twin_b",
                                  "family_archived_parent"])
def test_every_child_complete_and_every_model_decision_accepted(case):
    complete_and_accepted(load(case))


def test_a_parent_archived_before_its_readback_verifies_on_its_archived_bundle_and_fully_archived():
    """The parent archived before the runner read it back: its live manifest no longer holds its tasks, so the
    readback that verifies the run as it stood is the parent's archived bundle taken at proof time with the
    children's live bundles; once everything is archived, the archived bundles verify too."""
    mixed, archived = load("family_archived_parent"), load("family_archived_parent_archived")
    rb = mixed["facts"]["readback"]
    (parent,) = rb["archived_at_proof"]
    assert rb["mixed"] is True and rb["live_manifest_tasks"][parent] == 0
    assert len(manifest(mixed, parent)["tasks"]) > 0                      # the archived parent, named and kept
    assert mixed["facts"]["verify_live"]["verified"] and archived["facts"]["verify_archived"]["verified"]
    assert verified(mixed)["verified"] and verified(archived)["verified"]


@pytest.mark.parametrize("name", ["cut", "checkpoint", "given state", "producer", "protocol"])
def test_a_changed_child_input_is_refused_at_the_worker_before_any_inference(name):
    d = load("family_worker_refusals")
    c = d["facts"]["cases"][name]
    assert c["status"] == "failed" and c["requests"] == 0
    assert set(c["failed_tasks"]) <= {"lineage", "resume"} and c["failed_tasks"]
    m = manifest(d, c["run"])
    assert not [t for t in m["tasks"] if "_model#" in str(t.get("key"))]          # no model step ever ran


def test_a_child_without_its_source_is_refused_before_submission():
    d = load("family_worker_refusals")
    assert d["facts"]["missing_source"].startswith("ProducerRefused")


@pytest.mark.parametrize("change, word", [
    (lambda p: p["continuations"]["children"][0].update(options={"temperature": 0.7}), "settings"),
    (lambda p: p["continuations"]["children"][1].update(agent="ollama:qwen-synthetic:1b", options=None), "cast"),
    (lambda p: p["continuations"]["prefix"].update(decisions=2), "K"),
], ids=["a child's settings", "a child's assignment", "the cut"])
def test_a_plan_changed_after_the_fact_is_refused(change, word):
    d = load("family_main")
    plan = copy.deepcopy(d["plan"])
    change(plan)
    out = verified(d, plan=plan)
    assert not out["verified"] and any(word in p for p in out["problems"]), out["problems"][:4]


@pytest.mark.parametrize("case", ["family_main", "family_policy", "family_twin_a", "family_archived_parent"])
def test_child_attempts_by_exact_task_id_are_the_requests_at_the_service(case):
    """Each model step keyed by (run, exact task id), its attempts counted; per run they equal the requests the
    synthetic service received for that run, and the parent has none."""
    d = load(case)
    per_run = {}
    keys = set()
    for m in d["manifests"]:
        for t in m["tasks"]:
            if "_model#" in str(t.get("key")):
                assert (m["workflow_id"], t["task_id"]) not in keys
                keys.add((m["workflow_id"], t["task_id"]))
                per_run[m["workflow_id"]] = per_run.get(m["workflow_id"], 0) + len(t.get("attempts") or [])
    got = {r: n for r, n in d["facts"]["requests_by_run"].items() if n}
    assert "unattributed" not in got and got == {r: n for r, n in per_run.items() if n}


def first_step_args(m):
    key = "resume" if any(t.get("key") == "resume" for t in m["definition"]["tasks"]) else "admit"
    return next(t for t in m["definition"]["tasks"] if t.get("key") == key)["params"]["inputs"]["__args__"]


def test_every_run_of_the_family_records_its_occurrence():
    d = load("family_main")
    for wid, w in worlds(d).items():
        for rid in w["runs"]:
            fam = first_step_args(manifest(d, rid)).get("family")
            if w["method"] == "prefix_parent":
                assert fam == {"kind": "prefix_parent", "k": w["job"]["k"]}
            else:
                assert fam["kind"] == "child" and (fam["child"], fam["repetition"]) == \
                    (w["job"]["child"], w["job"]["repetition"])


def test_two_repetitions_labels_exchanged_in_the_ledger_are_refused_on_the_unchanged_records():
    d = load("family_main")
    lines = ledger(d)
    swap = {}
    for x in lines:
        if x.get("event") == "submitting" and x["place"]["world"].endswith(("/c1r1", "/c1r2")):
            w = x["place"]["world"]
            other = w[:-4] + ("c1r2" if w.endswith("c1r1") else "c1r1")
            x["place"]["world"] = other
            x["place"]["job"] = {**x["place"]["job"], "repetition": 3 - x["place"]["job"]["repetition"]}
            swap[w] = other
    assert swap
    out = verified(d, lines=lines)
    assert not out["verified"] and any("family" in p and "repetition" in p for p in out["problems"]), \
        out["problems"][:4]


@pytest.mark.parametrize("damage, word", [
    (lambda a: a.pop("family"), "no recorded family"),
    (lambda a: a.update(family={**a["family"], "repetition": a["family"]["repetition"] + 1}), "repetition"),
    (lambda a: a.update(family={**a["family"], "parent": "workflow-somebody-else"}), "parent"),
], ids=["missing", "another repetition", "another parent"])
def test_a_missing_or_wrong_recorded_family_is_refused(damage, word):
    d = copy.deepcopy(load("family_main"))
    rid = next(w["runs"][0] for w in worlds(d).values() if w["method"] == "continuation_child")
    damage(first_step_args(manifest(d, rid)))
    out = verified(d)
    assert not out["verified"] and any(word in p for p in out["problems"]), out["problems"][:4]


def test_a_reordered_recorded_family_is_the_same_family():
    d = copy.deepcopy(load("family_main"))
    rid = next(w["runs"][0] for w in worlds(d).values() if w["method"] == "continuation_child")
    a = first_step_args(manifest(d, rid))
    a["family"] = dict(reversed(list(a["family"].items())))
    out = verified(d)
    assert not [p for p in out["problems"] if "family" in p], out["problems"][:4]


# ---- the read-back controls (1-7, at d6e8ff2) ----------------------------------------------------

def child_worlds(d):
    return {wid: w for wid, w in worlds(d).items() if w["method"] == "continuation_child"}


def test_labels_exchanged_in_the_ledger_are_refused_on_the_archived_records_too():
    d = load("family_main_archived")
    lines = ledger(d)
    for x in lines:
        if x.get("event") == "submitting" and x["place"]["world"].endswith(("/c1r1", "/c1r2")):
            w = x["place"]["world"]
            x["place"]["world"] = w[:-4] + ("c1r2" if w.endswith("c1r1") else "c1r1")
            x["place"]["job"] = {**x["place"]["job"], "repetition": 3 - x["place"]["job"]["repetition"]}
    out = verified(d, lines=lines)
    assert not out["verified"] and any("family" in p and "repetition" in p for p in out["problems"])


def test_every_segment_of_a_split_child_records_the_same_occurrence():
    d = load("family_main")
    split = [w for w in child_worlds(d).values() if len(w["runs"]) > 1]
    assert split
    for w in split:
        fams = [first_step_args(manifest(d, rid))["family"] for rid in w["runs"]]
        assert all(f == fams[0] for f in fams) and fams[0]["parent"] == worlds(d)[next(
            wid for wid, x in worlds(d).items() if x["method"] == "prefix_parent")]["runs"][0]


def test_no_childs_requests_carry_the_family_or_the_parents_run_id():
    d = load("family_main")
    (prun,) = [w["runs"][0] for w in worlds(d).values() if w["method"] == "prefix_parent"]
    for w in child_worlds(d).values():
        for rid in w["runs"]:
            r = d["facts"]["first_request_by_run"].get(rid)
            if r:
                assert '"family"' not in r["raw"] and prun not in r["raw"]


@pytest.mark.parametrize("damage", ["repetition", "parent", "absent"])
def test_an_altered_family_names_its_run_and_leaves_its_neighbours(damage):
    d = copy.deepcopy(load("family_main"))
    rid = next(w["runs"][0] for w in child_worlds(d).values())
    a = first_step_args(manifest(d, rid))
    if damage == "absent":
        a.pop("family")
    elif damage == "repetition":
        a["family"] = {**a["family"], "repetition": a["family"]["repetition"] + 1}
    else:
        a["family"] = {**a["family"], "parent": "workflow-another"}
    out = verified(d)
    fam = [p for p in out["problems"] if "family" in p]
    assert fam and all(rid in p for p in fam)
    assert all(not [p for p in r["problems"] if "family" in p] for other, r in out["runs"].items() if other != rid)


def test_an_earlier_ordinary_record_without_a_family_input_is_unaffected():
    d = load("experiment_model")                 # an ordinary experiment's genuine records: no family input
    assert all(first_step_args(m).get("family") is None for m in d["manifests"])
    exp = Experiment.model_validate(d["plan"])
    out = verify.verify(exp, [json.loads(x) for x in d["facts"]["ledger"]], copy.deepcopy(d["manifests"]),
                        collected=d["collected"])
    assert out["verified"] and not [p for p in out["problems"] if "family" in p]


@pytest.mark.parametrize("note", ["settings", "repetition"])
def test_the_submission_note_altered_alone_is_refused_on_read_back(note):
    d = load("family_main")
    lines = ledger(d)
    for x in lines:
        if x.get("event") == "submitting" and x["place"]["world"].endswith("/c1r1"):
            job = dict(x["place"]["job"])
            if note == "settings":
                job["options"] = {"temperature": 0.25}
            else:
                job["repetition"] = 2
            x["place"]["job"] = job
    out = verified(d, lines=lines)
    assert not out["verified"], note
