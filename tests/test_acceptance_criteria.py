"""The acceptance criteria of the response to the external audit of 0.5.4 (plan revision 2, section 6): one named
test per criterion. Each test is the criterion in small; the tests that examine each rule in full are named
beside it.

| # | Criterion | Test here | In full |
|---|---|---|---|
| 1 | Every outcome satisfies its declared statistical domain | test_criterion_1_... | test_outcome_domain.py, test_outcome_domain_kinds.py, test_non_finite_outcomes.py |
| 2 | Every confirmatory comparison belongs to an explicitly defined multiplicity family | test_criterion_2_... | test_family_scope.py, test_family_conditions.py |
| 3 | No inferential interval bypasses the eligibility decision | test_criterion_3_... | test_result_state.py, test_result_state_comparisons.py |
| 4 | Every reported effect carries its denominator and its missingness | test_criterion_4_... | test_intervention_denominators.py, test_result_state_follow_up.py |
| 5 | Every claim is limited to what was verified | test_criterion_5_... | test_coupling_statements.py, test_temporal_record.py, test_checks_report_counts.py |
| 6 | Each counterexample of the audit is a test in the public suite | test_criterion_6_... (runs them) | the files it lists; B2: test_b2_... |
| 7 | The functions the validation studies call are unchanged | test_criterion_7_... | test_validation_functions.py |
| 8 | Reports, JSON exports and the Studio display read the same result state | test_criterion_8_... | test_result_state_readers.py |
| 9 | The external auditor's probes are rerun by the auditor on the release candidate | none: not a property of the code |

Criterion 6 says "and fails on v0.5.4": each of those tests was shown failing on the code before its correction
when it was written; that is a record of the work, not something a test of the present tree can show."""
import json
import os
import re

import pytest

from planspiel import analysis, stats
from planspiel.experiment import Experiment
from planspiel.scenarios import OutcomeDomainError
from planspiel.studio import plots
from test_result_state_comparisons import axis, flag_rows, one, passed, primary, rows_for

TESTS = os.path.dirname(os.path.abspath(__file__))


@pytest.fixture(scope="module")
def many():
    return rows_for(range(300))


def test_criterion_1_every_outcome_satisfies_its_declared_domain():
    """A flag of 2, a negative count, a negative time, a grade that is not a number, a value that is not finite:
    each is refused where it is read, by name."""
    import types
    import spread_reference as ref
    for kind, bad in (("flag", 2), ("count", -1), ("count", 1.5), ("time", -3.0), ("grade", "high"),
                      ("grade", float("nan")), ("time", float("inf")), ("count", True)):
        engine = types.ModuleType("k")
        engine.METRICS = {"y": {"kind": kind, "better": "lower"}}
        engine.outcome = lambda state, pid: dict(state["patients"][pid])
        rows = [ref.recorded({"method": "original", "agent": a, "ok": True, "config": {"seed": s}, "steps": [],
                              "start": {"patients": {"p0": {"y": bad if a == "A" else 0}}}})
                for a in ("A", "B") for s in range(3)]
        with pytest.raises(OutcomeDomainError, match="metric y"):
            stats.paired(rows, engine, "A", "B", "y")
        with pytest.raises(OutcomeDomainError, match="metric y"):
            analysis.outcomes(rows, engine)


def test_criterion_2_every_confirmatory_comparison_belongs_to_a_defined_family(many):
    """One prespecified contrast is confirmatory; several contrasts are a family, and no family has evidence;
    several strata need a stated scope, in the file and in a direct call."""
    assert primary(axis(many, passed(many)))["state"]["state"] == "confirmatory"
    three = rows_for(range(300), conditions=("none", "low_exposure", "same"))
    for c in axis(three, passed(three))["strata"][0]["primary"]:
        assert [r["code"] for r in c["state"]["reasons"]] == ["family_not_validated"] and c["ci"] is None
    strata = rows_for(range(300), patients=(10, 50))
    for st in axis(strata, passed(strata))["strata"]:
        assert [r["code"] for r in st["primary"][0]["state"]["reasons"]] == ["family_scope_not_stated"]
    with pytest.raises(Exception, match="analysis.family_scope"):
        Experiment.model_validate({"name": "x", "scenario": "exposure_reference", "seeds": {"start": 0, "stop": 3},
                                   "worlds": {"intervention": ["none", "low_exposure"], "patients": [10, 20]},
                                   "analysis": {"primary": "revision",
                                                "compare": {"axis": "intervention", "reference": "none"}}})


