"""A recorded outcome that is not finite (NaN, +inf, -inf) is an analysis error in every reader.

A count, a time and a grade are finite numbers. A value that is not is never read as missing, as zero or as
"not reached": comparisons, the outcome table, the intervention effects, the reach flag and the scenario's own
outcome check refuse it with the same error, which names the metric, the subject and the value. None stays
missing (for a time: not reached), and zero stays an observed value. A summary written by an earlier version
that recorded such a value is shown as recorded and said to be no analysis of this version."""
import math
import types

import pytest

import spread_reference as ref
from planspiel import analysis, stats
from planspiel.checks import check_scenario
from planspiel.scenarios import OutcomeDomainError, outcome_problem
from test_unavailable_results import intervention_engine, intervention_pair

BAD = [float("nan"), float("inf"), float("-inf")]
KINDS = ["count", "time", "grade"]


def engine(kind):
    m = types.ModuleType("values")
    m.METRICS = {"y": {"kind": kind, "better": "lower"}}
    m.outcome = lambda state, pid: dict(state["patients"][pid])
    return m


def rows(a, b, seeds=12):
    out = []
    for agent, values in (("A", a), ("B", b)):
        for seed in range(seeds):
            final = {"patients": {f"p{i}": {"y": v} for i, v in enumerate(values)}}
            out.append(ref.recorded({"method": "original", "agent": agent, "ok": True, "config": {"seed": seed},
                                     "start": final, "steps": []}))
    return out


# ------------------------------------------------------------------------------------------------- the rule

@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("value", BAD)
def test_a_value_that_is_not_finite_is_outside_every_numeric_kind(kind, value):
    text = outcome_problem(kind, value)
    assert text is not None and "non-finite outcome value" in text and f"a {kind} is a finite number" in text


@pytest.mark.parametrize("kind", KINDS)
def test_missing_and_zero_are_not_touched(kind):
    assert outcome_problem(kind, None) is None and outcome_problem(kind, 0) is None
    assert outcome_problem(kind, 0.0) is None and outcome_problem(kind, 3) is None


def test_a_flag_that_is_not_finite_was_and_is_outside_its_domain():
    for value in BAD:
        assert outcome_problem("flag", value) is not None


# -------------------------------------------------------------------------------------------- every reader

@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("value", BAD)
def test_a_comparison_refuses_it_naming_the_metric_the_subject_and_the_value(kind, value):
    with pytest.raises(OutcomeDomainError) as e:
        stats.paired(rows([1.0, value], [1.0, 1.0]), engine(kind), "A", "B", "y")
    text = str(e.value)
    assert "metric y" in text and "subject p1" in text and "non-finite outcome value" in text and "under A" in text


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("position", [0, 1, 2])
def test_the_outcome_table_refuses_it_wherever_it_stands(kind, position):
    values = [3.0, 4.0, 5.0]
    values[position] = math.nan
    with pytest.raises(OutcomeDomainError, match="metric y: subject p%d" % position):
        analysis.outcomes(rows(values, [1.0, 2.0, 3.0]), engine(kind))


def test_the_outcome_table_never_shows_it_as_an_unavailable_mean():
    """Before: the mean and the extrema of the row were "unavailable (non-finite value)" and the table was valid."""
    try:
        table = analysis.outcomes(rows([math.inf, 1.0], [1.0, 1.0]), engine("grade"))
    except OutcomeDomainError:
        return
    raise AssertionError(f"a table was returned: {table}")


@pytest.mark.parametrize("value", BAD)
def test_the_intervention_effects_refuse_it_in_the_original_and_in_the_branch(value):
    e = intervention_engine("grade")
    for before, after, where in (({"p1": value}, {"p1": 1.0}, "original"), ({"p1": 1.0}, {"p1": value}, "branch")):
        with pytest.raises(OutcomeDomainError, match="non-finite outcome value") as err:
            analysis.intervention_effects([intervention_pair("A", before, after)], e, "y")
        assert where in str(err.value)


@pytest.mark.parametrize("value", BAD)
def test_a_time_that_is_not_finite_is_never_reached_and_never_not_reached(value):
    e = engine("time")
    with pytest.raises(OutcomeDomainError):
        stats.paired(rows([1.0, value], [1.0, 1.0]), e, "A", "B", "reached:y")
    with pytest.raises(OutcomeDomainError):
        stats.paired(rows([1.0, value], [1.0, 1.0]), e, "A", "B", "y")


