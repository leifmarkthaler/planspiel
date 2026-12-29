"""Intervention effects carry their denominators and their missingness.

Per effect (recipients, peers, system): the subjects matched in the original and the branch, the pairs with both
outcomes observed, the changes among those, the pairs missing by side, the subjects on one side only, and the
number of pairs behind the mean. A pair with a missing outcome is not a change. A row without role information
is not read as if every decider had the compared role.
"""
import copy

import spread_reference as ref
from planspiel import analysis
from planspiel.experiment import Interventions, intervention_jobs, role_targets

FLAG = ref.engine("flag", better="lower")
ACTION = {"treat": True}


def state(values):
    """A final state: subject -> its flag (None: not observed). `values` may be a list or a mapping."""
    values = values if isinstance(values, dict) else {f"p{i}": v for i, v in enumerate(values)}
    return {"patients": {pid: {"y": v} for pid, v in values.items()}}


def pair(original, branch, target="p0", seed=1):
    """One applied intervention after decision 0: the action forced on `target`, accepted, applied as supplied."""
    forced = {"decision": 1, "decided": [target], "agents": {target: {"kind": "forced", "action": ACTION}},
              "proposed_actions": {target: ACTION}, "applied_actions": {target: ACTION}, "invalid_actions": {}}
    o = {"id": f"o{seed}", "method": "original", "agent": "A", "ok": True, "config": {"seed": seed},
         "steps": [{"record": {"decision": 1, "decided": [target]}, "state": state(original)}]}
    b = {"id": f"b{seed}", "method": "checkpoint_branch", "ok": True, "config": {"seed": seed},
         "steps": [{"record": forced, "state": state(branch)}]}
    return {"intervention": True, "original": o, "branch": b, "k": 0, "action": ACTION, "decider": None,
            "targets": [target]}


def effects(*pairs):
    (group,) = analysis._intervention_effects(list(pairs), FLAG, "y")
    return group


# ---------------------------------------------------------------- the external case

def test_one_observed_change_of_one_observed_pair_three_missing_and_a_mean_over_one():
    """Originals 0, 0, 0, 0 against 1, missing, missing, missing. Before: "changed 4 of 4, mean difference +1.0",
    with nothing saying that the mean rests on one subject."""
    g = effects(pair([0, 0, 0, 0], [1, None, None, None]))
    assert g["applied"] == 1
    assert g["system"] == {"subjects": 4, "observed_pairs": 1, "changed": 1,
                           "missing": {"original": 0, "branch": 3, "both": 0},
                           "only_original": 0, "only_branch": 0, "mean_difference": 1.0, "mean_n": 1}
    assert g["recipients"] == {"subjects": 1, "observed_pairs": 1, "changed": 1,
                               "missing": {"original": 0, "branch": 0, "both": 0},
                               "only_original": 0, "only_branch": 0, "mean_difference": 1.0, "mean_n": 1}
    assert g["peers"] == {"subjects": 3, "observed_pairs": 0, "changed": 0,
                          "missing": {"original": 0, "branch": 3, "both": 0},
                          "only_original": 0, "only_branch": 0, "mean_difference": None, "mean_n": 0}


def test_a_pair_with_a_missing_outcome_is_never_a_change():
    for original, branch, side in (([0, None], [1, 1], "original"), ([0, 1], [1, None], "branch"),
                                   ([0, None], [1, None], "both")):
        s = effects(pair(original, branch))["system"]
        assert (s["subjects"], s["observed_pairs"], s["changed"]) == (2, 1, 1)
        assert s["missing"] == {k: int(k == side) for k in ("original", "branch", "both")}
        assert (s["mean_difference"], s["mean_n"]) == (1.0, 1)


def test_the_counts_of_a_part_add_up():
    g = effects(pair([0, 0, 1, None, None], [1, 0, None, 1, None]), pair([0, 1], [0, 1], seed=2))
    for part in ("recipients", "peers", "system"):
        c = g[part]
        assert c["subjects"] == c["observed_pairs"] + sum(c["missing"].values())
        assert c["changed"] <= c["observed_pairs"] and c["mean_n"] <= c["observed_pairs"]
    assert g["system"]["subjects"] == g["recipients"]["subjects"] + g["peers"]["subjects"] == 7
    assert g["system"]["observed_pairs"] == 4 and g["system"]["changed"] == 1


