"""A scenario's own declarations are validated (0.5.5, S4b follow-up, item 1). Every known effective deciding-role
maximum - the scenario's MAX_PENDING(state) as well as a caller's max_pending - is a whole number of at least 0 and at
most Gleitzeit's maximum map limit (1,000), checked before any graph arithmetic, sum, fallback or submission, naming
the source and the role. Valid overrides, the undeclared scripted fallback, a legal zero, empty maps and the runtime
checks are kept.

declared_bounds: one deciding role, one key per moment, MAX_PENDING by seed (1 valid; True, 1.0, -1, 1.5, -3, "1",
1001 not). Two subjects, T = 25, max_runs = 1, max_moments = 2: the valid declaration gives K = 2."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "reference"))
from sources import recorded  # noqa: E402  (a checkpoint's verified source, 0.5.5 S5)
from planspiel import branch, capacity, core, workflow  # noqa: E402
from planspiel.experiment import Experiment, execution_bound  # noqa: E402
from planspiel.scenarios import load  # noqa: E402

SC = "declared_bounds"
WORLD = {"subjects": 2}
INVALID = {2: "True", 3: "1.0", 4: "-1", 5: "1.5", 6: "-3", 7: "'1'", 8: "1001"}
AGENTS = {"model": "ollama:choice-a", "shared script": "first", "explicit script": {"observer": "first"},
          "explicit model": {"observer": "ollama:choice-a"}}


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


def test_the_valid_declaration_runs(submissions):
    r = capacity.plan_world("ollama:choice-a", SC, seed=1, world=WORLD, limits={"run_tasks": 25}, max_moments=2,
                            continues=False)
    assert r["K"] == 2 and type(r["K"]) is int and r["keys"] == {"observer": 1}
    with pytest.raises(Submitted):
        workflow.run_world(1, "ollama:choice-a", scenario=SC, world=WORLD, limits={"run_tasks": 25}, max_moments=2,
                           max_runs=1)


@pytest.mark.parametrize("seed", sorted(INVALID))
@pytest.mark.parametrize("agent", sorted(AGENTS))
def test_an_invalid_scenario_declaration_is_refused_everywhere(submissions, seed, agent):
    a = AGENTS[agent]
    st = load(SC).initial_state(seed, **WORLD)
    paths = {
        "planner": lambda: capacity.plan("initial", a, SC, seed=seed, world=WORLD),
        "restored planner": lambda: capacity.plan("restored", a, SC, state=st, source=recorded(st)),
        "initial graph": lambda: workflow.encounter.to_dict(seed, a, scenario=SC, world=WORLD),
        "restored graph": lambda: branch.encounter_from.to_dict(st, a, "p", 0, core.digest(st), scenario=SC, source=recorded(st, "p")),
        "run_world": lambda: workflow.run_world(seed, a, scenario=SC, world=WORLD, limits={"run_tasks": 25},
                                                max_moments=2, max_runs=1),
        "experiment": lambda: Experiment(name="d", scenario=SC, seeds=[seed], worlds={"subjects": [2]},
                                         agents=[a] if isinstance(a, str) else ["first"], limits={"run_tasks": 25},
                                         max_moments=2, max_runs=1),
    }
    for name, fn in paths.items():
        with pytest.raises(ValueError) as e:            # CapacityRefused is a ValueError; never another error
            fn()
        assert "MAX_PENDING" in str(e.value) and "'observer'" in str(e.value), (name, str(e.value))
    assert submissions == []


def test_a_caller_override_replaces_an_invalid_scenario_value(submissions):
    r = capacity.plan("initial", "ollama:choice-a", SC, seed=4, world=WORLD, max_pending={"observer": 1})
    assert r["keys"] == {"observer": 1}


def test_the_bound_is_never_negative_or_fractional():
    e = Experiment(name="d", scenario=SC, seeds=[1], worlds={"subjects": [2]}, agents=["first"], max_runs=1,
                   max_moments=2)
    b = execution_bound(e)
    assert b["logical_decisions_at_most"] == 2 and type(b["logical_decisions_at_most"]) is int


def test_zero_and_the_fallback_are_kept():
    r = capacity.plan("initial", "first", "roles_world_undeclared", seed=1, world=WORLD)
    assert r["maps"][0]["n_max_source"] == "map_items_default"
    r = capacity.plan("initial", "first", "roles_world_cast", seed=1, world=WORLD, max_pending={"triage": 0})
    assert r["maps"][0]["roles_declared"]["triage"] == 0
