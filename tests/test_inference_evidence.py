"""Public comparison API, with a primary contrast that is otherwise confirmatory."""
import pytest

from planspiel import stats
from planspiel.experiment import check, not_applicable
from test_result_state_comparisons import flag_rows

WORLD = ("runs_completed", "e1_playback", "e3_untouched", "e5_invariants",
         "e6_verified", "e7_oracle", "temporal_integrity")


def complete():
    return [check(name, [None]) for name in WORLD]


def compare(checks, oracle=False):
    engine, rows = flag_rows(seeds=100)
    if oracle:
        engine.oracle = lambda *a: {}
    return stats.paired(rows, engine, "A", "B", "f", primary=True, checks=checks)


def blocked(checks, **kw):
    result = compare(checks, **kw)
    assert result["state"]["state"] == "descriptive"
    assert result["ci"] is None and result["favours"] is None


def test_confirmatory_control():
    result = compare(complete())
    assert result["state"]["state"] == "confirmatory"
    assert result["ci"] and result["favours"]


@pytest.mark.parametrize("name", WORLD)
def test_missing_world_evidence(name):
    blocked([c for c in complete() if c["id"] != name])


@pytest.mark.parametrize("table", [
    [], [check("e2_converges", [None])], [not_applicable("e7_oracle", "no oracle")],
    [check("e1_playback", ["failed"])], [dict(check("temporal_integrity", [None]), status="unknown")],
    complete() + [check("e6_verified", [None])], complete() + [check("unknown", [None])],
    complete() + [None], complete() + [{"id": [], "status": "passed"}],
])
def test_incomplete_or_invalid_table(table):
    blocked(table)


@pytest.mark.parametrize("patch", [
    {"status": "unknown"}, {"status": None}, {"scope": "branch"}, {"n": 0}, {"passed": 0},
    {"status": "not applicable", "reason": "unchecked"}, {"status": "failed", "affected": []},
    {"status": "not executed", "not_executed_for": "other"},
])
def test_bad_temporal_record_among_passes(patch):
    records = complete()
    records[-1].update(patch)
    blocked(records)


def test_real_exemptions():
    records = complete()
    records[2] = not_applicable("e3_untouched", "the experiment has no branches")
    records[-2] = not_applicable("e7_oracle", "the scenario has no closed-form oracle")
    assert compare(records)["state"]["state"] == "confirmatory"
    blocked(records, oracle=True)
    blocked(records + [check("e2_shared_prefix", [None])])


@pytest.mark.parametrize("name", ["runs_completed", "e1_playback", "e5_invariants", "e6_verified"])
def test_unconditional_check_cannot_be_waived(name):
    blocked([not_applicable(name, "no evidence") if c["id"] == name else c for c in complete()])
