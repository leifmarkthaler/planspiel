"""Observed rarity of binary outcomes - a reporting diagnostic separate from declared rarity
(an audit of 0.5.1, priority fixes, section 1)."""
import json
import types

import pytest

import spread_reference as ref
import on_request
from planspiel import stats


def confirmed_paired(*args, **kw):
    """stats.paired as the prespecified primary contrast of an experiment whose checks passed - what a
    comparison within the tested conditions needs to show its interval and a direction (0.5.5) - with the
    interval that is there on request beside it (`interval_computed`, on_request)."""
    return on_request.paired(*args, **{**on_request.CONFIRMED, **kw})


def confirmed_compare(rows, engine, analysis, agents, **kw):
    return on_request.compare(rows, engine, analysis, agents, **{"checks": on_request.PASSED, **kw})


def confirmed_axis(rows, engine, analysis, **kw):
    return on_request.compare_axis(rows, engine, analysis, **{"checks": on_request.PASSED, **kw})



def flag_engine(kind="flag"):
    m = types.ModuleType("flags")
    m.METRICS = {"f": {"kind": kind, "better": "lower"}}
    m.outcome = lambda state, pid: dict(state["patients"][pid])
    return m


def rows_for(arms, seeds=30, per_seed=50, missing=None):
    """arms: {agent: total events}; events spread over the seeds (patient p0 of every seed first, then
    p1, ...), so the observed rate is events / (seeds * per_seed). missing: {(agent, seed, pid)} None."""
    rows = []
    for agent, events in arms.items():
        for seed in range(seeds):
            patients = {}
            for i in range(per_seed):
                v = 1.0 if i * seeds + seed < events else 0.0
                patients[f"p{i}"] = {"f": None if (agent, seed, f"p{i}") in (missing or set()) else v}
            rows.append(ref.recorded({"method": "original", "agent": agent, "ok": True, "config": {"seed": seed},
                                      "start": {"patients": patients}, "steps": []}))
    return rows


def rate_events(rate, seeds=30, per_seed=50):
    return round(rate * seeds * per_seed)


@pytest.mark.parametrize("rate,fires", [(0.0, True), (0.02, True), (0.05, False), (0.5, False),
                                        (0.95, False), (0.98, True), (1.0, True)])
def test_the_thresholds_are_strict(rate, fires):
    rows = rows_for({"A": rate_events(rate), "B": rate_events(0.5)})
    c = confirmed_paired(rows, flag_engine(), "A", "B", "f")
    assert c["rarity"]["observed_rare"] is fires
    assert c["rarity"]["state"] == ("caution" if fires else "none")
    assert c["rarity"]["arms"]["A"]["rate"] == pytest.approx(rate)


@pytest.mark.parametrize("seeds,fires", [(30, True), (99, True), (100, False)])
def test_the_seed_boundary(seeds, fires):
    rows = rows_for({"A": rate_events(0.02, seeds, 10), "B": rate_events(0.5, seeds, 10)}, seeds=seeds, per_seed=10)
    c = confirmed_paired(rows, flag_engine(), "A", "B", "f")
    assert c["rarity"]["seeds"] == seeds and c["rarity"]["observed_rare"] is fires


def test_declared_rarity_keeps_its_own_gating_and_is_never_upgraded():
    rows = rows_for({"A": rate_events(0.02), "B": rate_events(0.5)})
    c = confirmed_paired(rows, flag_engine(), "A", "B", "f", rare=True)
    assert c["rarity"]["state"] == "declared" and c["rarity"]["declared_rare"]
    assert c["tested"]["state"] == "inadequate" and c["favours"] is None       # the declared conditions govern
    assert "interval_caution" not in c
    # a declared-rare outcome whose observed rate is common stays under the rare-outcome classification
    common = confirmed_paired(rows_for({"A": rate_events(0.4), "B": rate_events(0.5)}), flag_engine(), "A", "B", "f",
                          rare=True)
    assert common["tested"]["state"] == "inadequate"


def test_one_rare_arm_is_found_although_the_pooled_rate_is_not_rare():
    rows = rows_for({"A": rate_events(0.02), "B": rate_events(0.30)})          # pooled 16%
    r = confirmed_paired(rows, flag_engine(), "A", "B", "f")["rarity"]
    assert r["state"] == "caution" and len(r["reasons"]) == 1 and "arm A" in r["reasons"][0]


