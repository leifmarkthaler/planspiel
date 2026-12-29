"""Answer contracts for model agents (0.5.5): what a model agent's answer must look like, per role, and the
static checks before anything is submitted.

- The two older built-ins without ACTIONS (illness_x, illness_y) get the versioned local contract
  `legacy-actions/1`. Scripted behaviour and their `validate` are unchanged; the contract applies to model
  decisions only.
- A schema refusal (the contract), the kernel's adjudication (`validate`: invalid -> wait one hour, with the
  reason) and default application (an omitted `hours`) are three different things, tested apart.
- The five declaration states are told apart. No declaration is never "anything goes" for a model agent.
- A conditional (`when`) form is refused for model agents: no equivalent rewrite is proven, and no field is
  dropped to make it sendable.
- Gleitzeit's public `decisions.preflight`, with the selector string, judges whether a form and the settings can
  be sent faithfully on the model backend's route - before submission for a static form, per item for the
  actual form an item carries.

Schema validity below is the contract read as JSON Schema (draft 2020-12, `jsonschema`). The validation that
governs a model decision is Gleitzeit's, in the decision body of a later step; these tests fix the contract it
will receive."""
import json

import pytest
from jsonschema import Draft202012Validator

from gleitzeit import decisions
from planspiel import contracts, workflow
from planspiel.actions import check as form_check
from planspiel.experiment import Experiment
from planspiel.scenarios import load

OLLAMA, OPENAI = "ollama:qwen3:4b", "openai:lab/team/model"


def schema_valid(schema, answer):
    return Draft202012Validator(schema).is_valid(answer)


def adjudicate(engine, answer, seed=7):
    """The kernel's adjudication of an answer at the first decision of a world (scripted and model alike)."""
    state = engine.initial_state(seed)
    pid = sorted(state["pending"])[0]
    return engine.validate(state, pid, answer)


# ---------------------------------------------------------------- legacy-actions/1

# (answer, schema valid?, applied action, problem category or None)
ILLNESS_X = [
    ({"action": "wait"}, True, {"action": "wait", "hours": 4}, None),                 # default applied (reassess_h)
    ({"action": "wait", "hours": 4}, True, {"action": "wait", "hours": 4}, None),
    ({"action": "wait", "hours": 1.5}, True, {"action": "wait", "hours": 1}, None),    # normalised: 1.5 -> 1
    ({"action": "wait", "hours": 2.0}, True, {"action": "wait", "hours": 2}, None),
    ({"action": "wait", "hours": True}, False, {"action": "wait", "hours": 1}, None),  # tightening: model route only
    ({"action": "wait", "hours": 0}, False, {"action": "wait", "hours": 1}, "invalid_parameter"),
    ({"action": "wait", "hours": 13}, False, {"action": "wait", "hours": 1}, "invalid_parameter"),
    ({"action": "wait", "hours": "4"}, False, {"action": "wait", "hours": 1}, "invalid_parameter"),
    ({"action": "wait", "hours": 4, "note": "x"}, False, {"action": "wait", "hours": 4}, None),   # extra key
    ({"action": "order_scan_2", "hours": 3}, False, {"action": "order_scan_2"}, None),       # hours with another action
    ({"action": "order_scan_2"}, True, {"action": "order_scan_2"}, None),
    ({"action": "fly"}, False, {"action": "wait", "hours": 1}, "unknown"),
    ({}, False, {"action": "wait", "hours": 1}, "unparseable"),
]
ILLNESS_Y = [
    ({"action": "wait"}, True, {"action": "wait", "hours": 1}, None),                 # default applied (1)
    ({"action": "wait", "hours": 3}, True, {"action": "wait", "hours": 3}, None),
    ({"action": "wait", "hours": 1.5}, False, {"action": "wait", "hours": 1}, "invalid_parameter"),
    ({"action": "wait", "hours": 2.0}, True, {"action": "wait", "hours": 1}, "invalid_parameter"),  # schema-valid,
    ({"action": "wait", "hours": True}, False, {"action": "wait", "hours": 1}, "invalid_parameter"),  # kernel-invalid
    ({"action": "wait", "hours": 0}, False, {"action": "wait", "hours": 1}, "invalid_parameter"),
    ({"action": "wait", "hours": 13}, False, {"action": "wait", "hours": 1}, "invalid_parameter"),
    ({"action": "wait", "hours": 3, "note": "x"}, False, {"action": "wait", "hours": 3}, None),
    ({"action": "order_test_1", "hours": 3}, False, {"action": "order_test_1"}, None),
    ({"action": "order_test_1"}, True, {"action": "order_test_1"}, None),
    ({"action": "fly"}, False, {"action": "wait", "hours": 1}, "unknown"),
    ({}, False, {"action": "wait", "hours": 1}, "unparseable"),
]