def test_criterion_3_no_inferential_interval_bypasses_the_eligibility_decision(many):
    """An interval and a direction are in a result only where the state shows them; an interval that is not
    shown is in no field, and the state is the only thing that grants one."""
    shown = primary(axis(many, passed(many)))
    for c in (primary(axis(many)), primary(axis(many, [])), one(*flag_rows(a_missing=True)),
              one(*flag_rows(lost=True)), one(*flag_rows(extra=True), exploratory_intervals=True)):
        assert c["state"]["state"] != "confirmatory" and c["state"]["shows"]["interval"] is None
        assert c["ci"] is None and c["favours"] is None and "interval_computed" not in c and "sensitivity_ci" not in c
        for end in shown["ci"]:
            assert repr(end) not in json.dumps(c, default=str)
    for c in (shown, primary(axis(many, exploratory_intervals=True))):
        assert (c["ci"] is not None) == (c["state"]["shows"]["interval"] is not None)
        assert (c["favours"] is not None) <= (c["state"]["shows"]["direction"] == "confirmatory")


def test_criterion_4_every_reported_effect_carries_its_denominator_and_its_missingness():
    """A comparison: subjects matched and compared, and the three kinds of missingness, each in its own unit. An
    intervention effect: subjects, observed pairs, missing pairs by side, subjects on one side only."""
    c = one(*flag_rows(a_missing=True))
    assert (c["patients"], c["n"]) == (720, 719) and c["denominators"]
    assert c["missingness"] == {"outcome": {"subjects": 1}, "execution": {"worlds": 0},
                                "population_mismatch": {"subjects": 0}}
    from test_unavailable_results import intervention_engine, intervention_pair
    (effect,) = analysis.intervention_effects(
        [intervention_pair("A", {"p1": 1.0, "p2": None, "p3": 2.0}, {"p1": 3.0, "p2": 2.0})], intervention_engine(), "y")
    system = effect["system"]
    assert (system["subjects"], system["observed_pairs"], system["changed"]) == (2, 1, 1)
    assert system["missing"] == {"original": 1, "branch": 0, "both": 0} and system["only_original"] == 1
    assert system["mean_n"] == 1


def test_criterion_5_every_claim_is_limited_to_what_was_verified(many):
    """The claims as a report prints them for real results - not constants: the coupling of worlds whose oracle
    passed, the checks of an experiment, a temporal record, the numerical environment of a comparison."""
    import exposure_reference as ex
    from planspiel import temporal
    from planspiel.experiment import check
    from planspiel.scenarios import load
    checks = passed(many) + [{"check": "E7 scenario oracle (every complete world against its closed form)",
                              "id": "e7_oracle", "scope": "world", "status": "passed", "n": len(many),
                              "passed": len(many), "seeds": 300, "configurations": 2, "failures": [], "affected": [],
                              "unidentified": 0}]
    cond = axis(many, checks)
    coupling = "\n".join(analysis.coupling_lines(analysis.coupling_statements(ex, checks, None, cond, many))).lower()
    assert "within-world correctness: verified" in coupling            # what the oracle shows ...
    for overclaim in ("same population", "the same subjects", "established: the scenario", "counterfactually coupled"):
        assert overclaim not in coupling                               # ... and nothing beyond it
    assert "baseline-state correspondence: not verified" in coupling
    assert "does not show that an identifier names the same subject" in coupling
    table = "\n".join(analysis.check_lines(checks))
    assert "95 %" not in table and "CI" not in table and "| 600 | 600 | 300 |" in table       # counts, no interval
    rows = [{"id": f"{a}-{s}", "agent": a, "method": "original", "ok": True, "steps": [], "start": None,
             "config": {"seed": s, "jobs": 1}, "runs": []} for a in ("always", "yield_to_urgent") for s in range(2)]
    recorded = temporal.experiment_check(load("shared_bay"), rows, None)
    said = "\n".join(analysis.check_lines([recorded]))
    assert recorded["status"] == "passed" and "on 5 seeds" in said
    assert "not temporal integrity for every execution" in said
    unrecorded = temporal.experiment_check(load("shared_bay"), [{**r, "config": {**r["config"], "jobs": 7}} for r in rows])
    said = "\n".join(analysis.check_lines([unrecorded]))
    assert unrecorded["status"] == "not executed" and "no comparison of those world configurations is confirmatory" in said
    row = next(line for line in stats.lines(cond["strata"][0], {"primary": "revision", "_digest": "sha256:x"})
               if line.startswith("| intervention=low_exposure"))
    assert "confirmatory:" in row and "within empirically tested conditions" in row
    assert "proves" not in row.lower() and "significant" not in row.lower()


