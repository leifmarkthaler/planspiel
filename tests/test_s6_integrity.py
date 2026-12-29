"""S6 · the decisions the engine task reduces. Before the kernel step,
each joined record must agree with itself: Gleitzeit's typed decision (status accepted or rejected; its id; a
rejection's stage and reason), the provenance beside it (kind, decision id and task, status, proposal, rejection,
prompt hash, observation digest, an integer moment) and the action the engine is to receive - an accepted proposal
exactly (JSON-typed: 1.0 is not 1, true is not 1), null for a rejection, a script's action again from its policy and
the pre-step observation, a forced action its recorded one. Anything else refuses the step before the kernel. What
needs the collected task list - which mapped task produced a record with equal content - is the binding check's
(provenance.binding_problems, S5) and the later verifier's. Fixtures: real Gleitzeit decision records
(decision_record.assemble_v2 via tests/provenance_runs.decide_model), bound by the packaged bind task; a test then
alters one field (an injected fault)."""
import copy
import json
import os
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
sys.path.insert(0, os.path.dirname(__file__))
from provenance_runs import decide_model  # noqa: E402
from roles_world import build  # noqa: E402

from planspiel import core, identity, workflow  # noqa: E402

EXP = identity.compatibility()
SPONDY, SEL = "illness_x", "ollama:six"
PROPOSAL, OTHER = {"action": "wait", "hours": 1}, {"action": "discharge"}


def one(rejected=False):
    a = workflow.admit.fn(3, SPONDY, {"patients": 1})
    (item,) = workflow.due.fn(a, "patient", SEL)
    d = decide_model("r1", "t1", item, SPONDY, SEL, json.dumps(OTHER if rejected else PROPOSAL), rejected)
    if rejected:
        d.update(status="rejected", proposal=None, rejection={"stage": "completion", "reason": "length"})
    bound = json.loads(json.dumps(workflow.bind.fn(item, d)))
    return a, bound


def reduce(a, groups, roles):
    with patch.object(core, "step", wraps=core.step) as step:
        try:
            out = workflow.advance.fn(copy.deepcopy(a), groups, expected=EXP, roles=roles)
        except ValueError as exc:
            assert not step.called, "refused only after the kernel step"
            return "refused", str(exc)
        return "committed", out


def g_p(b):
    return b["decision"], b["provenance"]


ALTER = {
    "another action": lambda b: b.__setitem__("action", copy.deepcopy(OTHER)),
    "no action": lambda b: b.pop("action"),
    "status disagrees": lambda b: g_p(b)[1].__setitem__("status", "rejected" if g_p(b)[1]["status"] == "accepted"
                                                       else "accepted"),
    "no decision": lambda b: b.pop("decision"),
    "no decision id": lambda b: [g_p(b)[0].pop("decision_id"), g_p(b)[1].pop("decision_id"), g_p(b)[1].pop("task")],
    "another decision id": lambda b: g_p(b)[0].__setitem__("decision_id", "other/r42"),
    "relabelled scripted": lambda b: g_p(b)[1].__setitem__("kind", "scripted"),
    "no kind": lambda b: g_p(b)[1].pop("kind"),
    "no observation": lambda b: g_p(b)[1].pop("observation_sha256"),
    "no prompt hash": lambda b: [g_p(b)[1].pop("prompt_sha256"), g_p(b)[0]["hashes"].pop("prompt_sha256")],
    "prompt hashes disagree": lambda b: g_p(b)[0]["hashes"].__setitem__("prompt_sha256", "a" * 64),
    "decision emptied": lambda b: g_p(b)[0].clear(),
    "proposal and rejection both": lambda b: [q.__setitem__("rejection", {"stage": "completion", "reason": "x"})
                                              if g_p(b)[1]["status"] == "accepted" else q.__setitem__("proposal", OTHER)
                                              for q in g_p(b)],
}
ACCEPTED_ONLY = {
    "a boolean for a number": lambda b: b["action"].__setitem__("hours", True),
    "a float for an integer": lambda b: b["action"].__setitem__("hours", 1.0),
}
REJECTED_ONLY = {
    "no stage": lambda b: [q["rejection"].pop("stage") for q in g_p(b)],
    "no reason": lambda b: [q["rejection"].pop("reason") for q in g_p(b)],
    "an unknown stage": lambda b: [q["rejection"].__setitem__("stage", "unknown") for q in g_p(b)],
}


@pytest.mark.parametrize("rejected", [False, True], ids=["accepted", "rejected"])
def test_the_controls_commit(rejected):
    a, b = one(rejected)
    result, out = reduce(a, [[b]], ["patient"])
    assert result == "committed"
    assert out["record"]["applied_actions"]["p1"] == (PROPOSAL if not rejected else {"action": "wait", "hours": 1})
    assert out["record"]["proposed_actions"]["p1"] == (None if rejected else PROPOSAL)


