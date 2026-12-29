"""Model admission (0.5.5): every role a model agent serves, the settings it is given, and compatibility with
0.5.4's agent names.

- A single model selector for a scenario with several deciding roles serves every one of them: each role's answer
  contract and the known settings are checked before submission - never the first role only. In an explicit cast
  only the roles given to a model agent are checked; a scripted role needs no model contract. Informants (roles
  that do not decide) are not checked.
- The settings are known before the world's state is: they are checked on the selector's route before submission
  even when the action form depends on the state (enum_from). Only the form itself waits for the item.
- Model settings are a JSON object: any other value is refused before anything is converted or defaulted.
- 0.5.4 compatibility: the same model on both sides of a switch stays an accepted experiment agent, and a
  scripted policy declared with a colon in its name stays a scripted policy. A name that is both a declared policy
  and a valid model selector is refused as ambiguous - nothing is guessed, and an invalid or unavailable model is
  never run as a script."""
import copy
import json
import sys
import types

import pytest

from gleitzeit import decisions
from sources import recorded  # noqa: E402  (a checkpoint's verified source, 0.5.5 S5)
from planspiel import branch, contracts, core, workflow
from planspiel.experiment import Experiment, _model_roles, deterministic
from planspiel.scenarios import cast, deciding, load, pending_items, policies

MODEL = "ollama:m"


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
        fn()
        return "accepted"
    except Submitted:
        return "submit"
    except (ValueError, SystemExit):
        return "refused"


def module(monkeypatch, name, source, actions=None, roles_reversed=False, **attrs):
    """A scenario module copied from a packaged one, with its ACTIONS (and optionally its role order) changed."""
    src = load(source)
    engine = types.ModuleType(name)
    for k in dir(src):
        if not k.startswith("_"):
            setattr(engine, k, getattr(src, k))
    engine.POLICIES = copy.deepcopy(getattr(src, "POLICIES", None) or __import__(
        src.__name__ + "_policies", fromlist=["POLICIES"]).POLICIES)
    if actions is not None:
        engine.ACTIONS = actions
    if roles_reversed:
        engine.ROLES = dict(reversed(list(engine.ROLES.items())))
    for k, v in attrs.items():
        setattr(engine, k, v)
    monkeypatch.setitem(sys.modules, name, engine)
    return engine


# ---------------------------------------------------------------- every role the model serves

def triage_variant(monkeypatch, kind, reverse):
    actions = copy.deepcopy(load("triage_desk").ACTIONS)
    if kind == "missing":
        del actions["doctor"]
    elif kind == "empty":
        actions["doctor"] = {}
    elif kind == "conditional":
        actions["doctor"]["note"] = {"type": "str", "when": {"disposition": "admit"}}
    return module(monkeypatch, f"adm_triage_{kind}_{int(reverse)}", "triage_desk", actions, roles_reversed=reverse)


@pytest.mark.parametrize("reverse", [False, True], ids=["triage-first", "doctor-first"])
@pytest.mark.parametrize("kind", ["complete", "missing", "empty", "conditional"])
def test_a_shared_selector_is_checked_for_every_role(monkeypatch, submissions, kind, reverse):
    engine = triage_variant(monkeypatch, kind, reverse)
    name = engine.__name__
    assert set(deciding(engine)) == {"triage", "doctor"}
    state = engine.initial_state(3, patients=1)
    state, _, _ = core.step(state, {state["pending"][0]: {"category": "urgent"}}, engine)   # the doctor is due next
    got = [
        outcome(lambda: workflow.encounter.to_dict(3, MODEL, scenario=name)),                 # initial graph
        outcome(lambda: branch.encounter_from.to_dict(state, MODEL, "parent", state["decisions"],
                                                      core.digest(state), scenario=name, source=recorded(state, "parent"))),    # resumed graph
        outcome(lambda: workflow.main(["--scenario", name, "--agent", MODEL])),              # command line
        outcome(lambda: workflow.run_world(3, MODEL, scenario=name)),                          # run_world
        outcome(lambda: workflow.run_world(3, {"triage": "by_pain", "doctor": MODEL}, scenario=name)),
        outcome(lambda: Experiment(name="e", scenario=name, seeds=[1], role="triage", agents=["by_pain"],
                                   cast={"doctor": MODEL})),
        outcome(lambda: cast(engine, {"triage": "by_pain", "doctor": MODEL})),
        outcome(lambda: workflow.run_world(3, {"triage": MODEL, "doctor": "by_exam"}, scenario=name)),
    ]
    if kind == "complete":                                     # a valid shared selector stays usable
        assert got == ["accepted", "accepted", "submit", "submit", "submit", "accepted", "accepted", "submit"]
    else:                                                      # whichever role comes first
        assert got[:6] == ["refused"] * 6
        assert got[7] == "submit"                              # a scripted doctor needs no model contract
    if kind != "complete":
        assert len(submissions) == 1                           # only the run with a scripted doctor submitted