# the counterexamples of the audit and the test that holds each (finding: file, test)
COUNTEREXAMPLES = {
    "R1 a decision that moves before the cut": ("test_temporal_prefixes.py", "test_a_first_decision_that_moves_from_80_to_10_before_the_cut_fails"),
    "S1 a failed check beside a result": ("test_result_state_comparisons.py", "test_a_failed_check_for_a_world_the_comparison_reads_withholds_every_interval"),
    "S2 family evidence of another outcome kind": ("test_family_conditions.py", "test_no_group_claims_a_binary_family"),
    "S3 a world axis over several strata": ("test_family_scope.py", "test_several_strata_without_a_scope_are_refused_naming_both_choices"),
    "S4 an interval kept beside the reported one": ("test_result_state_comparisons.py", "test_an_interval_that_is_not_shown_is_in_no_field"),
    "S5 a flag of 2 and 3": ("test_outcome_domain.py", "test_a_flag_with_2_and_3_is_refused_for_every_estimand"),
    "S6 an interval over correlated subjects": ("test_no_patient_level_interval.py", "test_two_worlds_of_correlated_subjects_export_no_patient_level_interval"),
    "S7 a thousand identical cases": ("test_checks_report_counts.py", "test_a_thousand_identical_cases_give_counts_only"),
    "S8 a missing outcome counted as a change": ("test_intervention_denominators.py", "test_one_observed_change_of_one_observed_pair_three_missing_and_a_mean_over_one"),
    "S9 two and three subjects under one seed": ("test_coupling_statements.py", "test_two_and_three_subjects_under_one_seed_with_a_passed_oracle_claim_no_common_population"),
    "S10 a typed threshold": ("test_family_conditions.py", "test_the_sentence_is_the_tables_not_a_typed_number"),
    "B3 a check that applied and did not run": ("test_check_applicability_request.py", "test_switches_requested_and_none_placed_is_not_executed"),
}


def test_criterion_6_each_counterexample_is_a_test_in_the_suite_and_passes():
    """Each named test exists, is collected and passes - run here, in a process of their own - and none is
    skipped or expected to fail."""
    import subprocess
    import sys
    nodes = []
    for finding, (name, test) in COUNTEREXAMPLES.items():
        path = os.path.join(TESTS, name)
        assert os.path.exists(path), (finding, name)
        found = re.findall(r"^def (test_\w+)", open(path, encoding="utf-8").read(), flags=re.M)
        assert test in found, (finding, test)
        nodes.append(f"{path}::{test}")
    out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rA", *nodes],
                         capture_output=True, text=True, cwd=os.path.join(TESTS, ".."))
    assert out.returncode == 0, out.stdout[-3000:]
    ran = {line.split("::")[1].split("[")[0].split(" ")[0] for line in out.stdout.splitlines() if line.startswith("PASSED ")}
    assert ran == {test for _, test in COUNTEREXAMPLES.values()}, sorted(ran)
    assert " skipped" not in out.stdout.splitlines()[-1] and " xfailed" not in out.stdout.splitlines()[-1]


