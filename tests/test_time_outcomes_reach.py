"""A time outcome: "not reached" is an observed non-occurrence, never a missing value; a status the scenario did
not produce is missing and never False.

- A subject of a complete world has reached the event (a number), has not reached it (the key is present, the
  value is None) or has no status (the key is absent).
- A comparison of times is over the subjects who reached the event under both sides. It is always descriptive,
  with the paired occurrence table beside it, and never has an interval.
- Whether the event is reached can be a confirmatory endpoint, only when the experiment file names it
  beforehand as `reached:<metric>`; it is never put in the place of a time primary afterwards.
"""
import types

import pytest
from pydantic import ValidationError

import spread_reference as ref
from planspiel import stats
from planspiel.experiment import CHECKS, Experiment, check

ABSENT = object()


def engine():
    m = types.ModuleType("times")
    m.METRICS = {"t": {"kind": "time", "better": "lower", "unit": "h"}, "y": {"kind": "grade", "better": "lower"}}
    m.outcome = lambda state, pid: dict(state["patients"][pid])
    return m


def rows_for(a, b):
    """a, b: {seed: {pid: time | None | ABSENT}} - one world per seed and side."""
    rows = []
    for agent, seeds in (("A", a), ("B", b)):
        for seed, people in seeds.items():
            final = {"patients": {pid: ({"y": 1.0} if t is ABSENT else {"t": t, "y": 1.0})
                                  for pid, t in people.items()}}
            rows.append(ref.recorded({"method": "original", "agent": agent, "ok": True, "config": {"seed": seed},
                                      "start": final, "steps": []}))
    return rows


def passed(rows):
    return [check(name, [None] * len(rows), rows) for name, spec in CHECKS.items()
            if spec["scope"] == "world"]


def many(seeds=120, absent=False):
    """A reaches the event in two of three subjects, B in one of three; where both reach it A is one hour faster."""
    a = {s: {"p1": 4.0 + s % 5, "p2": 6.0 + s % 3, "p3": None} for s in range(seeds)}
    b = {s: {"p1": 5.0 + s % 5, "p2": None if s % 2 else 7.0 + s % 3, "p3": None} for s in range(seeds)}
    if absent:
        a[0]["p3"] = ABSENT
    return rows_for(a, b)


def codes(c):
    return [r["code"] for r in c["state"]["reasons"]]


# ------------------------------------------------------------------------------------ the time comparison

def test_a_time_comparison_is_always_descriptive_and_has_no_interval():
    rows = many()
    for asked in (False, True):
        c = stats.paired(rows, engine(), "A", "B", "t", primary=True, checks=passed(rows),
                         exploratory_intervals=asked)
        assert c["state"]["state"] == "descriptive" and codes(c) == ["conditional_on_reaching"]
        assert c["ci"] is None and c["favours"] is None and "exploratory" not in c
        assert c["difference"] == pytest.approx(-1.0)


def test_not_reached_is_not_a_missing_outcome():
    rows = many()
    c = stats.paired(rows, engine(), "A", "B", "t", primary=True, checks=passed(rows))
    assert c["missingness"]["outcome"]["subjects"] == 0 and "outcome_missing" not in codes(c)


def test_the_paired_occurrence_table():
    rows = many(seeds=120)
    c = stats.paired(rows, engine(), "A", "B", "t")
    # p1: both, every seed; p2: both in even seeds, only A in odd seeds; p3: neither
    assert c["occurrence"] == {"both": 120 + 60, "only_agent": 60, "only_reference": 0, "neither": 120,
                               "status_missing": 0}
    assert sum(c["occurrence"].values()) == c["patients"] == 360
    assert c["n"] == c["occurrence"]["both"] and c["neither"] == 120


def test_a_status_the_scenario_did_not_produce_is_missing_never_not_reached():
    rows = many(absent=True)
    c = stats.paired(rows, engine(), "A", "B", "t", primary=True, checks=passed(rows))
    assert c["occurrence"]["status_missing"] == 1 and c["occurrence"]["neither"] == 119
    assert c["neither"] == 119
    assert c["missingness"]["outcome"]["subjects"] == 1
    assert codes(c) == ["outcome_missing", "conditional_on_reaching"]


def test_the_disclosure_says_who_is_compared_and_why_it_is_not_the_effect():
    c = stats.paired(many(), engine(), "A", "B", "t")
    assert c["conditional"] == (
        "among the subjects who reached the event under both sides. Who belongs to that group depends on the "
        "outcomes under both sides, so this difference is not the effect on all subjects and may depend on how "
        "the two sides are coupled")


def test_the_report_prints_the_occurrence_table_with_the_time():
    rows = many()
    res = stats.compare(rows, engine(), {"primary": "t"}, ["B", "A"], checks=passed(rows))
    text = "\n".join(stats.lines(res, {"primary": "t", "_digest": "sha256:abc"}))
    assert "occurrence (matched subjects): both 180, only A 60, only B 0, neither 120, status missing 0" in text
    assert "descriptive only: a time among the subjects who reached the event under both sides" in text


# ------------------------------------------------------------------------------------- the reach endpoint

def test_reached_is_a_flag_defined_for_every_subject_with_a_status():
    rows = many()
    c = stats.paired(rows, engine(), "A", "B", "reached:t", primary=True, checks=passed(rows))
    assert c["metric"] == "reached:t" and c["kind"] == "flag" and c["reach_of"] == "t"
    assert c["n"] == c["patients"] == 360                       # every subject, reached or not
    assert c["agent_mean"] == pytest.approx(2 / 3) and c["reference_mean"] == pytest.approx(0.5)
    assert c["difference"] == pytest.approx(2 / 3 - 0.5)
    assert c["occurrence"]["both"] == 180