@pytest.mark.parametrize("scenario,table", [("illness_x", ILLNESS_X), ("illness_y", ILLNESS_Y)])
def test_legacy_contract_schema_kernel_and_defaults_apart(scenario, table):
    engine = load(scenario)
    c = contracts.contract(engine, "patient")
    assert c["name"] == "legacy-actions/1" and c["static"]
    for answer, valid, applied, category in table:
        assert schema_valid(c["schema"], answer) is valid, (scenario, answer)
        got, problem = adjudicate(engine, answer)
        assert got == applied, (scenario, answer, got)
        assert (problem or {}).get("category") == category, (scenario, answer, problem)


def test_legacy_contract_shape():
    for scenario, hours in (("illness_x", "number"), ("illness_y", "integer")):
        engine = load(scenario)
        schema = contracts.contract(engine, "patient")["schema"]
        assert schema["type"] == "object" and len(schema["anyOf"]) == 2
        wait, other = schema["anyOf"]
        assert wait["properties"]["hours"]["type"] == hours and wait["required"] == ["action"]
        assert sorted(other["properties"]["action"]["enum"]) == sorted(n for n in engine.ACTION_NAMES if n != "wait")
        assert wait["additionalProperties"] is False and other["additionalProperties"] is False


def test_scripted_behaviour_and_validators_are_unchanged():
    """The contract is for model decisions: validate() and the scripted policies do not see it."""
    for scenario in ("illness_x", "illness_y"):
        engine = load(scenario)
        assert getattr(engine, "ACTIONS", None) is None
        state = engine.initial_state(7)
        pid = sorted(state["pending"])[0]
        assert form_check(engine, state, pid, {"anything": 1}) == ({"anything": 1}, None)   # pass-through, as 0.5.4


# ---------------------------------------------------------------- the five declaration states and Q13

@pytest.fixture
def stubs(tmp_path, monkeypatch):
    """Scenario modules that copy a packaged scenario and change only its ACTIONS."""
    monkeypatch.syspath_prepend(str(tmp_path))
    single = "from planspiel.scenarios.illness_y import *\nfrom planspiel.scenarios.illness_y import prompt\n"
    cast = "from planspiel.scenarios.triage_desk import *\nfrom planspiel.scenarios.triage_desk import prompt\n"
    files = {
        "stub_none": single + "ACTIONS = None\n",
        "stub_empty": single + "ACTIONS = {}\n",
        "stub_no_fields": single + "ACTIONS = {'patient': {}}\n",
        "stub_optional": single + "ACTIONS = {'patient': {'note': {'type': 'str', 'optional': True}}}\n",
        "stub_conditional": single + ("ACTIONS = {'patient': {'action': {'enum': ['wait', 'discharge']},\n"
                                      "  'hours': {'type': 'int', 'min': 1, 'max': 12, 'when': {'action': 'wait'}}}}\n"),
        "stub_other_role": cast + ("from planspiel.scenarios.triage_desk import ACTIONS as _A\n"
                                   "ACTIONS = {'triage': _A['triage']}\n"),
    }
    for name, text in files.items():
        (tmp_path / f"{name}.py").write_text(text)
    return {name: load(name) for name in files}


def test_the_declaration_states_are_told_apart(stubs):
    assert contracts.declaration_state(stubs["stub_none"], "patient") == "none"
    assert contracts.declaration_state(stubs["stub_empty"], "patient") == "empty"
    assert contracts.declaration_state(stubs["stub_other_role"], "doctor") == "other-roles"
    assert contracts.declaration_state(stubs["stub_other_role"], "triage") == "declared"
    assert contracts.declaration_state(stubs["stub_no_fields"], "patient") == "no-fields"
    assert contracts.declaration_state(stubs["stub_optional"], "patient") == "declared"
    assert contracts.declaration_state(load("illness_x"), "patient") == "none"


