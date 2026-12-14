"""Studio's approval plan is not below what the runner may do (F2, 0.5.4) - with the plan's own keys,
present on 5df5f00 too, so this fails there on the numbers: 5df5f00's plan counted one run of max_moments per
model world, and branches once - without continuations or the convergence branch."""
import json
import os

from planspiel.studio.execution import plan

HERE = os.path.dirname(__file__)


def test_studios_plan_is_not_below_what_the_runner_may_do():
    model = json.load(open(os.path.join(HERE, "..", "experiments", "models", "declared-treatment.json")))
    experiment = {"name": "p", "seeds": [0], "worlds": {"patients": [3]}, "max_moments": 10,
                  "agents": ["d_treat_none", "ollama:qwen3:4b"],
                  "branching": {"of_agents": ["ollama:qwen3:4b"], "depths": [0.5], "alternatives": []}}
    p = plan({"experiment": experiment, "model": model}, "run")
    max_runs, moments, subjects = 20, 10, 3
    per_job = max_runs * moments * subjects        # up to max_runs runs, max_moments moments, one call per subject
    # the model agent's original, and its convergence branch (a replay and a full rerun), each continued
    assert p["model_decisions_at_most"] >= 3 * per_job
    jobs = 2 + 2                                   # two originals; one replay branch and its full rerun
    assert p["runs_at_most"] >= jobs * max_runs
