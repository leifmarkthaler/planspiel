"""Every check of an experiment has a stable id, a scope, the cases it failed for (not capped) and one of four
statuses: passed, failed, not executed (it applies and no case ran) or not applicable (it does not apply to
this experiment, with the reason). Every check is listed, so that one that does not apply can be told from one
that was forgotten."""
import os
import sys

from planspiel import core, experiment
from planspiel.experiment import check, evaluate

CHECKS = getattr(experiment, "CHECKS", {})                  # absent before the table existed: each test fails on its own
STATUSES = getattr(experiment, "STATUSES", None)


def not_applicable(*a):
    return experiment.not_applicable(*a)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference"))
import exposure_reference as ex  # noqa: E402

ALL = ["runs_completed", "e1_playback", "e2_branch_fresh", "e2_converges", "e2_shared_prefix", "e2_fresh_suffix",
       "e2_placed", "e3_untouched", "e2_intervention_applied", "e5_invariants", "e7_oracle", "e6_verified",
       "temporal_integrity"]
BRANCH = ["e2_branch_fresh", "e2_converges", "e2_shared_prefix", "e2_fresh_suffix", "e2_placed",
          "e2_intervention_applied"]


def rows_for(seeds, runs=True):
    out = []
    for seed in seeds:
        for iv in ("none", "low_exposure"):
            final = ex.initial_state(seed, patients=10, intervention=iv)
            out.append({"id": f"s{seed}-{iv}", "agent": "none", "spec": "none", "method": "original", "ok": True,
                        "config": {"seed": seed, "patients": 10, "intervention": iv}, "steps": [], "start": final,
                        "final_hash": core.digest(final),
                        "incomplete": None, "statuses": [], "runs": [f"run-{seed}-{iv}"] if runs else []})
    return out


def by_id(ev):
    return {c["id"]: c for c in ev["checks"]}


# ------------------------------------------------------------------------------------------------ the table

def test_the_table_names_every_check_once_with_a_scope():
    assert list(CHECKS) == ALL
    assert {c["scope"] for c in CHECKS.values()} == {"world", "branch"}
    assert [k for k, c in CHECKS.items() if c["scope"] == "branch"] == BRANCH
    assert CHECKS["e3_untouched"]["scope"] == "world"            # the original feeds the comparisons
    assert CHECKS["e6_verified"]["scope"] == "world"
    assert len({c["name"] for c in CHECKS.values()}) == len(CHECKS)


def test_the_four_statuses_are_the_strings_summaries_already_hold_and_one_more():
    assert STATUSES == ("passed", "failed", "not executed", "not applicable")


def test_the_names_are_the_ones_reports_and_saved_summaries_have():
    assert CHECKS["e1_playback"]["name"] == "E1 exact playback"
    assert CHECKS["runs_completed"]["name"] == "runs completed (world ended, every Gleitzeit run succeeded)"
    assert CHECKS["e7_oracle"]["name"].startswith("E7 scenario oracle")


# ---------------------------------------------------------------------------------------- one check's result

def test_a_check_carries_its_id_and_scope():
    c = check("e1_playback", [None, None], [{"id": "a", "config": {"seed": 1}}, {"id": "b", "config": {"seed": 2}}])
    assert c["id"] == "e1_playback" and c["scope"] == "world" and c["check"] == "E1 exact playback"
    assert c["status"] == "passed" and c["affected"] == []


def test_a_check_outside_the_table_has_no_id_and_no_scope():
    c = check("a check of my own", [None, "no"])
    assert c["check"] == "a check of my own" and c["id"] is None and c["scope"] is None
    assert c["status"] == "failed" and c["affected"] == [] and c["unidentified"] == 1


