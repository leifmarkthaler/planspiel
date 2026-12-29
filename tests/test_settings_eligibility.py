"""Settings must reach a model (0.5.5, S4 correction B). Before the first submission, `options` is checked against
the whole planned set of assignments - a direct call's own cast (a shared agent included); an experiment's every
varied and fixed assignment and permitted branch alternative. Refused, naming the path:

- a non-empty selector block whose selector no role is assigned in the plan (e.g. a misspelled selector);
- a non-empty role block for a deciding role that a scripted policy decides in every assignment;
- flat settings when no Ollama model is assigned anywhere in the plan.

Unchanged: empty containers, unknown roles, wrong-route settings and invalid values (their own refusals); per-key
precedence, an explicit null over every lower level; a role with nobody due at a moment, an empty model map, a
shared selector; flat settings never sent to an OpenAI-compatible role (not_applied). An experiment's own graphs -
worlds, continuations, branch replays, full reruns - are checked against the experiment's whole plan (`planned`),
never against their own world alone."""
import sys

import pytest

sys.path.insert(0, __file__.rsplit("/", 1)[0] + "/reference")
import roles_world  # noqa: E402,F401

from sources import recorded  # noqa: E402  (a checkpoint's verified source, 0.5.5 S5)
from planspiel import branch, core, settings, workflow  # noqa: E402
from planspiel.scenarios import load  # noqa: E402

CAST = "roles_world_cast"
HOSTED = "openai:stack-hosted/choice-c"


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


def direct_paths(agent, options):
    st = load(CAST).initial_state(1, subjects=1)
    return {
        "encounter definition": lambda: workflow.encounter.to_dict(1, agent, scenario=CAST, world={"subjects": 1},
                                                                   options=options),
        "encounter submission": lambda: workflow.encounter.run(1, agent, scenario=CAST, world={"subjects": 1},
                                                               options=options, api_url="http://127.0.0.1:9"),
        "encounter_from submission": lambda: branch.encounter_from.run(st, agent, "p", 0, core.digest(st),
                                                                      scenario=CAST, options=options,
                                                                      api_url="http://127.0.0.1:9", source=recorded(st, "p")),
        "run_world": lambda: workflow.run_world(1, agent, scenario=CAST, world={"subjects": 1}, options=options),
    }


def outcome(fn):
    try:
        fn()
        return "accepted"
    except Submitted:
        return "submit"
    except (ValueError, SystemExit) as e:
        return f"refused: {e}"


@pytest.mark.parametrize("agent,options,path,hint", [
    ({"triage": "ollama:choice-a", "doctor": "first"}, {"ollama:choise-a": {"seed": 1}},
     "options['ollama:choise-a']", "ollama:choice-a"),                                      # a misspelled selector
    ({"triage": "first", "doctor": "ollama:choice-a"}, {"roles": {"triage": {"seed": 1}}},
     "options.roles.triage", "'doctor'"),                                                   # an always-scripted role
    ({"triage": HOSTED, "doctor": "first"}, {"seed": 1},
     "options (flat", HOSTED),                                                              # flat, no Ollama model
    ("first", {"seed": 1}, "options (flat", "no model"),                                    # shared script
])
def test_settings_that_reach_no_model_are_refused_before_submission(submissions, agent, options, path, hint):
    got = {name: outcome(fn) for name, fn in direct_paths(agent, options).items()}
    for name, result in got.items():
        assert result.startswith("refused") and path in result and hint in result, (name, result)
    assert submissions == []


def test_the_command_line_refuses_settings_that_reach_no_model(submissions):
    with pytest.raises(SystemExit) as e:
        workflow.main(["--scenario", "triage_desk", "--agent", "by_pain", "--options", '{"seed": 1}'])
    assert "flat" in str(e.value)
    assert submissions == []


@pytest.mark.parametrize("agent,options", [
    ({"triage": "ollama:choice-a", "doctor": "first"}, {"roles": {"triage": {}}, "ollama:zzz": {}}),   # empty
    ({"triage": "ollama:choice-a", "doctor": HOSTED}, {"seed": 1, HOSTED: {"max_tokens": 4}}),         # flat: Ollama
    ("ollama:choice-a", {"roles": {"triage": {"seed": 1}, "doctor": {"seed": 2}}}),                    # shared
    ({"triage": "first", "doctor": "ollama:choice-a"}, {"roles": {"doctor": {"seed": 3}}}),           # nobody due
])
def test_settings_that_reach_a_model_are_kept(submissions, agent, options):
    got = {name: outcome(fn) for name, fn in direct_paths(agent, options).items()}
    assert set(got.values()) <= {"accepted", "submit"}, got


