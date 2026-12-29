"""S6 · the exact actor join before reduction. The engine
task (workflow.advance) receives the moment's decision records, one list per map. Before anything is reduced to
actions, the expected decision keys are derived from the pre-step state - not from the lists being checked - and
exactly one correctly bound record per key is required: its actor the key, its role the map's role, its moment the
step's moment, its observation the one the pre-step state gives. A missing, duplicate, extra, swapped or stale record
stops the step - nothing is committed, the pre-step state stays the last verified boundary (the initial state on a
first-moment failure). Fixtures: the packaged task functions (admit, due, decide, resume) build the records; a test
then removes, repeats, swaps or alters them - an injected fault, not a run."""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))
import adjudication_desk  # noqa: E402,F401
import roles_world_cast  # noqa: E402,F401

from sources import recorded  # noqa: E402
from planspiel import branch, core, workflow  # noqa: E402

DESK = "adjudication_desk"


def start(subjects=2):
    return workflow.admit.fn(0, DESK, {"subjects": subjects})


def records(previous, agent="step", role="clerk"):
    return [workflow.decide.fn(i, DESK) for i in workflow.due.fn(previous, role, agent)]


def refused(previous, parts, roles=None):
    with pytest.raises(ValueError, match="Planspiel adjudication refusal") as caught:
        workflow.advance.fn(previous, parts, None, roles)
    return str(caught.value)


def restored(subjects=2):
    """A restored start after the first moment (resume), as a continuation's first task gives it."""
    s0 = start(subjects)
    after = workflow.advance.fn(s0, [records(s0)])
    state = after["state"]
    origin = branch.lineage.fn("run-0", state["decisions"], core.digest(state), "step", "continuation",
                               recorded(state, "run-0"))
    return branch.resume.fn(state, origin, DESK)


PATHS = {"initial": start, "restored": restored}


@pytest.mark.parametrize("path", PATHS)
def test_one_record_per_key_commits_the_step(path):
    p = PATHS[path]()
    out = workflow.advance.fn(p, [records(p)])
    assert out["record"]["decided"] == sorted(p["state"]["pending"])


FAULTS = {
    "missing": lambda ds, p: ds[:1],
    "duplicate": lambda ds, p: ds + [copy.deepcopy(ds[0])],
    "extra": lambda ds, p: ds + [{**copy.deepcopy(ds[0]), "actor": "clerk:desk/s9",
                                  "provenance": {**ds[0]["provenance"], "actor": "clerk:desk/s9"}}],
    "swapped": lambda ds, p: [{**ds[0], "actor": ds[1]["actor"]}, {**ds[1], "actor": ds[0]["actor"]}],
    "stale moment": lambda ds, p: [{**ds[0], "provenance": {**ds[0]["provenance"],
                                                            "moment": ds[0]["provenance"]["moment"] - 1}}] + ds[1:],
    "wrong role": lambda ds, p: [{**ds[0], "provenance": {**ds[0]["provenance"], "role": "auditor"}}] + ds[1:],
    "no provenance": lambda ds, p: [{k: v for k, v in ds[0].items() if k != "provenance"}] + ds[1:],
}


@pytest.mark.parametrize("fault", list(FAULTS))
@pytest.mark.parametrize("path", PATHS)
def test_a_record_that_does_not_join_stops_the_step(path, fault):
    p = PATHS[path]()
    before = copy.deepcopy(p)
    why = refused(p, [FAULTS[fault](records(p), p)])
    assert p == before                                   # nothing committed: the pre-step state is the boundary
    assert why


def test_one_actor_with_several_subjects_is_joined_by_the_full_key():
    p = start(3)
    ds = records(p)
    assert len({core.who(d["actor"], adjudication_desk)["actor"] for d in ds}) == 1 and len(ds) == 3
    workflow.advance.fn(p, [ds])
    refused(p, [ds[:2]])                                 # one subject of the actor left out


def cast_start():
    return workflow.admit.fn(1, "roles_world_cast", {"subjects": 2})


def cast_parts(previous, drop=None):
    parts = []
    for role in ("doctor", "triage"):                    # the course's sorted role order
        items = workflow.due.fn(previous, role, "first")
        ds = [workflow.decide.fn(i, "roles_world_cast") for i in items if i["actor"] != drop]
        parts.append(ds)
    return parts


def test_a_mixed_cast_with_an_empty_map_joins_and_an_actor_dropped_everywhere_fails():
    p = cast_start()
    parts = cast_parts(p)
    assert [] in parts                                    # one role has nobody due at this moment
    workflow.advance.fn(p, parts, None, ["doctor", "triage"])        # the course passes each map's role
    due = p["state"]["pending"][0]
    refused(p, cast_parts(p, drop=due), ["doctor", "triage"])        # dropped from every routed list


def test_a_record_routed_to_the_other_roles_map_fails():
    p = cast_start()
    parts = cast_parts(p)
    full = [x for x in parts if x]
    refused(p, [[], full[0]] if parts[0] else [full[0], []], ["doctor", "triage"])


def test_an_observation_that_is_not_the_pre_step_one_fails():
    """Recomputed from the pre-step state by checked_decisions, before the step: refused, nothing committed."""
    p = start()
    before = copy.deepcopy(p)
    ds = records(p)
    ds[0]["provenance"]["observation_sha256"] = "sha256:" + "0" * 64
    with pytest.raises(ValueError, match="Planspiel provenance refusal.*observation"):
        workflow.advance.fn(p, [ds], None, ["clerk"])
    assert p == before


def test_a_first_moment_failure_leaves_the_initial_state_as_the_boundary():
    p = start()
    initial = copy.deepcopy(p["state"])
    refused(p, [records(p)[:1]])
    assert p["state"] == initial and p["state"]["decisions"] == 0
