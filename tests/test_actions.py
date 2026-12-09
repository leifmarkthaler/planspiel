"""Action schemas (actions.py): the form of an action, declared once - check,
JSON schema and answer format from the same declaration."""

import types

import pytest

from planspiel import actions, core
from planspiel.scenarios import contract, pending_items
from planspiel.scenarios import triage_desk as td


def dispatch_like():
    """A scenario module with a composite action, a dependent field and choices from the world."""
    m = types.ModuleType("dispatch_like")
    m.ROLES = {"dispatcher": {"doc": "the desk"}}
    m.ACTIONS = {"dispatcher": {
        "care": {"enum": ["outpatient", "inpatient"]},
        "transport": {"enum": ["parents", "ambulance", "air"]},
        "destination": {"enum_from": "hospitals", "doc": "where to"},
        "minutes": {"type": "int", "min": 1, "max": 120, "when": {"transport": "parents"}},
        "note": {"type": "str", "optional": True},
    }}
    m.choices = lambda state, key, name: sorted(state["hospitals"]) if name == "hospitals" else []
    return m


STATE = {"hospitals": {"klinikum": {}, "kreisklinik": {}}}
KEY = "dispatcher:desk1/c1"
GOOD = {"care": "inpatient", "transport": "ambulance", "destination": "klinikum"}


@pytest.mark.parametrize("action,problem", [
    ("ambulance", "not an object"),
    ({**GOOD, "colour": "red"}, "unknown field 'colour'"),
    ({"care": "inpatient", "transport": "ambulance"}, "missing 'destination'"),
    ({**GOOD, "care": "maybe"}, "'care': not one of"),
    ({**GOOD, "destination": "atlantis"}, "'destination': not one of ['klinikum', 'kreisklinik']"),
    ({**GOOD, "transport": "parents"}, "missing 'minutes'"),
    ({**GOOD, "transport": "parents", "minutes": 500}, "'minutes': outside [1, 120]"),
    ({**GOOD, "transport": "parents", "minutes": True}, "'minutes': not int"),
    ({**GOOD, "minutes": 30}, "'minutes' only when"),
])
def test_the_form_is_checked_strictly(action, problem):
    applied, found = actions.check(dispatch_like(), STATE, KEY, action)
    assert applied is None and found.startswith(problem)


def test_a_good_action_passes_as_it_is():
    m = dispatch_like()
    assert actions.check(m, STATE, KEY, GOOD) == (GOOD, None)
    with_note = {**GOOD, "transport": "parents", "minutes": 40, "note": "mother drives"}
    assert actions.check(m, STATE, KEY, with_note) == (with_note, None)


def test_without_a_declaration_nothing_is_checked():
    assert actions.check(types.ModuleType("bare"), STATE, "p1", "anything") == ("anything", None)


def test_schema_and_answer_format_come_from_the_same_declaration():
    m = dispatch_like()
    schema = actions.json_schema(m, STATE, KEY)
    assert schema["required"] == ["care", "transport", "destination"]           # dependent and optional: not
    assert schema["properties"]["destination"]["enum"] == ["klinikum", "kreisklinik"]
    assert schema["properties"]["minutes"] == {"type": "integer", "minimum": 1, "maximum": 120,
                                               "description": "only when {'transport': 'parents'}"}
    assert schema["additionalProperties"] is False
    text = actions.answer_format(m, STATE, KEY)
    assert '"destination": "klinikum" | "kreisklinik" - where to' in text
    assert '"minutes": int from 1 to 120 (only when transport is "parents")' in text


@pytest.mark.parametrize("break_it,problem", [
    (lambda m: m.ACTIONS.update(hospital={"x": {"enum": ["a"]}}), "is not a role"),
    (lambda m: m.ACTIONS["dispatcher"].update(x={"enum": []}), "empty enum"),
    (lambda m: m.ACTIONS["dispatcher"].update(x={"enum": ["a"], "type": "str"}), "exactly one of"),
    (lambda m: m.ACTIONS["dispatcher"].update(x={"type": "date"}), "type one of"),
    (lambda m: m.ACTIONS["dispatcher"].update(x={"enum": ["a"], "colour": 1}), "unknown ['colour']"),
    (lambda m: m.ACTIONS["dispatcher"].update(x={"enum": ["a"], "when": {"y": 1}}), "unknown field 'y'"),
    (lambda m: delattr(m, "choices"), "enum_from needs choices"),
])
def test_a_broken_declaration_is_reported(break_it, problem):
    m = dispatch_like()
    break_it(m)
    assert any(problem in p for p in actions.problems(m))


def test_the_kernel_checks_the_form_before_the_world_rules():
    s = td.initial_state(2, patients=1)
    key = s["pending"][0]
    _, _, record = core.step(s, {key: {"category": "whenever"}}, td)
    assert record["invalid_actions"][key].startswith("'category': not one of")
    assert record["applied_actions"][key] is None
    _, _, record = core.step(s, {key: {"category": "urgent"}}, td)
    assert record["invalid_actions"] == {} and record["applied_actions"][key] == {"category": "urgent"}


def test_the_agents_item_carries_its_answer_format():
    s = td.initial_state(2, patients=1)
    item = pending_items(td, td.observations(s), s)[0]
    assert item["answer"]["schema"]["properties"]["category"]["enum"] == ["immediate", "urgent", "standard"]
    assert '"category": "immediate" | "urgent" | "standard"' in item["answer"]["format"]
    assert "answer" not in pending_items(td, td.observations(s))[0]                # no state given: none


def test_the_example_declaration_is_valid():
    assert actions.problems(td) == [] and contract(td) == []


def test_a_model_answer_is_passed_on_whole_when_the_form_is_declared():
    from planspiel.agents import parse_action
    assert parse_action('Sure: {"category": "standard"}', declared=True) == {"category": "standard"}
    assert parse_action("no idea", declared=True) == "no idea"                    # the kernel: "not an object"
    assert parse_action('{"category": "standard"}') == {}                          # the old shape: action, hours
    assert parse_action('{"action": "wait", "hours": 2, "why": "x"}') == {"action": "wait", "hours": 2}
