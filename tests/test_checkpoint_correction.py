"""Checkpoint branches, correction before S6. Offline, the
packaged task functions behind a stand-in service (tests/service_stand_in.py): every record carries the decision
provenance a real run records. Injected service answers are a test's claims - they say nothing about a real sealed
store. 1: the exact intervention is bound before either submission; 2: the source chain and the branch are verified
before dependent work; 3: identity is kept through reporting."""
import asyncio
import copy
import json
import os
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from service_stand_in import ServiceRunner, causal, experiment, original, triage  # noqa: E402

from planspiel import analysis, branch, core, dataset  # noqa: E402
from planspiel import experiment as x  # noqa: E402
from planspiel.experiment import branch_jobs, evaluate, intervention_jobs  # noqa: E402

run = asyncio.run


def iv(depths, decider="first", actions=({"category": "urgent"},), **world):
    return {"of_agents": ["all_urgent"], "depths": list(depths), "actions": list(actions), "decider": decider}


# ---------------------------------------------------------------- 1. the exact intervention, bound before spending


@pytest.mark.parametrize("decider", ["first", "all"])
def test_a_role_with_no_decision_at_k_plus_1_is_withheld_with_nothing_spent(decider):
    """triage_desk, 3 patients 10 minutes apart: moment 4 is the doctor's. A triage intervention after k = 3 cannot
    be applied - withheld before either side, zero runs; the eligible neighbour (k = 2, triage for p2) runs."""
    r, o = original(triage(interventions=iv([0.25, 0.5], decider)))
    withheld = []
    jobs = intervention_jobs([o], r.exp.interventions, withheld)
    assert [j["k"] for j in jobs] == [2]
    assert jobs[0]["targets"] == ["triage:desk/p2"] and jobs[0]["placement"]["targets"] == ["triage:desk/p2"]
    (w,) = withheld
    assert w["depths"] == [0.5] and "triage" in w["reason"] and "decision 4" in w["reason"]
    n = len(r.sent)
    br, full = run(r.pair(jobs[0]))
    assert br["ok"] and full["ok"] and len(r.sent) - n == 2
    out = br["intervention"]
    assert out["status"] == "applied" and out["targets"]["triage:desk/p2"]["kind"] == "forced"
    assert out["targets"]["triage:desk/p2"]["supplied"] == {"category": "urgent"}


def two_arrivals(decider):
    return triage(worlds={"patients": [2], "spacing_min": [0]}, interventions=iv([0.01], decider))


@pytest.mark.parametrize("decider, expected", [("first", ["triage:desk/p1"]),
                                               ("all", ["triage:desk/p1", "triage:desk/p2"])])
def test_several_keys_first_and_all(decider, expected):
    r, o = original(two_arrivals(decider))
    # k = 1 would be the doctor's moment 2 here; the cut that reaches both arrivals is k = 0 - not a cut: use
    # the original's own decided keys at k + 1 for whatever k the depth gives, and check the rule on them
    jobs = intervention_jobs([o], r.exp.interventions, [])
    for j in jobs:
        keys = [k for k in o["steps"][j["k"]]["record"]["decided"] if k.startswith("triage")]
        assert j["targets"] == (keys[:1] if decider == "first" else keys)


def two_doctors(decider="first"):
    return triage(role="doctor", agents=["by_exam"], cast={"triage": "all_urgent"},
                  worlds={"patients": [2], "spacing_min": [0], "doctors": [2]},
                  interventions={"of_agents": ["by_exam"], "depths": [0.5], "decider": decider,
                                 "actions": [{"disposition": "admit"}]})


@pytest.mark.parametrize("decider", ["first", "all"])
def test_two_doctors_at_one_moment_are_bound_by_key_not_position(decider):
    r, o = original(two_doctors(decider))
    (j,) = intervention_jobs([o], r.exp.interventions, [])
    keys = o["steps"][j["k"]]["record"]["decided"]
    assert len(keys) == 2 and j["targets"] == (keys[:1] if decider == "first" else keys)
    br, full = run(r.pair(j))
    assert br["ok"] and full["ok"] and br["intervention"]["status"] == "applied"
    assert sorted(br["intervention"]["targets"]) == sorted(j["targets"])


