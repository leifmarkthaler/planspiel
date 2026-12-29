"""The accepted forms of an agent (0.5.5): a shared agent name (a string) or an explicit dict {role: agent} - an
ordinary dict subclass (OrderedDict) included. Any other representation (UserDict, ChainMap, MappingProxyType, ...)
is refused with a clear error before the cast is expanded or submitted, on every path. The entries checked are the
entries expanded: both read the dict itself (dict.keys / dict.items), never a subclass's overrides."""
import types
from collections import ChainMap, OrderedDict, UserDict

import pytest

from sources import recorded  # noqa: E402  (a checkpoint's verified source, 0.5.5 S5)
from planspiel import branch, core, workflow
from planspiel.scenarios import load

TRIAGE = "triage_desk"
WORLD = {"patients": 1, "spacing_min": 0, "doctors": 1}
INCOMPLETE = {"triage": "ollama:triage-urgent"}
COMPLETE = {"triage": "ollama:triage-urgent", "doctor": "by_exam"}


class Submitted(Exception):
    pass


@pytest.fixture
def submissions(monkeypatch):
    seen = []

    async def submit(self, definition, *a, **k):
        seen.append(definition)
        raise Submitted(definition.get("name"))
    from gleitzeit.client import GleitzeitClient
    monkeypatch.setattr(GleitzeitClient, "submit_workflow", submit)
    return seen


def outcome(fn):
    try:
        out = fn()
        return ("accepted", out)
    except Submitted:
        return ("submit", None)
    except (ValueError, TypeError, SystemExit) as e:
        return (f"refused: {type(e).__name__}: {e}", None)


def state():
    return load(TRIAGE).initial_state(0, **WORLD)


def paths(agent, scenario=TRIAGE, world=WORLD, st=None):
    st = st if st is not None else load(scenario).initial_state(0, **world)
    return {
        "encounter definition": lambda: workflow.encounter.to_dict(0, agent, scenario=scenario, world=world),
        "encounter submission": lambda: workflow.encounter.run(0, agent, scenario=scenario, world=world,
                                                               api_url="http://127.0.0.1:9"),
        "encounter_from definition": lambda: branch.encounter_from.to_dict(st, agent, "p", 0, core.digest(st),
                                                                          scenario=scenario, source=recorded(st, "p")),
        "encounter_from submission": lambda: branch.encounter_from.run(st, agent, "p", 0, core.digest(st),
                                                                      scenario=scenario, api_url="http://127.0.0.1:9", source=recorded(st, "p")),
        "run_world": lambda: workflow.run_world(0, agent, scenario=scenario, world=world),
    }


WRAPPERS = {
    "UserDict": UserDict,
    "ChainMap": lambda d: ChainMap(dict(d)),
    "MappingProxyType": lambda d: types.MappingProxyType(dict(d)),
}


@pytest.mark.parametrize("wrapper", sorted(WRAPPERS))
@pytest.mark.parametrize("cast", [INCOMPLETE, COMPLETE, {}], ids=["incomplete", "complete", "empty"])
def test_other_representations_are_refused_on_every_path(submissions, wrapper, cast):
    agent = WRAPPERS[wrapper](cast)
    got = {name: outcome(fn)[0] for name, fn in paths(agent).items()}
    for name, result in got.items():
        assert result.startswith("refused") and "dict" in result and type(agent).__name__ in result, (name, result)
    assert submissions == []


@pytest.mark.parametrize("cast,role", [
    ({}, "missing"),
    ({**COMPLETE, "nurse": "by_exam"}, "'nurse'"),
    ({**COMPLETE, "companion": "by_pain"}, "'companion'"),
    (INCOMPLETE, "'doctor'"),
])
@pytest.mark.parametrize("kind", [dict, OrderedDict], ids=["dict", "OrderedDict"])
def test_dicts_keep_their_role_messages(submissions, cast, role, kind):
    got = {name: outcome(fn)[0] for name, fn in paths(kind(cast)).items()}
    for name, result in got.items():
        assert result.startswith("refused") and role in result, (name, result)
    assert submissions == []


@pytest.mark.parametrize("kind", [dict, OrderedDict], ids=["dict", "OrderedDict"])
def test_a_complete_dict_runs(submissions, kind):
    got = {name: outcome(fn)[0] for name, fn in paths(kind(COMPLETE)).items()}
    assert got == {"encounter definition": "accepted", "encounter submission": "submit",
                   "encounter_from definition": "accepted", "encounter_from submission": "submit",
                   "run_world": "submit"}


class HidesARole(dict):
    """A dict subclass whose items() and keys() hide the doctor: the dict itself is complete."""
    def items(self):
        return [(k, v) for k, v in dict.items(self) if k != "doctor"]

    def keys(self):
        return [k for k in dict.keys(self) if k != "doctor"]


class AddsARole(dict):
    """A dict subclass whose items() and keys() add a role the dict itself does not hold: the dict is incomplete."""
    def items(self):
        return list(dict.items(self)) + [("doctor", "by_exam")]

    def keys(self):
        return list(dict.keys(self)) + ["doctor"]


def roles_in(definition):
    text = repr(definition)
    return {role for role in ("triage", "doctor") if f"-{role}" in text or f"_{role}" in text}


def test_the_entries_checked_are_the_entries_expanded(submissions):
    complete = outcome(lambda: workflow.encounter.to_dict(0, HidesARole(COMPLETE), scenario=TRIAGE, world=WORLD))
    assert complete[0] == "accepted"
    assert roles_in(complete[1]) == {"triage", "doctor"}         # both roles expanded, as both were checked
    incomplete = outcome(lambda: workflow.encounter.to_dict(0, AddsARole(INCOMPLETE), scenario=TRIAGE, world=WORLD))
    assert incomplete[0].startswith("refused") and "'doctor'" in incomplete[0]


def test_the_shared_form_and_role_free_worlds_are_unchanged(submissions):
    for agent in ("by_pain", "ollama:triage-urgent"):
        got = {name: outcome(fn)[0] for name, fn in paths(agent).items()}
        assert set(got.values()) <= {"accepted", "submit"}, (agent, got)
    import sys
    sys.path.insert(0, __file__.rsplit("/", 1)[0] + "/reference")
    st = load("roles_world_cast").initial_state(1)
    nobody_due = {name: outcome(fn)[0] for name, fn in paths(OrderedDict(triage="first", doctor="ollama:choice-a"),
                                                             "roles_world_cast", {"subjects": 1}, st).items()}
    assert set(nobody_due.values()) <= {"accepted", "submit"}, nobody_due
    assert outcome(lambda: workflow.encounter.to_dict(1, "none", scenario="exposure_reference"))[0] == "accepted"
