"""Caps validated before submission and before coercion (0.5.5, S4b correction, item 6). One rule for the capacity
planner, run_world and experiments (Python and YAML), wherever the field applies: max_moments, gleitzeit_max_moments,
max_runs and every limit value are positive whole numbers; a role's max_pending is a whole number of at least 0;
limits and max_pending are mappings, also when empty; optional fields stay optional. Booleans, fractions, integral
floats (2.0) and numeric strings ("3") are refused, naming the field. The command line still parses whole-number
tokens. Both moment caps only tighten: a secondary cap of 2 works with the default primary cap of 90."""
import os
import sys

import pytest
from pydantic import ValidationError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
from planspiel import capacity, workflow  # noqa: E402
from planspiel.experiment import Experiment, read_file  # noqa: E402

BAD = [True, 2.0, 2.5, "3", 0]
TOG = "roles_world_together"
CAST2 = {"doctor": "ollama:choice-a", "triage": "openai:stack-hosted/choice-b"}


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


def experiment(**kw):
    return Experiment(**{"name": "i", "scenario": TOG, "seeds": [3], "worlds": {"subjects": [2]}, "role": "doctor",
                         "agents": ["ollama:choice-a"], "cast": {"triage": "openai:stack-hosted/choice-b"}, **kw})


@pytest.mark.parametrize("bad", BAD, ids=repr)
@pytest.mark.parametrize("field", ["max_moments", "gleitzeit_max_moments", "max_runs"])
def test_moment_and_run_caps_are_positive_whole_numbers(submissions, field, bad):
    with pytest.raises((ValidationError, ValueError), match=field):
        experiment(**{field: bad})
    if field != "gleitzeit_max_moments":
        with pytest.raises(ValueError, match=field):
            workflow.run_world(3, CAST2, scenario=TOG, world={"subjects": 2}, **{field: bad})
    if field == "max_moments":
        with pytest.raises(ValueError, match=field):
            capacity.plan("initial", CAST2, TOG, seed=3, world={"subjects": 2}, max_moments=bad)
    assert submissions == []


@pytest.mark.parametrize("bad", BAD, ids=repr)
def test_limit_values(submissions, bad):
    with pytest.raises((ValidationError, ValueError), match="limits.run_tasks"):
        experiment(limits={"run_tasks": bad})
    with pytest.raises(ValueError, match="limits.run_tasks"):
        workflow.run_world(3, CAST2, scenario=TOG, world={"subjects": 2}, limits={"run_tasks": bad})
    with pytest.raises(ValueError, match="limits.run_tasks"):
        capacity.plan("initial", CAST2, TOG, seed=3, world={"subjects": 2}, limits={"run_tasks": bad})
    assert submissions == []


@pytest.mark.parametrize("bad", [True, 2.0, 2.5, "3", -1], ids=repr)
def test_max_pending_values(submissions, bad):
    with pytest.raises((ValidationError, ValueError), match="max_pending.doctor"):
        experiment(max_pending={"doctor": bad})
    with pytest.raises(ValueError, match="max_pending.doctor"):
        workflow.run_world(3, CAST2, scenario=TOG, world={"subjects": 2}, max_pending={"doctor": bad})
    assert submissions == []


@pytest.mark.parametrize("field,bad", [("limits", []), ("limits", [("run_tasks", 44)]), ("max_pending", []),
                                       ("max_pending", [("doctor", 1)])], ids=str)
def test_the_containers_are_mappings_also_when_empty(submissions, field, bad):
    with pytest.raises((ValidationError, ValueError), match=field):
        experiment(**{field: bad})
    with pytest.raises(ValueError, match=field):
        workflow.run_world(3, CAST2, scenario=TOG, world={"subjects": 2}, **{field: bad})
    assert submissions == []


def test_valid_inputs_and_optional_fields(submissions):
    experiment(limits={}, max_pending={"doctor": 0, "triage": 1})          # zero: a role with nobody due
    experiment(limits=None, max_pending=None)
    with pytest.raises(Submitted):
        workflow.run_world(3, CAST2, scenario=TOG, world={"subjects": 2}, max_moments=3, max_runs=2,
                           limits={"run_tasks": 100}, max_pending={"doctor": 1, "triage": 1})


def test_a_secondary_cap_of_2_works_with_the_default_primary_cap():
    e = experiment(gleitzeit_max_moments=2)
    assert e.max_moments == 90 and e.capacity_world(e.cast_of("ollama:choice-a"), 3, {"subjects": 2})["K"] == 2
    e = experiment(max_moments=200)                                        # a cap above 90 is capped at 90
    assert e.capacity_world(e.cast_of("ollama:choice-a"), 3, {"subjects": 2})["K"] <= 90


@pytest.mark.parametrize("value,ok", [("3", True), ('"3"', False), ("2.0", False), ("2.5", False), ("true", False)])
def test_yaml_experiment_files(tmp_path, value, ok):
    p = tmp_path / "e.yaml"
    p.write_text(f"name: y\nscenario: {TOG}\nseeds: [3]\nworlds: {{subjects: [2]}}\nrole: doctor\n"
                 f"agents: ['ollama:choice-a']\ncast: {{triage: 'openai:stack-hosted/choice-b'}}\nmax_moments: {value}\n")
    if ok:
        Experiment.model_validate(read_file(str(p)))
    else:
        with pytest.raises((ValidationError, ValueError), match="max_moments"):
            Experiment.model_validate(read_file(str(p)))


def test_the_command_line_parses_whole_number_tokens(submissions):
    with pytest.raises(Submitted):
        workflow.main(["--scenario", TOG, "--agent", "first", "--world", '{"subjects": 2}', "--max-moments", "3"])
    with pytest.raises(SystemExit):
        workflow.main(["--scenario", TOG, "--agent", "first", "--world", '{"subjects": 2}', "--max-moments", "2.5"])