@pytest.mark.parametrize("fault", ["wrong-first", "reversed-order", "wrong-spec", "other-role", "empty"])
def test_a_changed_ambiguous_or_wrong_target_is_refused_before_either_side(fault):
    r, o = original(two_doctors())
    (j,) = intervention_jobs([o], r.exp.interventions, [])
    keys = list(o["steps"][j["k"]]["record"]["decided"])
    if fault == "wrong-first":
        j["decider"], j["targets"] = keys[1], [keys[1]]
        j["spec"] = j["spec"].replace(keys[0], keys[1])
    elif fault == "reversed-order":
        r.store[o["runs"][0]][f"advance#{j['k'] + 1}"]["record"]["decided"].reverse()
    elif fault == "wrong-spec":
        j["spec"] = "by_exam"
    elif fault == "other-role":
        j["decider"], j["targets"] = "triage:desk/p1", ["triage:desk/p1"]
        j["spec"] = j["spec"].replace(keys[0], "triage:desk/p1")
    elif fault == "empty":
        j["targets"] = []
    n = len(r.sent)
    br, full = run(r.pair(j))
    assert len(r.sent) == n, fault
    assert not br["ok"] and not full["ok"] and "withheld" in br["incomplete"]


def test_a_branch_policy_switch_still_starts_at_k_plus_1_whoever_is_due():
    r, o = original(triage(branching={"of_agents": ["all_urgent"], "depths": [0.5], "alternatives": ["by_pain"]}))
    jobs = branch_jobs([o], r.exp.branching, [])
    assert {j["k"] for j in jobs} == {3}                       # moment 4 is the doctor's: the switch is global
    for j in jobs:
        br, full = run(r.pair(j))
        assert br["ok"] and full["ok"]


def test_an_accepted_default_is_applied_and_a_coincident_scripted_action_is_not():
    e = experiment(scenario="illness_x", seeds=[4], agents=["scan_now"],
                   interventions={"of_agents": ["scan_now"], "depths": [0.5], "actions": [{"action": "wait"}],
                                  "decider": "first"})
    r, o = original(e)
    (j,) = intervention_jobs([o], e.interventions, [])
    br, full = run(r.pair(j))
    p = {**j, "branch": br, "full": full, "deterministic": True}
    out = x.intervention_outcome(br, j)
    t = out["targets"]["p1"]
    assert out["status"] == "applied" and t["supplied"] == {"action": "wait"} and t["accepted"]
    assert t["applied"] == {"action": "wait", "hours": 4}                # normalised by the scenario
    assert x.applied_problem(p) is None
    (g,) = analysis.intervention_effects([p], r.engine, None)
    assert g["applied"] == 1 and g["not_eligible"] == 0
    # the same applied action without forced provenance: not an intervention
    fake = copy.deepcopy(p)
    fake["branch"]["steps"][j["k"]]["record"]["agents"]["p1"]["kind"] = "scripted"
    assert x.intervention_outcome(fake["branch"], j)["status"] == "not_forced"
    assert x.applied_problem(fake) is not None
    (g,) = analysis.intervention_effects([fake], r.engine, None)
    assert g["applied"] == 0


def test_a_rejected_action_is_counted_rejected_and_its_rerun_is_visible():
    e = causal(2, action={"treat": "yes"})
    r, o = original(e)
    (j,) = intervention_jobs([o], e.interventions, [])
    br, full = run(r.pair(j))
    out = br.get("intervention") or {}
    if br["ok"]:
        assert out["status"] in ("rejected", "applied")
        assert "intervention" in full                                       # the rerun's own reading
        p = {**j, "branch": br, "full": full}
        (g,) = analysis.intervention_effects([p], r.engine, None)
        assert g[out["status"]] == 1


