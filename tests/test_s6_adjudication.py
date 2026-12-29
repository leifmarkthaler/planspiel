"""S6 · adjudication. Gleitzeit's
status governs: an accepted decision gives its proposal, a rejected one null - sent once, its text never read. For
each key and moment four fields are recorded apart: the original proposal (Gleitzeit's, or none), the adjudication
input (what the engine received: the proposal or null), the applied action (the scenario's, with its defaults and
normalisation) and the reason (the scenario's, and the rejection's stage and reason - both kept when both exist). The
scenario's consequence applies exactly once. Fixtures: decision records as Gleitzeit's gz.model_decision returns them
(status, proposal, rejection, hashes), bound by the packaged bind task and adjudicated by the packaged advance task."""
import hashlib
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
import adjudication_desk  # noqa: E402,F401

from planspiel import core, provenance, workflow  # noqa: E402
from planspiel.scenarios import load  # noqa: E402

DESK = "adjudication_desk"
MODEL = "ollama:qwen-synthetic:1b"


def decision(engine, item, status, proposal=None, rejection=None, readings=None):
    """A Gleitzeit decision record for `item` - its prompt hash the one the pre-step state rebuilds."""
    h = hashlib.sha256(provenance.request_text(engine, item).encode()).hexdigest()
    return {"status": status, "proposal": proposal, "rejection": rejection, "decision_id": f"run/{item['actor']}",
            "model": {"provider": "ollama", "identity": MODEL, "model": "qwen-synthetic:1b"},
            "hashes": {"prompt_sha256": h, "schema_sha256": "s", "answer_sha256": "a"},
            "readings": readings or {}, "reader": "strict-v1"}


def adjudicate(world, answers, scenario=DESK, role="clerk"):
    """answers: per due key, ("accepted", proposal) or ("rejected", stage) - the moment's model records, adjudicated."""
    engine = load(scenario)
    prev = workflow.admit.fn(0, scenario, world)
    items = workflow.due.fn(prev, role, MODEL)
    ds = []
    for item in items:
        status, value = answers[item["actor"]]
        if status == "accepted":
            d = decision(engine, item, "accepted", proposal=value)
        else:
            d = decision(engine, item, "rejected", rejection={"stage": value, "reason": f"a {value} rejection"},
                         readings={"strict-v1": {"value": {"move": "stop"}}})   # a legal-looking text, never read
        ds.append(workflow.bind.fn(item, d))
    out = workflow.advance.fn(prev, [ds], None, [role])
    return prev, out


def fields(out, key):
    p = out["record"]["agents"][key]
    return p["proposal"], p["adjudication_input"], p["applied_action"], p["reason"]


S1, S2 = "clerk:desk/s1", "clerk:desk/s2"


def test_a_valid_action_is_applied():
    prev, out = adjudicate({"subjects": 2}, {S1: ("accepted", {"move": "go", "steps": 2}),
                                             S2: ("accepted", {"move": "go", "steps": 1})})
    assert fields(out, S1) == ({"move": "go", "steps": 2}, {"move": "go", "steps": 2}, {"move": "go", "steps": 2},
                               {"stage": None, "scenario": None, "rejection": None})
    assert out["state"]["patients"]["s1"]["moved"] == 2


def test_a_default_is_applied_and_kept_apart_from_the_proposal():
    _, out = adjudicate({"subjects": 2}, {S1: ("accepted", {"move": "go"}), S2: ("accepted", {"move": "go"})})
    proposal, given, applied, reason = fields(out, S1)
    assert proposal == given == {"move": "go"} and applied == {"move": "go", "steps": 1} and reason["scenario"] is None


def test_a_legal_action_that_looks_like_a_marker_is_an_action():
    _, out = adjudicate({"subjects": 2}, {S1: ("accepted", {"move": "go", "rejected": True}),
                                          S2: ("accepted", {"move": "go"})})
    proposal, given, applied, reason = fields(out, S1)
    assert applied == {"move": "go", "steps": 1, "rejected": True} and reason == {"stage": None, "scenario": None, "rejection": None}
    assert out["state"]["patients"]["s1"]["marked"] == 1 and out["record"]["agents"][S1]["kind"] == "model"


def test_an_accepted_domain_illegal_proposal_keeps_its_proposal_and_the_scenarios_reason():
    _, out = adjudicate({"subjects": 2, "budget": 1}, {S1: ("accepted", {"move": "go", "steps": 3}),
                                                       S2: ("accepted", {"move": "go"})})
    proposal, given, applied, reason = fields(out, S1)
    assert proposal == given == {"move": "go", "steps": 3}
    assert applied == {"move": "wait"} and reason["scenario"]["category"] == "domain" and reason["rejection"] is None
    assert out["state"]["patients"]["s1"]["waits"] == 1                       # the consequence, once


