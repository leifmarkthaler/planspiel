"""The domain of each compared outcome kind, and the flag as a rate.

    flag    0, 1 or missing                                   (tests/test_outcome_domain.py)
    count   a whole number, not negative, or missing; zero is an observed value
    time    a number, not negative, or None: the event was not reached - an observed non-occurrence, not a
            domain error
    grade   a number, within the metric's declared `min` and `max` where it declares them, or missing

A time or a grade that is not finite is left to the handling that existed before: a comparison refuses it, a
summary shows it unavailable with its reason.

A bool is a flag, never a count, a time or a grade. Truth, category and label metrics are not compared and have
no rule. A flag is a rate in the outcome table whether its values are bools or 0/1 numbers.
"""
import pytest

import spread_reference as ref
from planspiel import analysis, scenarios, stats
from planspiel.checks import _summary

OutcomeDomainError = getattr(scenarios, "OutcomeDomainError", ValueError)


def problem(kind, value, **metric):
    return scenarios.outcome_problem(kind, value, {"kind": kind, **metric})


@pytest.mark.parametrize("kind,value", [
    ("count", 0), ("count", 3), ("count", 4.0), ("count", None),
    ("time", 0), ("time", 12.5), ("time", 3), ("time", None),
    ("grade", -2.5), ("grade", 0), ("grade", 7), ("grade", None),
    ("truth", "B"), ("truth", 2), ("category", "urgent"), ("label", [1])])
def test_values_inside_the_domain(kind, value):
    assert problem(kind, value) is None


@pytest.mark.parametrize("kind,value,says", [
    ("count", -1, "a count is a whole number, not negative, or missing, not -1"),
    ("count", 2.5, "a count is a whole number, not negative, or missing, not 2.5"),
    ("count", True, "a count is a whole number, not negative, or missing, not True"),
    ("count", "3", "a count is a whole number, not negative, or missing, not '3'"),
    ("count", float("inf"), "a non-finite outcome value inf: a count is a finite number"),
    ("time", -5, "a time is a number, not negative, or None (not reached), not -5"),
    ("time", False, "a time is a number, not negative, or None (not reached), not False"),
    ("time", "soon", "a time is a number, not negative, or None (not reached), not 'soon'"),
    ("grade", True, "a grade is a number, or missing, not True"),
    ("grade", "high", "a grade is a number, or missing, not 'high'")])
def test_values_outside_the_domain_are_named(kind, value, says):
    assert problem(kind, value) == says


