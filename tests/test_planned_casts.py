"""Casts in planned= (0.5.5, S4 correction 2, item 3). `planned` stays a public argument of encounter and
encounter_from: the caller declares the wider plan its settings were checked against. Every cast in it must pass
the checks the call's own cast passes - the accepted forms, exactly the deciding roles (no missing or extra role, no
informant), valid selectors, and its model roles' admission - before it contributes any eligible model assignment;
an invalid cast refuses the call before anything is built or submitted. The plan must still include the call's own
models. Kept: an experiment's own plan, valid alternative casts."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))

from sources import recorded  # noqa: E402  (a checkpoint's verified source, 0.5.5 S5)
from planspiel import branch, core, workflow  # noqa: E402
from planspiel.scenarios import load  # noqa: E402

CAST = "roles_world_cast"
SCRIPTED = {"triage": "first", "doctor": "first"}
OPTIONS = {"ollama:other": {"seed": 1}}


class Submitted(Exception):
    pass


@pytest.fixture
def submissions(monkeypatch):
    seen = []

    async def submit(self, definition, *a, **k):
        seen.append(definition)
        raise Submitted()
    from gleitzeit.client import GleitzeitClient
    monkeypatch.setattr(GleitzeitClient, "submit_workflow", submit)
    return seen


def outcome(fn):
    try:
        fn()
        return "accepted"
    except Submitted:
        return "submit"
    except (ValueError, SystemExit) as e:
        return f"refused: {e}"


def both(planned, options=OPTIONS, agent=SCRIPTED):
    st = load(CAST).initial_state(1, subjects=1)
    return {
        "initial definition": lambda: workflow.encounter.to_dict(1, agent, scenario=CAST, world={"subjects": 1},
                                                                 options=options, planned=planned),
        "initial submission": lambda: workflow.encounter.run(1, agent, scenario=CAST, world={"subjects": 1},
                                                             options=options, planned=planned,
                                                             api_url="http://127.0.0.1:9"),
        "restored definition": lambda: branch.encounter_from.to_dict(st, agent, "p", 0, core.digest(st), scenario=CAST,
                                                                     options=options, planned=planned, source=recorded(st, "p")),
        "restored submission": lambda: branch.encounter_from.run(st, agent, "p", 0, core.digest(st), scenario=CAST,
                                                                 options=options, planned=planned,
                                                                 api_url="http://127.0.0.1:9", source=recorded(st, "p")),
    }


@pytest.mark.parametrize("extra,why", [
    ({"triage": "vllm:x", "doctor": "ollama:other"}, "vllm:x"),                                 # invalid selector
    ({"doctor": "ollama:other"}, "missing"),                                                    # a missing role
    ({**SCRIPTED, "absent": "ollama:other"}, "absent"),                                         # an extra role
    ({"triage": "first", "doctor": "ollama:other", "absent": "ollama:other"}, "absent"),
    ({"triage": "first", "doctor": "ollama:other", "nurse": "first"}, "nurse"),
    ({"triage": "first", "doctor": "ollama:other "}, "ollama:other "),                          # a broken selector
    ([("doctor", "ollama:other")], "a string) or a dict"),                                      # not a cast
])
def test_an_invalid_planned_cast_refuses_and_contributes_nothing(submissions, extra, why):
    got = {name: outcome(fn) for name, fn in both([SCRIPTED, extra]).items()}
    for name, result in got.items():
        assert result.startswith("refused") and "planned[1]" in result and why in result, (name, result)
    assert submissions == []


def test_the_briefs_example_an_informant_in_an_extra_cast():
    """triage_desk's companion answers, it does not decide: a cast naming it is not a valid cast."""
    st = load("triage_desk").initial_state(0, patients=1, spacing_min=0, doctors=1)
    scripted = {"triage": "by_pain", "doctor": "by_exam"}
    extra = {"triage": "by_pain", "doctor": "ollama:other", "companion": "by_pain"}
    for fn in (lambda: workflow.encounter.to_dict(0, scripted, scenario="triage_desk", options=OPTIONS,
                                                  world={"patients": 1, "spacing_min": 0, "doctors": 1},
                                                  planned=[scripted, extra]),
               lambda: branch.encounter_from.to_dict(st, scripted, "p", 0, core.digest(st), scenario="triage_desk",
                                                     options=OPTIONS, planned=[scripted, extra], source=recorded(st, "p"))):
        result = outcome(fn)
        assert result.startswith("refused") and "planned[1]" in result and "companion" in result, result


def test_without_the_invalid_cast_the_settings_reach_no_model(submissions):
    got = {name: outcome(fn) for name, fn in both([SCRIPTED]).items()}
    for name, result in got.items():
        assert result.startswith("refused") and "options['ollama:other']" in result, (name, result)


def test_a_valid_alternative_cast_still_makes_settings_eligible(submissions):
    got = {name: outcome(fn) for name, fn in both([SCRIPTED, {"triage": "first", "doctor": "ollama:other"}]).items()}
    assert got == {"initial definition": "accepted", "initial submission": "submit",
                   "restored definition": "accepted", "restored submission": "submit"}


def test_the_calls_own_models_must_be_in_the_plan(submissions):
    own = {"triage": "first", "doctor": "ollama:other"}
    got = {name: outcome(fn) for name, fn in both([SCRIPTED], agent=own).items()}
    for name, result in got.items():
        assert result.startswith("refused") and "planned" in result and "this call's own models" in result, result


def test_an_experiments_own_plan_is_kept():
    from planspiel.experiment import Experiment
    e = Experiment(name="p", scenario=CAST, seeds=[1], worlds={"subjects": [1]}, role="doctor",
                   agents=["first", "ollama:other"], cast={"triage": "first"}, options=OPTIONS)
    workflow.encounter.to_dict(1, e.cast_of("first"), None, None, None, e.options, scenario=CAST,
                               world={"subjects": 1}, planned=e.planned_casts())