def test_an_intentional_stop_against_a_rejected_legal_looking_stop():
    _, stop = adjudicate({"subjects": 2}, {S1: ("accepted", {"move": "stop"}), S2: ("accepted", {"move": "go"})})
    _, rej = adjudicate({"subjects": 2}, {S1: ("rejected", "completion"), S2: ("accepted", {"move": "go"})})
    assert stop["state"]["patients"]["s1"]["stopped"] is True
    assert rej["state"]["patients"]["s1"]["stopped"] is False and rej["state"]["patients"]["s1"]["waits"] == 1
    proposal, given, applied, reason = fields(rej, S1)
    assert proposal is None and given is None                                 # null, sent once; the text never read
    assert reason["rejection"] == {"stage": "completion", "reason": "a completion rejection"}
    assert reason["scenario"] is not None                                     # both reasons kept
    assert rej["record"]["agents"][S1]["status"] == "rejected" and stop["record"]["agents"][S1]["status"] == "accepted"


@pytest.mark.parametrize("stage", ["completion", "syntax", "schema"])
def test_a_rejection_is_null_with_one_consequence(stage):
    _, out = adjudicate({"subjects": 2}, {S1: ("rejected", stage), S2: ("accepted", {"move": "go"})})
    proposal, given, applied, reason = fields(out, S1)
    assert proposal is None and given is None and reason["rejection"]["stage"] == stage
    assert out["record"]["proposed_actions"][S1] is None
    p = out["state"]["patients"]["s1"]
    assert (p["waits"], p["moved"], p["stopped"]) == (1, 0, False)            # exactly one consequence


def test_scripted_and_forced_decisions_keep_their_kind_and_record_the_same_fields():
    engine = load(DESK)
    prev = workflow.admit.fn(0, DESK, {"subjects": 2})
    items = workflow.due.fn(prev, "clerk", 'step!0|clerk:desk/s2={"move":"stop"}')
    ds = [workflow.decide.fn(i, DESK) for i in items]
    out = workflow.advance.fn(prev, [ds], None, ["clerk"])
    a, b = out["record"]["agents"][S1], out["record"]["agents"][S2]
    assert (a["kind"], b["kind"]) == ("scripted", "forced")
    assert a["proposal"] is None and a["adjudication_input"] == {"move": "go"} and a["applied_action"] == {"move": "go",
                                                                                                        "steps": 1}
    assert b["adjudication_input"] == {"move": "stop"} and out["state"]["patients"]["s2"]["stopped"] is True


def test_a_normalised_proposal_in_a_built_in():
    """illness_x, legacy-actions/1: proposal 1.5 hours, applied 1 - recorded apart."""
    engine = load("illness_x")
    prev = workflow.admit.fn(4, "illness_x", {"patients": 1})
    (item,) = workflow.due.fn(prev, None, MODEL)
    d = workflow.bind.fn(item, decision(engine, item, "accepted", proposal={"action": "wait", "hours": 1.5}))
    out = workflow.advance.fn(prev, [[d]], None, [None])
    proposal, given, applied, reason = fields(out, item["actor"])
    assert proposal == given == {"action": "wait", "hours": 1.5} and applied == {"action": "wait", "hours": 1}


@pytest.mark.parametrize("scenario, world, consequence", [
    ("illness_x", {"patients": 1}, {"action": "wait", "hours": 1}),
    ("illness_y", {}, {"action": "wait", "hours": 1}),
])
def test_the_built_ins_documented_absent_action_consequence(scenario, world, consequence):
    engine = load(scenario)
    s = engine.initial_state(4, **world)
    _, _, record = core.step(s, {k: None for k in s["pending"]}, engine)
    for k in record["decided"]:
        assert record["applied_actions"][k] == consequence
        assert record["invalid_actions"][k]["category"] == "unparseable"


def test_a_declared_forms_absent_action_applies_nothing_and_says_why():
    engine = load(DESK)
    s = engine.initial_state(0, subjects=1)
    s2, _, record = core.step(s, {k: None for k in s["pending"]}, engine)
    (k,) = record["decided"]
    assert record["applied_actions"][k] is None and record["invalid_actions"][k]
    assert s2["patients"]["s1"]["waits"] == 1                                # the scenario's documented wait, once
