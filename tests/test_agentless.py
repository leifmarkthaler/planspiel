"""Experiments without agents (0.5.0): worlds in which nobody decides, compared by
a world condition, paired by seed - one comparison per combination of the other
axes. The review's acceptance tests, on an analytical reference with a closed
form (tests/reference/exposure_reference.py)."""
import os
import sys

import pytest
from pydantic import ValidationError

import on_request
from planspiel import core, dataset, stats
from planspiel.experiment import Experiment, coupling_statements

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference"))
import exposure_reference as ex  # noqa: E402


def confirmed_paired(*args, **kw):
    """stats.paired as the prespecified primary contrast of an experiment whose checks passed - what a
    comparison within the tested conditions needs to show its interval and a direction (0.5.5) - with the
    interval that is there on request beside it (`interval_computed`, on_request)."""
    return on_request.paired(*args, **{**on_request.CONFIRMED, **kw})


def confirmed_compare(rows, engine, analysis, agents, **kw):
    return on_request.compare(rows, engine, analysis, agents, **{"checks": on_request.PASSED, **kw})


def confirmed_axis(rows, engine, analysis, **kw):
    return on_request.compare_axis(rows, engine, analysis, **{"checks": on_request.PASSED, **kw})


AXIS = {"primary": "revision", "compare": {"axis": "intervention", "reference": "none"}}


def starts_of(rows):
    """The start producer of each world: these worlds take no step (nobody decides), so a comparison needs the
    producer of their start (S12 G6). They were started here, by this process's own engine - through a service
    the runner records it from the start task (Runner.starts)."""
    from planspiel import identity
    return {r["id"]: identity.engine_identity() for r in rows}


def rows_for(seeds, conditions, patients=(50,)):
    """Original rows as the runner records them - every world runs to its end in initial_state."""
    out = []
    for seed in seeds:
        for iv in conditions:
            for n in patients:
                final = ex.initial_state(seed, patients=n, intervention=iv)
                assert final["done"] and final["pending"] == []
                out.append({"id": f"s{seed}-{iv}-{n}", "agent": "none", "method": "original", "ok": True,
                            "config": {"seed": seed, "patients": n, "intervention": iv}, "steps": [],
                            "start": final, "runs": [f"run-{seed}-{iv}-{n}"]})
    return out


def test_an_agentless_experiment_is_accepted_and_agents_are_refused():
    base = {"name": "x", "scenario": "exposure_reference", "seeds": {"start": 0, "stop": 3},
            "worlds": {"intervention": ["none", "low_exposure"]}, "analysis": AXIS}
    exp = Experiment.model_validate(base)
    assert exp.agents_or_none() == ["none"] and exp.axis_mode()
    for bad in ({"agents": ["c1"]}, {"branching": {"of_agents": ["x"]}},
                {"analysis": {"primary": "revision", "compare": ["a", "b"]}},
                {"analysis": {"primary": "revision", "compare": {"axis": "nope", "reference": "none"}}},
                {"analysis": {"primary": "revision", "compare": {"axis": "intervention", "reference": "nope"}}}):
        with pytest.raises(ValidationError):
            Experiment.model_validate({**base, **bad})


def test_the_closed_form_and_identical_baselines_across_conditions():
    for seed in range(5):
        worlds = {iv: ex.initial_state(seed, patients=20, intervention=iv) for iv in ("none", "low_exposure")}
        for iv, final in worlds.items():
            assert ex.oracle(final, "none", {"patients": 20, "intervention": iv}) == []
        a, b = (w["patients"] for w in worlds.values())
        assert all(a[p]["hidden"]["sensitive"] == b[p]["hidden"]["sensitive"] for p in a)   # the same population


def test_the_paired_comparison_finds_the_known_difference():
    rows = rows_for(range(60), ("none", "low_exposure"))
    res = confirmed_axis(rows, ex, AXIS, starts=starts_of(rows))
    (st,) = res["strata"]
    (c,) = st["primary"]
    assert c["agent"] == "intervention=low_exposure" and c["reference"] == "intervention=none"
    assert abs(c["difference"] - (ex.TRUE["low_exposure"] - ex.TRUE["none"])) < 0.02 and c["seeds"] == 60
    assert c["tested"]["state"] == "within" and c["ci"][0] <= -0.045 <= c["ci"][1]


def test_a_no_effect_control_gives_identical_worlds():
    rows = rows_for(range(10), ("none", "same"))
    by = {(r["config"]["seed"], r["config"]["intervention"]): r["start"] for r in rows}
    for seed in range(10):
        assert core.digest(by[(seed, "none")]["patients"]) == core.digest(by[(seed, "same")]["patients"])
    c = confirmed_axis(rows, ex, {**AXIS}, starts=starts_of(rows))["strata"][0]["primary"][0]
    assert c["difference"] == 0 and c["between_seed_spread"] == "zero" and c["favours"] is None


def test_other_axes_give_separate_comparisons_never_pooled():
    rows = rows_for(range(30), ("none", "low_exposure"), patients=(10, 40))
    res = confirmed_axis(rows, ex, AXIS, starts=starts_of(rows))
    assert [s["stratum"] for s in res["strata"]] == [{"patients": 10}, {"patients": 40}]
    assert [s["primary"][0]["patients"] for s in res["strata"]] == [300, 1200]


def test_a_missing_paired_world_is_counted():
    rows = rows_for(range(12), ("none", "low_exposure"))
    rows[3]["ok"] = False                                   # one world of seed 1 did not complete
    c = confirmed_axis(rows, ex, AXIS, starts=starts_of(rows))["strata"][0]["primary"][0]
    assert c["incomplete_worlds"] >= 1 and c["seeds"] == 11


def test_coupling_is_stated_apart_from_seed_pairing():
    passed = coupling_statements(ex, [{"check": "E7 scenario oracle", "status": "passed"}])
    assert passed["within_world"]["status"] == "verified" and passed["baseline_state"]["status"] == "not_verified"
    assert coupling_statements(ex, [])["within_world"]["status"] == "not_verified"


def test_a_dataset_exports_worlds_without_decisions():
    worlds = []
    for seed in range(3):
        final = ex.initial_state(seed, patients=5)
        worlds.append({"world_id": f"s{seed}", "seed": seed, "start": final, "steps": [], "agent": "none",
                       "spec": "none", "config": {"seed": seed, "patients": 5}, "branch_of": None,
                       "final_hash": core.digest(final), "runs": ["r"],
                       # who made the start, as load_worlds reads it from admit (0.5.5, S5): its only producer
                       "start_producer": __import__("planspiel.identity", fromlist=["x"]).engine_identity()})
    writer = dataset.MemoryWriter()
    manifest = dataset.export(iter(worlds), ex, writer, "exp", dataset.assign_splits([0, 1, 2], None))
    assert manifest["worlds"] and len(writer.rows["outcomes"]) == 3 * 5
