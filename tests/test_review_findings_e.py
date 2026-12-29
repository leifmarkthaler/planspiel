"""Findings of the review of the non-finite readers and the temporal record.

N1  the dataset export and the calibration summary read outcomes through the domain rule, as every other reader;
T1  among the records that match, the most cautious status wins - a supplied record cannot overrule a failure;
T2  the check says how large the procedure was (seeds, cuts, budget, policies) for each configuration;
T3  a one-word status never reads "passed" alone when the temporal check did not run;
T4  the records' digest and the compare step are named release steps."""
import copy
import math
import os
import types

import pytest

from planspiel import analysis, checks, dataset, experiment, temporal
from planspiel.scenarios import OutcomeDomainError, load
from planspiel.studio import results
from test_non_finite_outcomes import scenario_with
from test_temporal_record import bay_rows

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


# ----------------------------------------------------------------- N1: the export and the calibration

def test_the_dataset_export_refuses_a_value_that_is_not_finite():
    import test_dataset as t
    for value in (math.nan, math.inf, -math.inf):
        engine = scenario_with(value)
        world = t.record_world(engine, 1, "first_come")
        with pytest.raises(dataset.ExportError, match="non-finite outcome value") as e:
            t.run_export(engine, [world])
        assert "metric cost" in str(e.value)


def test_the_dataset_export_of_finite_values_is_as_before():
    import test_dataset as t
    engine = scenario_with(15)
    writer, m = t.run_export(engine, [t.record_world(engine, 1, "first_come")])
    assert m["tables"]["outcomes"]["rows"] > 0


def test_the_calibration_summary_refuses_a_value_that_is_not_finite():
    for value in (math.nan, math.inf):
        with pytest.raises(OutcomeDomainError, match="non-finite outcome value"):
            checks.calibration(scenario_with(value), range(2))
    assert checks.calibration(scenario_with(15), range(2))["policies"]


# ------------------------------------------------------------- T1: the most cautious record wins

@pytest.fixture(scope="module")
def bay():
    return temporal.make(load("shared_bay"), [{"jobs": 1}])


def with_status(record, status, **more):
    r = copy.deepcopy(record)
    r["configurations"][0].update(status=status, **more)
    return r


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_a_record_that_says_passed_cannot_overrule_one_that_says_failed(bay, order):
    records = [bay, with_status(bay, "failed", failures=["seed 0: decision 1 differs"])]
    got = temporal.status_for(load("shared_bay"), {"jobs": 1}, [records[i] for i in order])
    assert got["status"] == "failed"


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_nor_one_that_did_not_test_every_cut(bay, order):
    records = [bay, with_status(bay, "not tested", not_tested=2)]
    got = temporal.status_for(load("shared_bay"), {"jobs": 1}, [records[i] for i in order])
    assert got["status"] == "not executed"


def test_failed_wins_over_not_tested_and_passed_over_not_applicable(bay):
    engine, world = load("shared_bay"), {"jobs": 1}
    mixed = [with_status(bay, "not tested", not_tested=2), bay, with_status(bay, "failed", failures=["x"])]
    assert temporal.status_for(engine, world, mixed)["status"] == "failed"
    assert temporal.status_for(engine, world, [with_status(bay, "not applicable"), bay])["status"] == "passed"
    assert temporal.status_for(engine, world, [bay, with_status(bay, "not applicable")])["status"] == "passed"


def test_a_supplied_passed_record_does_not_hide_a_packaged_failure(bay, monkeypatch):
    failed = with_status(bay, "failed", failures=["seed 0: decision 1 differs"])
    monkeypatch.setattr(temporal, "packaged", lambda engine: (failed, None))
    c = temporal.experiment_check(load("shared_bay"), bay_rows([{"jobs": 1}]), [bay])
    assert c["status"] == "failed"


def test_a_record_that_does_not_match_still_does_no_harm(bay):
    stale = {**with_status(bay, "failed", failures=["x"]), "simulation_digest": "sha256:" + "0" * 64}
    assert temporal.status_for(load("shared_bay"), {"jobs": 1}, [stale, bay])["status"] == "passed"


# ----------------------------------------------------------- T2: how large the procedure was

def test_the_status_of_a_configuration_says_how_it_was_shown(bay):
    got = temporal.status_for(load("shared_bay"), {"jobs": 1}, [bay])
    assert got["procedure"] == {"seeds": [0, 1, 2, 3, 4], "cuts": [0.25, 0.5, 0.75], "budget": 500,
                                "policies": bay["policies"]}
    assert "procedure" not in temporal.status_for(load("shared_bay"), {"jobs": 9}, [bay])


