"""S6 · the assigned agent at collection (G-1). The step task does not receive the cast, so it cannot know which agent was assigned; the due
result carries each item's effective agent (a switch A>B@k resolved, an intervention's forced action), and the
completeness check compares it with the recorded decision: a scripted decision must name that policy, a forced one
that action, a model one that selector. A script replaced by another policy or a forced action - or the reverse -
stops the check; matching scripts and forced actions, legal switches, shared and cast maps pass. Fixtures: the
packaged task functions; the decision task is given another agent than the due item names (an injected fault)."""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
from planspiel import trajectory, workflow  # noqa: E402
from planspiel.identity import compatibility  # noqa: E402
from planspiel.scenarios import load  # noqa: E402

EXP = compatibility()
CAUSAL = "causal_reference"
FORCE = 'do:{"treat": true}'


def shared_segment(assigned, used):
    state = workflow.admit.fn(3, CAUSAL, {"patients": 2}, expected=EXP)
    due = workflow.due.fn(state, None, assigned, expected=EXP)
    (item,) = due
    d = workflow.decide.fn({**copy.deepcopy(item), "agent": used}, CAUSAL, expected=EXP)
    step = workflow.advance.fn(copy.deepcopy(state), [[copy.deepcopy(d)]], expected=EXP, roles=[None])
    results = {"admit": state, "due#1": due, "decide#1[0]": d, "advance#1": step, "course": copy.deepcopy(step)}
    tasks = {k: {"task_id": str(i), "status": "completed", "name": k} for i, k in enumerate(results)}
    return [{"run": "t", "results": results, "tasks": tasks, "status": "completed_with_warnings",
             "state": step["state"]}]


@pytest.mark.parametrize("assigned, used, ok", [
    ("treat_none", "treat_none", True),
    (FORCE, FORCE, True),
    ("treat_none", "treat_all", False),
    ("treat_none", FORCE, False),
    (FORCE, "treat_none", False),
    ("treat_none>treat_all@0", "treat_all", True),          # a legal switch: the effective agent at decision 1
    ("treat_none>treat_all@0", "treat_none", False),
], ids=["matching script", "matching forced", "another policy", "a forced action for a script",
        "a script for a forced action", "a legal switch", "the switch's earlier policy"])
def test_the_recorded_agent_is_the_assigned_one_on_a_shared_map(assigned, used, ok):
    v = trajectory.check(shared_segment(assigned, used), load(CAUSAL), CAUSAL, allow_prefix=True)
    assert v["ok"] is ok, v


def cast_segment(triage_used):
    name = "triage_desk"
    state = workflow.admit.fn(0, name, {"patients": 2, "spacing_min": 0}, expected=EXP)
    from planspiel import names
    parts, results = [], {"admit": state}
    for role, agent in (("doctor", "by_exam"), ("triage", "by_pain")):
        due = workflow.due.fn(state, role, agent, expected=EXP)
        results[f"{names.due(role, True)}#1"] = due
        ds = []
        for j, item in enumerate(due):
            used = triage_used if role == "triage" and j == 0 else item["agent"]
            d = workflow.decide.fn({**copy.deepcopy(item), "agent": used}, name, expected=EXP)
            results[f"{names.scripted_map(role, True)}#1[{j}]"] = d
            ds.append(d)
        parts.append(ds)
    step = workflow.advance.fn(copy.deepcopy(state), parts, expected=EXP, roles=["doctor", "triage"])
    results.update({"advance#1": step, "course": copy.deepcopy(step)})
    tasks = {k: {"task_id": str(i), "status": "completed", "name": k} for i, k in enumerate(results)}
    return [{"run": "t", "results": results, "tasks": tasks, "status": "completed_with_warnings",
             "state": step["state"]}]


@pytest.mark.parametrize("used, ok", [("by_pain", True), ("all_urgent", False),
                                      ('do:{"category": "immediate"}', False)],
                         ids=["the cast's policy", "another declared policy", "a forced action"])
def test_the_recorded_agent_is_the_casts_in_a_cast_map(used, ok):
    v = trajectory.check(cast_segment(used), load("triage_desk"), "triage_desk", allow_prefix=True)
    assert v["ok"] is ok, v


def test_an_unknown_policy_is_a_named_refusal_at_the_step():
    state = workflow.admit.fn(3, CAUSAL, {"patients": 2}, expected=EXP)
    (item,) = workflow.due.fn(state, None, "treat_none", expected=EXP)
    d = workflow.decide.fn(copy.deepcopy(item), CAUSAL, expected=EXP)
    d["provenance"]["policy"] = "no_such_policy"
    with pytest.raises(ValueError, match="Planspiel adjudication refusal"):
        workflow.advance.fn(copy.deepcopy(state), [[d]], expected=EXP, roles=[None])