def test_the_reason_names_the_role_without_a_contract(monkeypatch):
    engine = triage_variant(monkeypatch, "missing", False)
    problems = workflow.model_problems(MODEL, engine.__name__)
    assert problems and all("doctor" in p for p in problems) and not any("'triage'" in p for p in problems)


def test_informants_are_not_checked(monkeypatch):
    """A role that answers but does not decide is not served by the model agent."""
    engine = triage_variant(monkeypatch, "complete", False)
    roles = copy.deepcopy(engine.ROLES)
    roles["parent"] = {**next(iter(roles.values())), "decides": False}
    engine.ROLES = roles
    assert "parent" not in deciding(engine)
    assert workflow.model_problems(MODEL, engine.__name__) == []


def test_the_decision_body_is_built_from_s3_on():
    """At AC1 this test asserted that no decision-body task existed yet (that step's scope). From S3 on, the body
    exists: a model map per role and gz.model_decision's steps; the 0.5.4 reader is gone."""
    definition = json.dumps(workflow.encounter.to_dict(3, MODEL, scenario="triage_desk"))
    for marker in ("_request", "_check", "agent-", "model-", "prompt-", "form-", "bind-"):
        assert marker in definition, marker
    assert "read_action" not in definition


# ---------------------------------------------------------------- known settings, whatever the form

def choice_variant(monkeypatch, dynamic):
    spec = {"enum_from": "choices"} if dynamic else {"enum": ["wait", "discharge"]}
    return module(monkeypatch, f"adm_choice_{int(dynamic)}", "illness_x",
                  {"patient": {"action": spec}}, choices=lambda state, key, field: ["wait", "discharge"])


SETTINGS = [
    (None, True), ({}, True), ({"temperature": 0}, True), ({"num_predict": 5}, True),
    ({"max_tokens": 5}, False),                    # the other route's setting
    ({"temperature": True}, False),                # a boolean is not a number
]


@pytest.mark.parametrize("dynamic", [False, True], ids=["literal-choices", "enum_from"])
@pytest.mark.parametrize("options,ok", SETTINGS, ids=[json.dumps(s[0]) for s in SETTINGS])
def test_known_settings_are_checked_before_submission(monkeypatch, submissions, dynamic, options, ok):
    engine = choice_variant(monkeypatch, dynamic)
    name = engine.__name__
    got = [
        outcome(lambda: Experiment(name="e", scenario=name, seeds=[1], agents=["scan_now", MODEL], options=options)),
        outcome(lambda: workflow.encounter.to_dict(7, MODEL, options=options, scenario=name)),
        outcome(lambda: workflow.main(["--scenario", name, "--agent", MODEL]
                                      + (["--options", json.dumps(options)] if options is not None else []))),
        outcome(lambda: workflow.run_world(7, MODEL, options=options, scenario=name)),
    ]
    assert got == (["accepted", "accepted", "submit", "submit"] if ok else ["refused"] * 4)


@pytest.mark.parametrize("dynamic", [False, True], ids=["literal-choices", "enum_from"])
def test_a_wrong_route_setting_is_refused_at_the_helper(monkeypatch, dynamic):
    engine = choice_variant(monkeypatch, dynamic)
    hosted = "openai:local/team/model"
    problem = contracts.admission_problem(engine, "patient", hosted, {hosted: {"num_predict": 5}})
    assert problem and "num_predict" in problem
    assert contracts.admission_problem(engine, "patient", hosted, {hosted: {"max_tokens": 5}}) is None
    # S4: the flat form is Ollama's - not sent to this role, so not refused for it; an OpenAI name in it is refused
    assert contracts.admission_problem(engine, "patient", hosted, {"num_predict": 5}) is None
    assert "max_tokens" in contracts.admission_problem(engine, "patient", hosted, {"max_tokens": 5})


def test_the_state_dependent_form_stays_intact_and_waits_for_the_item(monkeypatch):
    engine = choice_variant(monkeypatch, True)
    c = contracts.contract(engine, "patient")
    assert c["static"] is False and c["schema"] is None
    state = engine.initial_state(7)
    item = pending_items(engine, {k: engine.observe(state, k) for k in state["pending"]}, state)[0]
    assert item["answer"]["schema"]["properties"]["action"]["enum"] == ["wait", "discharge"]
    assert contracts.item_problem(engine, item, MODEL) is None
    assert "max_tokens" in contracts.item_problem(engine, item, MODEL, {"max_tokens": 5})


@pytest.mark.parametrize("options", [False, 0, [], [["temperature", 0.0]], "temperature"],
                         ids=["false", "zero", "empty-array", "pairs", "string"])
