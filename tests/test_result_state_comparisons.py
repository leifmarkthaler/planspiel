"""Every comparison carries its state, decided once where its numbers are, with the experiment's checks passed
in. The interval, the direction and the sensitivity range are written from the state; an interval that is not
shown is in no field of the result."""
import os
import sys
import types

import pytest

import spread_reference as ref
from planspiel import analysis, identity, stats
from planspiel.experiment import CHECKS, Experiment, check

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference"))
import exposure_reference as ex  # noqa: E402

AXIS = {"primary": "revision", "compare": {"axis": "intervention", "reference": "none"}}


def rows_for(seeds, conditions=("none", "low_exposure"), patients=(50,)):
    out = []
    for seed in seeds:
        for iv in conditions:
            for n in patients:
                final = ex.initial_state(seed, patients=n, intervention=iv)
                out.append({"id": f"s{seed}-{iv}-{n}", "agent": "none", "method": "original", "ok": True,
                            "config": {"seed": seed, "patients": n, "intervention": iv}, "steps": [],
                            "start": final, "runs": [f"run-{seed}-{iv}-{n}"]})
    return out


def starts(rows):
    return {r["id"]: identity.engine_identity() for r in rows}


def passed(rows):
    return [check(name, [None] * len(rows), rows) for name, spec in CHECKS.items()
            if spec["scope"] == "world"]


def axis(rows, checks=None, **spec):
    return stats.compare_axis(rows, ex, {**AXIS, **spec}, starts=starts(rows), checks=checks)


def codes(c):
    return [r["code"] for r in c["state"]["reasons"]]


@pytest.fixture(scope="module")
def many():
    return rows_for(range(300))


def primary(res, stratum=0):
    (c,) = res["strata"][stratum]["primary"]
    return c


# ------------------------------------------------------------------------------------- without the checks

def test_a_direct_call_without_checks_is_descriptive_and_shows_no_interval(many):
    c = primary(axis(many))
    assert c["state"]["state"] == "descriptive" and codes(c) == ["no_checks"]
    assert c["ci"] is None and c["favours"] is None and "exploratory" not in c
    assert c["difference"] == pytest.approx(-0.045, abs=0.02)        # the estimate is always there
    assert c["tested"]["state"] == "within"                          # the classification, not the state


def test_an_interval_that_is_not_shown_is_in_no_field(many):
    c = primary(axis(many))
    assert "interval_computed" not in c and "sensitivity_ci" not in c
    assert c["interval_available"] is True and c["interval_reason"] is None
    flat = repr(c)
    with_checks = primary(axis(many, passed(many)))
    for end in with_checks["ci"]:
        assert repr(end) not in flat


def test_an_interval_on_request_is_exploratory_and_has_no_direction(many):
    c = primary(axis(many, exploratory_intervals=True))
    assert c["state"]["state"] == "exploratory" and codes(c) == ["no_checks"]
    assert c["ci"] is not None and c["exploratory"] is True and c["favours"] is None
    assert c["state"]["shows"] == {"estimate": True, "interval": "exploratory", "direction": None}


# ---------------------------------------------------------------------------------------- with the checks

def test_with_passed_checks_a_single_primary_contrast_is_confirmatory(many):
    c = primary(axis(many, passed(many)))
    assert c["state"]["state"] == "confirmatory" and c["state"]["reasons"] == []
    assert c["ci"][0] <= -0.045 <= c["ci"][1] and c["ci"][1] < 0
    assert c["state"]["shows"]["direction"] == "confirmatory" and c["favours"] == "intervention=low_exposure"
    assert c["state"]["checks"] == {"status": "passed", "failed": [], "not_executed": []}


def test_the_numbers_are_the_same_with_and_without_checks(many):
    a, b = primary(axis(many, exploratory_intervals=True)), primary(axis(many, passed(many)))
    assert a["difference"] == b["difference"] and a["ci"] == b["ci"] and a["seeds"] == b["seeds"]


def test_a_failed_check_for_a_world_the_comparison_reads_withholds_every_interval(many):
    checks = passed(many)
    checks[1] = check("e1_playback", [f"{many[0]['id']}: differs"] + [None] * (len(many) - 1), many)
    for asked in (False, True):
        c = primary(axis(many, checks, exploratory_intervals=asked))
        assert c["state"]["state"] == "descriptive" and codes(c) == ["check_failed"]
        assert c["state"]["reasons"][0]["checks"] == ["e1_playback"]
        assert c["ci"] is None and c["favours"] is None


