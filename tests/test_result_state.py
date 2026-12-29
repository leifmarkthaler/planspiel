"""One state per comparison, decided once by one function: confirmatory, exploratory or descriptive.

`stats.result_state(facts)` holds the whole rule. A comparison is confirmatory only when it is a prespecified
primary contrast, within tested conditions, in a defined family, with every check in scope passed or not
applicable, and with nothing missing. Otherwise it is exploratory (an interval on request, marked, never a
direction) or descriptive (the estimate only). `shows` is all a reader may print."""
import pytest

from planspiel import stats

OK = {"status": "passed", "failed": [], "not_executed": []}
NONE = {"outcome": {"subjects": 0}, "execution": {"worlds": 0}, "population_mismatch": {"subjects": 0}}


def facts(**change):
    base = {"role": "primary", "tested": "within", "family": False, "missingness": NONE, "checks": OK,
            "kind": "flag", "estimand": "patient_weighted", "bounds": None, "scope_not_stated": False,
            "stratum_missing": 0, "exploratory_intervals": False, "estimate": True, "interval": True,
            "excludes_zero": True, "few_seeds": False, "spread": "positive", "caution": False, "zero_width": False}
    return {**base, **change}


def state(**change):
    return stats.result_state(facts(**change))


def codes(s):
    return [r["code"] for r in s["reasons"]]


def missing(outcome=0, worlds=0, mismatch=0):
    return {"outcome": {"subjects": outcome}, "execution": {"worlds": worlds},
            "population_mismatch": {"subjects": mismatch}}


# ----------------------------------------------------------------------------------------------- the shape

def test_the_state_has_its_fields_and_names_its_rule():
    s = state()
    assert sorted(s) == ["checks", "direction_withheld", "reasons", "rule", "shows", "state"]
    assert s["rule"] == stats.RULE == "result-state/1"
    assert sorted(s["shows"]) == ["direction", "estimate", "interval"]


def test_everything_in_order_is_confirmatory():
    s = state()
    assert s["state"] == "confirmatory" and s["reasons"] == [] and s["direction_withheld"] == []
    assert s["shows"] == {"estimate": True, "interval": "primary", "direction": "confirmatory"}


def test_a_confirmatory_interval_that_includes_zero_shows_no_direction():
    s = state(excludes_zero=False)
    assert s["state"] == "confirmatory" and s["shows"]["interval"] == "primary" and s["shows"]["direction"] is None
    assert s["direction_withheld"] == ["interval_includes_zero"]


@pytest.mark.parametrize("change, code", [
    ({"few_seeds": True}, "too_few_seeds"), ({"spread": "zero"}, "zero_spread"),
    ({"spread": "undetermined"}, "spread_undetermined"), ({"caution": True}, "rarity_caution"),
    ({"zero_width": True}, "zero_width"),
])
def test_the_numeric_conditions_withhold_the_direction_and_keep_the_state(change, code):
    s = state(**change)
    assert s["state"] == "confirmatory" and s["shows"]["interval"] == "primary"
    assert s["shows"]["direction"] is None and code in s["direction_withheld"]


# -------------------------------------------------------------------------------- each reason, on its own

@pytest.mark.parametrize("change, code", [
    ({"role": "other"}, "not_primary"), ({"role": "by_world"}, "not_primary"),
    ({"tested": "outside"}, "outside_tested_conditions"),
    ({"tested": "outside", "family": True}, "family_not_validated"),
    ({"checks": None}, "no_checks"),
    ({"scope_not_stated": True}, "family_scope_not_stated"),
    ({"stratum_missing": 1}, "stratum_missing"),
])
def test_a_reason_that_allows_an_interval_on_request(change, code):
    s = state(**change)
    assert s["state"] == "descriptive" and codes(s) == [code]
    assert s["shows"] == {"estimate": True, "interval": None, "direction": None}
    asked = state(exploratory_intervals=True, **change)
    assert asked["state"] == "exploratory" and codes(asked) == [code]
    assert asked["shows"] == {"estimate": True, "interval": "exploratory", "direction": None}


