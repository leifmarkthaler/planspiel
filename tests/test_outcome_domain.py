"""An outcome satisfies its declared kind before any statistic is computed.

A flag is 0, 1 or missing - as a bool, an int or a float. Any other value is an analysis error that names the
metric, the subject and the value, whatever the estimand and whoever asks (a comparison, an axis comparison, the
outcome table, the intervention effects). The scenario checks refuse a flag that returns anything else, so a
model with such an outcome does not pass authoring.
"""
import sys
import types

import pytest

import spread_reference as ref
from planspiel import analysis, scenarios, stats
from planspiel.checks import check_scenario
from planspiel.model import Model, compile_into, fire, set_

# on a source without the rule the tests fail one by one: the error class falls back to ValueError and the rule
# itself is looked up where it is used
OutcomeDomainError = getattr(scenarios, "OutcomeDomainError", ValueError)


def outcome_problem(kind, value):
    return scenarios.outcome_problem(kind, value)

FLAG = ref.engine("flag", better="lower")


def rows(a, b, seeds=100):
    """`seeds` worlds per agent, two subjects each: agent A's values `a`, agent B's `b`."""
    return ref.rows({s: list(a) for s in range(seeds)}, {s: list(b) for s in range(seeds)})


# ---------------------------------------------------------------- the rule

@pytest.mark.parametrize("value", [None, True, False, 0, 1, 0.0, 1.0])
def test_a_flag_is_zero_one_or_missing(value):
    assert outcome_problem("flag", value) is None


@pytest.mark.parametrize("value", [2, 3, -1, 0.5, 1.0000001, "1", "yes", [1], float("nan"), float("inf")])
def test_any_other_value_of_a_flag_is_named(value):
    assert outcome_problem("flag", value) == f"a flag is 0, 1 or missing, not {value!r}"


# ---------------------------------------------------------------- every estimand, every caller

@pytest.mark.parametrize("estimand", ["seed_weighted", "patient_weighted"])
def test_a_flag_with_2_and_3_is_refused_for_every_estimand(estimand):
    """100 seeds, agent A's flag 2 and 3, agent B's 0 and 0: before, the seed-weighted comparison gave a
    difference of 2.5 with an interval and was within tested conditions."""
    with pytest.raises(OutcomeDomainError) as info:
        stats.paired(rows([2, 3], [0, 0]), FLAG, "A", "B", "y", estimand=estimand)
    text = str(info.value)
    assert "metric y" in text and "subject p0" in text and "seed 0" in text and "not 2" in text
    assert isinstance(info.value, ValueError)


@pytest.mark.parametrize("call", [
    lambda r: stats.pairs(r, FLAG, "A", "B", "y"),
    lambda r: stats.bounds(r, FLAG, "A", "B", "y"),
    lambda r: stats.compare(r, FLAG, {"primary": "y", "estimand": "seed_weighted"}, ["A", "B"]),
    lambda r: stats.compare(r, FLAG, None, ["A", "B"]),
    lambda r: analysis.outcomes(r, FLAG),
], ids=["pairs", "bounds", "compare seed-weighted", "compare without an analysis", "outcome table"])
def test_every_reader_of_outcomes_refuses_it(call):
    with pytest.raises(OutcomeDomainError, match="metric y"):
        call(rows([2, 3], [0, 0], seeds=12))


def test_an_axis_comparison_refuses_it():
    r = []
    for level, values in (("lo", [0, 1]), ("hi", [2, 3])):
        for s in range(12):
            r.append(ref.recorded({"method": "original", "agent": "A", "ok": True, "config": {"seed": s, "level": level},
                                   "start": {"patients": {f"p{i}": {"y": v} for i, v in enumerate(values)}}, "steps": []}))
    with pytest.raises(OutcomeDomainError, match="metric y"):
        stats.compare_axis(r, FLAG, {"primary": "y", "compare": {"axis": "level", "reference": "lo"}})


def test_no_classification_is_produced_for_it():
    """The refusal comes before the tested-conditions lookup: there is no result to classify."""
    looked = []
    original = stats.tested_state
    stats.tested_state = lambda *a, **k: looked.append(a) or original(*a, **k)
    try:
        with pytest.raises(OutcomeDomainError):
            stats.paired(rows([2, 3], [0, 0]), FLAG, "A", "B", "y", estimand="seed_weighted")
    finally:
        stats.tested_state = original
    assert looked == []


# ---------------------------------------------------------------- valid inputs are unchanged

