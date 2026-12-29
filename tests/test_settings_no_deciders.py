"""A scenario without deciding roles (0.5.5, S4 correction 2, item 2): a shared model selector assigns no model -
nothing decides - so non-empty model settings reach no model and are refused, on both routes, in initial and
restored workflows, run_world, the command line and experiments. Kept: agentless worlds without settings, empty
blocks, and - in a scenario with deciding roles - a role with nobody due at a moment."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))

from sources import recorded  # noqa: E402  (a checkpoint's verified source, 0.5.5 S5)
from planspiel import branch, core, settings, workflow  # noqa: E402
from planspiel.scenarios import deciding, load  # noqa: E402

NONE = "exposure_reference"
HOSTED = "openai:stack-hosted/choice-a"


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


def paths(agent, options):
    st = load(NONE).initial_state(1)
    return {
        "encounter definition": lambda: workflow.encounter.to_dict(1, agent, scenario=NONE, world={}, options=options),
        "encounter submission": lambda: workflow.encounter.run(1, agent, scenario=NONE, world={}, options=options,
                                                               api_url="http://127.0.0.1:9"),
        "encounter_from submission": lambda: branch.encounter_from.run(st, agent, "p", 0, core.digest(st),
                                                                      scenario=NONE, options=options,
                                                                      api_url="http://127.0.0.1:9", source=recorded(st, "p")),
        "run_world": lambda: workflow.run_world(1, agent, scenario=NONE, world={}, options=options),
    }


def test_the_scenario_has_no_deciding_roles():
    assert deciding(load(NONE)) == []
    assert settings.model_assignments(["ollama:choice-a"], NONE) == set()
    assert settings.model_assignments([HOSTED], NONE) == set()


@pytest.mark.parametrize("agent", ["ollama:choice-a", HOSTED, {}, "none"])
@pytest.mark.parametrize("options", [{"seed": 1}, {"ollama:choice-a": {"seed": 1}}, {HOSTED: {"max_tokens": 4}}],
                         ids=["flat", "ollama-selector", "hosted-selector"])
def test_model_settings_without_a_deciding_role_are_refused(submissions, agent, options):
    got = {name: outcome(fn) for name, fn in paths(agent, options).items()}
    for name, result in got.items():
        assert result.startswith("refused") and "no deciding role" in result, (name, result)
    assert submissions == []


def test_the_command_line(submissions):
    for agent, options in (("ollama:choice-a", '{"seed": 1}'), (HOSTED, '{"%s": {"max_tokens": 4}}' % HOSTED)):
        with pytest.raises(SystemExit) as e:
            workflow.main(["--scenario", NONE, "--agent", agent, "--world", "{}", "--options", options])
        assert "no deciding role" in str(e.value)
    assert submissions == []


@pytest.mark.parametrize("agent", ["none", "ollama:choice-a", {}])
@pytest.mark.parametrize("options", [None, {}, {"roles": {}}, {"ollama:choice-a": {}}])
def test_agentless_worlds_without_settings_are_kept(submissions, agent, options):
    got = {name: outcome(fn) for name, fn in paths(agent, options).items()}
    assert set(got.values()) <= {"accepted", "submit"}, got


def test_experiments_without_agents():
    from planspiel.experiment import Experiment
    base = dict(name="n", scenario=NONE, seeds=[1])
    Experiment(**base)
    Experiment(**base, options={"ollama:choice-a": {}})
    with pytest.raises(ValueError, match="no deciding role"):
        Experiment(**base, options={"seed": 1})
    with pytest.raises(ValueError, match="no deciding role"):
        Experiment(**base, options={HOSTED: {"max_tokens": 4}})


def test_a_role_with_nobody_due_at_a_moment_is_still_a_target(submissions):
    """roles_world_cast asks one role per moment: the other role's map is empty then, but the role decides."""
    st = load("roles_world_cast").initial_state(1, subjects=1)
    agent = {"triage": "first", "doctor": "ollama:choice-a"}
    options = {"seed": 1, "roles": {"doctor": {"temperature": 0}}}
    assert outcome(lambda: workflow.encounter.to_dict(1, agent, scenario="roles_world_cast", world={"subjects": 1},
                                                      options=options)) == "accepted"
    assert outcome(lambda: branch.encounter_from.to_dict(st, agent, "p", 0, core.digest(st), scenario="roles_world_cast",
                                                         options=options, source=recorded(st, "p"))) == "accepted"
