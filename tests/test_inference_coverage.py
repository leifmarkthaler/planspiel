"""One comparison reads 200 original worlds with one or more runs apiece."""
import pytest

from planspiel import stats
from planspiel.experiment import check, not_applicable
from test_result_state_comparisons import flag_rows

WORLD = ("runs_completed", "e1_playback", "e5_invariants")


def evidence():
    engine, rows = flag_rows(seeds=100)
    for row in rows:
        row["runs"] = ["run-" + row["id"]]
    records = {name: check(name, [None] * 200, rows) for name in WORLD}
    records["e6_verified"] = check("e6_verified", [None] * 200)
    records["e3_untouched"] = not_applicable("e3_untouched", "the experiment has no branches")
    records["e7_oracle"] = not_applicable("e7_oracle", "the scenario has no closed-form oracle")
    records["temporal_integrity"] = dict(check("temporal_integrity", [None]),
                                         by_configuration=[{"world": {}, "status": "passed"}])
    return engine, rows, records


def result(engine, rows, records):
    return stats.paired(rows, engine, "A", "B", "f", primary=True, checks=list(records.values()),
                        exploratory_intervals=True)


def withheld(c, name):
    assert c["state"]["state"] == "descriptive"
    assert c["ci"] is None and c["favours"] is None
    assert c["state"]["checks"]["invalid"] == [name]


@pytest.mark.parametrize("name", [*WORLD, "e6_verified"])
@pytest.mark.parametrize("n", [1, 199])
def test_one_case_or_one_short_is_not_enough(name, n):
    engine, rows, records = evidence()
    records[name] = check(name, [None] * n)
    withheld(result(engine, rows, records), name)


def test_aggregate_temporal_pass_is_not_configuration_evidence():
    engine, rows, records = evidence()
    del records["temporal_integrity"]["by_configuration"]
    withheld(result(engine, rows, records), "temporal_integrity")


def test_e6_counts_distinct_runs_including_continuations():
    engine, rows, records = evidence()
    rows[0]["runs"].extend(["continuation", "continuation"])
    withheld(result(engine, rows, records), "e6_verified")
    records["e6_verified"] = check("e6_verified", [None] * 201)
    assert result(engine, rows, records)["state"]["state"] == "confirmatory"


def test_failed_case_outside_comparison_does_not_count_as_a_pass():
    engine, rows, records = evidence()
    for n in (199, 200):
        records["e1_playback"] = check("e1_playback", [None] * n + ["differs"], rows[:n] + [{"id": "other"}])
        c = result(engine, rows, records)
        if n == 199:
            withheld(c, "e1_playback")
        else:
            assert c["state"]["state"] == "confirmatory"


def test_complete_or_wider_table_and_unrelated_runs():
    engine, rows, records = evidence()
    rows.append({**rows[0], "agent": "C", "id": "unrelated", "runs": ["other"]})
    for n in (200, 201):
        for name in (*WORLD, "e6_verified"):
            records[name] = check(name, [None] * n)
        c = result(engine, rows, records)
        assert c["state"]["state"] == "confirmatory"
        assert c["ci"] and c["favours"]


@pytest.mark.parametrize("n", [1, 199, 200, 201])
def test_oracle_must_cover_every_complete_world_when_defined(n):
    engine, rows, records = evidence()
    engine.oracle = lambda *args: {}
    records["e7_oracle"] = check("e7_oracle", [None] * n)
    c = result(engine, rows, records)
    if n < 200:
        withheld(c, "e7_oracle")
    else:
        assert c["state"]["state"] == "confirmatory"