@pytest.mark.parametrize("rejected", [False, True], ids=["accepted", "rejected"])
@pytest.mark.parametrize("change", list(ALTER) + list(ACCEPTED_ONLY) + list(REJECTED_ONLY))
def test_a_record_that_disagrees_with_itself_is_refused_before_the_kernel(rejected, change):
    if (change in ACCEPTED_ONLY and rejected) or (change in REJECTED_ONLY and not rejected):
        pytest.skip("not this case's field")
    a, b = one(rejected)
    {**ALTER, **ACCEPTED_ONLY, **REJECTED_ONLY}[change](b)
    result, why = reduce(a, [[b]], ["patient"])
    assert result == "refused", (change, why if result == "refused" else why["record"]["applied_actions"])


# ---------------------------------------------------------------- scripted and mixed maps, equal content

NAME = "s6_twins"


def twins():
    m = build(NAME, ["blue", "blue_model"], "subject", together=True, simultaneous=True)
    m.observe = lambda state, k: {"role": "common", "subject": "common", "asked": 0}     # equal prompts
    return m


def series(mixed):
    twins()
    pre = workflow.admit.fn(11, NAME, {"subjects": 2}, expected=EXP)
    groups = []
    for role in ("blue", "blue_model"):
        agent = "ollama:z" if mixed and role == "blue" else "second"
        group = []
        for j, item in enumerate(workflow.due.fn(pre, role, agent)):
            if agent == "second":
                group.append(workflow.decide.fn(item, NAME))
            else:                                                                        # equal answers
                group.append(workflow.bind.fn(item, decide_model("r1", f"t{j}", item, NAME, agent, '{"choice":"a"}')))
        groups.append(group)
    return pre, groups


MIXED = {
    "a moment of true": lambda x, y: x["provenance"].__setitem__("moment", True),
    "a moment of 1.0": lambda x, y: x["provenance"].__setitem__("moment", 1.0),
    "no observation": lambda x, y: x["provenance"].pop("observation_sha256"),
    "a tampered action": lambda x, y: x.__setitem__("action", {"choice": "b"}),
    "no status": lambda x, y: x["decision"].pop("status"),
    "no prompt hash": lambda x, y: x["provenance"].pop("prompt_sha256"),
    "another task": lambda x, y: x["provenance"].__setitem__("task", "foreign"),
    "decisions exchanged": lambda x, y: (x.__setitem__("decision", y["decision"]),
                                         y.__setitem__("decision", x["decision"])) and None,
    "one decision twice": lambda x, y: (x.__setitem__("decision", copy.deepcopy(y["decision"])),
                                        x["provenance"].update(task=y["provenance"]["task"],
                                                               decision_id=y["provenance"]["decision_id"])),
    "a rejection instead": lambda x, y: x["decision"].update(status="rejected", proposal=None,
                                                             rejection={"stage": "completion", "reason": "length"}),
}
SCRIPTED = {"a moment of true": MIXED["a moment of true"], "a moment of 1.0": MIXED["a moment of 1.0"],
            "no observation": MIXED["no observation"],
            "a tampered script": lambda x, y: x.__setitem__("action", {"choice": "a"})}


@pytest.mark.parametrize("mixed", [False, True], ids=["scripts", "mixed"])
def test_equal_content_controls_commit(mixed):
    pre, groups = series(mixed)
    assert reduce(pre, groups, ["blue", "blue_model"])[0] == "committed"


@pytest.mark.parametrize("change", list(MIXED))
def test_a_mixed_moment_with_equal_prompts_and_answers(change):
    pre, groups = series(True)
    x, y = groups[0]
    MIXED[change](x, y)
    assert reduce(pre, groups, ["blue", "blue_model"])[0] == "refused", change


@pytest.mark.parametrize("change", list(SCRIPTED))
def test_a_scripted_moment(change):
    pre, groups = series(False)
    x, y = groups[0]
    SCRIPTED[change](x, y)
    assert reduce(pre, groups, ["blue", "blue_model"])[0] == "refused", change


def test_a_full_producer_swap_with_equal_content_needs_the_task_list():
    """Both records' decision, id and task exchanged consistently: at reduction the two are indistinguishable (equal
    prompts, equal answers, each self-consistent) - committed here; the binding check against the collected task list
    detects it (tests/test_provenance.py::test_swapped_tasks_with_identical_content_are_detected)."""
    pre, groups = series(True)
    x, y = groups[0]
    for key in ("decision",):
        x[key], y[key] = y[key], x[key]
    for f in ("task", "decision_id"):
        x["provenance"][f], y["provenance"][f] = y["provenance"][f], x["provenance"][f]
    assert reduce(pre, groups, ["blue", "blue_model"])[0] == "committed"


def test_a_domain_illegal_proposal_is_recorded_with_stage_domain():
    import adjudication_desk  # noqa: F401
    from test_s6_adjudication import adjudicate, fields
    _, out = adjudicate({"subjects": 2, "budget": 1}, {"clerk:desk/s1": ("accepted", {"move": "go", "steps": 3}),
                                                       "clerk:desk/s2": ("accepted", {"move": "go"})})
    assert fields(out, "clerk:desk/s1")[3]["stage"] == "domain"
    assert fields(out, "clerk:desk/s2")[3]["stage"] is None
    _, rej = adjudicate({"subjects": 2}, {"clerk:desk/s1": ("rejected", "schema"),
                                          "clerk:desk/s2": ("accepted", {"move": "go"})})
    assert fields(rej, "clerk:desk/s1")[3]["stage"] == "schema"