def test_reached_as_the_only_primary_can_be_confirmatory():
    rows = many()
    res = stats.compare(rows, engine(), {"primary": "reached:t"}, ["B", "A"], checks=passed(rows))
    (c,) = res["primary"]
    assert c["metric"] == "reached:t" and c["state"]["state"] == "confirmatory" and c["ci"][0] > 0
    assert c["favours"] is None and c["better"] is None        # a reach flag declares no better direction
    times = [x for x in res["exploratory"] if x["metric"] == "t"]
    assert len(times) == 1 and "conditional_on_reaching" in codes(times[0])


def test_a_missing_status_is_a_missing_outcome_of_the_reach_flag_never_false():
    rows = many(absent=True)
    c = stats.paired(rows, engine(), "A", "B", "reached:t", primary=True, checks=passed(rows))
    assert c["missingness"]["outcome"]["subjects"] == 1 and c["n"] == 359
    assert "outcome_missing" in codes(c) and c["ci"] is None


def test_beside_a_time_primary_the_reach_flag_is_shown_and_is_no_primary():
    rows = many()
    res = stats.compare(rows, engine(), {"primary": "t", "exploratory_intervals": False}, ["B", "A"],
                        checks=passed(rows))
    (time,) = res["primary"]
    assert time["metric"] == "t" and codes(time) == ["conditional_on_reaching"]
    (reach,) = [x for x in res["exploratory"] if x["metric"] == "reached:t"]
    assert codes(reach) == ["not_primary"] and reach["ci"] is None and reach["favours"] is None
    assert res["multiplicity"]["family"] == ["A"]              # one contrast: the flag is in no family


def test_with_another_primary_no_reach_flag_is_formed():
    rows = many()
    res = stats.compare(rows, engine(), {"primary": "y"}, ["B", "A"], checks=passed(rows))
    assert not [x for x in res["exploratory"] if x["metric"].startswith("reached:")]
    assert [x["metric"] for x in res["exploratory"]] == ["t"]


def test_reached_of_something_that_is_not_a_time_is_refused():
    with pytest.raises(ValueError, match=r"reached:y - `reached:` names a time metric: one of \['t'\]"):
        stats.paired(many(), engine(), "A", "B", "reached:y")
    with pytest.raises(ValueError, match="reached:nope"):
        stats.paired(many(), engine(), "A", "B", "reached:nope")


def test_a_time_defined_for_every_subject_gives_a_reach_flag_without_spread():
    a = {s: {"p1": 4.0 + s % 5} for s in range(40)}
    b = {s: {"p1": 5.0 + s % 5} for s in range(40)}
    rows = rows_for(a, b)
    c = stats.paired(rows, engine(), "A", "B", "reached:t", primary=True, checks=passed(rows))
    assert c["difference"] == 0 and c["between_seed_spread"] == "zero" and c["favours"] is None


# --------------------------------------------------------------------------------------- the experiment file

BASE = {"name": "x", "scenario": "illness_x", "seeds": {"start": 0, "stop": 3}, "agents": ["scan_now", "no_scan"]}


def test_an_experiment_file_names_the_reach_endpoint_as_its_primary():
    exp = Experiment.model_validate({**BASE, "analysis": {"primary": "reached:time_to_procedure_b_h"}})
    assert exp.analysis.primary == "reached:time_to_procedure_b_h"
    assert exp.notices() == []
    rare = Experiment.model_validate({**BASE, "analysis": {"primary": "reached:time_to_procedure_b_h",
                                                           "rare": ["reached:time_to_procedure_b_h"]}})
    assert rare.analysis.rare == ["reached:time_to_procedure_b_h"]


def test_reached_of_a_metric_that_is_not_a_time_is_refused_naming_the_times():
    with pytest.raises(ValidationError) as e:
        Experiment.model_validate({**BASE, "analysis": {"primary": "reached:grade_1"}})
    assert "reached:grade_1" in str(e.value) and "time_to_procedure_b_h" in str(e.value)


def test_a_time_primary_is_valid_and_says_what_it_can_show_when_the_file_is_loaded():
    exp = Experiment.model_validate({**BASE, "analysis": {"primary": "time_to_procedure_b_h"}})
    (notice,) = exp.notices()
    assert notice == ("analysis.primary time_to_procedure_b_h is a time: its comparison is over the subjects who "
                      "reached the event under both sides and is descriptive only. For a confirmatory statement on "
                      "whether the event is reached, name reached:time_to_procedure_b_h as the primary.")


def test_another_primary_has_no_notice():
    assert Experiment.model_validate({**BASE, "analysis": {"primary": "grade_1"}}).notices() == []
    assert Experiment.model_validate(BASE).notices() == []


def test_the_notice_travels_with_the_analysis_and_is_printed_in_the_report():
    from planspiel.analysis import analysis_spec
    exp = Experiment.model_validate({**BASE, "analysis": {"primary": "time_to_procedure_b_h"}})
    spec = analysis_spec(exp, exp.engine())
    assert spec["notices"] == exp.notices()
    assert "notices" not in analysis_spec(exp)                 # without the scenario: the analysis and its digest
    plain = analysis_spec(Experiment.model_validate({**BASE, "analysis": {"primary": "grade_1"}}))
    assert "notices" not in plain
    from planspiel import core
    assert spec["_digest"] == core.digest(exp.analysis.model_dump())       # a notice is no part of the identity
    rows = many()
    res = stats.compare(rows, engine(), {"primary": "t"}, ["B", "A"], checks=passed(rows))
    text = "\n".join(stats.lines(res, {"primary": "t", "_digest": "sha256:abc", "notices": ["a notice."]}))
    assert "Notice: a notice." in text
