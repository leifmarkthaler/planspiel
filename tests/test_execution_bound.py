"""The approval plan is an upper bound (F2, 0.5.4).

execution_bound() counts what the runner may do: originals and their continuations, replay branches and
full reruns (each continued), the convergence alternative, intervention jobs, every deciding role and each
configuration's population. Each case runs the runner's own job code against a stand-in for Gleitzeit
(tests/test_runner.py's kernel-backed runs; a replay is run as the kernel would run its spec) and compares
what was submitted and recorded with the bound. On 5df5f00 the plan counted every world once at max_moments
(no continuations), branches once, and the model default's population."""
import asyncio
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_runner import FakeRunner, engine, simulate  # noqa: E402

from planspiel.experiment import Experiment, branch_jobs, execution_bound, intervention_jobs  # noqa: E402


def _find(d, key):
    if isinstance(d, dict):
        if key in d and isinstance(d[key], (str, dict)) and key != "code":
            return d[key]
        for v in d.values():
            got = _find(v, key)
            if got is not None:
                return got
    if isinstance(d, list):
        for v in d:
            got = _find(v, key)
            if got is not None:
                return got
    return None


@pytest.fixture(autouse=True)
def no_gleitzeit(monkeypatch):
    """Nothing here may reach a Gleitzeit: any client use is an error (never the owner's :8000)."""
    import gleitzeit.client

    def refuse(*a, **k):
        raise AssertionError("a test reached for a Gleitzeit client")
    monkeypatch.setattr(gleitzeit.client, "GleitzeitClient", refuse)
    from planspiel import branch
    monkeypatch.setattr(branch, "GleitzeitClient", refuse)
    monkeypatch.setattr(branch, "API", "http://127.0.0.1:9")


class ReplayingRunner(FakeRunner):           # the name kept; branches are checkpoint branches since 0.5.5
    """The fake runner, plus a replay: the kernel runs the definition's spec from its start (as a replay's
    decisions after k are made anew; reuse only lowers what is executed)."""

    def __init__(self, exp):
        super().__init__(exp)
        self.replay = self._replay                       # the Runner binds replay per instance

    async def _replay(self, of, definition):
        self.submitted.append("replay")
        args = definition["tasks"][0]["params"]["inputs"]["__args__"]
        spec = _find(definition["tasks"][1], "agent")
        max_moments = self.exp.max_moments
        return simulate(engine.initial_state(args["seed"], **(args["world"] or {})), spec, max_moments)


async def run_all(exp):
    r = ReplayingRunner(exp)
    originals = [await r.world(c, a) for c in exp.world_configs() for a in exp.agents_or_none()]
    rows = list(originals)
    for j in branch_jobs(originals, exp.branching) + intervention_jobs(originals, exp.interventions):
        rows.extend(await r.pair(j))              # the checkpoint branch, then its full rerun
    return r, rows


CASES = {
    "originals with continuations": {"seeds": [4, 5], "agents": ["scan_now", "no_scan"], "max_moments": 2},
    "several patients": {"seeds": [4], "agents": ["scan_now"], "worlds": {"patients": [2, 3], "spacing_min": [0]},
                         "max_moments": 4},
    "branches, convergence included": {"seeds": [4, 6], "agents": ["scan_now", "no_scan"], "max_moments": 3,
                                       "branching": {"of_agents": ["scan_now"], "depths": [0.3, 0.6],
                                                     "alternatives": ["no_scan"]}},
    "interventions": {"seeds": [4], "agents": ["scan_now"], "max_moments": 3,
                      "interventions": {"of_agents": ["scan_now"], "depths": [0.5],
                                        "actions": [{"action": "start_treatment_a"}, {"action": "order_test_1"}]}},
}