@pytest.mark.parametrize("change, code", [
    ({"tested": "inadequate"}, "known_inadequate"),
    ({"missingness": missing(outcome=3)}, "outcome_missing"),
    ({"missingness": missing(worlds=2)}, "execution_missing"),
    ({"missingness": missing(mismatch=1)}, "population_mismatch"),
    ({"checks": {"status": "failed", "failed": ["e1_playback"], "not_executed": []}}, "check_failed"),
    ({"checks": {"status": "not executed", "failed": [], "not_executed": ["e6_verified"]}}, "check_not_executed"),
    ({"kind": "time"}, "conditional_on_reaching"),
    ({"estimate": False}, "estimate_unavailable"),
    ({"interval": False}, "interval_unavailable"),
])
def test_a_reason_that_forbids_every_interval(change, code):
    for asked in (False, True):
        s = state(exploratory_intervals=asked, **change)
        assert s["state"] == "descriptive" and code in codes(s)
        assert s["shows"]["interval"] is None and s["shows"]["direction"] is None


def test_the_reasons_carry_their_counts_and_ids():
    s = state(missingness=missing(outcome=3, worlds=2, mismatch=1),
              checks={"status": "failed", "failed": ["e1_playback", "e5_invariants"], "not_executed": ["e6_verified"]},
              stratum_missing=2)
    by = {r["code"]: r for r in s["reasons"]}
    assert by["outcome_missing"]["subjects"] == 3 and by["execution_missing"]["worlds"] == 2
    assert by["population_mismatch"]["subjects"] == 1 and by["stratum_missing"]["strata"] == 2
    assert by["check_failed"]["checks"] == ["e1_playback", "e5_invariants"]
    assert by["check_not_executed"]["checks"] == ["e6_verified"]


def test_every_reason_that_applies_is_listed():
    s = state(role="other", tested="outside", checks=None, missingness=missing(outcome=1))
    assert codes(s) == ["not_primary", "no_checks", "outside_tested_conditions", "outcome_missing"]


def test_a_lost_world_is_one_finding_not_two():
    """Every lost world fails `runs_completed`; it is reported once, as execution missingness."""
    s = state(missingness=missing(worlds=1),
              checks={"status": "failed", "failed": ["runs_completed"], "not_executed": []})
    assert codes(s) == ["execution_missing"]
    both = state(missingness=missing(worlds=1),
                 checks={"status": "failed", "failed": ["runs_completed", "e1_playback"], "not_executed": []})
    assert codes(both) == ["check_failed", "execution_missing"]
    assert both["reasons"][0]["checks"] == ["e1_playback"]
    alone = state(checks={"status": "failed", "failed": ["runs_completed"], "not_executed": []})
    assert codes(alone) == ["check_failed"]                   # failed without a lost world of this comparison


def test_the_checks_verdict_is_part_of_the_state():
    assert state()["checks"] == OK
    assert state(checks=None)["checks"] == {"status": "not executed", "failed": [], "not_executed": []}


def test_not_applicable_checks_do_not_stand_in_the_way():
    s = state(checks={"status": "not applicable", "failed": [], "not_executed": []})
    assert s["state"] == "confirmatory"


def test_a_direction_is_never_shown_outside_the_confirmatory_state():
    for change in ({"role": "other"}, {"tested": "outside"}, {"checks": None}, {"scope_not_stated": True}):
        for asked in (False, True):
            assert state(exploratory_intervals=asked, **change)["shows"]["direction"] is None


# ------------------------------------------------------------------- the sensitivity statement for a flag

BOUNDS = {"lower": 0.02, "upper": 0.3, "subjects": 100, "missing_values": 4, "worlds_unknown_size": 0}


def test_a_flag_with_missing_outcomes_whose_bounds_exclude_zero_has_a_sensitivity_direction():
    s = state(missingness=missing(outcome=4), bounds=BOUNDS)
    assert s["state"] == "descriptive" and s["shows"]["interval"] is None
    assert s["shows"]["direction"] == "sensitivity"


@pytest.mark.parametrize("change", [
    {"bounds": {**BOUNDS, "lower": -0.02}},                       # the bounds include zero
    {"bounds": {**BOUNDS, "worlds_unknown_size": 1}},             # worlds lost under both: counted, not bounded
    {"bounds": None},
    {"kind": "count"},                                            # bounds exist for a flag only
    {"estimand": "seed_weighted"},
    {"missingness": missing(outcome=4, mismatch=1)},              # a population mismatch
])
def test_the_sensitivity_direction_needs_every_condition(change):
    s = state(**{"missingness": missing(outcome=4), "bounds": BOUNDS, **change})
    assert s["shows"]["direction"] is None and s["state"] == "descriptive"