def test_the_existing_refusals_stay_as_they_were(submissions):
    agent = {"triage": "ollama:choice-a", "doctor": HOSTED}
    for options, expect in (({"roles": {"nurse": {"seed": 1}}}, "deciding role"),
                            ({"roles": {"doctor": {"num_predict": 1}}}, "num_predict"),
                            ({"roles": {"triage": {"seed": "x"}}}, "seed"),
                            ({"roles": ["triage"]}, "a JSON object")):
        result = outcome(lambda: workflow.run_world(1, agent, scenario=CAST, world={"subjects": 1}, options=options))
        assert result.startswith("refused") and expect in result, result


def test_a_role_level_null_overrides_flat_and_selector_seeds():
    r = settings.resolve({"seed": 42, "ollama:choice-a": {"seed": 5}, "roles": {"doctor": {"seed": None}}},
                         "doctor", "ollama:choice-a")
    assert r["sent"] == {"seed": None, "think": False} and r["origin"]["seed"] == "role"


def test_flat_settings_still_never_reach_an_openai_compatible_role():
    r = settings.resolve({"seed": 42}, "doctor", HOSTED)
    assert r["sent"] is None and r["not_applied"] == {"flat": ["seed"]}


# ---------------------------------------------------------------- experiments: the whole plan

def experiment(**kw):
    from planspiel.experiment import Experiment
    base = dict(name="b", scenario=CAST, seeds=[1], worlds={"subjects": [1]}, role="doctor",
                agents=["first", "ollama:choice-a", HOSTED], cast={"triage": "first"},
                options={"seed": 42, "roles": {"doctor": {"temperature": 0}}, HOSTED: {"max_tokens": 12}})
    return Experiment(**{**base, **kw})


def test_the_positive_control_experiment():
    e = experiment()
    plans = {a: settings.plan(e.cast_of(a), CAST, e.options) for a in e.agents}
    assert plans["first"] == {"triage": None, "doctor": None}                          # no script inference
    assert plans["ollama:choice-a"]["doctor"]["sent"] == {"seed": 42, "temperature": 0, "think": False}
    assert plans[HOSTED]["doctor"]["sent"] == {"temperature": 0, "max_tokens": 12}      # seed only on Ollama
    assert plans[HOSTED]["doctor"]["not_applied"] == {"flat": ["seed"]}


def test_a_fixed_model_a_same_model_switch_and_a_null_override():
    e = experiment(agents=["first", "ollama:choice-a>ollama:choice-a@1"], cast={"triage": "ollama:choice-b"},
                   options={"seed": 42, "ollama:choice-a": {"seed": 5}, "roles": {"doctor": {"seed": None},
                                                                                     "triage": {"top_k": 2}}})
    p = settings.plan(e.cast_of("ollama:choice-a>ollama:choice-a@1"), CAST, e.options)
    assert p["doctor"]["sent"] == {"seed": None, "think": False}
    assert p["triage"]["sent"] == {"top_k": 2, "seed": 42, "think": False}


@pytest.mark.parametrize("kw,path", [
    (dict(options={"ollama:choise-a": {"seed": 1}}), "options['ollama:choise-a']"),          # misspelled
    (dict(options={"roles": {"triage": {"seed": 1}}}), "options.roles.triage"),               # triage: always a script
    (dict(agents=["first", HOSTED], options={"seed": 1}), "options (flat"),                   # wholly OpenAI-compatible
])
def test_an_experiment_refuses_settings_that_reach_no_model(kw, path):
    with pytest.raises(ValueError) as e:
        experiment(**kw)
    assert path in str(e.value), str(e.value)


def test_a_setting_used_by_one_varied_agent_only_is_kept():
    experiment(agents=["first", HOSTED], options={HOSTED: {"max_tokens": 12}})


