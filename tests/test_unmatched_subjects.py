def confirmed_paired(*args, **kw):
    """stats.paired as the prespecified primary contrast of an experiment whose checks passed - what a
    comparison within the tested conditions needs to show its interval and a direction (0.5.5) - with the
    interval that is there on request beside it (`interval_computed`, on_request)."""
    return on_request.paired(*args, **{**on_request.CONFIRMED, **kw})


def confirmed_compare(rows, engine, analysis, agents, **kw):
    return on_request.compare(rows, engine, analysis, agents, **{"checks": on_request.PASSED, **kw})


def confirmed_axis(rows, engine, analysis, **kw):
    return on_request.compare_axis(rows, engine, analysis, **{"checks": on_request.PASSED, **kw})



"""Unmatched subjects (F10, 0.5.4): execution missingness or a population mismatch puts a comparison
outside the tested operating conditions - the paired estimate stays, descriptive, with no validated
interval and the estimand unchanged; outcome missingness among matched subjects keeps the existing rules.

Expected estimates come from plain arithmetic written here (docs/validation/0.5.4-remediation/f10-oracle.md),
not from stats.py. Each test checks the classification first, so on 5df5f00 it fails on the
classification ("within" where it must be "outside"), not on a field that did not exist yet."""
import types

import spread_reference as ref
import on_request
from planspiel import stats

SEEDS = range(30)
BASE = ("p1", "p2", "p3", "p4")


def engine(kind):
    m = types.ModuleType("f10")
    m.METRICS = {"y": {"kind": kind, "better": "lower"}}
    m.outcome = lambda state, pid: dict(state["patients"][pid])
    return m


def rows(a, b, ok=None):
    """a, b: {seed: {pid: value}} - one world per seed and agent."""
    out = []
    for agent, by_seed in (("A", a), ("B", b)):
        for seed, patients in by_seed.items():
            final = {"patients": {pid: {"y": v} for pid, v in patients.items()}}
            out.append(ref.recorded({"method": "original", "agent": agent, "ok": (ok or {}).get((agent, seed), True),
                                     "config": {"seed": seed}, "start": final, "steps": []}))
    return out


def continuous():
    """A: 1 + 0.1 * (seed mod 5) for every subject; B: 1.0. Equal clusters of 4 complete pairs per seed.
    Patient-weighted difference by hand: each residue 0..4 occurs 6 times in 30 seeds -> mean residue 2
    -> 0.1 * 2 = 0.2."""
    a = {s: {p: 1 + 0.1 * (s % 5) for p in BASE} for s in SEEDS}
    b = {s: {p: 1.0 for p in BASE} for s in SEEDS}
    return a, b


EXPECTED = 0.2


def by_hand(a, b):
    """The independent calculation: the mean difference over the subjects both have a value for."""
    d = [a[s][p] - b[s][p] for s in a for p in a[s] if s in b and p in b[s]
         and a[s][p] is not None and b[s][p] is not None]
    return sum(d) / len(d)


def test_the_fully_matched_control_is_within():
    """Positive control - unchanged (passes on 5df5f00 too, by design)."""
    a, b = continuous()
    c = confirmed_paired(rows(a, b), engine("grade"), "A", "B", "y")
    assert c["tested"]["state"] == "within"
    assert abs(c["difference"] - EXPECTED) < 1e-12 and abs(by_hand(a, b) - EXPECTED) < 1e-12
    assert c["ci"] is not None


def test_the_three_labels_are_reported_in_their_own_units():
    """The labels themselves (new in 0.5.4 - this one fails on 5df5f00 because they did not exist)."""
    a, b = continuous()
    clean = confirmed_paired(rows(a, b), engine("grade"), "A", "B", "y")
    assert clean["missingness"] == {"outcome": {"subjects": 0}, "execution": {"worlds": 0},
                                    "population_mismatch": {"subjects": 0}} and clean["tested"]["reasons"] == []
    a[3]["p2"], a[0]["p5"] = None, 9.0
    c = confirmed_paired(rows(a, b, ok={("B", 9): False}), engine("grade"), "A", "B", "y")
    assert c["missingness"] == {"outcome": {"subjects": 1}, "execution": {"worlds": 1},
                                "population_mismatch": {"subjects": 1}}
    assert c["tested"]["reasons"] == [{"code": "execution_missingness", "worlds": 1},
                                      {"code": "population_mismatch", "subjects": 1}]


def test_one_unmatched_subject_in_one_arm_is_outside():
    a, b = continuous()
    a[0]["p5"] = 9.0                                        # a subject only A's world 0 has
    c = confirmed_paired(rows(a, b), engine("grade"), "A", "B", "y")
    assert c["tested"]["state"] == "outside"
    assert c["ci"] is None and c["favours"] is None             # no validated interval, no conclusion
    assert abs(c["difference"] - by_hand(a, b)) < 1e-12 and abs(c["difference"] - EXPECTED) < 1e-12
    assert c["tested"]["reasons"] == [{"code": "population_mismatch", "subjects": 1}]
    assert c["missingness"]["population_mismatch"] == {"subjects": 1}
    assert c["estimand"] == "patient_weighted" and c["n"] == 120  # unchanged estimand, the shared 120 pairs