def test_the_affected_cases_are_listed_without_a_cap():
    cases = [{"id": f"w{i}", "config": {"seed": i}} for i in range(120)]
    c = check("e5_invariants", [f"w{i}: broken" for i in range(120)], cases)
    assert len(c["failures"]) == 50                                    # the texts stay capped
    assert c["affected"] == [{"row": f"w{i}"} for i in range(120)]
    assert c["status"] == "failed"


def test_only_failed_cases_are_affected():
    cases = [{"id": "a", "config": {"seed": 1}}, {"id": "b", "config": {"seed": 2}}, {"id": "c", "config": {"seed": 3}}]
    c = check("e1_playback", [None, "b: differs", None], cases)
    assert c["affected"] == [{"row": "b"}]


def test_a_pair_is_named_by_its_original_its_alternative_and_its_cut():
    pair = {"original": {"id": "o1", "config": {"seed": 1}}, "branch": {"id": "o1>x@3"}, "alt": "x", "k": 3}
    c = check("e2_shared_prefix", ["o1>x@3: differs before decision 3"], [pair])
    assert c["scope"] == "branch"
    assert c["affected"] == [{"original": "o1", "branch": "o1>x@3", "alt": "x", "k": 3}]


def test_a_failed_case_that_names_nothing_is_counted_as_unidentified():
    c = check("e2_placed", ["w no_scan at depths [0.5]: fewer than 2 moments"], [None])
    assert c["affected"] == [] and c["unidentified"] == 1
    assert check("e1_playback", [None], [{"id": "a", "config": {"seed": 1}}])["unidentified"] == 0


def test_no_case_is_not_executed_and_a_check_that_does_not_apply_says_why():
    c = check("e1_playback", [], [])
    assert c["status"] == "not executed" and c["affected"] == []
    n = not_applicable("e7_oracle", "the scenario has no closed-form oracle")
    assert n["status"] == "not applicable" and n["reason"] == "the scenario has no closed-form oracle"
    assert n["id"] == "e7_oracle" and n["scope"] == "world" and n["n"] == 0 and n["passed"] == 0
    assert n["failures"] == [] and n["affected"] == [] and n["seeds"] is None and n["configurations"] is None


# ------------------------------------------------------------------------------------ every check is listed

def test_an_experiment_without_branches_lists_every_check():
    ev = evaluate(rows_for(range(2)), [], ex, False, {}, {"run-0-none": {"verified": True}})
    assert [c["id"] for c in ev["checks"]] == ALL
    got = by_id(ev)
    for key in BRANCH + ["e3_untouched"]:
        assert got[key]["status"] == "not applicable" and "no branches" in got[key]["reason"]
    assert got["runs_completed"]["status"] == "passed" and got["e7_oracle"]["status"] == "passed"


def test_a_scenario_without_an_oracle_has_e7_not_applicable():
    from planspiel.scenarios import load
    ev = evaluate([], [], load("two_job_queue"), False, {}, {})
    e7 = by_id(ev)["e7_oracle"]
    assert e7["status"] == "not applicable" and "no closed-form oracle" in e7["reason"]


def test_branching_without_a_case_is_not_executed_not_not_applicable():
    from planspiel.scenarios import load
    got = by_id(evaluate([], [], load("illness_x"), True, {}, {}))
    for key in ("e2_branch_fresh", "e2_shared_prefix", "e2_fresh_suffix", "e2_placed", "e3_untouched"):
        assert got[key]["status"] == "not executed", key
    # the call does not say which kinds were requested: both apply, and neither ran
    assert got["e2_converges"]["status"] == got["e2_intervention_applied"]["status"] == "not executed"


def test_not_applicable_does_not_fail_an_experiment_and_not_executed_does():
    assert experiment.checks_failed([not_applicable("e7_oracle", "x"), check("e1_playback", [None], [None])]) == []
    failed = experiment.checks_failed([check("e1_playback", [], []), check("e5_invariants", ["w: broken"], [None]),
                                       not_applicable("e7_oracle", "x")])
    assert [c["id"] for c in failed] == ["e1_playback", "e5_invariants"]