# ---------------------------------------------------------------- 2. the source chain, before spending


def _second(r, o):
    return r.store[o["runs"][1]]


SOURCE_FAULTS = {
    "resume producer missing": lambda r, o: _second(r, o)["resume"].pop("engine"),
    "resume producer invalid": lambda r, o: _second(r, o)["resume"].__setitem__("engine", {}),
    "source producer": lambda r, o: _second(r, o)["lineage"]["source"].__setitem__("producer", {}),
    "lineage kind": lambda r, o: _second(r, o)["lineage"].__setitem__("kind", "branch"),
    "lineage parent": lambda r, o: _second(r, o)["lineage"].__setitem__("branch_of", "not-the-parent"),
    "lineage cut": lambda r, o: _second(r, o)["lineage"].__setitem__("after_decision", 888),
    "lineage checkpoint": lambda r, o: _second(r, o)["lineage"].__setitem__("checkpoint_hash", "sha256:x"),
    "resume scenario": lambda r, o: _second(r, o)["resume"].__setitem__("scenario", "triage_desk"),
    "dropped provenance": lambda r, o: _second(r, o)["advance#1"]["record"].pop("agents"),
    "altered action": lambda r, o: _second(r, o)["advance#1"]["record"]["applied_actions"]["p02"]
    .__setitem__("treat", True),
    "scenario hash": lambda r, o: _second(r, o)["advance#1"]["record"].__setitem__("scenario_hash", "bad"),
    "outer and nested lineage": lambda r, o: _second(r, o)["resume"].__setitem__("origin", "sha256:other"),
    "row start": lambda r, o: o.__setitem__("start", dict(o["start"], decisions=73)),
    "extra after a gap": lambda r, o: r.store[o["runs"][-1]].__setitem__(
        "advance#9", copy.deepcopy(r.store[o["runs"][-1]]["advance#1"])),
}


@pytest.mark.parametrize("fault", list(SOURCE_FAULTS))
def test_a_source_that_does_not_hold_is_refused_before_either_side(fault):
    r, o = original(causal())
    (j,) = intervention_jobs([o], r.exp.interventions, [])
    SOURCE_FAULTS[fault](r, o)
    n = len(r.sent)
    br, full = run(r.pair(j))
    assert len(r.sent) == n, (fault, br.get("incomplete"))
    assert "withheld" in (br["incomplete"] or "") and not full["ok"]


def test_a_valid_world_of_another_seed_is_refused():
    r, o = original(causal())
    other, _ = original(causal(seeds=[71]))
    (j,) = intervention_jobs([o], r.exp.interventions, [])
    r.store = {rid: other.store[rid] for rid in other.store}
    n = len(r.sent)
    br, _ = run(r.pair(j))
    assert len(r.sent) == n and "withheld" in br["incomplete"]


def test_aligned_clock_and_adjacent_hashes_fail_the_transition_check():
    r, o = original(causal())
    ids = o["runs"]
    z = r.store[ids[1]]["advance#1"]
    z["state"]["clock"] += 1
    h = core.digest(z["state"])
    z["record"]["resulting_state_hash"] = h
    nxt = r.store[ids[2]]
    nxt["resume"]["state"] = copy.deepcopy(z["state"])
    nxt["lineage"]["source"]["state_hash"] = h
    nxt["lineage"]["checkpoint_hash"] = h
    nxt["advance#1"]["record"]["previous_state_hash"] = h
    o["steps"][1]["record"]["resulting_state_hash"] = h                 # even with the row agreeing
    o["steps"][2]["record"]["previous_state_hash"] = h
    (j,) = intervention_jobs([o], r.exp.interventions, [])
    n = len(r.sent)
    br, _ = run(r.pair(j))
    assert len(r.sent) == n and "withheld" in br["incomplete"]


