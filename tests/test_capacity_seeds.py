"""Every seed before any job (0.5.5, S4b correction, item 2). World arguments alone do not identify the initial state
or its key bounds - MAX_PENDING(state) can depend on the seed - so an experiment plans every seed and world for every
planned cast before its first job; any cache keeps every input a bound depends on.

The two-reviewer fixture (audit_team: one reviewer for an even seed, two for an odd one), one subject, T = 13: an
even seed's moment costs 13 tasks, an odd seed's 21. As in the reproduction of the defect the worlds are single runs
(max_runs = max_moments = 1); with more runs the even seed is refused too - no restored moment fits (item 1)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
from planspiel import capacity  # noqa: E402
from planspiel.experiment import Experiment  # noqa: E402


def experiment(seeds, **kw):
    base = dict(name="seeds", scenario="audit_team", seeds=seeds, worlds={"patients": [1]},
                agents=["ollama:choice-a"], limits={"run_tasks": 13}, max_runs=1, max_moments=1)
    return Experiment(**{**base, **kw})


@pytest.mark.parametrize("seeds", [[2, 3], [3, 2]])
def test_every_seed_is_checked_before_any_job(seeds):
    with pytest.raises(ValueError, match="no complete moment fits"):
        experiment(seeds)


def test_the_single_even_seed_runs():
    e = experiment([2])
    assert e.capacity_world("ollama:choice-a", 2, {"patients": 1})["K"] == 1


def test_the_even_seed_cannot_continue_at_13():
    with pytest.raises(ValueError, match="restored path"):
        experiment([2], max_runs=2)


def test_every_planned_cast_is_covered():
    experiment([3], agents=["first"], limits={"run_tasks": 13})                 # a script fits (3 + 2 x 1 tasks)
    with pytest.raises(ValueError, match="no complete moment fits"):
        experiment([3], agents=["first", "ollama:choice-a"])


def test_the_check_plans_each_seed(monkeypatch):
    seen = []
    real = capacity.plan_world

    def spy(agent, scenario, *, seed, world=None, **kw):
        seen.append((seed, tuple(sorted((world or {}).items()))))
        return real(agent, scenario, seed=seed, world=world, **kw)
    monkeypatch.setattr(capacity, "plan_world", spy)
    experiment([2, 4, 6])
    assert sorted({s for s, _ in seen}) == [2, 4, 6]