def test_the_rate_follows_the_estimand_with_unequal_worlds():
    """Seed 0: 1 patient with an event; seeds 1-29: 9 patients each, none. Patient-weighted the rate is
    1/262; seed-weighted it is the mean of the seeds' proportions, 1/30."""
    rows = []
    for agent in ("A", "B"):
        for seed in range(30):
            pats = {"p0": {"f": 1.0 if (seed == 0 and agent == "A") else 0.0}} if seed == 0 else \
                {f"p{i}": {"f": 0.0} for i in range(9)}
            rows.append(ref.recorded({"method": "original", "agent": agent, "ok": True, "config": {"seed": seed},
                                      "start": {"patients": pats}, "steps": []}))
    pw = confirmed_paired(rows, flag_engine(), "A", "B", "f")["rarity"]["arms"]["A"]
    sw = confirmed_paired(rows, flag_engine(), "A", "B", "f", estimand="seed_weighted")["rarity"]["arms"]["A"]
    assert pw == {"events": 1, "denominator": 262, "rate": pytest.approx(1 / 262)}
    assert sw["rate"] == pytest.approx(1 / 30) and sw["denominator"] == 262


def test_missing_outcomes_are_not_non_events():
    missing = {("A", s, f"p{i}") for s in range(30) for i in range(25)}          # half of A's patients unknown
    rows = rows_for({"A": rate_events(0.5), "B": rate_events(0.5)}, missing=missing)
    a = confirmed_paired(rows, flag_engine(), "A", "B", "f")["rarity"]["arms"]["A"]
    assert a["denominator"] == 750                                                 # complete pairs only


def test_no_complete_pair_is_unavailable_not_zero():
    missing = {("A", s, f"p{i}") for s in range(30) for i in range(50)}
    c = confirmed_paired(rows_for({"A": 0, "B": 10}, missing=missing), flag_engine(), "A", "B", "f")
    assert c["rarity"]["state"] == "unavailable" and c["rarity"]["observed_rare"] is None
    text = "\n".join(stats.lines({"primary": [], "exploratory": [c], "primary_by_world": [], "reference": "B"}, None))
    assert "event rate unavailable" in text


def test_continuous_and_count_outcomes_are_unaffected():
    for kind in ("grade", "count", "time"):
        rows = rows_for({"A": 1, "B": 750})
        assert "rarity" not in confirmed_paired(rows, flag_engine(kind), "A", "B", "f")


def test_an_undeclared_rare_outcome_gets_no_unqualified_verdict_and_nothing_else_changes(monkeypatch):
    rows = rows_for({"A": 0, "B": 0})
    for r in rows:                                                                 # B: 0-4 events per seed (4%)
        if r["agent"] == "B":
            for i in range(r["config"]["seed"] % 5):
                r["start"]["patients"][f"p{i}"]["f"] = 1.0
    c = confirmed_paired(rows, flag_engine(), "A", "B", "f")
    monkeypatch.setattr(stats, "RARE_SEEDS", 0)                                    # the diagnostic switched off
    plain = confirmed_paired(rows, flag_engine(), "A", "B", "f")
    assert plain["favours"] == "A"                                                 # it would have been a verdict
    assert c["favours"] is None and c["direction"] == "A" and c["interval_caution"]
    for k in ("difference", "ci", "interval_computed", "tested", "inference", "seeds"):
        assert c[k] == plain[k], k                                                 # method and estimate unchanged
    text = "\n".join(stats.lines({"primary": [], "exploratory": [c], "primary_by_world": [], "reference": "B"}, None))
    assert ("CAUTION: observed event rate 0.0% in arm A (0 of 1500); observed event rate 4.0% in arm B (60 of 1500) "
            "(patient-weighted, 30 usable paired seeds)") in text                 # both rare arms, one line
    assert text.count("CAUTION") == 1 and "rarity was not prespecified" in text
    assert "no directional conclusion is asserted" in text
    exported = json.loads(json.dumps(c))                                           # the structured export keeps it
    assert exported["rarity"]["state"] == "caution" and exported["favours"] is None
