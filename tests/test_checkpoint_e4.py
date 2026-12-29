"""E4 counts the pairs whose evidence holds. Two originals at the
same depth with different real ratios - causal_reference with 3 and 5 patients, k = 2 in both: newly executed
moments / full rerun 1/3 and 3/5, mean 0.4667, the healthy one alone 0.6. A pair is left out of every E4 field
when its own evidence fails - isolation of its original, final verification of any run it depends on (mismatch,
pending, unavailable or missing), playback of its sides, the shared history or any fresh-start condition - with its
reason; the other pair stays."""
import asyncio
import copy
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from service_stand_in import ServiceRunner, experiment  # noqa: E402
from test_checkpoint_correction import _experiment_run  # noqa: E402

from planspiel.experiment import branch_jobs, evaluate  # noqa: E402

GOOD = {"verified": True, "graph": {"verified": True}, "evidence": {"status": "verified"}, "versions": 1}


def two_worlds():
    e = experiment(scenario="causal_reference", agents=["treat_none"], seeds=[0], worlds={"patients": [3, 5]},
                   max_moments=1, max_runs=16, branching={"of_agents": ["treat_none"], "depths": [0.5],
                                                          "alternatives": []})
    r = ServiceRunner(e)
    originals = [asyncio.run(r.world(c, "treat_none")) for c in e.world_configs()]
    pairs = []
    for j in branch_jobs(originals, e.branching, []):
        br, full = asyncio.run(r.pair(j))
        pairs.append({**j, "branch": br, "full": full, "deterministic": True})
    by_n = {o["moments"]: o for o in originals}
    assert sorted(by_n) == [3, 5] and all(p["branch"]["ok"] and p["full"]["ok"] for p in pairs)
    return r, by_n, pairs


def run_ids(r):
    return {rid for row in r.rows for rid in row["runs"]}


def e4(r, pairs, isolation=None, verified=None):
    isolation = {o: None for o in {p["original"]["id"] for p in pairs}} if isolation is None else isolation
    verified = {rid: GOOD for rid in run_ids(r)} if verified is None else verified
    ev = evaluate(r.rows, pairs, r.engine, True, isolation, verified)
    (row,) = ev["efficiency"]
    return row, ev


def small(pairs):
    return next(p for p in pairs if p["original"]["moments"] == 3)


def test_both_valid_pairs_count():
    r, _, pairs = two_worlds()
    row, _ = e4(r, pairs)
    assert row["n"] == 2 and row["branch_over_full"]["moments"] == round((1 / 3 + 3 / 5) / 2, 4)
    assert row["excluded"] == {}


def check_only_the_small_pair_is_left_out(row, reason, left=0.6):
    assert row["n"] == 1 and row["branch_over_full"]["moments"] == left, row
    assert any(reason in why for why in row["excluded"]), row["excluded"]
    assert row["failure_cost"]["pairs"] == 1 and row["requested"] == 2


def test_isolation_failing_for_one_original():
    r, _, pairs = two_worlds()
    iso = {p["original"]["id"]: None for p in pairs}
    iso[small(pairs)["original"]["id"]] = "changed"
    row, ev = e4(r, pairs, isolation=iso)
    check_only_the_small_pair_is_left_out(row, "isolation")


@pytest.mark.parametrize("side", ["original", "branch first", "branch later segment", "full"])
@pytest.mark.parametrize("verdict", ["mismatch", "pending", "unavailable", "missing"])
def test_final_verification_of_any_run_the_pair_depends_on(side, verdict):
    r, _, pairs = two_worlds()
    # a later segment exists in the 5-patient pair's branch (3 moments after k = 2, one run each)
    p = small(pairs) if side != "branch later segment" else next(q for q in pairs if q is not small(pairs))
    rid = {"original": p["original"]["runs"][0], "branch first": p["branch"]["runs"][0],
           "branch later segment": p["branch"]["runs"][-1], "full": p["full"]["runs"][-1]}[side]
    if side == "branch later segment":
        assert len(p["branch"]["runs"]) > 1
    verified = {x: GOOD for x in run_ids(r)}
    if verdict == "missing":
        verified.pop(rid)
    elif verdict == "unavailable":
        verified[rid] = {"verified": False, "read_error": True, "graph": {"verified": None},
                         "evidence": {"status": "unavailable", "reason": "timed out"}}
    else:
        verified[rid] = {"verified": False, "graph": {"verified": True}, "evidence": {"status": verdict}}
    row, _ = e4(r, pairs, verified=verified)
    check_only_the_small_pair_is_left_out(row, "verification",
                                          0.6 if side != "branch later segment" else round(1 / 3, 4))


BREAK = {
    "shared history": lambda p: p["branch"]["steps"][0]["record"].__setitem__("resulting_state_hash", "x"),
    "inherited count": lambda p: p["branch"].__setitem__("inherited_moments", 1),
    "suffix start": lambda p: p["branch"]["steps"][p["k"]]["record"].__setitem__("previous_state_hash", "x"),
    "branch playback": lambda p: p["branch"]["steps"][-1]["record"]["applied_actions"].__setitem__(
        "p03", {"treat": True}),
    "rerun playback": lambda p: p["full"]["steps"][-1]["record"]["applied_actions"].__setitem__(
        "p03", {"treat": True}),
}
REASON = {"shared history": "shared history", "inherited count": "fresh", "suffix start": "fresh",
          "branch playback": "playback", "rerun playback": "playback"}


@pytest.mark.parametrize("fault", list(BREAK))
def test_a_pair_failing_playback_history_or_a_fresh_start_condition(fault):
    r, _, pairs = two_worlds()
    p = small(pairs)
    p["branch"], p["full"] = copy.deepcopy(p["branch"]), copy.deepcopy(p["full"])
    BREAK[fault](p)
    row, _ = e4(r, pairs)
    check_only_the_small_pair_is_left_out(row, REASON[fault])


def test_all_excluded_and_a_different_outcome_alone_is_a_result():
    r, _, pairs = two_worlds()
    iso = {p["original"]["id"]: "changed" for p in pairs}
    row, _ = e4(r, pairs, isolation=iso)
    assert row["n"] == 0 and row["branch_over_full"]["moments"] is None and row["failure_cost"]["pairs"] == 2
    r, _, pairs = two_worlds()
    for p in pairs:                       # a model agent's pair may legitimately end elsewhere: measured, not a reason
        p["deterministic"] = False
    row, ev = e4(r, pairs)
    assert row["n"] == 2 and ev["model_agreement"]["pairs"] == 2


def test_the_saved_json_and_markdown_agree(tmp_path):
    e = experiment(scenario="causal_reference", agents=["treat_none"], seeds=[0], worlds={"patients": [3, 5]},
                   max_moments=1, max_runs=16, branching={"of_agents": ["treat_none"], "depths": [0.5],
                                                          "alternatives": []})
    r = ServiceRunner(e)
    s = _experiment_run(r, tmp_path, change="w01")             # the 3-patient original's run changes: E3 fails it
    saved = json.loads((tmp_path / "checks.json").read_text())
    (row,) = saved["efficiency"]
    assert row["n"] == 1 and row["branch_over_full"]["moments"] == 0.6 and row == s["efficiency"][0]
    md = (tmp_path / "summary.md").read_text()
    line = next(x for x in md.splitlines() if x.startswith("| 0.5 |"))
    cells = [c.strip() for c in line.strip("|").split("|")]
    assert cells[2] == "1" and cells[5].startswith("0.6")
