"""Settings bound to roles (0.5.5).

`options` is one JSON object with three kinds of key:

    roles: {<role>: {<setting>: value}}       level "role":    the role's own settings
    "<selector>": {<setting>: value}           level "agent":   the agent selector's settings (a key with ':')
    <setting>: value                           level "flat":    the 0.5.4 flat form, for Ollama roles only

For each setting separately, the first level that names it decides: role, agent, flat (Ollama roles), then
Planspiel's default (only think: false, Ollama roles); otherwise the setting is not sent. An explicit null at a
higher level means "not sent" and overrides every lower level, the default included; Gleitzeit omits it from the
wire and records it under request.omitted. An absent key inherits; 0 and false are values. Two different values for
one key at one level (duplicate keys in an experiment file or the command line's JSON) are refused; equal ones are
accepted. Settings are checked by Gleitzeit's public selector parser and decisions.preflight on each role's route
before anything is submitted; nothing is translated, and flat settings never reach an OpenAI-compatible role."""
import json
import sys

import pytest

sys.path.insert(0, __file__.rsplit("/", 1)[0] + "/reference")
sys.path.insert(0, __file__.rsplit("/", 1)[0])
import roles_world  # noqa: E402,F401
from test_decision_body import flat, tok  # noqa: E402

from sources import recorded  # noqa: E402  (a checkpoint's verified source, 0.5.5 S5)
from planspiel import branch, core, workflow  # noqa: E402
try:
    from planspiel import settings  # noqa: E402
except ImportError:        # before S4: every test fails on its own
    settings = None
from planspiel.scenarios import load  # noqa: E402

OLLAMA, HOSTED = "ollama:qwen3:4b", "openai:stack-hosted/syn"
CAST = "roles_world_cast"          # triage and doctor, asked one at a time
TOGETHER = "roles_world_together"  # triage and doctor, asked at the same moment


def sent(options, role, selector):
    return settings.resolve(options, role, selector)["sent"]


def origin(options, role, selector):
    return settings.resolve(options, role, selector)["origin"]


# ---------------------------------------------------------------- each level alone

def test_each_level_alone():
    assert sent({"roles": {"triage": {"temperature": 0.3}}}, "triage", OLLAMA) == {"temperature": 0.3, "think": False}
    assert origin({"roles": {"triage": {"temperature": 0.3}}}, "triage", OLLAMA) == {"temperature": "role",
                                                                                      "think": "default"}
    assert sent({OLLAMA: {"seed": 4}}, "triage", OLLAMA) == {"seed": 4, "think": False}
    assert origin({OLLAMA: {"seed": 4}}, "triage", OLLAMA) == {"seed": "agent", "think": "default"}
    assert sent({"top_k": 5}, "triage", OLLAMA) == {"top_k": 5, "think": False}
    assert origin({"top_k": 5}, "triage", OLLAMA) == {"top_k": "flat", "think": "default"}
    assert sent(None, "triage", OLLAMA) == {"think": False}
    assert origin(None, "triage", OLLAMA) == {"think": "default"}
    assert sent(None, "triage", HOSTED) is None                 # nothing: the provider's own defaults apply
    assert sent({}, "triage", HOSTED) is None


def test_levels_in_combination_one_key_at_a_time():
    options = {"temperature": 0.9, "seed": 1, "top_k": 7,                        # flat
               OLLAMA: {"temperature": 0.5, "seed": 2},                          # agent
               "roles": {"triage": {"temperature": 0.1}}}                        # role
    r = settings.resolve(options, "triage", OLLAMA)
    assert r["sent"] == {"temperature": 0.1, "seed": 2, "top_k": 7, "think": False}
    assert r["origin"] == {"temperature": "role", "seed": "agent", "top_k": "flat", "think": "default"}
    other = settings.resolve(options, "doctor", OLLAMA)                          # no role entry: the agent's
    assert other["sent"] == {"temperature": 0.5, "seed": 2, "top_k": 7, "think": False}


def test_an_explicit_null_is_not_sent_and_overrides_every_lower_level():
    r = settings.resolve({"temperature": 0.9, OLLAMA: {"temperature": 0.5},
                          "roles": {"triage": {"temperature": None, "think": None}}}, "triage", OLLAMA)
    assert r["sent"] == {"temperature": None, "think": None}       # None: Gleitzeit omits it and records it
    assert r["origin"] == {"temperature": "role", "think": "role"}
    assert sent({OLLAMA: {"think": None}}, "triage", OLLAMA) == {"think": None}   # the default suppressed
    assert sent({"think": None}, "triage", OLLAMA) == {"think": None}


