"""Explicit None for run_world's counts (0.5.5, S4b follow-up, item 3): max_runs and max_moments are positive whole
numbers there, so None is refused by field name before anything is submitted - as the experiment constructor does.
Omitted, they take their defaults; the planner's max_moments, limits and max_pending stay optional."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
from planspiel import capacity, workflow  # noqa: E402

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


@pytest.mark.parametrize("field", ["max_runs", "max_moments"])
def test_explicit_none_is_refused_by_name(submissions, field):
    with pytest.raises(ValueError, match=field):
        workflow.run_world(3, CAST2, scenario=TOG, world={"subjects": 2}, **{field: None})
    assert submissions == []


def test_omitted_defaults_and_optional_inputs(submissions):
    with pytest.raises(Submitted):
        workflow.run_world(3, CAST2, scenario=TOG, world={"subjects": 2}, limits=None, max_pending=None)
    r = capacity.plan("initial", CAST2, TOG, seed=3, world={"subjects": 2}, max_moments=None, limits=None,
                      max_pending=None)
    assert r["K"] >= 1