@pytest.mark.parametrize("name,role,reason", [
    ("stub_none", "patient", "declares no ACTIONS"),
    ("stub_empty", "patient", "ACTIONS is empty"),
    ("stub_other_role", "doctor", "declares no action form for role 'doctor'"),
    ("stub_no_fields", "patient", "no fields"),
    ("stub_conditional", "patient", "conditional"),
])
def test_no_arbitrary_model_actions(stubs, name, role, reason):
    with pytest.raises(contracts.ContractRefused, match=reason):
        contracts.contract(stubs[name], role)
    for selector in (OLLAMA, OPENAI):
        assert reason in contracts.admission_problem(stubs[name], role, selector)


def test_an_all_optional_form_accepts_the_empty_answer(stubs):
    c = contracts.contract(stubs["stub_optional"], "patient")
    assert c["name"] == "declared" and c["static"]
    assert schema_valid(c["schema"], {}) and schema_valid(c["schema"], {"note": "x"})
    assert not schema_valid(c["schema"], {"other": 1})
    assert contracts.admission_problem(stubs["stub_optional"], "patient", OLLAMA) is None


def test_a_conditional_form_is_refused_without_dropping_fields(stubs):
    """Q13: no rewrite - the refusal names the field; Gleitzeit could not send the form either."""
    engine = stubs["stub_conditional"]
    with pytest.raises(contracts.ContractRefused) as e:
        contracts.contract(engine, "patient")
    assert "'hours'" in str(e.value)
    from planspiel.actions import json_schema
    state = engine.initial_state(7)
    unsendable = json_schema(engine, state, sorted(state["pending"])[0])
    assert "allOf" in unsendable                                         # the released form is unchanged
    with pytest.raises(decisions.RequestRefused):
        decisions.preflight(OLLAMA, unsendable, {"think": False})


def test_scripted_controls_on_the_stubs_keep_their_released_behaviour(stubs):
    """The released actions.check per state (recorded on v0.5.4): scripted agents are not affected."""
    def chk(name, answer):
        engine = stubs[name]
        state = engine.initial_state(7)
        return form_check(engine, state, sorted(state["pending"])[0], answer)
    assert chk("stub_none", "anything") == ("anything", None)
    assert chk("stub_empty", {"x": 1}) == ({"x": 1}, None)
    assert chk("stub_no_fields", {}) == ({}, None)
    assert chk("stub_no_fields", {"x": 1})[1] is not None
    assert chk("stub_optional", {}) == ({}, None)


# ---------------------------------------------------------------- preflight per route

def test_static_forms_are_preflighted_on_their_route():
    for scenario in ("illness_x", "illness_y", "triage_desk", "long_term_monitoring"):
        engine = load(scenario)
        from planspiel.scenarios import deciding
        for role in deciding(engine):
            for selector in (OLLAMA, OPENAI):
                assert contracts.admission_problem(engine, role, selector) is None, (scenario, role, selector)


@pytest.mark.parametrize("selector,options,reason", [
    (OLLAMA, {"max_tokens": 5}, "max_tokens"),             # the other route's setting: refused, not translated
    (OPENAI, {OPENAI: {"num_predict": 5}}, "num_predict"),  # S4: at the selector's level - flat never reaches it
    (OLLAMA, {"temperature": True}, "temperature"),        # true is not a number
])
def test_settings_are_judged_by_gleitzeit_for_the_route(selector, options, reason):
    problem = contracts.admission_problem(load("illness_x"), "patient", selector, options)
    assert problem and reason in problem
    with pytest.raises(decisions.RequestRefused) as e:
        decisions.preflight(selector, contracts.contract(load("illness_x"), "patient")["schema"],
                            contracts.route_options(selector, options))
    assert str(e.value) in problem