def test_a_summary_saved_without_ids_is_judged_as_before():
    old = [{"check": "E1 exact playback", "status": "passed", "n": 2, "passed": 2, "failures": []},
           {"check": "E5 scenario invariants", "status": "not executed", "n": 0, "passed": 0, "failures": []}]
    assert [c["check"] for c in experiment.checks_failed(old)] == ["E5 scenario invariants"]


# ----------------------------------------------------------------------------------------------- E6 by run

def test_a_run_that_fails_verification_is_mapped_to_the_row_that_holds_it():
    rows = rows_for(range(2))
    verified = {r["runs"][0]: {"verified": True} for r in rows}
    verified["run-1-none"] = {"verified": False, "read_error": True, "evidence": {"reason": "seal differs"}}
    e6 = by_id(evaluate(rows, [], ex, False, {}, verified))["e6_verified"]
    assert e6["status"] == "failed" and e6["scope"] == "world"
    assert e6["affected"] == [{"run": "run-1-none", "row": "s1-none"}]
    assert e6["unidentified"] == 0


def test_a_failed_run_that_no_row_holds_widens_the_scope_to_the_experiment():
    rows = rows_for(range(2))
    verified = {"stray-run": {"verified": False, "read_error": True, "evidence": {"reason": "seal differs"}}}
    e6 = by_id(evaluate(rows, [], ex, False, {}, verified))["e6_verified"]
    assert e6["status"] == "failed" and e6["scope"] == "experiment"
    assert e6["affected"] == [{"run": "stray-run", "row": None}] and e6["unidentified"] == 1


# ------------------------------------------------------------------------------------------------ the report

def test_the_report_shows_not_applicable_with_its_reason():
    from planspiel.analysis import check_lines
    text = "\n".join(check_lines([check("e1_playback", [None], [{"id": "a", "config": {"seed": 1}}]),
                                  not_applicable("e7_oracle", "the scenario has no closed-form oracle")]))
    assert "| E7 scenario oracle (every complete world against its closed form) | not applicable |" in text
    assert "Not applicable: E7 scenario oracle" in text and "the scenario has no closed-form oracle" in text


def test_live_policy_check_uses_experiment_statuses(tmp_path, monkeypatch, capsys):
    import json
    monkeypatch.syspath_prepend(os.path.join(os.path.dirname(__file__), "live"))
    import check_policy_parameters as policy

    # As in ci-policy-parameters, there are no branches and no temporal record.
    checks = [not_applicable(key, "no branches") if key in BRANCH + ["e3_untouched", "e7_oracle"]
              else check(key, [None], [None]) for key in ALL]
    checks[-1].update(status="not executed", blocks="inference", passed=0)
    summary = {"checks": checks, "parameters": {"threshold": [0.5]}, "fixed_policy_parameters": ["threshold"],
               "outcomes": [{"agent": "d_cut", "metric": "treated", "mean": 0}]}
    (tmp_path / "experiment.yaml").write_text("fixed_policy_parameters: [threshold]\n")
    (tmp_path / "runs.jsonl").write_text(json.dumps({"method": "original", "ok": True, "config": {"threshold": 0.5}}))

    def run(rows):
        (tmp_path / "checks.json").write_text(json.dumps(dict(summary, checks=rows)))
        return policy.main(str(tmp_path)), capsys.readouterr().out

    code, output = run(checks)
    assert code == 0, output
    assert "not executed" in output
    for status in ("failed", "not executed", "unknown"):
        code, output = run([dict(c, status=status) if c["id"] == "e1_playback" else c for c in checks])
        assert code == 1 and "E1 exact playback" in output
    assert run(checks[:-1] + [dict(checks[-1], status="failed")])[0] == 1
    assert run(checks[:-1])[0] == 1
    assert run([])[0] == 1
    summary["outcomes"][0]["mean"] = 1
    assert run(checks)[0] == 1