@pytest.mark.parametrize("kind", ["time", "grade"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_a_time_or_grade_that_is_not_finite_is_outside_its_kind(kind, value):
    """An analysis error in every reader (0.5.5, external reply): the comparison and the outcome table refuse it
    with the same error; the table no longer shows the mean as unavailable."""
    assert "non-finite outcome value" in problem(kind, value)
    with pytest.raises(ValueError, match="non-finite outcome value"):
        stats.paired(rows([1.0, value], [1.0, 1.0]), ref.engine(kind), "A", "B", "y")
    with pytest.raises(ValueError, match="non-finite outcome value"):
        analysis.outcomes(rows([1.0, value], [1.0, 1.0]), ref.engine(kind))


def test_a_grade_is_held_to_the_range_its_metric_declares():
    assert problem("grade", 3, min=0, max=3) is None and problem("grade", 0, min=0, max=3) is None
    assert problem("grade", 4, min=0, max=3) == "a grade of this metric lies in [0, 3], not 4"
    assert problem("grade", -1, min=0) == "a grade of this metric is at least 0, not -1"
    assert problem("grade", 11, max=10) == "a grade of this metric is at most 10, not 11"
    assert problem("grade", 99) is None                                    # no range declared: none applied


def test_a_declared_range_must_be_numbers_in_order():
    def metrics(**y):
        e = ref.engine("grade")
        e.METRICS["y"].update(y)
        return scenarios.metric_problems(e.METRICS)
    assert metrics(min=0, max=3) == [] and metrics() == []
    assert metrics(min=3, max=0) == ["METRICS y: min 3 above max 0"]
    assert metrics(min="0") == ["METRICS y: min / max must be numbers"]
    flag = ref.engine("flag")
    flag.METRICS["y"]["max"] = 1
    assert scenarios.metric_problems(flag.METRICS) == ["METRICS y: min / max are for a grade, not a flag"]


# ---------------------------------------------------------------- every reader

def rows(a, b, seeds=12):
    return ref.rows({s: list(a) for s in range(seeds)}, {s: list(b) for s in range(seeds)})


@pytest.mark.parametrize("kind,bad,word", [("count", [1, -1], "count"), ("count", [1, 2.5], "count"),
                                           ("time", [3.0, -5], "time"), ("grade", [1, "high"], "grade")])
@pytest.mark.parametrize("estimand", ["patient_weighted", "seed_weighted"])
def test_a_comparison_refuses_a_value_outside_its_kind(kind, bad, word, estimand):
    with pytest.raises(OutcomeDomainError) as info:
        stats.paired(rows(bad, [1, 1]), ref.engine(kind), "A", "B", "y", estimand=estimand)
    assert "metric y" in str(info.value) and "subject p1" in str(info.value) and f"a {word}" in str(info.value)


def test_the_outcome_table_refuses_it_too():
    with pytest.raises(OutcomeDomainError, match="metric y: subject p1 .*a count"):
        analysis.outcomes(rows([1, -1], [1, 1]), ref.engine("count"))


def test_a_declared_range_reaches_the_comparison():
    e = ref.engine("grade")
    e.METRICS["y"].update(min=0, max=3)
    with pytest.raises(OutcomeDomainError, match=r"metric y: subject p1 .*lies in \[0, 3\], not 4"):
        stats.paired(rows([1, 4], [1, 1]), e, "A", "B", "y")
    assert stats.paired(rows([1, 3], [1, 1]), e, "A", "B", "y")["difference"] == 1.0


# ---------------------------------------------------------------- not reached, zero, missing

def test_a_time_not_reached_is_not_a_domain_error():
    got = stats.pairs(rows([10.0, None], [12.0, None], seeds=3), ref.engine("time"), "A", "B", "y")
    assert got[(0, (), "p0")] == (10.0, 12.0) and got[(0, (), "p1")] == (None, None)
    c = stats.paired(rows([10.0, None], [12.0, 8.0]), ref.engine("time"), "A", "B", "y")
    assert c["difference"] == -2.0 and c["n"] == 12 and c["only_reference"] == 12


def test_a_count_of_zero_is_an_observed_value():
    c = stats.paired(rows([0, 0], [1, 0]), ref.engine("count"), "A", "B", "y")
    assert (c["n"], c["patients"], c["difference"]) == (24, 24, -0.5)
    assert c["missingness"]["outcome"]["subjects"] == 0


def test_a_missing_count_stays_missing_and_is_never_zero():
    c = stats.paired(rows([None, 2], [1, 2]), ref.engine("count"), "A", "B", "y")
    assert (c["n"], c["patients"]) == (12, 24) and c["missingness"]["outcome"]["subjects"] == 12
    assert c["difference"] == 0.0


def test_a_missing_flag_is_never_false():
    table = analysis.outcomes(rows([None, True], [False, False]), ref.engine("flag"))
    a = next(t for t in table if t["agent"] == "A")
    assert (a["n"], a["patients"], a["true"], a["rate"]) == (12, 24, 12, 1.0)


# ---------------------------------------------------------------- the flag is a rate, in every spelling

@pytest.mark.parametrize("spelling", [[True, False, False], [1, 0, 0], [1.0, 0.0, 0.0]], ids=["bool", "int", "float"])
def test_a_flag_is_a_rate_in_the_outcome_table_whatever_its_spelling(spelling):
    table = analysis.outcomes(rows(spelling, [0, 0, 0]), ref.engine("flag"))
    a = next(t for t in table if t["agent"] == "A")
    assert (a["true"], a["n"], a["rate"]) == (12, 36, 0.3333)
    assert "mean" not in a and "min" not in a and "ci95_seeds" in a
    assert isinstance(a["true"], int)


def test_the_three_spellings_give_the_same_row():
    made = [next(t for t in analysis.outcomes(rows(s, [0, 0, 0]), ref.engine("flag")) if t["agent"] == "A")
            for s in ([True, False, False], [1, 0, 0], [1.0, 0.0, 0.0])]
    assert made[0] == made[1] == made[2]


def test_the_scenario_checks_summarise_a_flag_as_a_rate_too():
    e = ref.engine("flag")
    assert _summary([{"y": 1}, {"y": 0}, {"y": 0}, {"y": None}], e) == {"y": {"rate": 1 / 3, "n": 3}}
    assert _summary([{"y": True}, {"y": False}], e) == {"y": {"rate": 0.5, "n": 2}}


def test_a_truth_metric_keeps_its_reading():
    e = ref.engine("truth")
    table = analysis.outcomes(rows(["B", "A"], ["A", "A"]), e)
    assert next(t for t in table if t["agent"] == "A")["counts"] == {"A": 12, "B": 12}


# ---------------------------------------------------------------- nothing packaged is refused

def test_the_packaged_scenarios_and_reference_worlds_stay_inside_their_domains():
    from planspiel.checks import check_scenario
    for name in ("illness_x", "illness_y", "long_term_monitoring", "triage_desk", "causal_reference",
                 "causal_reference_shared", "declarative_reference", "shared_bay", "two_job_queue",
                 "information_acquisition"):
        engine = scenarios.load(name)
        assert scenarios.metric_problems(engine.METRICS) == [], name
        assert check_scenario(engine, range(3))["outcomes"] == [], name