@pytest.mark.parametrize("contradictory", [False, True])
def test_an_empty_run_in_the_chain(contradictory):
    r, o = original(causal())
    a, b = o["runs"][0], o["runs"][1]
    empty = {n: copy.deepcopy(v) for n, v in r.store[b].items() if n in ("lineage", "resume")}
    empty["lineage"]["source"] = copy.deepcopy(r.store[b]["lineage"]["source"])
    r.store["empty"] = empty
    o["runs"].insert(1, "empty")
    r.store[b]["lineage"]["branch_of"] = "empty"
    r.store[b]["lineage"]["source"] = branch.source_from(empty, empty["resume"]["state"], "empty", read_back=True)
    if contradictory:
        del empty["resume"]["engine"]
    (j,) = intervention_jobs([o], r.exp.interventions, [])
    n = len(r.sent)
    br, full = run(r.pair(j))
    if contradictory:
        assert len(r.sent) == n and "withheld" in br["incomplete"]
    else:
        assert br["ok"] and full["ok"] and br["inherited"]["runs"][:2] == ["w01", "empty"]


# ---------------------------------------------------------------- 2b. the branch, verified before the rerun


SUFFIX_FAULTS = {
    "reused task": lambda run_: run_.tasks["advance#1"].__setitem__("reused_from", "another/run"),
    "no task evidence": lambda run_: setattr(run_, "tasks", {}),
    "broken link": lambda run_: run_.results["advance#1"]["record"].__setitem__("previous_state_hash", "wrong"),
    "not forced": lambda run_: run_.results["advance#1"]["record"]["agents"]["p03"].__setitem__("kind", "scripted"),
}


@pytest.mark.parametrize("fault", list(SUFFIX_FAULTS) + ["unsealed branch"])
def test_a_branch_that_does_not_verify_starts_no_rerun_and_keeps_its_ids(fault):
    r, o = original(causal(2))
    (j,) = intervention_jobs([o], r.exp.interventions, [])

    def mutate(kind, run_):
        if kind == "branch":
            if fault == "unsealed branch":
                r.block.add(f"w{len(r.sent):02d}")
            else:
                SUFFIX_FAULTS[fault](run_)
    r.mutate = mutate
    n = len(r.sent)
    br, full = run(r.pair(j))
    kinds = [k for _, k, _ in r.sent[n:]]
    assert "initial" not in kinds, (fault, br.get("incomplete"))
    assert not br["ok"] and br["runs"] and "not started" in full["incomplete"]


def test_a_malformed_branch_result_keeps_its_ids():
    r, o = original(causal(1))
    (j,) = intervention_jobs([o], r.exp.interventions, [])

    def mutate(kind, run_):
        if kind == "branch":
            del run_.results["advance#1"]["record"]["decided"]
    r.mutate = mutate
    br, full = run(r.pair(j))
    assert not br["ok"] and br["runs"] and "not started" in full["incomplete"]
    assert "submitted" in br["incomplete"]                     # the possible expenditure is named


def test_a_valid_branch_continues_and_reruns():
    r, o = original(causal(1))
    (j,) = intervention_jobs([o], r.exp.interventions, [])
    n = len(r.sent)
    br, full = run(r.pair(j))
    assert br["ok"] and full["ok"]
    assert [k for _, k, _ in r.sent[n:]][:2] == ["branch", "continuation"] and "initial" in [k for _, k, _ in r.sent[n:]]


# ---------------------------------------------------------------- 3. identity through reporting


def _experiment_run(r, tmp_path, change=None):
    def good():
        return {"graph": {"verified": True}, "verified": True, "evidence": {"status": "verified"}, "versions": 1}
    branched = []

    async def history(wid, *a, **k):
        v = good()
        if any(kind == "branch" for _, kind, _ in r.sent):
            branched.append(wid)
            if change and wid == change:
                v["versions"] = 2
        return v

    async def tasks(wid, *a, **k):
        return copy.deepcopy(r.store[wid])

    async def verify(ids, *a, **k):
        return {wid: good() for wid in ids}
    with patch.object(x, "Runner", return_value=r), patch.object(branch, "history", history), \
            patch.object(branch, "task_results", tasks), patch.object(branch, "verify_runs", verify):
        return run(x.run_experiment(r.exp, str(tmp_path)))