def test_an_experiments_own_graphs_are_checked_against_its_whole_plan():
    """A world of the scripted agent gets the experiment's options, which target the other agents' models: checked
    alone it would be refused; checked against the experiment's plan it is not - worlds, continuations, branch
    replays and full reruns alike."""
    e = experiment(agents=["first", HOSTED], options={HOSTED: {"max_tokens": 12}},
                   branching={"of_agents": ["first"], "depths": [0.5], "alternatives": ["second"]})
    planned = e.planned_casts()
    alone = outcome(lambda: workflow.encounter.to_dict(1, e.cast_of("first"), None, None, None, e.options,
                                                       scenario=CAST, world={"subjects": 1}))
    assert alone.startswith("refused") and "options['openai:stack-hosted/choice-c']" in alone
    workflow.encounter.to_dict(1, e.cast_of("first"), None, None, None, e.options, scenario=CAST,
                               world={"subjects": 1}, planned=planned)                    # a world
    workflow.encounter.to_dict(1, e.cast_of("first>second@1"), None, None, None, e.options, scenario=CAST,
                               world={"subjects": 1}, planned=planned)                    # a branch / full rerun
    st = load(CAST).initial_state(1, subjects=1)
    branch.encounter_from.to_dict(st, e.cast_of("first"), "p", 0, core.digest(st), "continuation", e.options,
                                  scenario=CAST, planned=planned, source=recorded(st, "p"))                         # a continuation


def test_planned_must_cover_the_calls_own_models():
    with pytest.raises(ValueError, match="planned"):
        workflow.encounter.to_dict(1, {"triage": "first", "doctor": HOSTED}, scenario=CAST, world={"subjects": 1},
                                   options={HOSTED: {"max_tokens": 1}}, planned=[{"triage": "first", "doctor": "first"}])


def test_the_runner_passes_the_whole_plan(monkeypatch):
    """Every graph the runner builds - an original world, a continuation, a checkpoint branch, a full rerun - receives
    the experiment's planned assignments."""
    import asyncio
    from planspiel import experiment as ex
    e = experiment(agents=["first", HOSTED], options={HOSTED: {"max_tokens": 12}},
                   branching={"of_agents": ["first"], "depths": [0.5], "alternatives": ["second"]})
    seen = []

    class Recorder:
        def __init__(self, fn, label):
            self.fn, self.name, self.label = fn, getattr(fn, "name", label), label

        def to_dict(self, *a, **k):
            seen.append((self.label, k.get("planned")))
            return self.fn.to_dict(*a, **k)

    async def stop(*a, **k):
        raise Submitted()
    runner = ex.Runner(e)
    runner.encounter, runner.encounter_from = Recorder(workflow.encounter, "encounter"), \
        Recorder(branch.encounter_from, "encounter_from")
    runner.replay = stop
    monkeypatch.setattr(branch, "submit_and_collect", stop)
    cfg = {"seed": 1, "subjects": 1}
    original = {"config": cfg, "agent": "first", "id": "w", "runs": ["run-0"], "steps": [], "start": None}
    runner.starts["w"] = __import__("planspiel.identity", fromlist=["x"]).engine_identity()  # its recorded start
    st = load(CAST).initial_state(1, subjects=1)
    for job in (lambda: runner.world(cfg, "first"),                                       # an original world
                lambda: runner.full_rerun(original, 1, "second"),                         # a full rerun
                lambda: runner.checkpoint_branch(original, {"k": 0, "alt": "second"}, "first>second@1",
                                                 {"state": st, "owner_run": "run-0", "local": 1, "history": [],
                                                  "next": {"decision": 2, "owner_run": "run-0", "local": 2,
                                                           "decided": []},
                                                  "source": recorded(st, "run-0")},
                                                 {"K": e.max_moments, "keys": None}, []),         # a checkpoint branch
                lambda: runner._submit(runner.encounter_from, st, e.cast_of("first"), "run-0", 0, core.digest(st),
                                       "continuation", e.options, e.max_moments, e.scenario_arg(),
                                       source=recorded(st, "run-0"))):                         # continuation
        with pytest.raises(Submitted):
            asyncio.run(job())
    assert [label for label, _ in seen] == ["encounter", "encounter", "encounter_from", "encounter_from"]
    assert all(p == e.planned_casts() for _, p in seen), seen
