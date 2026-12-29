"""limits and max_pending read once (0.5.5, S4b follow-up, item 2). At every public boundary - the planner, run_world
and the experiment constructor - a supported mapping (a dict, an ordinary subclass read as the dict itself, as for
casts) is copied once to plain data before any truth test, validation or conversion; the same entries are then used
for the initial and the restored check, every real continuation, the graph's inputs and the records.

roles_world_together, two models, two subjects: run_tasks 23 must refuse a continuing world (a restored moment needs
24), doctor 1,001 must refuse - whether the caps come as a dict or as one of two subclasses that would otherwise lose
them (one falsy despite its entries, one whose items() is empty after the first read)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
from planspiel import capacity, workflow  # noqa: E402
from planspiel.experiment import Experiment  # noqa: E402

TOG = "roles_world_together"
CAST2 = {"doctor": "ollama:choice-a", "triage": "openai:stack-hosted/choice-b"}
W2 = {"subjects": 2}


class FalseValue(dict):
    def __bool__(self):
        return False


class Once(dict):
    def items(self):
        self.reads = getattr(self, "reads", 0) + 1
        return dict.items(self) if self.reads == 1 else {}.items()


KINDS = [dict, FalseValue, Once]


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
    return Experiment(name="m", scenario=TOG, seeds=[5], worlds={"subjects": [2]}, role="doctor",
                      agents=["ollama:choice-a"], cast={"triage": "openai:stack-hosted/choice-b"}, **kw)


@pytest.mark.parametrize("kind", KINDS, ids=lambda k: k.__name__)
def test_a_task_cap_of_23_refuses_a_continuing_world(submissions, kind):
    with pytest.raises(capacity.CapacityRefused, match="restored path"):
        capacity.plan_world(CAST2, TOG, seed=5, world=W2, limits=kind({"run_tasks": 23}), continues=True)
    with pytest.raises(capacity.CapacityRefused, match="restored path"):
        workflow.run_world(5, CAST2, scenario=TOG, world=W2, limits=kind({"run_tasks": 23}))
    with pytest.raises(ValueError, match="restored path"):
        experiment(limits=kind({"run_tasks": 23}))
    assert submissions == []


@pytest.mark.parametrize("kind", KINDS, ids=lambda k: k.__name__)
def test_a_declaration_of_1001_refuses(submissions, kind):
    with pytest.raises(capacity.CapacityRefused, match="1001.*1000"):
        capacity.plan_world(CAST2, TOG, seed=5, world=W2, max_pending=kind({"doctor": 1001}), continues=True)
    with pytest.raises(capacity.CapacityRefused, match="1001.*1000"):
        workflow.run_world(5, CAST2, scenario=TOG, world=W2, max_pending=kind({"doctor": 1001}))
    with pytest.raises(ValueError, match="1001.*1000"):
        experiment(max_pending=kind({"doctor": 1001}))
    assert submissions == []


@pytest.mark.parametrize("kind", KINDS, ids=lambda k: k.__name__)
def test_valid_tighter_caps_and_zero_reach_every_use(submissions, kind):
    r = capacity.plan_world(CAST2, TOG, seed=5, world={"subjects": 4}, limits=kind({"run_tasks": 44}),
                            max_pending=kind({"doctor": 0}), continues=True)
    assert r["limits"]["run_tasks"] == 44 and r["keys"]["doctor"] == 0 and r["restored_check"]["K"] >= 1
    log = []
    with pytest.raises(Submitted):
        workflow.run_world(5, CAST2, scenario=TOG, world={"subjects": 4}, limits=kind({"run_tasks": 44}),
                           capacity_log=log)
    assert log[0]["limits"]["run_tasks"] == 44 and log[0]["K"] == 2
    e = experiment(limits=kind({"run_tasks": 44}), max_pending=kind({"doctor": 1}))
    assert type(e.limits) is dict and e.limits == {"run_tasks": 44} and e.max_pending == {"doctor": 1}
    assert e.capacity_world(e.cast_of("ollama:choice-a"), 5, W2)["limits"]["run_tasks"] == 44


def test_unsupported_containers_are_refused_by_name(submissions):
    from types import MappingProxyType
    for bad in (MappingProxyType({"run_tasks": 44}), [("run_tasks", 44)], []):
        with pytest.raises(ValueError, match="limits"):
            workflow.run_world(5, CAST2, scenario=TOG, world=W2, limits=bad)
    assert submissions == []
