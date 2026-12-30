"""Public comparison API, with a primary contrast that is otherwise confirmatory."""
import pytest

from planspiel import stats
from planspiel.experiment import check, not_applicable
from test_result_state_comparisons import flag_rows

WORLD = ("runs_completed", "e1_playback", "e3_untouched", "e5_invariants",
         "e6_verified", "e7_oracle", "temporal_integrity")


def complete(worlds=200):
    records = [check(name, [None] * worlds) for name in WORLD[:-1]]
    return records + [dict(check("temporal_integrity", [None]),
                           by_configuration=[{"world": {}, "status": "passed"}])]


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


def test_temporal_exemption_requires_the_compared_configuration():
    records = complete()
    records[-1].update(status="not applicable", reason="no later draws",
                       by_configuration=[{"world": {}, "status": "not applicable"}])
    assert compare(records)["state"]["state"] == "confirmatory"
    records[-1]["by_configuration"][0]["world"] = {"other": 1}
    blocked(records)


def test_scoped_temporal_omission_cannot_hide_behind_a_failure_elsewhere():
    records = complete()
    records[-1].update(status="failed", n=2, passed=0, affected=[{"row": "elsewhere"}],
                       by_configuration=[{"world": {}, "status": "not executed"},
                                         {"world": {"other": 1}, "status": "failed"}])
    blocked(records)


def test_passes_without_positive_counts_are_insufficient():
    blocked([{k: v for k, v in c.items() if k != "n"} for c in complete()])


def test_partial_checks_cannot_unlock_an_exploratory_interval():
    engine, rows = flag_rows(seeds=100)
    result = stats.paired(rows, engine, "A", "B", "f", primary=True, checks=complete()[:-1],
                          exploratory_intervals=True)
    assert result["ci"] is None and result["favours"] is None
    assert "temporal_integrity" in result["state"]["checks"]["invalid"]


def test_axis_checks_use_both_original_world_configurations():
    from test_result_state_comparisons import axis, primary, rows_for
    rows = rows_for(range(300))
    records = complete(len(rows))
    entries = [{"world": {"patients": 50, "intervention": iv}, "status": "passed"}
               for iv in ("none", "low_exposure")]
    records[-1].update(n=2, passed=2, by_configuration=entries)
    assert primary(axis(rows, records))["state"]["state"] == "confirmatory"
    records[-1].update(n=1, passed=1, by_configuration=entries[:1])
    assert primary(axis(rows, records))["state"]["state"] == "descriptive"