def test_absent_null_zero_and_false_are_distinct():
    assert sent({"roles": {"triage": {"temperature": 0}}}, "triage", OLLAMA) == {"temperature": 0, "think": False}
    assert sent({"roles": {"triage": {"think": False}}}, "triage", OLLAMA) == {"think": False}
    assert origin({"roles": {"triage": {"think": False}}}, "triage", OLLAMA) == {"think": "role"}
    assert sent({"roles": {"triage": {"seed": 0}}}, "triage", HOSTED) == {"seed": 0}
    assert sent({"roles": {"triage": {}}}, "triage", HOSTED) is None              # absent: nothing
    assert sent({"roles": {"triage": {"seed": None}}}, "triage", HOSTED) == {"seed": None}


def test_the_legacy_flat_form_for_ollama_roles_unchanged():
    assert sent({"temperature": 0.2}, "patient", OLLAMA) == {"temperature": 0.2, "think": False}
    assert sent({"think": False}, "patient", OLLAMA) == {"think": False}
    assert origin({"think": False}, "patient", OLLAMA) == {"think": "flat"}       # explicit, not the default
    assert sent({"think": True, "temperature": 0}, "patient", OLLAMA) == {"think": True, "temperature": 0}


def test_flat_settings_never_reach_an_openai_compatible_role():
    r = settings.resolve({"temperature": 0.2, "seed": 3}, "triage", HOSTED)
    assert r["sent"] is None and r["not_applied"] == {"flat": ["seed", "temperature"]}
    r = settings.resolve({"temperature": 0.2, HOSTED: {"seed": 3}}, "triage", HOSTED)
    assert r["sent"] == {"seed": 3} and r["not_applied"] == {"flat": ["temperature"]}


def test_a_selector_with_a_slash_as_a_key():
    r = settings.resolve({HOSTED: {"max_tokens": 32}, "openai:other-alias/m-1": {"max_tokens": 64}}, "d", HOSTED)
    assert r["sent"] == {"max_tokens": 32} and r["origin"] == {"max_tokens": "agent"}


# ---------------------------------------------------------------- refusals: containers, types, routes

@pytest.mark.parametrize("options,expect", [
    ([("temperature", 0.1)], "a JSON object"),
    ({"roles": [{"triage": {}}]}, "roles"),
    ({"roles": {"triage": [("seed", 1)]}}, "triage"),
    ({OLLAMA: 0.5}, OLLAMA),
    ({"ollama:": {"seed": 1}}, "selector"),
    ({"openai:no-model": {"seed": 1}}, "selector"),
    ({"roles": {"nurse": {"seed": 1}}}, "'nurse'"),
    ({"roles": {"companion": {"seed": 1}}}, "'companion'"),
])
def test_containers_are_checked_before_anything_is_coerced(options, expect):
    problem = settings.problem(options, "triage_desk")
    assert problem and expect in problem, problem


@pytest.mark.parametrize("options,role,selector,expect", [
    ({"roles": {"triage": {"temperature": "hot"}}}, "triage", OLLAMA, "temperature"),
    ({"roles": {"triage": {"seed": 1.5}}}, "triage", HOSTED, "seed"),
    ({"roles": {"triage": {"think": "no"}}}, "triage", OLLAMA, "think"),
    ({"roles": {"triage": {"num_predict": 5}}}, "triage", HOSTED, "num_predict"),     # Ollama's name, hosted role
    ({"roles": {"doctor": {"max_tokens": 5}}}, "doctor", OLLAMA, "max_tokens"),       # hosted name, Ollama role
    ({HOSTED: {"num_ctx": 512}}, "triage", HOSTED, "num_ctx"),
    ({"max_tokens": 5}, "triage", OLLAMA, "max_tokens"),                              # flat: Ollama's settings
])
def test_wrong_types_and_wrong_route_names_are_refused_on_the_role(options, role, selector, expect):
    from planspiel.contracts import admission_problem
    problem = admission_problem(load(CAST), role, selector, options)
    assert problem and f"option {expect!r}" in problem and selector in problem and f"role {role!r}" in problem, problem


def test_a_wrong_route_setting_is_refused_on_the_role_it_targets_not_on_another():
    from planspiel.contracts import admission_problem
    options = {"roles": {"triage": {"max_tokens": 16}, "doctor": {"num_predict": 16}}}
    assert admission_problem(load(CAST), "triage", HOSTED, options) is None
    assert admission_problem(load(CAST), "doctor", OLLAMA, options) is None
    assert "num_predict" in admission_problem(load(CAST), "doctor", HOSTED, options)


# ---------------------------------------------------------------- one source document, one value per key and level