def test_no_sensitivity_direction_without_missing_outcomes():
    assert state(bounds=BOUNDS)["shows"]["direction"] == "confirmatory"


# ------------------------------------------------------------------------------------ the checks in scope

def chk(cid, status, affected=(), scope="world", unidentified=0):
    return {"id": cid, "check": cid, "scope": scope, "status": status, "affected": list(affected),
            "unidentified": unidentified}


def test_no_list_of_checks_is_no_verdict():
    assert stats.checks_in_scope(None, {"a"}) is None
    assert stats.checks_in_scope([], {"a"}) is None            # an empty list shows nothing passed


def test_passed_and_not_applicable():
    assert stats.checks_in_scope([chk("e1_playback", "passed")], {"a"}) == OK
    v = stats.checks_in_scope([chk("e7_oracle", "not applicable")], {"a"})
    assert v == {"status": "not applicable", "failed": [], "not_executed": []}
    mixed = stats.checks_in_scope([chk("e1_playback", "passed"), chk("e7_oracle", "not applicable")], {"a"})
    assert mixed["status"] == "passed"


def test_a_world_check_that_failed_for_a_row_the_comparison_reads_is_in_scope():
    checks = [chk("e1_playback", "failed", [{"row": "a"}])]
    assert stats.checks_in_scope(checks, {"a", "b"})["failed"] == ["e1_playback"]
    assert stats.checks_in_scope(checks, {"c", "d"}) == OK            # another agent's world: independent


def test_a_failed_run_is_in_scope_through_the_row_that_holds_it():
    checks = [chk("e6_verified", "failed", [{"run": "r1", "row": "a"}])]
    assert stats.checks_in_scope(checks, {"a"})["status"] == "failed"
    assert stats.checks_in_scope(checks, {"b"}) == OK


def test_a_failure_that_cannot_be_confined_reaches_every_comparison():
    for check in (chk("e6_verified", "failed", [{"run": "r1", "row": None}], scope="experiment", unidentified=1),
                  chk("e5_invariants", "failed", [], unidentified=2),
                  {"check": "a check of my own", "id": None, "scope": None, "status": "failed", "affected": [],
                   "unidentified": 1}):
        v = stats.checks_in_scope([check], {"z"})
        assert v["status"] == "failed" and len(v["failed"]) == 1


def test_a_check_without_a_scope_counts_for_the_whole_experiment_and_is_named():
    v = stats.checks_in_scope([{"check": "a check of my own", "id": None, "scope": None, "status": "failed",
                                "affected": [{"row": "a"}], "unidentified": 0}], {"z"})
    assert v["failed"] == ["a check of my own"]


def test_a_branch_check_is_not_in_scope_of_a_comparison_of_originals():
    checks = [chk("e2_shared_prefix", "failed", [{"original": "a", "branch": "a>x@2", "alt": "x", "k": 2}],
                  scope="branch"),
              chk("e2_placed", "not executed", scope="branch")]
    assert stats.checks_in_scope(checks, {"a"}) == {"status": "not applicable", "failed": [], "not_executed": []}


def test_e3_names_an_original_and_is_in_scope():
    checks = [chk("e3_untouched", "failed", [{"row": "a"}])]
    assert stats.checks_in_scope(checks, {"a"})["failed"] == ["e3_untouched"]


def test_a_world_check_that_was_not_executed_reaches_every_comparison():
    v = stats.checks_in_scope([chk("e6_verified", "not executed"), chk("e1_playback", "passed")], {"a"})
    assert v == {"status": "not executed", "failed": [], "not_executed": ["e6_verified"]}


def test_failed_wins_over_not_executed():
    v = stats.checks_in_scope([chk("e6_verified", "not executed"), chk("e1_playback", "failed", [{"row": "a"}])], {"a"})
    assert v["status"] == "failed" and v["failed"] == ["e1_playback"] and v["not_executed"] == ["e6_verified"]


def test_a_check_saved_without_a_scope_or_affected_cases_counts_for_everything():
    """A summary written before checks had ids: a failure cannot be confined."""
    old = [{"check": "E1 exact playback", "status": "failed", "n": 2, "passed": 1, "failures": ["a: differs"]}]
    assert stats.checks_in_scope(old, {"z"})["failed"] == ["E1 exact playback"]
