"""The preview contract (F1, 0.5.4): at most 2 seeds and 30 decision moments per world, exactly one Gleitzeit
run per world (no continuation), no branching or interventions; a world that does not end in it is
"truncated" - not completed - and no inferential conclusion is drawn. A full run keeps its continuations.

Against the runner's stand-in for Gleitzeit (tests/test_runner.py: a run holds at most max_moments moments,
like a Gleitzeit loop). On 5df5f00 a preview world was continued up to max_runs runs (20 by default):
600 moments, not 30."""
import asyncio
import os
import sys

import pytest
from pydantic import ValidationError

sys.path.insert(0, os.path.dirname(__file__))
from test_runner import FakeRunner, engine, world_moments  # noqa: E402

from planspiel import core  # noqa: E402
from planspiel.experiment import Experiment  # noqa: E402

SEED = 4                                     # spondylodiscitis seed 4, mri_now: more moments than a small run holds


def needs():
    _, records = world_moments(SEED, "mri_now")
    return len(records)


def preview_of(experiment: dict) -> Experiment:
    """What Studio approves as a preview of `experiment` (studio.execution.bounded)."""
    from planspiel.studio.execution import bounded
    return Experiment.model_validate(bounded(experiment))


@pytest.mark.parametrize("given", [{}, {"max_runs": 5}, {"max_runs": 20}])
def test_a_preview_world_gets_exactly_one_run_whatever_max_runs_was(given):
    n = needs()
    moments = 3
    assert n > moments                                   # the world needs more than the preview allows
    exp = preview_of({"name": "t", "scenario": "spondylodiscitis", "seeds": [SEED], "agents": ["mri_now"],
                      "max_moments": moments, **given})
    assert exp.preview and exp.max_runs == 1
    r = FakeRunner(exp)
    (cfg,) = exp.world_configs()
    row = asyncio.run(r.world(cfg, "mri_now"))
    assert len(r.submitted) == 1 and len(row["runs"]) == 1          # no continuation
    assert row["moments"] == moments <= exp.max_moments                # never beyond the limit
    assert row["truncated"] and not row["ok"] and row["incomplete"].startswith("truncated")


def test_the_preview_limit_is_30_moments_even_when_the_experiment_asks_more():
    exp = preview_of({"name": "t", "scenario": "spondylodiscitis", "seeds": [SEED], "agents": ["mri_now"],
                      "max_moments": 80, "gleitzeit_max_moments": 90})
    assert exp.max_moments == 30 and exp.max_runs == 1
    r = FakeRunner(exp)
    (cfg,) = exp.world_configs()
    row = asyncio.run(r.world(cfg, "mri_now"))
    assert row["moments"] <= 30 and len(row["runs"]) == 1
    if needs() > 30:
        assert row["truncated"] and not row["ok"]


def test_a_preview_world_that_ends_in_its_run_is_complete_not_truncated():
    exp = preview_of({"name": "t", "scenario": "spondylodiscitis", "seeds": [SEED], "agents": ["mri_now"],
                      "max_moments": 30})
    n = needs()
    r = FakeRunner(exp)
    (cfg,) = exp.world_configs()
    row = asyncio.run(r.world(cfg, "mri_now"))
    if n <= 30:
        assert row["ok"] and not row["truncated"] and row["moments"] == n


def test_a_full_run_keeps_its_continuations():
    """Control - unchanged (passes on 5df5f00 too)."""
    exp = Experiment.model_validate({"name": "t", "scenario": "spondylodiscitis", "seeds": [SEED],
                                     "agents": ["mri_now"], "max_moments": 2})
    final, records = world_moments(SEED, "mri_now")
    r = FakeRunner(exp)
    (cfg,) = exp.world_configs()
    row = asyncio.run(r.world(cfg, "mri_now"))
    assert row["ok"] and len(row["runs"]) > 1 and row["final_hash"] == core.digest(final)


@pytest.mark.parametrize("extra,why", [
    ({"max_runs": 2}, "exactly one Gleitzeit run"),
    ({"seeds": [0, 1, 2]}, "at most 2 seeds"),
    ({"max_moments": 31}, "at most 30 moments"),
    ({"max_moments": 10, "branching": {"of_agents": ["mri_now"], "alternatives": ["no_mri"]}}, "no branching"),
])
def test_the_runner_refuses_a_preview_beyond_its_limits(extra, why):
    with pytest.raises(ValidationError, match=why):
        Experiment.model_validate({"name": "t", "scenario": "spondylodiscitis", "seeds": [SEED],
                                   "agents": ["mri_now"], "preview": True, **extra})


def test_a_preview_draws_no_inference():
    """The analysis a preview's summary gets: outcomes, but no comparison, conditions or intervention
    effects - the same worlds analysed as a full run do get their comparison."""
    from planspiel.experiment import analysis_of
    base = {"name": "t", "scenario": "spondylodiscitis", "seeds": [SEED, 5], "agents": ["mri_now", "no_mri"],
            "max_moments": 30, "analysis": {"primary": "decompressed", "compare": ["mri_now", "no_mri"]}}
    full = Experiment.model_validate(base)
    preview = preview_of(base)
    r = FakeRunner(full)
    rows = [asyncio.run(r.world(cfg, a)) for cfg in full.world_configs() for a in full.agents]
    assert analysis_of(full, rows, [], engine, [])["comparisons"] is not None
    got = analysis_of(preview, rows, [], engine, [])
    assert got["comparisons"] is None and got["conditions"] is None and got["interventions"] == []
    assert got["outcomes"]                                                  # descriptive outcomes stay


def test_the_approval_plan_shows_agents_subjects_and_parameter_combinations():
    import json
    from planspiel.studio.execution import plan
    here = os.path.dirname(__file__)
    model = json.load(open(os.path.join(here, "..", "experiments", "models", "declared-treatment.json")))
    experiment = {"name": "p", "seeds": {"start": 0, "stop": 5}, "worlds": {"patients": [3, 4]},
                  "parameters": {"p_high": [0.2, 0.8]}, "agents": ["d_treat_none", "d_treat_all"], "max_moments": 50,
                  "max_runs": 7}
    p = plan({"experiment": experiment, "model": model}, "preview")
    assert p["experiment"]["preview"] and p["experiment"]["max_runs"] == 1 and p["max_moments"] == 30
    assert p["agents"] == ["d_treat_none", "d_treat_all"] and p["seeds"] == [0, 1]
    assert p["subjects_per_world"] == [3, 4]
    assert p["parameter_combinations"] == [{"p_high": 0.2}, {"p_high": 0.8}]
    full = plan({"experiment": experiment, "model": model}, "run")
    assert full["seeds"] == [0, 1, 2, 3, 4] and not full["experiment"].get("preview")