@pytest.mark.parametrize("name", list(CASES))
def test_what_runs_never_exceeds_the_bound(name):
    exp = Experiment.model_validate({"name": "b", "scenario": "illness_x", **CASES[name]})
    bound = execution_bound(exp)
    r, rows = asyncio.run(run_all(exp))
    submitted = len(r.submitted)
    moments = sum(row["moments"] for row in rows)
    decisions = sum(row["agent_calls"] for row in rows)
    assert submitted <= bound["submitted_workflows_at_most"], (submitted, bound)
    assert moments <= bound["decision_moments_at_most"], (moments, bound)
    assert decisions <= bound["logical_decisions_at_most"], (decisions, bound)
    for method, kind in (("checkpoint_branch", "branch_checkpoints"), ("full_rerun", "branch_reruns")):
        if exp.branching:
            assert sum(1 for x in rows if x["method"] == method) <= bound["jobs"][kind]
    assert bound["provider_requests_at_most"] == 0                   # scripted policies: no model call


def test_continuations_are_counted():
    """A world longer than its run: the bound counts max_runs runs per world - 5df5f00's plan counted one."""
    exp = Experiment.model_validate({"name": "b", "scenario": "illness_x", "seeds": [4], "agents": ["scan_now"],
                                     "max_moments": 2})
    r, rows = asyncio.run(run_all(exp))
    assert len(rows[0]["runs"]) > 1                                  # it was continued
    assert execution_bound(exp)["submitted_workflows_at_most"] == exp.max_runs


def test_model_agents_make_provider_requests_and_roles_count():
    exp = Experiment.model_validate({"name": "b", "scenario": "illness_x", "seeds": [4],
                                     "agents": ["scan_now", "ollama:qwen3:4b"], "max_moments": 2,
                                     "worlds": {"patients": [3]}})
    b = execution_bound(exp)
    per_world = exp.max_runs * exp.max_moments * 3                   # runs x moments x subjects (one role)
    assert b["logical_decisions_at_most"] == 2 * per_world
    # S4b follow-up: this counted model decisions as provider requests - decisions now, requests not bounded
    assert b["model_decisions_at_most"] == per_world                 # only the model agent's world
    assert b["provider_requests_at_most"] == "unknown"
    # REVISED (cleanup of Gleitzeit 0.5.8 text): the note named 0.5.8's resending client; with the floor at 0.6.0
    # it says that a submission is sent at most once
    assert "intended execution" in b["intended_execution"] and "at most once" in b["intended_execution"]
    assert "0.5.8" not in b["intended_execution"]


def test_the_zero_model_call_control():
    exp = Experiment.model_validate({"name": "b", "scenario": "illness_x", "seeds": [4],
                                     "agents": ["scan_now", "no_scan"]})
    assert execution_bound(exp)["provider_requests_at_most"] == 0


def test_studio_shows_the_bound_and_says_it_is_intended_execution():
    from planspiel.studio.execution import plan
    here = os.path.dirname(__file__)
    model = json.load(open(os.path.join(here, "..", "experiments", "models", "declared-treatment.json")))
    experiment = {"name": "p", "seeds": {"start": 0, "stop": 3}, "worlds": {"patients": [3, 5]},
                  "agents": ["d_treat_none", "d_treat_all"], "max_moments": 10,
                  "branching": {"of_agents": ["d_treat_none"], "depths": [0.5], "alternatives": ["d_treat_all"]}}
    p = plan({"experiment": experiment, "model": model}, "run")
    b = p["bound"]
    # 3 seeds x 2 populations x 2 agents = 12 originals; d_treat_none's 6 originals x 1 depth x
    # (convergence + d_treat_all) = 12 branch pairs -> 24 jobs more; each up to max_runs (20) runs
    assert b["jobs"] == {"originals": 12, "branch_checkpoints": 12, "branch_reruns": 12, "intervention_checkpoints": 0,
                         "intervention_reruns": 0}
    assert b["submitted_workflows_at_most"] == 36 * 20
    assert b["population_per_configuration"] == [3, 5, 3, 5, 3, 5] or sorted(set(b["population_per_configuration"])) == [3, 5]
    assert "intended execution" in b["intended_execution"]

