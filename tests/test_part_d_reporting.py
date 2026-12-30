"""Part D of the external-audit corrections: what the report says beside an exploratory interval and about a
reach endpoint, and what the documentation claims about the validation studies and the sequential streams."""
import os
import types

import pytest

import spread_reference as ref
from planspiel import stats
from planspiel.studio import plots
from test_time_outcomes_reach import engine as time_engine, many as time_rows, passed as time_passed

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def read(name):
    """A document as one line: a phrase may be wrapped."""
    return " ".join(open(os.path.join(ROOT, name), encoding="utf-8").read().split())


# ------------------------------------------------ the percentile range beside an exploratory interval

def grade_rows(seeds):
    e = types.ModuleType("g")
    e.METRICS = {"y": {"kind": "grade", "better": "lower"}}
    e.outcome = lambda state, pid: dict(state["patients"][pid])
    rows = [ref.recorded({"method": "original", "agent": a, "ok": True, "config": {"seed": s}, "steps": [],
                          "start": {"patients": {"p0": {"y": 1.0 + (s % 5) / 10 + (0.5 if a == "A" else 0)},
                                                 "p1": {"y": 2.0 + (s % 3) / 10}}}})
            for a in ("A", "B") for s in range(seeds)]
    return e, rows


def row_of(c):
    text = stats.lines({"primary": [c], "exploratory": [], "primary_by_world": [], "reference": "B"},
                       {"primary": "y", "_digest": "sha256:x"})
    return next(line for line in text if line.startswith("| A - B |"))


def test_the_percentile_range_beside_an_exploratory_interval_is_marked_exploratory():
    e, rows = grade_rows(30)
    c = stats.paired(rows, e, "A", "B", "y", exploratory_intervals=True)          # no checks: exploratory
    assert c["exploratory"] is True and c["sensitivity_ci"] is not None
    assert "sensitivity (percentile, exploratory): [" in row_of(c)
    assert [t for _, t in plots.notes(c) if t.startswith("sensitivity (percentile, exploratory): [")]


def test_the_range_beside_a_primary_interval_has_no_such_mark():
    import on_request
    e, rows = grade_rows(30)
    c = stats.paired(rows, e, "A", "B", "y", primary=True, checks=on_request.passed(rows, e))
    assert c["state"]["state"] == "confirmatory" and "exploratory" not in c
    assert "sensitivity (percentile): [" in row_of(c) and "percentile, exploratory" not in row_of(c)
    assert [t for _, t in plots.notes(c) if t.startswith("sensitivity (percentile): [")]


# ---------------------------------------------------------------------------- a reach endpoint's wording

def reach(seeds=120):
    rows = time_rows(seeds)
    res = stats.compare(rows, time_engine(), {"primary": "reached:t"}, ["B", "A"], checks=time_passed(rows))
    (c,) = res["primary"]
    return res, c


def test_a_reach_endpoint_is_described_as_an_increase_or_a_decrease_of_occurrence():
    res, c = reach()
    assert c["difference"] > 0 and c["favours"] is None and c["direction"] is None
    text = "\n".join(stats.lines(res, {"primary": "reached:t", "_digest": "sha256:x"}))
    assert "occurrence of the event: an increase under A against B (no better or worse is declared for it)" in text
    assert stats.occurrence_note(c) in [t for _, t in plots.notes(c)]


def test_the_wording_follows_the_sign_and_never_says_better_or_worse():
    _, c = reach()
    down = {**c, "difference": -c["difference"]}
    assert "a decrease under A against B" in stats.occurrence_note(down)
    assert "no difference between A and B" in stats.occurrence_note({**c, "difference": 0.0})
    assert stats.occurrence_note({**c, "difference": None}) is None
    for note in (stats.occurrence_note(c), stats.occurrence_note(down)):
        low = note.lower().replace("no better or worse is declared", "")
        assert "better" not in low and "worse" not in low and "favour" not in low


def test_a_metric_that_is_no_reach_endpoint_has_no_such_note():
    e, rows = grade_rows(30)
    assert stats.occurrence_note(stats.paired(rows, e, "A", "B", "y")) is None


# -------------------------------------------------------------------------------------- the documentation

def test_the_validation_is_not_described_as_coverage_given_that_inference_was_permitted():
    for name in ("docs/validation/README.md", "docs/statistical-foundations.md"):
        text = read(name).lower()
        assert "coverage conditional on the reporting rule permitting inference" in text, name
        assert "was not done" in text, name


def test_the_sequential_streams_stay_not_established_with_the_conditions_for_later():
    text = read("docs/random-streams.md")
    assert "not established" in text
    for condition in ("identical stream initialisation", "a fixed or verifiable draw schedule",
                      "stable mechanism identities", "no policy-dependent insertion, omission or reordering",
                      "a verification that the disturbances correspond"):
        assert condition in text, condition
    assert "illness_x" in text and "illness_y" in text and "long_term_monitoring" in text


def test_the_documentation_says_how_a_reach_endpoint_is_described():
    assert "an increase or a decrease of the event's occurrence" in read("docs/api.md")
    assert pytest is not None