@pytest.mark.parametrize("estimand", ["seed_weighted", "patient_weighted"])
def test_valid_flags_in_any_spelling_give_one_result(estimand):
    spellings = [([True, False], [False, False]), ([1, 0], [0, 0]), ([1.0, 0.0], [0.0, 0.0])]
    results = [stats.paired(rows(a, b, seeds=30), FLAG, "A", "B", "y", estimand=estimand) for a, b in spellings]
    assert results[0]["difference"] == 0.5 and results[0] == results[1] == results[2]


def test_a_missing_flag_stays_missing():
    got = stats.pairs(rows([None, 1], [0, 0], seeds=3), FLAG, "A", "B", "y")
    assert got[(0, (), "p0")] == (None, 0.0) and got[(0, (), "p1")] == (1.0, 0.0)


def test_other_kinds_are_not_held_to_the_flag_rule():
    for kind in ("grade", "count", "time"):
        result = stats.paired(rows([2, 3], [0, 0], seeds=30), ref.engine(kind), "A", "B", "y")
        assert result["difference"] == 2.5


# ---------------------------------------------------------------- the scenario checks

def model(flag_expression):
    m = Model("flagged", version="0.1.0", horizon_min=24 * 60, subjects=3, arrival="(index - 1) * 60",
              params={}, doc="a flag outcome")
    m.state("treated", init="False", doc="treated")
    m.event("outcome", terminal=True, doc="the outcome is determined")
    m.action("decide", role="patient", fields={"treat": {"type": "bool", "doc": "treat"}}, on=["start"],
             effects=[set_("treated", "treat"), fire("outcome", delay=30)])
    m.outcome("y", flag_expression, kind="flag")
    module = types.ModuleType("_test_model_flagged")
    sys.modules[module.__name__] = module
    compile_into(module.__dict__, m, policies={"patient": {"all": lambda obs: {"treat": True}}})
    return module


def test_a_declarative_model_returning_3_for_a_flag_fails_the_scenario_checks():
    failures = check_scenario(model("3"), range(2))
    assert failures["outcomes"] and all("metric y" in f and "not 3" in f for f in failures["outcomes"])
    assert not any(v for k, v in failures.items() if k != "outcomes")


def test_a_declarative_model_with_a_valid_flag_passes_them():
    assert not any(check_scenario(model("treated"), range(2)).values())


def test_the_packaged_scenarios_have_no_outcome_outside_its_kind():
    for name in ("illness_x", "illness_y", "long_term_monitoring", "triage_desk", "causal_reference",
                 "causal_reference_shared", "declarative_reference", "shared_bay", "two_job_queue",
                 "information_acquisition"):
        assert check_scenario(scenarios.load(name), range(2))["outcomes"] == [], name


# ---------------------------------------------------------------- the intervention effects are a reader too

def intervention_pair(original, branch):
    """One applied intervention after decision 0 on p0; `original` and `branch`: the subjects' flags at the end."""
    action = {"treat": True}
    def final(values):
        return {"patients": {f"p{i}": {"y": v} for i, v in enumerate(values)}}
    forced = {"decision": 1, "decided": ["p0"], "agents": {"p0": {"kind": "forced", "action": action}},
              "proposed_actions": {"p0": action}, "applied_actions": {"p0": action}, "invalid_actions": {}}
    o = {"id": "o", "method": "original", "agent": "A", "ok": True, "config": {"seed": 1},
         "steps": [{"record": {"decision": 1, "decided": ["p0"]}, "state": final(original)}]}
    b = {"id": "b", "method": "checkpoint_branch", "ok": True, "config": {"seed": 1},
         "steps": [{"record": forced, "state": final(branch)}]}
    return {"intervention": True, "original": o, "branch": b, "k": 0, "action": action, "decider": None,
            "targets": ["p0"]}


@pytest.mark.parametrize("original,branch,where", [([0, 2], [1, 0], "in the original world"),
                                                   ([0, 0], [1, 3], "in the branch")],
                         ids=["in the original", "in the branch"])
def test_the_intervention_effects_refuse_a_flag_outside_its_domain(original, branch, where):
    with pytest.raises(OutcomeDomainError) as info:
        analysis._intervention_effects([intervention_pair(original, branch)], FLAG, "y")
    assert "metric y" in str(info.value) and "subject p1" in str(info.value) and where in str(info.value)


def test_the_intervention_effects_accept_valid_flags():
    (g,) = analysis._intervention_effects([intervention_pair([0, 0], [1, 0])], FLAG, "y")
    assert (g["system"]["observed_pairs"], g["system"]["changed"]) == (2, 1)
