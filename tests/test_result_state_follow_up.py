"""Follow-up to the result state: a confirmatory comparison says why it has no direction; missing outcomes get the
sentence on missingness mechanisms; a failed check of a branch marks the intervention effects derived from it."""
import pytest

from planspiel import analysis, stats
from planspiel.experiment import check
from test_result_state_comparisons import flag_rows, passed
from test_unavailable_results import intervention_engine, intervention_pair


# ------------------------------------------------------ 1. the state line names why a direction is withheld

def facts(**change):
    base = {"role": "primary", "tested": "within", "family": False,
            "missingness": {"outcome": {"subjects": 0}, "execution": {"worlds": 0},
                            "population_mismatch": {"subjects": 0}},
            "checks": {"status": "passed", "failed": [], "not_executed": []}, "kind": "flag",
            "estimand": "patient_weighted", "bounds": None, "scope_not_stated": False, "stratum_missing": 0,
            "exploratory_intervals": False, "estimate": True, "interval": True, "excludes_zero": True,
            "few_seeds": False, "spread": "positive", "caution": False, "zero_width": False}
    return {**base, **change}


BASE = "confirmatory: a prespecified primary contrast, within tested conditions, every check in scope passed, nothing missing"


def note(**change):
    return stats.state_note({"state": stats.result_state(facts(**change))})


def test_a_confirmatory_comparison_with_a_direction_says_no_more():
    assert note() == BASE


@pytest.mark.parametrize("change, words", [
    ({"few_seeds": True}, "fewer than 10 seeds"),
    ({"spread": "zero"}, "the same contrast in every seed"),
    ({"spread": "undetermined"}, "the spread between seeds could not be determined"),
    ({"caution": True}, "an extreme event rate that was not declared rare"),
    ({"zero_width": True}, "the two ends of the interval are equal"),
    ({"excludes_zero": False}, "the interval includes zero"),
])
def test_a_confirmatory_comparison_without_a_direction_says_why(change, words):
    assert note(**change) == f"{BASE} - no direction: {words}"


def test_every_withheld_condition_is_named():
    text = note(few_seeds=True, spread="zero", excludes_zero=False)
    assert text.endswith("no direction: fewer than 10 seeds, the same contrast in every seed, the interval includes zero")


def test_the_state_line_does_not_repeat_the_wording_of_the_other_notes():
    """The notes on seeds, spread and interval width keep their own sentences; tests count them."""
    text = note(few_seeds=True, spread="zero", zero_width=True, caution=True)
    for phrase in ("no variation between seeds", "the bounds coincide", "the quantiles coincide",
                   "zero-width interval", "every resample equal", "few seeds ("):
        assert phrase not in text


def test_the_report_row_of_a_real_comparison_names_it():
    engine, rows = flag_rows(seeds=120)
    for r in rows:                                   # the same outcomes under both: an interval that includes zero
        if r["agent"] == "A":
            twin = next(x for x in rows if x["agent"] == "B" and x["config"] == r["config"])
            r["steps"][-1]["state"] = twin["steps"][-1]["state"]
    res = stats.compare(rows, engine, {"primary": "f"}, ["B", "A"], checks=passed(rows))
    (c,) = res["primary"]
    assert c["state"]["state"] == "confirmatory" and c["favours"] is None
    text = "\n".join(stats.lines(res, {"primary": "f", "_digest": "sha256:abc"}))
    assert "no direction: the same contrast in every seed" in text


# --------------------------------------------- 2. the missingness mechanisms, for missing outcomes too

MECHANISMS = "outcome-dependent loss ("


def conditions(option):
    engine, rows = flag_rows(**({option: True} if option else {}))
    return stats.compare(rows, engine, {"primary": "f"}, ["B", "A"], checks=passed(rows))["operating_conditions"]


def test_a_missing_outcome_gets_the_sentence_on_mechanisms():
    (line,) = [c for c in conditions("a_missing") if MECHANISMS in c]
    assert line.startswith("1 matched subject has a missing outcome in a comparison - complete-case analysis;")
    assert "lies outside the tested conditions: read the bounds first" in line


def test_a_lost_world_keeps_its_sentence():
    (line,) = [c for c in conditions("lost") if MECHANISMS in c]
    assert line.startswith("1 worlds incomplete - complete-case analysis;")


def test_nothing_missing_has_no_such_sentence():
    assert not [c for c in conditions(None) if MECHANISMS in c]
    assert not [c for c in conditions("extra") if MECHANISMS in c]        # a population mismatch is not missingness