# ---------------------------------------------------------------- subjects on one side only

def test_a_subject_that_exists_only_in_the_branch_is_reported_not_omitted():
    g = effects(pair({"p0": 0, "p1": 0}, {"p0": 1, "p1": 0, "p9": 1}))
    assert g["system"]["subjects"] == 2 and g["system"]["only_branch"] == 1 and g["system"]["only_original"] == 0
    assert g["peers"]["only_branch"] == 1 and g["recipients"]["only_branch"] == 0
    assert (g["system"]["observed_pairs"], g["system"]["changed"], g["system"]["mean_n"]) == (2, 1, 2)


def test_a_subject_that_exists_only_in_the_original_is_reported_and_not_paired():
    g = effects(pair({"p0": 0, "p1": 0, "p2": 1}, {"p0": 1, "p1": 0}))
    assert g["system"]["subjects"] == 2 and g["system"]["only_original"] == 1 and g["system"]["only_branch"] == 0
    assert (g["system"]["observed_pairs"], g["system"]["changed"]) == (2, 1)


# ---------------------------------------------------------------- unchanged where nothing is missing

def test_complete_pairs_give_the_counts_and_the_mean_of_before():
    g = effects(pair([0, 0, 1, 1], [1, 0, 1, 0]))
    assert (g["system"]["subjects"], g["system"]["changed"], g["system"]["mean_difference"]) == (4, 2, 0.0)
    assert (g["recipients"]["subjects"], g["recipients"]["changed"], g["recipients"]["mean_difference"]) == (1, 1, 1.0)
    assert g["system"]["observed_pairs"] == g["system"]["mean_n"] == 4


# ---------------------------------------------------------------- what is shown

def summary(group):
    return {"experiment": "e", "scenario": {"module": "m", "name": "m", "version": "1"}, "engine": {}, "worlds": 1,
            "complete": 1, "incomplete": 0, "checks": [], "outcomes": [], "interventions": [group]}


def test_the_report_states_the_denominators():
    g = effects(pair([0, 0, 0, 0], [1, None, None, None]))
    text = "\n".join(analysis.intervention_lines([g], "checkpoint"))
    assert "1 of 1 observed pairs changed" in text and "3 of 4 pairs missing an outcome" in text
    assert "mean 1.0 (n = 1)" in text
    assert "4 of 4" not in text


def test_the_report_says_when_subjects_are_on_one_side_only():
    g = effects(pair({"p0": 0, "p1": 0}, {"p0": 1, "p1": 0, "p9": 1}))
    text = "\n".join(analysis.intervention_lines([g], "checkpoint"))
    assert "1 only in the branch" in text


# ---------------------------------------------------------------- a row without role information

def row(decided, role, decided_roles=None):
    o = {"id": "w", "agent": "A", "ok": True, "role": role, "moments": 2, "first_run_moments": 2,
         "steps": [{"record": {"decision": n + 1, "decided": keys}, "state": None} for n, keys in enumerate(decided)]}
    if decided_roles is not None:
        o["decided_roles"] = decided_roles
    return o


def test_without_recorded_roles_no_decider_is_taken_for_the_compared_role():
    two_roles = [["nurse:n1/p1", "doctor:d1/p1"], ["doctor:d1/p1"]]
    assert role_targets(row(two_roles, "doctor"), 0, "doctor", "all") == []
    assert role_targets(row(two_roles, "doctor", [["nurse", "doctor"], ["doctor"]]), 0, "doctor", "all") == \
        ["doctor:d1/p1"]


def test_a_scenario_with_one_role_and_no_compared_role_is_read_as_before():
    assert role_targets(row([["p1", "p2"], ["p1"]], None), 0, None, "all") == ["p1", "p2"]
    assert role_targets(row([["p1", "p2"], ["p1"]], None), 0, None, "first") == ["p1"]


def test_the_request_is_withheld_with_its_reason():
    withheld = []
    o = row([["nurse:n1/p1", "doctor:d1/p1"], ["doctor:d1/p1"]], "doctor")
    jobs = intervention_jobs([o], Interventions(of_agents=["A"], depths=[0.5], actions=[copy.deepcopy(ACTION)],
                                                decider="all"), withheld=withheld)
    assert jobs == [] and len(withheld) == 1
    assert "records no roles of its deciders" in withheld[0]["reason"]