def test_a_failed_check_in_another_stratum_leaves_this_one_confirmatory():
    rows = rows_for(range(300), patients=(10, 50))
    ten = [r for r in rows if r["config"]["patients"] == 10]
    checks = [check("runs_completed", [None] * len(rows), rows),
              check("e1_playback", [f"{ten[0]['id']}: differs"] + [None] * (len(rows) - 1), [ten[0]] +
                    [r for r in rows if r is not ten[0]])] + passed(rows)[2:]
    res = axis(rows, checks, family_scope="per_stratum")
    by = {st["stratum"]["patients"]: st["primary"][0] for st in res["strata"]}
    assert codes(by[10]) == ["check_failed"] and by[10]["ci"] is None
    assert by[50]["state"]["state"] == "confirmatory" and by[50]["ci"] is not None


def test_a_check_that_was_not_executed_stands_in_the_way_of_every_comparison(many):
    checks = [check("e6_verified", [], []) if c["id"] == "e6_verified" else c for c in passed(many)]
    c = primary(axis(many, checks, exploratory_intervals=True))
    assert c["state"]["state"] == "descriptive" and codes(c) == ["check_not_executed"] and c["ci"] is None


def test_an_empty_list_of_checks_is_no_evidence(many):
    assert codes(primary(axis(many, []))) == ["no_checks"]


# -------------------------------------------------------------------------- primary, family, scope, strata

def test_a_metric_that_is_not_the_primary_is_never_confirmatory():
    engine = types.ModuleType("two")
    engine.METRICS = {"y": {"kind": "grade", "better": "lower"}, "z": {"kind": "grade", "better": "lower"}}
    engine.outcome = lambda state, pid: dict(state["patients"][pid])
    rows = []
    for agent, shift in (("A", 0.0), ("B", 1.0)):
        for seed in range(40):
            final = {"patients": {"p1": {"y": seed % 7 + shift, "z": seed % 5 + shift}}}
            rows.append(ref.recorded({"method": "original", "agent": agent, "ok": True, "config": {"seed": seed},
                                      "start": final, "steps": []}))
    res = stats.compare(rows, engine, {"primary": "y"}, ["A", "B"], checks=passed(rows))
    (other,) = res["exploratory"]
    assert other["metric"] == "z" and codes(other) == ["not_primary"] and other["ci"] is None
    assert other["favours"] is None
    (by_world,) = res["primary_by_world"]
    assert codes(by_world) == ["not_primary"] and by_world["state"]["reasons"][0]["role"] == "by_world"


def test_a_family_of_two_contrasts_is_not_validated():
    rows = rows_for(range(300), conditions=("none", "low_exposure", "same"))
    res = axis(rows, passed(rows))
    for c in res["strata"][0]["primary"]:
        assert c["state"]["state"] == "descriptive" and codes(c) == ["family_not_validated"]
        assert c["ci"] is None and c["favours"] is None


def test_several_strata_without_a_stated_scope_are_never_confirmatory_also_with_checks():
    rows = rows_for(range(300), patients=(10, 50))
    res = axis(rows, passed(rows))
    for st in res["strata"]:
        assert codes(st["primary"][0]) == ["family_scope_not_stated"] and st["primary"][0]["favours"] is None


def test_a_missing_stratum_of_a_family_across_strata_is_a_reason():
    rows = rows_for(range(300))
    res = stats.compare_axis(rows, ex, {**AXIS, "family_scope": "across_strata"}, starts=starts(rows),
                             checks=passed(rows), strata_declared=2)
    c = primary(res)
    assert "stratum_missing" in codes(c) and "family_not_validated" in codes(c)


def test_a_missing_stratum_does_not_touch_a_question_asked_per_stratum():
    rows = rows_for(range(300))
    res = stats.compare_axis(rows, ex, {**AXIS, "family_scope": "per_stratum"}, starts=starts(rows),
                             checks=passed(rows), strata_declared=2)
    assert primary(res)["state"]["state"] == "confirmatory"


# ------------------------------------------------------------------------------------------- missingness

def flag_rows(a_missing=False, lost=False, extra=False, seeds=120):
    """A against B on a flag: A has the event more often. Options: one outcome missing under A, one world of A
    lost, one subject that exists under A only."""
    engine = types.ModuleType("flags")
    engine.METRICS = {"f": {"kind": "flag", "better": "lower"}}
    engine.outcome = lambda state, pid: dict(state["patients"][pid])
    rows = []
    for agent in ("A", "B"):
        for seed in range(seeds):
            people = {f"p{i}": {"f": 1.0 if (agent == "A" and (seed + i) % 3 == 0) or (seed + i) % 11 == 0 else 0.0}
                      for i in range(6)}
            if a_missing and agent == "A" and seed == 0:
                people["p1"] = {"f": None}
            if extra and agent == "A" and seed == 0:
                people["p9"] = {"f": 0.0}
            ok = not (lost and agent == "A" and seed == 1)
            rows.append(ref.recorded({"method": "original", "agent": agent, "ok": ok, "config": {"seed": seed},
                                      "start": {"patients": people}, "steps": []}))
    return engine, rows