EXPERIMENT = """\
name: dup
scenario: roles_world_cast
seeds: [1]
role: doctor
agents: ["ollama:choice-a"]
cast: {{triage: first}}
options:
{options}
"""


@pytest.mark.parametrize("block,ok", [
    ("  temperature: 0.1\n  temperature: 0.2", False),
    ("  temperature: 0.1\n  temperature: 0.1", True),
    ("  roles:\n    doctor: {seed: 1, seed: 2}", False),
    ("  roles:\n    doctor: {seed: 1}\n    doctor: {seed: 2}", False),
    ("  roles:\n    doctor: {seed: 1}\n    doctor: {seed: 1}", True),
    ("  'ollama:choice-a': {seed: 1}\n  'ollama:choice-a': {seed: 3}", False),
])
def test_two_values_for_one_key_at_one_level_are_refused(tmp_path, block, ok):
    from planspiel.experiment import read_file
    path = tmp_path / "e.yaml"
    path.write_text(EXPERIMENT.format(options=block))
    if ok:
        assert read_file(str(path))["options"]
    else:
        with pytest.raises(ValueError, match="two different values"):
            read_file(str(path))


def test_the_command_lines_json_refuses_two_values_for_one_key():
    with pytest.raises(ValueError, match="two different values"):
        settings.loads_json('{"temperature": 0.1, "temperature": 0.2}')
    with pytest.raises(ValueError, match="two different values"):
        settings.loads_json('{"roles": {"doctor": {"seed": 1}, "doctor": {"seed": 2}}}')
    assert settings.loads_json('{"temperature": 0.1, "temperature": 0.1}') == {"temperature": 0.1}


# ---------------------------------------------------------------- the graph: per role, both workflows, any order

def requests(definition):
    """{role token: the literal options of its model decision}"""
    return {n[len("agent-"):-len("_request")]: t["params"].get("options")
            for n, _m, t, _p in flat(definition["tasks"]) if n and n.startswith("agent-") and n.endswith("_request")}


def binds(definition):
    """{role token: the resolution its bind task receives} - a literal argument, under inputs.__args__"""
    return {n[len("bind-"):]: t["params"]["inputs"]["__args__"].get("settings")
            for n, _m, t, _p in flat(definition["tasks"]) if n and n.startswith("bind-")}


SEEDS = {"roles": {"triage": {"seed": 1}, "doctor": {"seed": 2}}}


@pytest.mark.parametrize("scenario", [CAST, TOGETHER])
def test_one_selector_two_roles_different_seeds(scenario):
    d = workflow.encounter.to_dict(1, "ollama:choice-a", scenario=scenario, world={"subjects": 1}, options=SEEDS)
    assert requests(d) == {tok("triage"): {"seed": 1, "think": False}, tok("doctor"): {"seed": 2, "think": False}}
    b = binds(d)
    assert b[tok("triage")] == {"selector": "ollama:choice-a", "route": "ollama", "sent": {"seed": 1, "think": False},
                                "origin": {"seed": "role", "think": "default"}, "not_applied": {}}


def test_a_mixed_route_cast_with_a_scripted_partner():
    options = {"temperature": 0.4, HOSTED: {"max_tokens": 32}, "roles": {"triage": {"seed": 9}}}
    d = workflow.encounter.to_dict(1, {"triage": "ollama:choice-a", "doctor": HOSTED}, scenario=CAST,
                                   world={"subjects": 1}, options=options)
    assert requests(d) == {tok("triage"): {"seed": 9, "temperature": 0.4, "think": False},
                           tok("doctor"): {"max_tokens": 32}}
    assert binds(d)[tok("doctor")]["not_applied"] == {"flat": ["temperature"]}
    # S4 B: with triage scripted, its role settings and the flat form would reach no model - only the hosted
    # agent's own settings are given here
    scripted = workflow.encounter.to_dict(1, {"triage": "first", "doctor": HOSTED}, scenario=CAST,
                                          world={"subjects": 1}, options={HOSTED: {"max_tokens": 32}})
    assert requests(scripted) == {tok("doctor"): {"max_tokens": 32}}       # a scripted role sends nothing


