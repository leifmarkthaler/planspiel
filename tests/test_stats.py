"""Paired comparisons (stats.py) and the experiment's analysis section."""

import pytest
from pydantic import ValidationError

from planspiel import core, stats
from planspiel.experiment import Experiment
from planspiel.scenarios import spondylodiscitis as engine
from planspiel.scenarios.spondylodiscitis_policies import POLICIES


def _rows(agents, seeds=range(8), worlds=({"patients": 1, "spacing_min": 30, "mri_units": 1},
                                          {"patients": 2, "spacing_min": 0, "mri_units": 1})):
    rows = []
    for agent in agents:
        for seed in seeds:
            for world in worlds:
                final, _ = core.run(engine.initial_state(seed, **world), POLICIES[agent], engine)
                rows.append({"method": "original", "ok": True, "agent": agent, "config": {"seed": seed, **world},
                             "start": None, "steps": [{"state": final}]})
    return rows


@pytest.fixture(scope="module")
def rows():
    return _rows(["mri_now", "no_mri"])


def test_an_agent_against_itself_differs_by_nothing(rows):
    c = stats.paired(rows, engine, "mri_now", "mri_now", "neuro_grade")
    assert c["difference"] == 0 and c["ci"] == [0, 0] and c["favours"] is None
    assert c["n"] == c["patients"] == 8 * 3                 # the same patients, paired


def test_the_difference_and_who_it_favours(rows):
    c = stats.paired(rows, engine, "no_mri", "mri_now", "neuro_grade")
    assert c["difference"] > 0 and c["ci"][0] > 0          # no MRI: worse grades
    assert c["favours"] == "mri_now"                        # lower is better
    assert c["difference"] == round(c["agent_mean"] - c["reference_mean"], 4)


def test_a_time_reached_under_one_agent_only_is_counted_not_compared(rows):
    c = stats.paired(rows, engine, "no_mri", "mri_now", "time_to_decompression_h")
    assert c["n"] == 0 and c["difference"] is None
    assert c["only_reference"] == c["patients"] and c["only_agent"] == 0


def test_the_bootstrap_resamples_seeds_and_is_reproducible(rows):
    a = stats.paired(rows, engine, "no_mri", "mri_now", "decisions")
    b = stats.paired(rows, engine, "no_mri", "mri_now", "decisions")
    assert a == b and a["seeds"] == 8
    assert a["ci"][0] <= a["difference"] <= a["ci"][1]


def test_seeds_needed():
    # (z_0.975 + z_0.8) = 2.8016; (2.8016 * 1 / 0.5)^2 = 31.4
    assert stats.seeds_needed(1.0, 0.5) == 32
    assert stats.seeds_needed(1.0, 0.5, power=0.9) == 43
    assert stats.seeds_needed(0.0, 0.5) == 2 and stats.seeds_needed(1.0, None) is None


def test_the_primary_comes_with_its_sizing_and_per_world(rows):
    analysis = {"primary": "neuro_grade", "compare": ["mri_now", "no_mri"], "minimal_difference": 1.0,
                "alpha": 0.05, "power": 0.8, "_digest": "abc"}
    res = stats.compare(rows, engine, analysis, ["mri_now", "no_mri"])
    assert [c["metric"] for c in res["primary"]] == ["neuro_grade"]
    assert res["primary"][0]["sizing"]["seeds_needed"] >= 2
    assert len(res["primary_by_world"]) == 2
    assert "neuro_grade" not in {c["metric"] for c in res["exploratory"]}
    assert {c["kind"] for c in res["exploratory"]} <= set(stats.COMPARED)
    text = "\n".join(stats.lines(res, analysis))
    assert "Primary outcome, fixed before the run: neuro_grade" in text and "Exploratory" in text


@pytest.mark.parametrize("analysis", [
    {"primary": "no_such_measure"},
    {"primary": "end"},                                     # a label is not compared
    {"primary": "neuro_grade", "compare": ["mri_now", "guess"]},
    {"primary": "neuro_grade", "compare": ["mri_now"]},
    {"primary": "neuro_grade", "alpha": 1.5},
])
def test_an_analysis_that_cannot_be_run_is_refused(analysis):
    with pytest.raises(ValidationError):
        Experiment.model_validate({"name": "x", "seeds": [1], "agents": ["mri_now", "no_mri"], "analysis": analysis})


def test_an_analysis_is_accepted():
    e = Experiment.model_validate({"name": "x", "seeds": [1], "agents": ["mri_now", "no_mri"],
                                   "analysis": {"primary": "neuro_grade", "minimal_difference": 0.5}})
    assert e.analysis.compare == [] and e.analysis.power == 0.8


def test_incomplete_worlds_are_counted_not_silently_dropped():
    from planspiel import stats
    from planspiel.scenarios import spondylodiscitis as sc
    from planspiel.scenarios.spondylodiscitis_policies import POLICIES
    from planspiel import core
    rows = []
    for seed in range(3):
        for agent in ("mri_now", "no_mri"):
            start = sc.initial_state(seed)
            final, records = core.run(start, POLICIES[agent], sc)
            ok = not (seed == 2 and agent == "no_mri")             # one world did not complete
            rows.append({"method": "original", "ok": ok, "agent": agent, "config": {"seed": seed},
                         "start": start, "steps": [{"state": final, "record": records[-1]}]})
    metric = next(k for k, m in sc.METRICS.items() if m["kind"] in stats.COMPARED)
    c = stats.paired(rows, sc, "no_mri", "mri_now", metric)
    assert c["incomplete_worlds"] == 1
    assert any("1 incomplete worlds left out" in line
               for line in stats.lines({"primary": [], "exploratory": [c], "primary_by_world": [],
                                        "reference": "mri_now"}, None))
