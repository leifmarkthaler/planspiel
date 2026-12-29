"""A verification check reports counts, not an interval.

The cases of a check are replays, branches and reruns of the same worlds, not a sample of independent
observations. A check states its cases, how many passed, its failures, and - where its cases come from worlds -
the number of independent seeds and of world configurations they cover. No confidence interval is attached.
"""
import copy
import json
import os

from planspiel import analysis
from planspiel import experiment as x

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
KEYS = ["affected", "check", "configurations", "failures", "id", "n", "passed", "scope", "seeds", "status",
        "unidentified"]


def world(seed, **config):
    return {"id": f"w{seed}-{json.dumps(config, sort_keys=True)}", "config": {"seed": seed, **config}}


def test_a_thousand_identical_cases_give_counts_only():
    """Before: passed 1,000 of 1,000 with a 95 % interval of 0.9962 to 1."""
    one = world(7)
    c = x.check("E-test", [None] * 1000, [one] * 1000)
    assert sorted(c) == KEYS
    assert (c["status"], c["n"], c["passed"], c["failures"]) == ("passed", 1000, 1000, [])
    assert (c["seeds"], c["configurations"]) == (1, 1)
    assert not [k for k in c if "wilson" in k or "ci" == k or "interval" in k]


def test_the_seeds_and_configurations_are_those_the_cases_cover():
    cases = [world(s, patients=p) for s in range(5) for p in (4, 8)] + [world(0, patients=4)] * 20
    c = x.check("E-test", [None] * len(cases), cases)
    assert (c["n"], c["seeds"], c["configurations"]) == (30, 5, 2)


def test_a_pair_counts_by_its_original():
    pairs = [{"original": world(s), "branch": {"id": f"b{s}"}} for s in (1, 1, 2)]
    c = x.check("E-test", [None, "differs", None], pairs)
    assert (c["status"], c["n"], c["passed"], c["seeds"], c["configurations"]) == ("failed", 3, 2, 2, 1)


def test_cases_that_name_no_world_have_no_seed_count():
    c = x.check("E-test", [None, None])
    assert sorted(c) == KEYS and (c["seeds"], c["configurations"]) == (None, None)


def test_a_configuration_without_a_seed_names_no_seed():
    """A case whose configuration has no seed says nothing about seeds: the seed count is null, not one. The
    configurations it names are still counted."""
    cases = [{"id": "a", "config": {"patients": 4}}, {"id": "b", "config": {"patients": 8}}]
    c = x.check("E-test", [None, None], cases)
    assert (c["seeds"], c["configurations"]) == (None, 2)
    mixed = x.check("E-test", [None, None], [world(1, patients=4), {"id": "b", "config": {"patients": 4}}])
    assert (mixed["seeds"], mixed["configurations"]) == (None, 1)


def test_no_case_is_not_executed():
    c = x.check("E-test", [], [])
    assert sorted(c) == KEYS and (c["status"], c["n"], c["passed"], c["seeds"], c["configurations"]) == \
        ("not executed", 0, 0, 0, 0)


def test_the_number_of_cases_must_be_the_number_of_results():
    try:
        x.check("E-test", [None, None], [world(1)])
    except ValueError as e:
        assert "2 results" in str(e) and "1 cases" in str(e)
    else:
        raise AssertionError("accepted")


# ---------------------------------------------------------------- the experiment's own checks

def rows(n=3):
    return [{"id": f"r{s}", "ok": True, "config": {"seed": s}, "start": None, "steps": [], "final_hash": None,
             "statuses": ["completed"], "method": "original", "agent": "A"} for s in range(n)]


def test_the_checks_of_an_experiment_carry_no_interval():
    import types
    engine = types.ModuleType("e")
    out = x.evaluate(rows(), [], engine, False, {}, {})
    assert out["checks"] and all("wilson95" not in c and sorted(k for k in c if k != "reason") == KEYS for c in out["checks"]
                                 if c["id"] != "temporal_integrity")       # read from a record: its own fields
    completed = next(c for c in out["checks"] if c["check"].startswith("runs completed"))
    assert (completed["n"], completed["seeds"], completed["configurations"]) == (3, 3, 1)


# ---------------------------------------------------------------- what is shown

def test_the_report_shows_counts_seeds_and_configurations():
    lines = analysis.check_lines([x.check("E-test", [None] * 4, [world(s) for s in (1, 1, 2, 2)])])
    assert lines[0] == "| Check | status | cases | passed | seeds | configurations |"
    assert lines[2] == "| E-test | passed | 4 | 4 | 2 | 1 |"
    assert "95 %" not in "\n".join(lines)


def test_a_check_whose_cases_name_no_world_shows_a_dash():
    lines = analysis.check_lines([x.check("E-test", [None, "no"])])
    assert lines[2] == "| E-test | failed | 2 | 1 | - | - |"


def test_a_summary_saved_with_intervals_shows_them_as_recorded_and_says_what_they_are():
    with open(os.path.join(ROOT, "tests", "data", "studio", "ci-dataset", "checks.json")) as f:
        stored = json.load(f)
    before = copy.deepcopy(stored)
    lines = analysis.check_lines(stored["checks"])
    assert lines[0] == "| Check | status | cases | passed | seeds | configurations | 95 % CI (as recorded) |"
    first = stored["checks"][0]
    assert lines[2] == (f"| {first['check']} | {first['status']} | {first['n']} | {first['passed']} | - | - | "
                        f"{first['wilson95']} |")
    assert any("not independent observations" in ln for ln in lines)
    assert stored == before


def test_a_recorded_interval_is_printed_as_recorded_never_recalculated():
    """A check saved with the interval of an earlier version (50 of 50: 0.9286 then, 0.9287 by a later rule):
    the report prints what the summary holds."""
    saved = [{"check": "E-recorded fifty", "status": "passed", "n": 50, "passed": 50, "wilson95": [0.9286, 1.0],
              "failures": []}]
    lines = analysis.check_lines(saved)
    assert lines[2] == "| E-recorded fifty | passed | 50 | 50 | - | - | [0.9286, 1.0] |"
    assert "0.9287" not in "\n".join(lines)
