"""Follow-up to the numerical environment: every step's producer, what a row of the table says, the release step,
the payload by path, and the line for a saved comparison that recorded a value that is not finite."""
import copy
import json
import os
import subprocess
import sys

import pytest

from planspiel import analysis, conditions, identity, stats
from test_numerical_environment import LISTED, compared, env, worlds_recorded_in
from test_result_state_comparisons import passed

pytestmark = pytest.mark.real_environment
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
KEYS = stats.ENVIRONMENT_KEYS


# ---------------------------------------------------------------- 1. every step's producer

def two_steps(first, last):
    """The confirmatory flag comparison, each world with two decision records made in `first` and `last`."""
    engine, rows = worlds_recorded_in(last)
    for r in rows:
        earlier = copy.deepcopy(r["steps"][-1])
        earlier["record"] = {**earlier["record"], "decision": 0,
                             "engine": {**earlier["record"]["engine"]}}
        if first is None:
            earlier["record"]["engine"].pop("environment", None)
        else:
            earlier["record"]["engine"]["environment"] = first
        r["steps"] = [earlier] + r["steps"]
    return engine, rows


def state_of(engine, rows, monkeypatch):
    monkeypatch.setattr(identity, "environment", lambda: LISTED)
    monkeypatch.setattr(identity, "homogeneous", lambda identities, what: 2)      # two builds of one code
    (c,) = stats.compare(rows, engine, {"primary": "f"}, ["B", "A"], checks=passed(rows))["primary"]
    return c


def test_a_world_is_classified_by_every_step_not_the_last(monkeypatch):
    c = state_of(*two_steps(env(numpy="2.3.0"), LISTED), monkeypatch)
    assert c["environment"]["status"] == "untested"
    assert [r["code"] for r in c["state"]["reasons"]] == ["environment_untested"] and c["ci"] is None
    assert sorted(t["numpy"] for t in c["environment"]["simulation"]) == ["2.3.0", "2.5.5"]


def test_one_step_without_a_recorded_environment_makes_the_world_unknown(monkeypatch):
    c = state_of(*two_steps(None, LISTED), monkeypatch)
    assert c["environment"]["status"] == "unknown"
    assert [r["code"] for r in c["state"]["reasons"]] == ["environment_unknown"]


def test_two_listed_builds_in_one_world_are_tested(monkeypatch):
    c = state_of(*two_steps(env(python="3.11.10", numpy="2.4.6", scipy="1.17.1"), LISTED), monkeypatch)
    assert c["environment"]["status"] == "tested" and len(c["environment"]["simulation"]) == 2


def test_the_summary_counts_the_same_environments_as_the_comparison():
    engine, rows = two_steps(env(numpy="2.3.0"), LISTED)
    found = stats.environments_of(rows, None)
    assert len(found) == 2 and env(numpy="2.3.0") in found and LISTED in found
    _, unrecorded = two_steps(None, LISTED)
    assert None in stats.environments_of(unrecorded, None)
    from planspiel import core, experiment
    assert experiment.recorded_environments(rows, None) == {
        "environments": sorted(core.digest(e) for e in (env(numpy="2.3.0"), LISTED)), "unrecorded": 0}
    assert experiment.recorded_environments(unrecorded, None)["unrecorded"] == len(unrecorded)


def test_a_world_without_steps_is_classified_by_its_recorded_start():
    row = {"id": "w", "ok": True, "method": "original", "agent": "A", "config": {"seed": 1}, "steps": []}
    assert stats.environments_of([row], {"w": {"environment": LISTED}}) == [LISTED]
    assert stats.environments_of([row], None) == [None]


# ------------------------------------------------------------ 2. what a row of the table says

def test_every_row_says_what_was_measured_on_it_and_when():
    table = stats.tested_environments()
    for r in table["rows"]:
        assert sorted(r) == sorted(KEYS + ("measured_python", "native", "measured")), r
        assert r["native"] is True and r["measured"]
        for m in r["measured"]:
            assert sorted(m) == ["date", "evidence", "what"] and m["what"] in conditions.MEASUREMENTS, m
            assert len(m["date"]) == 10 and m["date"][4] == "-"
        assert "reference_worlds" in {m["what"] for m in r["measured"]}


def test_no_row_claims_a_suite_or_an_analysis_that_did_not_run_there():
    """A measurement is named by a fixed word; what each word means is stated once, in the table's own text."""
    table = stats.tested_environments()
    assert sorted(table["measurements"]) == sorted(conditions.MEASUREMENTS)
    assert "the full test suite on every commit" not in json.dumps(table)
    for r in table["rows"]:
        if r["system"] != "Darwin":                      # the suites ran on the two macOS builds only
            assert "full_suites" not in {m["what"] for m in r["measured"]}, r


def test_the_table_says_how_far_a_pairing_of_two_listed_builds_is_tested():
    about = " ".join(stats.tested_environments()["about"].split()).lower()
    assert "worlds made on one listed build and analysed on another" in about
    assert "only as far as" in about


def test_the_table_has_one_copy_of_its_rows():
    """No second typed table in a test: the suite's fixed build and the crossed pairs are read against the file."""
    text = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_numerical_environment.py")).read()
    assert "NATIVE = [" not in text
    from conftest import FIXED
    rows = [{k: r[k] for k in KEYS} for r in stats.tested_environments()["rows"]]
    assert FIXED in rows and len({tuple(r.values()) for r in rows}) == len(rows)


# ------------------------------------------------------------------------- 3. the release step

def test_this_build_is_not_on_the_incompatible_list():
    here = identity.numerical_tuple(identity.environment())
    listed = [tuple(r[k] for k in KEYS) for r in stats.tested_environments()["incompatible"]]
    assert tuple(here[k] for k in KEYS) not in listed