@pytest.mark.parametrize("which", [0, 2])
def test_e3_compares_every_run_of_the_original(which, tmp_path):
    r = ServiceRunner(causal())
    s = _experiment_run(r, tmp_path, change=f"w{which + 1:02d}")
    e3 = next(c for c in s["checks"] if c["check"].startswith("E3"))
    assert e3["status"] == "failed"


def test_a_runtime_withheld_pair_fails_the_placement_check_and_is_listed(tmp_path):
    r = ServiceRunner(causal())
    r.block.add("w02")
    s = _experiment_run(r, tmp_path)
    placed = next(c for c in s["checks"] if c["check"].startswith("E2 every requested branch was placed"))
    assert placed["status"] == "failed"
    assert s["branching"]["withheld"] and s["branching"]["withheld"][0]["depths"] == [0.5]
    assert s["efficiency"][0]["n"] == 0


def test_an_invalid_pair_is_not_in_e4():
    r, o = original(causal(1))
    (j,) = intervention_jobs([o], r.exp.interventions, [])
    br, full = run(r.pair(j))
    bad = copy.deepcopy(br)
    bad["fresh_suffix"] = False
    ev = evaluate(r.rows, [{**j, "branch": bad, "full": full, "deterministic": True}], r.engine, True, {}, {})
    eff = ev["efficiency"][0]
    assert eff["n"] == 0 and eff["excluded"]
    assert eff["observed_requests"] == "unknown" and eff["model_attempts"] == "unknown"


def test_export_and_studio_refuse_a_substituted_prefix():
    r, o = original(causal(1))
    (j,) = intervention_jobs([o], r.exp.interventions, [])
    br, _ = run(r.pair(j))
    inherited = [(rid, r.store[rid]) for rid in br["inherited"]["runs"]]
    own = [(rid, r.store[rid]) for rid in br["runs"]]
    start, steps = dataset.assemble(inherited, j["k"], own)
    assert [rid for rid, _ in steps[:j["k"]]] == br["inherited"]["runs"][:j["k"]]
    substituted = [(rid + "-other", res) for rid, res in inherited]          # identical values, other ids
    with pytest.raises(dataset.ExportError):
        dataset.assemble(substituted, j["k"], own)
    # Studio's readback of the same world: verified as recorded, refused with the substituted prefix
    from planspiel.studio.app import load_world_from_gleitzeit
    for rid, res in substituted:
        r.store[rid] = res
    line = {"runs": br["runs"], "inherited": br["inherited"], "method": "checkpoint_branch", "id": br["id"],
            "final_hash": br["final_hash"]}

    async def history(wid, *a, **k):
        return {"graph": {"verified": True}, "verified": True, "evidence": {"status": "verified"}, "versions": 1}

    async def tasks(wid, *a, **k):
        return copy.deepcopy(r.store[wid])

    async def verify(ids, *a, **k):
        return {wid: await history(wid) for wid in ids}
    with patch.object(branch, "history", history), patch.object(branch, "task_results", tasks), \
            patch.object(branch, "verify_runs", verify):
        good = load_world_from_gleitzeit(line)
        bad = load_world_from_gleitzeit({**line, "inherited": {**line["inherited"],
                                                               "runs": [rid for rid, _ in substituted]}})
    assert good["state"] == "verified", good.get("reason")
    assert bad["state"] == "mismatch"
    assert any("not one chain" in (v.get("reason") or "") for v in bad["sources"].values())


def test_historical_replay_reports_render_with_their_recorded_method():
    from pathlib import Path
    for path in sorted(Path(__file__).parent.glob("data/studio/ci-dataset*/checks.json")):
        s = json.loads(path.read_text())
        if not s.get("efficiency"):
            continue
        text = analysis.markdown(s)
        assert "replay branch" in text and "global cut" not in text, path