def test_the_check_names_the_procedure_of_each_configuration(bay):
    small = temporal.make(load("shared_bay"), [{"jobs": 3}], seeds=[0], budget=40)
    c = temporal.experiment_check(load("shared_bay"), bay_rows([{"jobs": 1}, {"jobs": 3}]), [small])
    by = {x["world"]["jobs"]: x for x in c["by_configuration"]}
    assert by[1]["procedure"]["seeds"] == [0, 1, 2, 3, 4] and by[1]["procedure"]["budget"] == 500
    assert by[3]["procedure"] == {"seeds": [0], "cuts": [0.25, 0.5, 0.75], "budget": 40, "policies": small["policies"]}
    assert c["procedures"] == [{"seeds": 1, "cuts": [0.25, 0.5, 0.75], "budget": 40, "configurations": 1},
                               {"seeds": 5, "cuts": [0.25, 0.5, 0.75], "budget": 500, "configurations": 1}]


def test_the_report_states_the_size_of_the_procedure(bay):
    small = temporal.make(load("shared_bay"), [{"jobs": 3}], seeds=[0], budget=40)
    c = temporal.experiment_check(load("shared_bay"), bay_rows([{"jobs": 1}, {"jobs": 3}]), [small])
    text = "\n".join(analysis.check_lines([c]))
    assert ("Temporal integrity is read from records of a procedure: 1 world configuration on 1 seed, cut shares "
            "0.25, 0.5, 0.75, at most 40 decisions per course; 1 world configuration on 5 seeds, cut shares 0.25, 0.5, "
            "0.75, at most 500 decisions per course.") in text
    assert "not temporal integrity for every execution" in text


# ------------------------------------------------------------------------- T3: the one-word status

def checks_with(temporal_status):
    passed = experiment.check("e1_playback", [None], [None])
    t = {"check": "temporal integrity", "id": "temporal_integrity", "scope": "world", "status": temporal_status,
         "blocks": "inference", "n": 1, "passed": int(temporal_status == "passed"), "failures": [], "affected": [],
         "not_executed_for": ["w"] if temporal_status == "not executed" else []}
    return [passed, t]


def test_the_word_for_a_run_whose_temporal_check_did_not_run_is_not_passed_alone():
    assert experiment.checks_word(checks_with("passed")) == "passed"
    assert experiment.checks_word(checks_with("not applicable")) == "passed"
    assert experiment.checks_word(checks_with("not executed")) == "passed; temporal integrity not executed"
    assert experiment.checks_word(checks_with("failed")) == "failed"
    other = checks_with("passed") + [experiment.check("e6_verified", [], [])]
    assert experiment.checks_word(other) == "failed"                    # a check that applies and did not run


def test_studios_run_list_uses_the_same_word():
    assert results._check_status(checks_with("not executed")) == "passed; temporal integrity not executed"
    assert results._check_status(checks_with("passed")) == "passed"
    assert results._check_status(checks_with("failed")) == "failed"


def test_studios_badge_is_not_the_passed_badge_for_such_a_run():
    for name in ("experiments.html", "_tab_overview.html"):
        text = open(os.path.join(os.path.dirname(results.__file__), "templates", name), encoding="utf-8").read()
        assert "badge_class" in text, name
    assert results.badge_class("passed") == "passed"
    assert results.badge_class("passed; temporal integrity not executed") == "partial"
    assert results.badge_class("not recorded") == "not-recorded"


def test_the_command_ends_with_the_word(capsys, monkeypatch):
    lines = experiment.closing_lines({"checks": checks_with("not executed")})
    assert lines[-1] == ("checks: passed; temporal integrity not executed - no comparison of the world configurations "
                         "without a record is confirmatory")
    assert experiment.closing_lines({"checks": checks_with("passed")})[-1] == "checks: passed"


# --------------------------------------------------------------------------- T4: the release steps

def test_the_release_steps_name_the_records_comparison_and_their_digest():
    text = open(os.path.join(ROOT, "docs", "validation", "README.md"), encoding="utf-8").read()
    assert "python -m planspiel.temporal compare" in text and "python -m planspiel.temporal digest" in text
    assert "stated in the release notes beside the package's digests" in text
    assert types is not None