def test_the_release_step_fails_when_a_platform_meant_to_be_supported_has_no_row(monkeypatch):
    table = copy.deepcopy(stats.tested_environments())
    assert conditions.environment_problems(table) == conditions.environment_problems()
    table["supported_platforms"] = [{"system": r["system"], "machine": r["machine"]} for r in table["rows"]]
    assert conditions.environment_problems(table) == []
    table["supported_platforms"].append({"system": "Plan9", "machine": "mips"})
    (problem,) = conditions.environment_problems(table)
    assert "Plan9 mips" in problem and "no row" in problem


def test_the_release_step_names_every_supported_platform_without_a_row_today():
    table = stats.tested_environments()
    have = {(r["system"], r["machine"]) for r in table["rows"]}
    want = {(p["system"], p["machine"]) for p in table["supported_platforms"]}
    missing = sorted(want - have)
    assert [p for p in conditions.environment_problems() if "no row" in p] == [
        f"{s} {m}: meant to be supported and no row of the table lists it - a user there gets exploratory results at "
        "most" for s, m in missing]


def test_the_command_prints_this_builds_status_and_exits_by_the_problems():
    out = subprocess.run([sys.executable, "-m", "planspiel.conditions", "--environments"], capture_output=True, text=True)
    assert "this build:" in out.stdout and ("tested" in out.stdout or "untested" in out.stdout)
    assert out.returncode == (1 if conditions.environment_problems() else 0)


def test_the_suite_header_states_the_real_builds_status():
    import conftest
    (line,) = conftest.pytest_report_header(None)
    here = identity.numerical_tuple(identity.environment())
    assert f"numpy {here['numpy']}" in line and f"scipy {here['scipy']}" in line
    status = stats.environment_state([identity.environment()], identity.environment())["status"]
    assert f": {status}" in line and "the suite classifies its own environment as" in line


def test_the_documents_say_how_a_row_is_added():
    text = " ".join(open(os.path.join(ROOT, "docs", "validation", "README.md"), encoding="utf-8").read().split())
    for step in ("python -m planspiel.conditions --environments", "tests/test_reference_hashes.py",
                 "the saved payload", "one row", "what was measured on it and when"):
        assert step in text, step


# -------------------------------------------------------------------------- 4. the payload by path

def test_the_payload_removes_provenance_where_it_stands_and_nowhere_else():
    comparison = {"difference": 0.5, "environment": {"status": "tested"}, "inference": {"numpy": "2.5.5", "reps": 2000},
                  "runs": 3, "world": {"environment": "a world axis of that name", "numpy": 1}}
    summary = {"engine": {"version": "0.5.5"}, "analysis_environment": {"tuple": {}}, "environments": ["x"],
               "runs": ["r1"], "outcomes": [{"mean": 1.0, "runs": 7, "environment": "kept"}],
               "outcome_intervals": {"numpy": "2.5.5", "scipy": "1.18.1", "reps": 2000},
               "comparisons": {"primary": [comparison], "exploratory": [], "primary_by_world": [comparison]},
               "conditions": {"axis": "x", "strata": [{"stratum": {"runs": 2}, "primary": [comparison],
                                                       "exploratory": [], "primary_by_world": []}]}}
    kept = {"difference": 0.5, "inference": {"reps": 2000}, "runs": 3,
            "world": {"environment": "a world axis of that name", "numpy": 1}}
    assert analysis.payload(summary) == {
        "outcomes": [{"mean": 1.0, "runs": 7, "environment": "kept"}], "outcome_intervals": {"reps": 2000},
        "comparisons": {"primary": [kept], "exploratory": [], "primary_by_world": [kept]},
        "conditions": {"axis": "x", "strata": [{"stratum": {"runs": 2}, "primary": [kept], "exploratory": [],
                                                "primary_by_world": []}]}}
    assert analysis.comparison_payload(comparison) == kept
    assert summary["engine"] and comparison["environment"]                    # nothing was removed from the result


def test_the_payload_of_two_real_comparisons_differs_only_where_the_numbers_do(monkeypatch):
    a = compared(LISTED, LISTED, monkeypatch, exploratory_intervals=True)
    b = compared(env(python="3.12.1"), LISTED, monkeypatch, exploratory_intervals=True)
    assert analysis.comparison_payload(a) == analysis.comparison_payload(b) and a["environment"] != b["environment"]


# ------------------------------------------------ N2: a saved comparison with a value that is not finite

def test_a_saved_comparison_that_recorded_such_a_value_gets_the_line():
    saved = {"metric": "y", "kind": "grade", "unit": None, "better": "lower", "safety": False, "agent": "A",
             "reference": "B", "patients": 3, "n": 3, "only_agent": 0, "only_reference": 0, "difference": None,
             "difference_reason": "non-finite value", "ci": None, "favours": None, "seeds": 3}
    text = "\n".join(stats.lines({"primary": [], "exploratory": [saved], "primary_by_world": [], "reference": "B"}, None))
    assert stats.NON_FINITE_RECORDED in text and "not a valid analysis of this version" in stats.NON_FINITE_RECORDED
    ok = {**saved, "difference": 0.5, "difference_reason": None}
    assert stats.NON_FINITE_RECORDED not in "\n".join(
        stats.lines({"primary": [], "exploratory": [ok], "primary_by_world": [], "reference": "B"}, None))
    overflow = {**saved, "difference_reason": "non-finite difference"}        # finite outcomes: still valid
    assert stats.NON_FINITE_RECORDED not in "\n".join(
        stats.lines({"primary": [], "exploratory": [overflow], "primary_by_world": [], "reference": "B"}, None))