def test_b2_the_two_example_experiments_name_the_publication_grade_verification():
    """B2: an experiment's own evidence check is shallow by default; there is no publication mode in 0.5.5. The
    two packaged example experiment files and their page name the two commands a published result asks for - the
    offline read-back and the deep evidence verification - and both commands exist with those options."""
    import subprocess
    import sys
    root = os.path.join(TESTS, "..")
    page = " ".join(open(os.path.join(root, "docs", "examples.md"), encoding="utf-8").read().split())
    assert "shallow by default" in page and "There is no publication mode in 0.5.5" in page
    for name in ("two-job-queue", "information-acquisition"):
        text = open(os.path.join(root, "experiments", f"{name}.yaml"), encoding="utf-8").read()
        assert f"python -m planspiel.verify experiments/{name}.yaml --submissions" in text and "--manifests" in text
        assert "python -m planspiel.dataset export" in text and "--deep" in text
        assert f"experiments/{name}.yaml" in page
    assert "python -m planspiel.dataset export" in page and "--deep" in page and "python -m planspiel.verify" in page
    for command, option in ((["planspiel.dataset", "export"], "--deep"), (["planspiel.verify"], "--manifests"),
                            (["planspiel.verify"], "--submissions")):
        out = subprocess.run([sys.executable, "-m", *command, "--help"], capture_output=True, text=True, check=True)
        assert option in out.stdout, (command, option)


def test_criterion_7_the_functions_the_validation_studies_call_are_unchanged():
    import test_validation_functions as recorded
    recorded.test_every_definition_the_studies_use_is_listed()
    recorded.test_no_listed_definition_has_changed_since_the_studies_ran()
    recorded.test_the_two_study_modules_are_those_that_ran()


def test_criterion_8_reports_json_and_studio_read_the_same_state(many):
    """For every state: what the JSON holds, the report's row and Studio's row say the same - the state and its
    reasons, the interval cell, the direction."""
    engine, rows = flag_rows(a_missing=True)
    cases = {"confirmatory": primary(axis(many, passed(many))),
             "exploratory": primary(axis(many, exploratory_intervals=True)),
             "descriptive": primary(axis(many)),
             "descriptive, a sensitivity direction": one(engine, rows)}
    assert {c["state"]["state"] for c in cases.values()} == {"confirmatory", "exploratory", "descriptive"}
    for label, c in cases.items():
        saved = json.loads(json.dumps(c))                              # the JSON export, read back
        assert saved["state"] == c["state"], label
        result = {"primary": [saved], "exploratory": [], "primary_by_world": [], "reference": saved["reference"]}
        row = next(line for line in stats.lines(result, {"primary": saved["metric"], "_digest": "sha256:x"})
                   if line.startswith(f"| {saved['agent']} - {saved['reference']} |"))
        cells = [x.strip() for x in row.split("|")]
        studio = plots.notes(saved)
        kind = f"state-{saved['state']['state']}"
        assert studio[0] == (kind, stats.state_note(saved)) and studio[0][1] in row, label
        assert plots.interval_text(saved) == cells[7] == stats.interval_cell(saved), label
        assert (cells[7].startswith("[")) == (saved["state"]["shows"]["interval"] is not None), label
        assert ("(exploratory)" in cells[7]) == (saved["state"]["shows"]["interval"] == "exploratory"), label
        assert cells[8] == (saved["favours"] or ""), label
        assert (saved["favours"] is not None) == (saved["state"]["shows"]["direction"] == "confirmatory"), label
        assert (stats.sensitivity_note(saved) is not None) == (saved["state"]["shows"]["direction"] == "sensitivity")
        if stats.sensitivity_note(saved):
            assert stats.sensitivity_note(saved) in row and stats.sensitivity_note(saved) in [t for _, t in studio], label