def test_the_ollama_route_sends_think_false_explicitly():
    assert contracts.route_options(OLLAMA, None) == {"think": False}
    assert contracts.route_options(OLLAMA, {"temperature": 0}) == {"temperature": 0, "think": False}
    assert contracts.route_options(OPENAI, {"temperature": 0}) is None          # S4: flat is for Ollama roles only
    assert contracts.route_options(OPENAI, {OPENAI: {"temperature": 0}}) == {"temperature": 0}


def test_a_scenario_without_a_prompt_is_admitted_as_in_0_5_4():
    """Not an S2 check: a model agent on a scenario without prompt() is admitted statically, as in 0.5.4 (Studio
    plans such experiments), and fails when its first prompt task runs. Its declared form is still judged."""
    assert contracts.admission_problem(load("causal_reference"), "patient", OLLAMA) is None


def test_per_item_forms_before_inference():
    """The actual form each due item carries, judged per item - over the items of a scripted world."""
    from planspiel import core
    from planspiel.scenarios import pending_items, policies
    for scenario in ("triage_desk", "long_term_monitoring"):
        engine = load(scenario)
        state = engine.initial_state(3)
        seen = 0
        for _ in range(6):
            if state["done"]:
                break
            obs = {k: engine.observe(state, k) for k in state["pending"]}
            for item in pending_items(engine, obs, state):
                assert contracts.item_problem(engine, item, OLLAMA) is None
                seen += 1
            def first_policy(key):
                own = policies(engine, core.who(key, engine)["role"])
                return own[sorted(own)[0]]
            acts = {k: first_policy(k)(o) for k, o in obs.items()}
            state, _, _ = core.step(state, acts, engine)
        assert seen > 0
    bad = {"actor": "p1", "role": "patient", "observation": {},
           "answer": {"schema": {"type": "object", "properties": {"a": {"type": "string"}},
                                 "patternProperties": {"^x": {}}}}}
    assert "patternProperties" in contracts.item_problem(load("triage_desk"), bad, OLLAMA)


# ---------------------------------------------------------------- entry points: no submission on a refusal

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


def test_the_default_cli_is_unchanged(submissions, monkeypatch):
    calls = []
    monkeypatch.setattr(contracts, "admission_problem", lambda *a, **k: calls.append(a))
    with pytest.raises(Submitted):
        workflow.main([])                                  # illness_x, scripted scan_now
    assert calls == [] and len(submissions) == 1
    assert "decide" in json.dumps(submissions[0]) and "ollama" not in json.dumps(submissions[0])


@pytest.mark.parametrize("scenario", ["illness_x", "illness_y"])
def test_the_model_route_uses_the_contract(scenario, submissions, monkeypatch):
    seen = []
    real = contracts.admission_problem
    monkeypatch.setattr(contracts, "admission_problem", lambda *a, **k: seen.append(a) or real(*a, **k))
    with pytest.raises(Submitted):
        workflow.main(["--scenario", scenario, "--agent", OLLAMA])
    assert seen and seen[0][2] == OLLAMA and len(submissions) == 1


def test_static_refusals_submit_nothing(stubs, submissions):
    with pytest.raises(SystemExit, match="conditional"):
        workflow.main(["--scenario", "stub_conditional", "--agent", OLLAMA])
    with pytest.raises(SystemExit, match="declares no ACTIONS"):
        workflow.main(["--scenario", "stub_none", "--agent", OLLAMA])
    with pytest.raises(SystemExit, match="max_tokens"):
        workflow.main(["--agent", OLLAMA, "--options", '{"max_tokens": 5}'])
    with pytest.raises(ValueError, match="conditional"):
        workflow.encounter.to_dict(7, OLLAMA, scenario="stub_conditional")
    assert submissions == []


def test_experiments_admit_model_agents_through_the_contract(stubs):
    assert Experiment(name="e", scenario="illness_y", seeds=[1], agents=["scan_all", OLLAMA]).agents
    with pytest.raises(ValueError, match="max_tokens"):
        Experiment(name="e", scenario="illness_x", seeds=[1], agents=["scan_now", OLLAMA],
                   options={"max_tokens": 5})
    with pytest.raises(ValueError, match="declares no action form for role 'doctor'"):
        Experiment(name="e", scenario="stub_other_role", seeds=[1], role="triage", agents=["by_pain", OLLAMA],
                   cast={"doctor": OLLAMA})
