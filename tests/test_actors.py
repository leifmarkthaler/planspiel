"""Actors with roles (core.who, scenarios.ROLES) - and an example scenario
with several roles (scenarios/triage_desk.py) through the kernel, the
checks, the leakage measure and the experiment description."""

import pytest
from pydantic import ValidationError

from planspiel import core
from planspiel.checks import casts, check_scenario
from planspiel.experiment import Experiment
from planspiel.scenarios import cast, cauda_equina, deciding, hidden, policies, roles
from planspiel.scenarios import triage_desk as td

CAST = {"triage": policies(td, "triage")["by_pain"], "doctor": policies(td, "doctor")["by_exam"]}


def test_decision_keys():
    assert core.who("dispatcher:desk1/c37") == {"role": "dispatcher", "actor": "desk1", "subject": "c37"}
    assert core.who("hospital:klinikum") == {"role": "hospital", "actor": "klinikum", "subject": None}
    assert core.who("p1") == {"role": "patient", "actor": "p1", "subject": "p1"}          # one role: itself
    assert core.who("p1", td)["role"] == "triage"                                        # the first of ROLES


def test_one_role_scenarios_are_the_special_case():
    assert roles(cauda_equina) == {"patient": {"doc": "the patient's own decider"}}
    assert deciding(cauda_equina) == ["patient"] and cast(cauda_equina, "scan_first") == {"patient": "scan_first"}
    assert deciding(td) == ["triage", "doctor"]                                           # the companion decides nothing


@pytest.mark.parametrize("agent,match", [("by_pain", "per role"), ({"triage": "by_pain"}, "missing"),
                                         ({"triage": "a", "doctor": "b", "companion": "c"}, "not roles")])
def test_a_cast_must_name_every_deciding_role(agent, match):
    with pytest.raises(ValueError, match=match):
        cast(td, agent)


def test_a_world_with_several_roles_runs_and_plays_back():
    start = td.initial_state(3, patients=6, spacing_min=0, doctors=2)
    final, records = core.run(start, CAST, td)
    assert final["done"] and final["end"] == "all patients discharged"
    roles_seen = {core.who(k, td)["role"] for r in records for k in r["decided"]}
    assert roles_seen == {"triage", "doctor"}
    assert core.digest(core.playback(start, records, td)) == core.digest(final)
    assert td.invariants(final) == []
    with pytest.raises(KeyError, match="no agent for role"):
        core.run(start, {"triage": CAST["triage"]}, td)


def test_the_hidden_truth_is_the_subjects():
    s = td.initial_state(3, patients=2, spacing_min=0)
    key = s["pending"][0]
    assert hidden(td, s, key) == s["patients"][core.who(key, td)["subject"]]["hidden"]
    assert hidden(td, s, "hospital:klinikum") == {}                                      # about nobody


def test_each_role_sees_its_own_view():
    final, records = core.run(td.initial_state(5, patients=4, spacing_min=0), CAST, td)
    start = td.initial_state(5, patients=4, spacing_min=0)
    triage_obs = td.observe(start, start["pending"][0])
    assert "pain_score" in triage_obs and "exam" not in triage_obs
    doctor_key = next(k for r in records for k in r["decided"] if k.startswith("doctor:"))
    assert doctor_key.startswith("doctor:d")


def test_the_example_passes_every_check_per_role():
    details = {}
    result = check_scenario(td, range(15), [{}, {"patients": 8, "spacing_min": 0, "doctors": 2}], details=details)
    assert all(not v for v in result.values()), result
    assert {f["role"] for f in details["information"]} == {"triage", "doctor"}
    assert len(casts(td)) == 4                                                           # 2 x 2 scripted


def test_the_companion_can_be_heard():
    s = td.initial_state(4, patients=1)
    key = s["pending"][0]
    nxt, _, record = core.step(s, {key: {"category": "urgent"}}, td, {key: {"said": ["since lunch"]}})
    assert record["inputs"] == {key: {"said": ["since lunch"]}}
    assert nxt["patients"]["p1"]["heard"] == ["since lunch"]
    assert set(core.informants(s, td)[key]) == {"worried", "since_hours"}


def test_an_experiment_compares_one_role_with_the_others_cast():
    e = Experiment.model_validate({"name": "x", "scenario": "triage_desk", "seeds": [0], "role": "triage",
                                   "agents": ["by_pain", "all_urgent"], "cast": {"doctor": "by_exam"}})
    assert e.cast_of("all_urgent") == {"doctor": "by_exam", "triage": "all_urgent"}
    one = Experiment.model_validate({"name": "x", "scenario": "cauda_equina", "seeds": [0], "agents": ["scan_first"]})
    assert one.role == "patient" and one.cast_of("scan_first") == "scan_first"         # unchanged for one role


@pytest.mark.parametrize("bad", [
    {"role": None, "cast": {}},                                     # several roles decide: name the compared one
    {"cast": {}},                                                   # the doctor needs an agent
    {"cast": {"doctor": "by_pain"}},                                # a triage policy is no doctor's
    {"agents": ["by_exam"]},                                        # nor the other way round
    {"role": "companion", "cast": {"triage": "by_pain", "doctor": "by_exam"}},   # the companion decides nothing
])
def test_a_wrong_cast_is_refused(bad):
    base = {"name": "x", "scenario": "triage_desk", "seeds": [0], "role": "triage", "agents": ["by_pain"],
            "cast": {"doctor": "by_exam"}}
    with pytest.raises(ValidationError):
        Experiment.model_validate({**base, **bad})


def test_leakage_is_measured_per_role():
    pytest.importorskip("sklearn")
    from planspiel import leakage
    res = leakage.leakage(td, range(60), [{"patients": 8, "spacing_min": 0, "doctors": 2}], keys=["severity"])
    assert {r["role"] for r in res["results"]} == {"triage", "doctor"}