def one(engine, rows, checks="passed", **spec):
    res = stats.compare(rows, engine, {"primary": "f", **spec}, ["B", "A"],
                        checks=passed(rows) if checks == "passed" else checks)
    (c,) = res["primary"]
    return c


def test_the_complete_flag_comparison_is_confirmatory():
    c = one(*flag_rows())
    assert c["state"]["state"] == "confirmatory" and c["favours"] == "B" and c["ci"][0] > 0


@pytest.mark.parametrize("option, code", [("a_missing", "outcome_missing"), ("lost", "execution_missing"),
                                          ("extra", "population_mismatch")])
def test_anything_missing_withholds_every_interval(option, code):
    engine, rows = flag_rows(**{option: True})
    for asked in (False, True):
        c = one(engine, rows, exploratory_intervals=asked)
        assert c["state"]["state"] == "descriptive" and code in codes(c)
        assert c["ci"] is None and c["favours"] is None and "exploratory" not in c
        assert c["difference"] is not None                         # the complete-case estimate stays


def test_a_lost_world_that_failed_runs_completed_is_one_reason():
    engine, rows = flag_rows(lost=True)
    lost = next(r for r in rows if not r["ok"])
    checks = [check("runs_completed", [None if r["ok"] else f"{r['id']}: lost" for r in rows], rows),
              check("e1_playback", [None] * len(rows), rows)] + passed(rows)[2:]
    c = one(engine, rows, checks)
    assert codes(c) == ["execution_missing"] and lost["id"]


def test_a_flag_with_a_missing_outcome_whose_bounds_exclude_zero_keeps_a_sensitivity_direction():
    engine, rows = flag_rows(a_missing=True)
    c = one(engine, rows)
    assert c["bounds"]["lower"] > 0
    assert c["state"]["shows"] == {"estimate": True, "interval": None, "direction": "sensitivity"}
    assert c["favours"] is None and c["sensitivity_direction"] == "B"


def test_a_seed_weighted_flag_with_a_missing_outcome_has_no_sensitivity_direction():
    engine, rows = flag_rows(a_missing=True)
    c = one(engine, rows, estimand="seed_weighted")
    assert c["state"]["shows"]["direction"] is None and "sensitivity_direction" not in c


# ------------------------------------------------------------------------------------- a single comparison

def test_a_single_paired_comparison_says_whether_it_is_the_primary():
    engine, rows = flag_rows()
    plain = stats.paired(rows, engine, "A", "B", "f")
    assert codes(plain) == ["not_primary", "no_checks"] and plain["ci"] is None
    named = stats.paired(rows, engine, "A", "B", "f", primary=True, checks=passed(rows))
    assert named["state"]["state"] == "confirmatory" and named["ci"] is not None


def test_no_complete_pair_has_a_state_too():
    engine, rows = flag_rows(seeds=2)
    for r in rows:
        if r["agent"] == "A":
            r["ok"] = False
    c = stats.paired(rows, engine, "A", "B", "f", primary=True, checks=passed(rows))
    assert c["difference"] is None and c["ci"] is None
    assert c["state"]["state"] == "descriptive" and "estimate_unavailable" in codes(c)


# -------------------------------------------------------------------------------------------- the experiment

def experiment():
    return Experiment.model_validate({"name": "x", "scenario": "exposure_reference", "seeds": {"start": 0, "stop": 300},
                                      "worlds": {"intervention": ["none", "low_exposure"], "patients": [50]},
                                      "analysis": AXIS})


def test_the_analysis_passes_the_experiments_checks_and_never_changes_a_state_afterwards(many):
    out = analysis.analyse(experiment(), many, [], ex, passed(many), starts(many))
    c = primary(out["conditions"])
    assert c["state"]["state"] == "confirmatory" and c["favours"] == "intervention=low_exposure"
    failing = passed(many)
    failing[1] = check("e1_playback", [f"{many[0]['id']}: differs"] + [None] * (len(many) - 1), many)
    bad = primary(analysis.analyse(experiment(), many, [], ex, failing, starts(many))["conditions"])
    assert bad["state"]["state"] == "descriptive" and bad["ci"] is None and bad["favours"] is None


def test_an_analysis_without_checks_has_no_confirmatory_comparison(many):
    out = analysis.analyse(experiment(), many, [], ex, [], starts(many))
    assert codes(primary(out["conditions"])) == ["no_checks"]