def test_a_time_of_none_is_still_not_reached_and_a_count_of_zero_is_still_observed():
    c = stats.paired(rows([1.0, None], [1.0, 1.0]), engine("time"), "A", "B", "y")
    assert c["occurrence"]["only_reference"] == 12 and c["missingness"]["outcome"]["subjects"] == 0
    z = stats.paired(rows([0, 2], [1, 2]), engine("count"), "A", "B", "y")
    assert z["n"] == 24 and z["difference"] == pytest.approx(-0.5)


def test_the_analysis_of_an_experiment_raises_and_writes_no_table():
    from planspiel.experiment import Experiment
    bad = rows([1.0, math.nan], [1.0, 1.0])
    exp = types.SimpleNamespace(analysis=None, agents=["A", "B"], axis_mode=lambda: False)
    with pytest.raises(OutcomeDomainError):
        analysis.analyse(exp, bad, [], engine("grade"), [])
    assert Experiment is not None


# ---------------------------------------------------------------------------------- the scenario's own check

def scenario_with(value):
    """A packaged scenario whose outcome reports `value` as every subject's cost."""
    from planspiel.scenarios import load
    real = load("two_job_queue")
    m = types.ModuleType("two_job_queue_with_a_value")
    m.__dict__.update({k: v for k, v in vars(real).items() if not k.startswith("__")})
    m.__file__ = real.__file__
    m.outcome = lambda state, sid: {**real.outcome(state, sid), "cost": value}
    return m


def test_the_scenario_outcome_check_fails_for_a_value_that_is_not_finite():
    for value in BAD:
        failures = check_scenario(scenario_with(value), range(2))
        assert failures["outcomes"] and all("metric cost" in f and "non-finite outcome value" in f
                                            for f in failures["outcomes"])
    assert check_scenario(scenario_with(15), range(2))["outcomes"] == []


# ------------------------------------------------------------- a summary saved by an earlier version

SAVED_ROW = {"agent": "A", "metric": "y", "kind": "grade", "unit": None, "better": "lower", "safety": False,
             "patients": 3, "seeds": 1, "n": 3, "mean": None, "mean_reason": "non-finite value", "min": None,
             "max": None, "extrema_reason": "non-finite value", "ci95_seeds": None}


def test_a_saved_table_with_such_a_value_is_shown_as_recorded_and_said_to_be_no_analysis_of_this_version():
    text = "\n".join(analysis.outcome_lines([SAVED_ROW]))
    assert "mean unavailable (non-finite value)" in text                  # as recorded
    assert analysis.NON_FINITE_RECORDED in text
    assert "not a valid analysis of this version" in analysis.NON_FINITE_RECORDED


def test_a_saved_table_with_a_number_that_is_not_finite_gets_the_same_line():
    row = {**SAVED_ROW, "mean": float("inf"), "min": 1.0, "max": float("inf")}
    row.pop("mean_reason"), row.pop("extrema_reason")
    assert analysis.NON_FINITE_RECORDED in "\n".join(analysis.outcome_lines([row]))


def test_a_table_of_finite_values_has_no_such_line():
    table = analysis.outcomes(rows([1.0, 2.0], [1.0, 1.0]), engine("grade"))
    assert analysis.NON_FINITE_RECORDED not in "\n".join(analysis.outcome_lines(table))


def test_a_sum_beyond_binary64_of_finite_values_is_still_unavailable_and_no_error():
    """Finite outcomes are valid; that their sum cannot be formed is a property of the arithmetic, kept as it was."""
    table = analysis.outcomes(rows([1e308, 1e308], [1.0, 1.0], seeds=1), engine("grade"))
    a = next(t for t in table if t["agent"] == "A")
    assert a["mean"] is None and a["mean_reason"] == stats.SUM_BEYOND
    assert analysis.NON_FINITE_RECORDED not in "\n".join(analysis.outcome_lines(table))


def test_studio_prints_the_same_line_for_a_saved_table_with_such_a_value():
    import jinja2
    import os
    import planspiel.studio as studio
    from planspiel.studio import plots
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(os.path.join(os.path.dirname(studio.__file__), "templates")),
                             autoescape=True)

    def draw(table):
        return env.get_template("_plots.html").render(e={"summary": {"outcomes": table}}, outcomes=plots.outcomes,
                                                       comparison_sets=plots.comparison_sets, few_seeds=stats.FEW_SEEDS)
    assert analysis.NON_FINITE_RECORDED in draw([SAVED_ROW])
    finite = analysis.outcomes(rows([1.0, 2.0], [1.0, 1.0]), engine("grade"))
    assert analysis.NON_FINITE_RECORDED not in draw(finite)