def test_settings_must_be_an_object(monkeypatch, submissions, options):
    with pytest.raises(ValueError, match="JSON object"):
        contracts.route_options(MODEL, options)
    got = [
        outcome(lambda: Experiment(name="e", scenario="illness_x", seeds=[1], agents=["scan_now", MODEL],
                                   options=options)),
        outcome(lambda: workflow.encounter.to_dict(7, MODEL, options=options)),
        outcome(lambda: workflow.main(["--agent", MODEL, "--options", json.dumps(options)])),
        outcome(lambda: workflow.run_world(7, MODEL, options=options)),
    ]
    assert got == ["refused"] * 4 and submissions == []


@pytest.mark.parametrize("options", [None, {}, {"temperature": 0, "seed": 1}])
def test_omitted_empty_and_valid_settings_keep_working(submissions, options):
    assert outcome(lambda: workflow.run_world(7, MODEL, options=options)) == "submit"
    assert contracts.route_options(MODEL, options) == {**(options or {}), "think": False}


def test_openai_compatible_execution_reaches_submission(submissions):
    """0.5.5 S3: the OpenAI-compatible route runs through gz.model_decision (declined before S3)."""
    assert outcome(lambda: workflow.run_world(7, "openai:local/team/model")) == "submit"
    assert outcome(lambda: workflow.run_world(7, "openai:/team/model")) == "refused"      # still no identity


# ---------------------------------------------------------------- compatibility with 0.5.4

def test_the_same_model_switch_is_an_experiment_agent_again():
    spec = "ollama:qwen3>ollama:qwen3@3"
    assert Experiment(name="e", scenario="illness_x", seeds=[1], agents=["scan_now", spec]).agents[-1] == spec
    with pytest.raises(ValueError, match="between two models"):
        Experiment(name="e", scenario="illness_x", seeds=[1], agents=["scan_now", "ollama:qwen3>ollama:new@3"])
    with pytest.raises(ValueError, match="unknown agents"):              # as in 0.5.4: switches come from branching
        Experiment(name="e", scenario="illness_x", seeds=[1], agents=["scan_now", "scan_now>no_scan@3"])


@pytest.fixture
def colon_policy(monkeypatch):
    # a declared form, so that a model agent is admissible beside the scripted ones (a renamed copy of
    # illness_x is not one of the two built-ins under legacy-actions/1)
    engine = module(monkeypatch, "adm_colon", "illness_x",
                    {"patient": {"action": {"enum": ["wait", "discharge", "order_scan_2"]}}})
    engine.POLICIES["team:wait"] = lambda observation: {"action": "wait"}
    return engine


def test_a_declared_scripted_name_with_a_colon_stays_scripted(colon_policy, submissions):
    name = colon_policy.__name__
    assert Experiment(name="e", scenario=name, seeds=[1], agents=["scan_now", "team:wait"]).agents[-1] == "team:wait"
    assert cast(colon_policy, "team:wait") == {"patient": "team:wait"}
    definition = json.dumps(workflow.encounter.to_dict(7, "team:wait", scenario=name))
    assert "ollama" not in definition and '"decide' in definition
    assert outcome(lambda: workflow.run_world(7, "team:wait", scenario=name)) == "submit"
    assert outcome(lambda: workflow.main(["--scenario", name, "--agent", "team:wait"])) == "submit"
    scripted = set(policies(colon_policy))
    assert deterministic("team:wait", scripted)                       # repeatability as in 0.5.4
    assert deterministic("team:wait>scan_now@2", scripted)


def test_role_counts_keep_a_colon_policy_scripted(colon_policy):
    exp = Experiment(name="e", scenario=colon_policy.__name__, seeds=[1], agents=["scan_now", "team:wait", MODEL])
    assert [_model_roles(exp, a) for a in exp.agents] == [0, 0, 1]


def test_an_undeclared_colon_name_is_never_a_script(colon_policy):
    """No fallback: a name that is neither a declared policy nor a valid selector is refused with Gleitzeit's reason."""
    with pytest.raises(ValueError, match="the provider is never guessed"):
        Experiment(name="e", scenario=colon_policy.__name__, seeds=[1], agents=["scan_now", "team:other"])
    with pytest.raises(decisions.RequestRefused):
        decisions.parse_selector("team:other")


def test_a_name_that_is_both_a_policy_and_a_selector_is_refused(monkeypatch):
    engine = module(monkeypatch, "adm_conflict", "illness_x")
    engine.POLICIES["ollama:qwen3"] = lambda observation: {"action": "wait"}
    with pytest.raises(ValueError, match="both a declared scripted policy and a model selector"):
        Experiment(name="e", scenario=engine.__name__, seeds=[1], agents=["scan_now", "ollama:qwen3"])
    with pytest.raises(ValueError, match="both a declared scripted policy and a model selector"):
        workflow.encounter.to_dict(7, "ollama:qwen3", scenario=engine.__name__)
