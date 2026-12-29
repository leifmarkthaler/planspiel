"""S6 · observation isolation. An actor's rebuilt request - the
scenario's prompt of its observation plus its declared answer format, as the prompt task sends it and the step
rebuilds it (provenance.request_text) - must not change when another actor's private facts or the hidden truth are
perturbed with the actor's own visible facts held fixed (negative controls); it must change when a visible fact the
prompt uses is changed (positive control). On the packaged triage desk and the neutral adjudication desk."""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
import adjudication_desk  # noqa: E402,F401

from planspiel import provenance  # noqa: E402
from planspiel.scenarios import load, pending_items  # noqa: E402


def request(engine, state, key):
    items = {i["actor"]: i for i in pending_items(engine, {k: engine.observe(state, k) for k in state["pending"]},
                                                  state)}
    return provenance.request_text(engine, items[key])


def triage_state():
    e = load("triage_desk")
    s = e.initial_state(0, patients=2, spacing_min=0)
    assert set(s["pending"]) == {"triage:desk/p1", "triage:desk/p2"}
    return e, s


TRIAGE_NEGATIVE = {
    "another patient's hidden severity": lambda s: s["patients"]["p1"]["hidden"].__setitem__(
        "severity", 2 - s["patients"]["p1"]["hidden"]["severity"]),
    "another patient's private facts": lambda s: s["patients"]["p1"].update(heard=["a private note"], harmed=True),
}


@pytest.mark.parametrize("change", list(TRIAGE_NEGATIVE))
def test_another_patients_private_state_and_truth_do_not_reach_the_request(change):
    e, s = triage_state()
    before = request(e, s, "triage:desk/p2")
    t = copy.deepcopy(s)
    TRIAGE_NEGATIVE[change](t)
    assert e.observe(t, "triage:desk/p2") == e.observe(s, "triage:desk/p2")         # visible facts held fixed
    assert request(e, t, "triage:desk/p2") == before


def test_a_visible_fact_the_prompt_uses_changes_the_request():
    e, s = triage_state()
    before = request(e, s, "triage:desk/p2")
    t = copy.deepcopy(s)
    t["patients"]["p2"]["heard"] = ["it started an hour ago"]                  # what the patient said: visible
    assert request(e, t, "triage:desk/p2") != before


DESK_NEGATIVE = {
    "another subject's private note": lambda s: s["patients"]["s1"].__setitem__("note", "changed"),
    "another subject's hidden luck": lambda s: s["patients"]["s1"]["hidden"].__setitem__("luck", 9),
    "its own hidden luck": lambda s: s["patients"]["s2"]["hidden"].__setitem__("luck", 9),
}


@pytest.mark.parametrize("change", list(DESK_NEGATIVE))
def test_one_actor_with_several_subjects_sees_only_the_keys_own_facts(change):
    e = load("adjudication_desk")
    s = e.initial_state(0, subjects=2)
    before = request(e, s, "clerk:desk/s2")
    t = copy.deepcopy(s)
    DESK_NEGATIVE[change](t)
    assert request(e, t, "clerk:desk/s2") == before


def test_the_desk_positive_control_and_the_answer_format_in_the_request():
    e = load("adjudication_desk")
    s = e.initial_state(0, subjects=2)
    before = request(e, s, "clerk:desk/s2")
    assert "move" in before                                                      # the declared answer format
    t = copy.deepcopy(s)
    t["patients"]["s2"]["left"] = 1
    assert request(e, t, "clerk:desk/s2") != before