def test_the_mechanisms_named_are_the_tables():
    from planspiel import conditions as table
    (line,) = [c for c in conditions("a_missing") if MECHANISMS in c]
    assert ", ".join(table.load_table()["missingness"]["outside"]) in line


# ---------------------------- 3. a failed check of a branch marks the effects derived from that branch

def pairs():
    a = intervention_pair("A", {"p1": 1.0, "p2": 2.0}, {"p1": 3.0, "p2": 2.0})
    a["original"]["id"], a["branch"]["id"], a["alt"] = "A-1", "A-1>do@0", "do"
    b = intervention_pair("B", {"p1": 1.0, "p2": 2.0}, {"p1": 1.0, "p2": 5.0})
    b["original"]["id"], b["branch"]["id"], b["alt"] = "B-1", "B-1>do@0", "do"
    return [a, b]


def effects(checks):
    found = analysis.intervention_effects(pairs(), intervention_engine(), "y", checks=checks)
    return {g["agent"]: g for g in found}


def branch_check(status_of_a):
    ps = pairs()
    return check("e2_branch_fresh", [status_of_a, None], ps)


def test_without_checks_an_effect_says_nothing_about_them():
    assert "checks" not in effects(None)["A"]


def test_passed_checks_are_recorded_with_the_effect():
    got = effects([branch_check(None)])
    assert got["A"]["checks"] == {"status": "passed", "failed": [], "not_executed": [], "branches": 0}
    assert got["B"]["checks"]["status"] == "passed"


def test_a_failed_check_of_one_branch_marks_its_effect_and_no_other():
    got = effects([branch_check("A-1>do@0: the branch and a fresh run differ")])
    assert got["A"]["checks"] == {"status": "failed", "failed": ["e2_branch_fresh"], "not_executed": [], "branches": 1}
    assert got["B"]["checks"]["status"] == "passed"
    assert got["A"]["system"]["observed_pairs"] == 2               # the effect is kept, marked - not removed


def test_a_failed_check_of_the_original_marks_the_effect_too():
    ps = pairs()
    e3 = check("e3_untouched", ["A-1: changed", None], [ps[0]["original"], ps[1]["original"]])
    got = effects([e3])
    assert got["A"]["checks"]["failed"] == ["e3_untouched"] and got["B"]["checks"]["status"] == "passed"


def test_a_failure_that_names_no_branch_marks_every_effect():
    stray = check("e2_placed", ["w do at depths [0.5]: fewer than 2 moments"], [None])
    got = effects([stray])
    assert got["A"]["checks"]["failed"] == got["B"]["checks"]["failed"] == ["e2_placed"]


def test_a_branch_check_that_was_not_executed_marks_every_effect():
    got = effects([check("e2_intervention_applied", [], [])])
    assert got["A"]["checks"] == {"status": "not executed", "failed": [], "not_executed": ["e2_intervention_applied"],
                                  "branches": 0}


def test_a_check_that_is_not_applicable_marks_nothing():
    from planspiel.experiment import not_applicable
    got = effects([not_applicable("e7_oracle", "no oracle"), branch_check(None)])
    assert got["A"]["checks"]["status"] == "passed"


def test_the_report_marks_an_effect_whose_branch_failed_a_check():
    found = list(effects([branch_check("A-1>do@0: the branch and a fresh run differ")]).values())
    text = "\n".join(analysis.intervention_lines(found, None))
    assert ("Checks: the effect of A after decision 0 is derived from 1 branch that failed a check "
            "(e2_branch_fresh) - shown as recorded, not established") in text
    assert "the effect of B" not in text


def test_the_report_marks_effects_whose_checks_did_not_run():
    found = list(effects([check("e2_intervention_applied", [], [])]).values())
    text = "\n".join(analysis.intervention_lines(found, None))
    assert text.count("a check of its branches was not executed (e2_intervention_applied)") == 2


def test_a_saved_effect_without_checks_is_printed_as_before():
    found = list(effects(None).values())
    assert "Checks:" not in "\n".join(analysis.intervention_lines(found, None))


def test_studio_marks_an_effect_whose_branch_failed_a_check():
    import os
    import planspiel.studio as studio
    found = list(effects([branch_check("A-1>do@0: the branch and a fresh run differ")]).values())
    source = open(os.path.join(os.path.dirname(studio.__file__), "templates", "_plots.html")).read()
    assert "i.checks" in source and "failed a check" in source and "was not executed" in source
    assert found[0]["checks"]["status"] == "failed"