def test_role_bindings_do_not_depend_on_input_order():
    a = workflow.encounter.to_dict(1, {"triage": "ollama:choice-a", "doctor": HOSTED}, scenario=TOGETHER,
                                   world={"subjects": 1},
                                   options={"roles": {"triage": {"seed": 1}, "doctor": {"seed": 2}}, HOSTED: {"top_p": 1}})
    b = workflow.encounter.to_dict(1, {"doctor": HOSTED, "triage": "ollama:choice-a"}, scenario=TOGETHER,
                                   world={"subjects": 1},
                                   options={HOSTED: {"top_p": 1}, "roles": {"doctor": {"seed": 2}, "triage": {"seed": 1}}})
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_the_restored_workflow_resolves_the_same():
    st = load(TOGETHER).initial_state(1, subjects=1)
    agent = {"triage": "ollama:choice-a", "doctor": "ollama:choice-a"}
    initial = workflow.encounter.to_dict(1, agent, scenario=TOGETHER, world={"subjects": 1}, options=SEEDS)
    restored = branch.encounter_from.to_dict(st, agent, "p", 0, core.digest(st), scenario=TOGETHER, options=SEEDS, source=recorded(st, "p"))
    assert requests(initial) == requests(restored) and binds(initial) == binds(restored)


def test_the_plan_is_what_the_graph_sends():
    agent = {"triage": "ollama:choice-a", "doctor": HOSTED}
    options = {"seed": 5, "roles": {"doctor": {"seed": None}}}
    plan = settings.plan(agent, CAST, options)
    d = workflow.encounter.to_dict(1, agent, scenario=CAST, world={"subjects": 1}, options=options)
    assert {tok(r): p["sent"] for r, p in plan.items()} == requests(d)
    assert {tok(r): p for r, p in plan.items()} == binds(d)
    assert settings.plan({"triage": "first", "doctor": HOSTED}, CAST, options)["triage"] is None


def test_the_bound_decision_records_the_settings_and_their_origins():
    item = {"actor": "triage:t1/s1"}
    decision = {"status": "accepted", "proposal": {"choice": "a"}, "model": {"identity": OLLAMA}}
    resolution = settings.resolve({"seed": 3}, "triage", OLLAMA)
    out = workflow.bind.fn(item, decision, resolution)
    assert out["provenance"]["settings"] == resolution


# ---------------------------------------------------------------- static refusals submit nothing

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


@pytest.mark.parametrize("options,expect", [
    ({"roles": {"doctor": {"num_predict": 5}}}, ["role 'doctor'", "option 'num_predict'"]),   # Ollama's name, hosted
    ({"roles": {"doctor": {"seed": "x"}}}, ["role 'doctor'", "option 'seed'"]),               # a wrong type
    ({"roles": {"nurse": {"seed": 1}}}, ["'nurse'", "deciding role"]),                       # no such deciding role
    ({"roles": ["doctor"]}, ["roles", "a JSON object"]),                                      # not a container
    ([("seed", 1)], ["options", "a JSON object"]),
])
def test_static_refusals_submit_nothing(submissions, options, expect):
    agent = {"triage": "ollama:choice-a", "doctor": HOSTED}
    st = load(CAST).initial_state(1, subjects=1)
    for fn in (lambda: workflow.encounter.run(1, agent, scenario=CAST, world={"subjects": 1}, options=options,
                                              api_url="http://127.0.0.1:9"),
               lambda: branch.encounter_from.run(st, agent, "p", 0, core.digest(st), scenario=CAST, options=options,
                                                 api_url="http://127.0.0.1:9", source=recorded(st, "p")),
               lambda: workflow.run_world(1, agent, scenario=CAST, world={"subjects": 1}, options=options)):
        with pytest.raises((ValueError, SystemExit)) as e:
            fn()
        assert all(x in str(e.value) for x in expect), str(e.value)
    assert submissions == []


def test_the_command_line_refuses_conflicting_json_before_submission(submissions):
    with pytest.raises((ValueError, SystemExit)):
        workflow.main(["--scenario", "triage_desk", "--agent", "ollama:triage-urgent",
                       "--options", '{"seed": 1, "seed": 2}'])
    assert submissions == []


# ---------------------------------------------------------------- experiments: fixed and varied roles

def experiment(**kw):
    from planspiel.experiment import Experiment
    base = dict(name="s4", scenario=CAST, seeds=[1], worlds={"subjects": [1]}, role="doctor",
                agents=["ollama:choice-a", HOSTED], cast={"triage": "ollama:choice-b"})
    return Experiment(**{**base, **kw})


def test_an_experiment_checks_settings_for_the_varied_and_the_fixed_role():
    experiment(options={"roles": {"triage": {"num_predict": 8}, "doctor": {"seed": 1}}})
    with pytest.raises(ValueError, match="num_predict"):       # the varied role's hosted agent
        experiment(options={"roles": {"doctor": {"num_predict": 8}}})
    with pytest.raises(ValueError, match="max_tokens"):        # the fixed role is Ollama
        experiment(options={"roles": {"triage": {"max_tokens": 8}}})
    with pytest.raises(ValueError, match="nurse"):
        experiment(options={"roles": {"nurse": {"seed": 1}}})
