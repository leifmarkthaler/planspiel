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


# ---------------------------------------------------------------- the schema accepts what check() accepts

def _schema_ok(schema, action):
    import jsonschema
    return jsonschema.Draft202012Validator(schema).is_valid(action)


@pytest.mark.parametrize("action", [
    GOOD,                                                                    # dependent field absent, not applicable
    {**GOOD, "transport": "parents", "minutes": 30},                         # required and present
    {**GOOD, "transport": "parents", "minutes": 30, "note": "x"},            # optional present
    {**GOOD, "transport": "parents"},                                        # required and missing
    {**GOOD, "minutes": 30},                                                 # forbidden and present
    {"care": "inpatient", "destination": "klinikum", "minutes": 30},         # discriminator missing, field present
    {"care": "inpatient", "destination": "klinikum"},                        # discriminator missing
    {**GOOD, "transport": "parents", "minutes": True},                       # a boolean is no int
    {**GOOD, "transport": "parents", "minutes": 500},
    {**GOOD, "care": "maybe"},
    {**GOOD, "colour": "red"},
])
def test_the_schema_and_check_agree(action):
    """The audit's case: `minutes` required for transport "parents", forbidden
    otherwise - the JSON Schema used to accept either regardless."""
    pytest.importorskip("jsonschema")
    m = dispatch_like()
    schema = actions.json_schema(m, STATE, KEY)
    assert _schema_ok(schema, action) == (actions.check(m, STATE, KEY, action)[1] is None)


def test_an_optional_dependent_field_may_be_left_out_but_not_given_when_it_does_not_apply():
    pytest.importorskip("jsonschema")
    m = dispatch_like()
    m.ACTIONS["dispatcher"]["minutes"]["optional"] = True
    schema = actions.json_schema(m, STATE, KEY)
    for action in ({**GOOD, "transport": "parents"}, {**GOOD, "transport": "parents", "minutes": 5},
                   {**GOOD, "minutes": 5}):
        assert _schema_ok(schema, action) == (actions.check(m, STATE, KEY, action)[1] is None)
    assert actions.check(m, STATE, KEY, {**GOOD, "minutes": 5})[1].startswith("'minutes' only when")


def test_booleans_are_not_numbers_in_enums_and_conditions():
    pytest.importorskip("jsonschema")
    m = types.ModuleType("flags")
    m.ACTIONS = {"patient": {"level": {"enum": [0, 1]},
                             "why": {"type": "str", "when": {"level": 1}}}}
    schema = actions.json_schema(m, {}, "p1")
    for action in ({"level": True}, {"level": 1, "why": "x"}, {"level": 0}, {"level": False},
                   {"level": 1}, {"level": 0, "why": "x"}):
        assert _schema_ok(schema, action) == (actions.check(m, {}, "p1", action)[1] is None), action
    assert actions.check(m, {}, "p1", {"level": True})[1].startswith("'level': not one of")


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_a_non_finite_number_is_refused(value):
    m = types.ModuleType("nums")
    m.ACTIONS = {"patient": {"hours": {"type": "number", "min": 0}}}
    assert actions.check(m, {}, "p1", {"hours": value})[1] == "'hours': not a finite number"