def test_unmatched_subjects_in_both_arms():
    a, b = continuous()
    a[0]["p5"] = 9.0
    b[7]["p6"] = 0.0
    c = confirmed_paired(rows(a, b), engine("grade"), "A", "B", "y")
    assert c["tested"]["state"] == "outside" and c["ci"] is None
    assert c["tested"]["reasons"] == [{"code": "population_mismatch", "subjects": 2}]
    assert abs(c["difference"] - EXPECTED) < 1e-12


def test_execution_missingness_is_counted_in_worlds_and_is_outside():
    a, b = continuous()
    c = confirmed_paired(rows(a, b, ok={("A", 5): False}), engine("grade"), "A", "B", "y")
    assert c["tested"]["state"] == "outside" and c["ci"] is None
    assert c["tested"]["reasons"] == [{"code": "execution_missingness", "worlds": 1}]
    assert c["missingness"]["execution"] == {"worlds": 1}           # worlds - never turned into subjects
    expected = sum(0.1 * (s % 5) for s in SEEDS if s != 5) / 29     # by hand: seed 5 left out of both arms
    assert abs(c["difference"] - expected) < 1e-12


def test_outcome_missingness_alone_keeps_the_existing_rules():
    """Control - unchanged rules for missing outcomes among matched subjects (passes on 5df5f00 too)."""
    a, b = continuous()
    a[3]["p2"] = None                                               # a matched subject's outcome missing
    c = confirmed_paired(rows(a, b), engine("grade"), "A", "B", "y")
    assert c["tested"]["state"] == "within"
    assert abs(c["difference"] - by_hand(a, b)) < 1e-12


def test_a_count_metric_is_outside_too():
    a = {s: {p: s % 3 for p in BASE} for s in SEEDS}
    b = {s: {p: 0 for p in BASE} for s in SEEDS}
    a[0]["p5"] = 4
    c = confirmed_paired(rows(a, b), engine("count"), "A", "B", "y")
    assert c["tested"]["state"] == "outside" and c["ci"] is None
    assert abs(c["difference"] - 1.0) < 1e-12                       # residues 0, 1, 2 equally often -> 1


def test_a_conditional_time_outcome_is_outside_too():
    a = {s: {p: 10.0 + s % 2 for p in BASE} for s in SEEDS}
    b = {s: {p: 10.0 for p in BASE} for s in SEEDS}
    b[4]["p9"] = 3.0
    c = confirmed_paired(rows(a, b), engine("time"), "A", "B", "y")
    assert c["tested"]["state"] == "outside" and c["ci"] is None
    assert abs(c["difference"] - 0.5) < 1e-12 and "conditional" in c


def test_binary_bounds_count_the_unmatched_subject_and_agree_with_the_classification():
    a = {s: {p: (1 if p == "p1" else 0) for p in BASE} for s in SEEDS}
    b = {s: {p: 0 for p in BASE} for s in SEEDS}
    a[0]["p5"] = 1
    c = confirmed_paired(rows(a, b), engine("flag"), "A", "B", "y")
    assert c["tested"]["state"] == "outside" and c["ci"] is None
    assert abs(c["difference"] - 0.25) < 1e-12                      # 1 of 4 subjects per seed
    assert c["bounds"]["missing_values"] == 1                       # the bounds include the unmatched subject
    assert c["missingness"]["population_mismatch"] == {"subjects": 1}


def test_eligibility_never_increases_what_may_be_reported(monkeypatch):
    """GA-2: a comparison the tested conditions call inadequate (the estimate only, never an interval) stays
    inadequate when execution missingness or a population mismatch is added - it gains the reasons, and an
    exploratory interval, asked for, still does not appear (as "outside" would allow)."""
    real = stats.tested_state

    def inadequate(*a, **k):
        return {**real(*a, **k), "state": "inadequate", "reason": "tested at 30 seeds and found inadequate"}
    monkeypatch.setattr(stats, "tested_state", inadequate)
    a, b = continuous()
    a[0]["p5"] = 9.0
    c = confirmed_paired(rows(a, b), engine("grade"), "A", "B", "y", exploratory_intervals=True)
    assert c["tested"]["state"] == "inadequate" and c["ci"] is None and not c.get("exploratory")
    assert c["tested"]["reasons"] == [{"code": "population_mismatch", "subjects": 1}]
    assert "found inadequate" in c["tested"]["reason"] and "population mismatch" in c["tested"]["reason"]
    # without the override the classification is "outside" - and a population mismatch forbids every interval
    # (0.5.5): asked for, an exploratory interval does not appear either
    monkeypatch.setattr(stats, "tested_state", real)
    c = confirmed_paired(rows(a, b), engine("grade"), "A", "B", "y", exploratory_intervals=True)
    assert c["tested"]["state"] == "outside" and c["ci"] is None and "exploratory" not in c
    assert [r["code"] for r in c["state"]["reasons"]] == ["population_mismatch"]
    c = confirmed_paired(rows(a, b), engine("grade"), "A", "B", "y")
    assert c["ci"] is None
