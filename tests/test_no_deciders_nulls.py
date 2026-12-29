"""An explicit null names a setting (0.5.5, S4 correction 3, item 2). In a scenario without deciding roles a named
setting reaches no model whatever its value - null (which would suppress sending it), zero, false - and is refused
like a selector block holding a null. settings.plan has no entry there: nothing decides, no role None."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
from sources import recorded  # noqa: E402  (a checkpoint's verified source, 0.5.5 S5)
from planspiel import branch, core, settings, workflow  # noqa: E402
from planspiel.scenarios import load  # noqa: E402

NONE = "exposure_reference"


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


OPTIONS = [{"seed": None}, {"think": None}, {"seed": 0}, {"think": False}, {"ollama:choice-a": {"seed": None}}]


@pytest.mark.parametrize("options", OPTIONS, ids=["seed-null", "think-null", "seed-0", "think-false", "selector-null"])
@pytest.mark.parametrize("agent", ["ollama:choice-a", "openai:stack-hosted/choice-a", {}, "none"])
def test_named_settings_are_refused_whatever_their_value(submissions, options, agent):
    st = load(NONE).initial_state(1)
    for fn in (lambda: workflow.encounter.to_dict(1, agent, scenario=NONE, world={}, options=options),
               lambda: workflow.encounter.run(1, agent, scenario=NONE, world={}, options=options,
                                              api_url="http://127.0.0.1:9"),
               lambda: branch.encounter_from.run(st, agent, "p", 0, core.digest(st), scenario=NONE, options=options,
                                                 api_url="http://127.0.0.1:9", source=recorded(st, "p")),
               lambda: workflow.run_world(1, agent, scenario=NONE, world={}, options=options)):
        result = outcome(fn)
        assert result.startswith("refused") and "no deciding role" in result, result
    assert submissions == []


@pytest.mark.parametrize("options", ['{"seed": null}', '{"think": null}'])
def test_the_command_line_and_the_no_agent_experiment(submissions, options):
    with pytest.raises(SystemExit, match="no deciding role"):
        workflow.main(["--scenario", NONE, "--agent", "ollama:choice-a", "--world", "{}", "--options", options])
    from planspiel.experiment import Experiment
    import json
    with pytest.raises(ValueError, match="no deciding role"):
        Experiment(name="n", scenario=NONE, seeds=[1], options=json.loads(options))
    assert submissions == []


@pytest.mark.parametrize("options", [None, {}, {"roles": {}}, {"ollama:choice-a": {}}])
def test_omitted_options_and_empty_blocks_are_kept(submissions, options):
    assert outcome(lambda: workflow.run_world(1, "ollama:choice-a", scenario=NONE, world={}, options=options)) == "submit"


def test_the_plan_is_empty_without_deciding_roles():
    assert settings.plan("ollama:choice-a", NONE, None) == {}
    assert settings.plan({}, NONE, {"roles": {}}) == {}


def test_a_null_still_suppresses_for_a_real_model_and_a_role_with_nobody_due():
    r = settings.resolve({"seed": 3, "roles": {"doctor": {"seed": None, "think": None}}}, "doctor", "ollama:choice-a")
    assert r["sent"] == {"seed": None, "think": None}
    d = workflow.encounter.to_dict(1, {"triage": "first", "doctor": "ollama:choice-a"}, scenario="roles_world_cast",
                                   world={"subjects": 1}, options={"seed": None, "roles": {"doctor": {"think": None}}})
    assert d
