"""Matched differences are checked for finiteness before anything is reduced.

stats.t_details, stats.t_interval and stats.sizing take the matched differences directly. A difference that is
not finite makes the spread undetermined, and that is decided on the differences themselves: no total, no estimate
and no cluster list is formed first. Today's plain sum of [inf, -inf] returns nan without complaint; a summation
that raises on mixed infinities must never see them. With the differences given, the seed count comes from the
differences too, not from totals built for the purpose.
"""
import math

import pytest

import spread_reference as ref
from planspiel import stats
from spread_reference import Checks, attempt

W = ref.WEIGHTINGS
INF = float("inf")
NON_FINITE = {"both_infinities_in_one_seed": {1: [INF, -INF], 2: [0.0]},
              "one_infinity": {1: [0.2, INF], 2: [0.2, 0.2]},
              "nan": {1: [0.2, float("nan")], 2: [0.2, 0.2]},
              "infinities_of_both_signs_in_two_seeds": {1: [INF], 2: [-INF], 3: [0.1]}}
FINITE = {s: [0.1 * (1 + s % 3)] * (2 + s % 2) for s in range(12)}


class Reduced(AssertionError):
    """A total or an estimate was formed."""


def forbid_reductions(monkeypatch):
    """Any reduction of the values raises: clusters_of, estimate and the two exact helpers' callers are the only
    places stats forms a total, and math.fsum is what a later summation would use."""
    calls = []

    def refuse(name):
        def f(*a, **k):
            calls.append(name)
            raise Reduced(name)
        return f
    monkeypatch.setattr(stats, "clusters_of", refuse("clusters_of"))
    monkeypatch.setattr(stats, "estimate", refuse("estimate"))
    monkeypatch.setattr(stats, "_exact_sum", refuse("_exact_sum"))
    monkeypatch.setattr(stats.math, "fsum", refuse("math.fsum"))
    return calls


@pytest.mark.parametrize("weighting", W)
@pytest.mark.parametrize("name", list(NON_FINITE))
def test_nothing_is_reduced_before_a_non_finite_difference_is_found(name, weighting, monkeypatch):
    d, ck = NON_FINITE[name], Checks(f"{name} {weighting}")
    calls = forbid_reductions(monkeypatch)
    t, e1 = attempt(lambda: stats.t_details([], weighting, 0.05, d))
    ti, e2 = attempt(lambda: stats.t_interval([], weighting, 0.05, differences=d))
    s, e3 = attempt(lambda: stats.sizing([], weighting, 0.1, 0.05, 0.8, differences=d))
    sp, e4 = attempt(lambda: stats.spread([], weighting, differences=d))
    ck.eq("nothing was reduced, nothing raised", (calls, e1, e2, e3, e4), ([], None, None, None, None))
    t, s, sp = t or {}, s or {}, sp or {}
    ck.eq("t_details: state, reason", (t.get("between_seed_spread"), t.get("reason")), ("undetermined", ref.NON_FINITE))
    ck.eq("t_details: no interval, no estimate, the reason", (t.get("ci", 0), t.get("theta", 0), t.get("interval_reason")),
          (None, None, ref.NON_FINITE))
    ck.eq("t_interval", ti, None)
    ck.eq("sizing: state, reason, count", (s.get("between_seed_spread"), s.get("spread_reason"), s.get("seeds_needed", 0),
                                          s.get("enough")), ("undetermined", ref.NON_FINITE, None, False))
    ck.eq("sizing: the seeds that contribute, counted from the differences", s.get("seeds_run"), len(d))
    ck.eq("spread", (sp.get("between_seed_spread"), sp.get("spread_basis")), ("undetermined", "matched differences"))
    ck.done(7)


@pytest.mark.parametrize("weighting", W)
def test_sizing_from_matched_differences_forms_no_totals(weighting, monkeypatch):
    """With the differences given, the SD and the count of contributing seeds come from them: no rounded total
    is needed, so none is formed - also for finite data."""
    ck = Checks(f"sizing {weighting}")
    want = ref.spread(FINITE, weighting)
    before = stats.sizing([], weighting, 0.1, 0.05, 0.8, differences=FINITE)
    calls = []
    real = stats.clusters_of
    monkeypatch.setattr(stats, "clusters_of", lambda v: calls.append("clusters_of") or real(v))
    s = stats.sizing([], weighting, 0.1, 0.05, 0.8, differences={**FINITE, 99: []})
    ck.eq("no totals formed", calls, [])
    ck.eq("sd", s["sd"], want["sd"])
    ck.eq("seeds_run: the 12 seeds that contribute, not the empty one", s["seeds_run"], 12)
    need, enough, _ = ref.planning(want["sd"], 12, 0.1, 0.05, 0.8)
    ck.eq("seeds_needed, enough", (s["seeds_needed"], s["enough"]), (need, enough))
    ck.eq("the same result as without the empty seed", {**s}, before)
    ck.done(5)


@pytest.mark.parametrize("weighting", W)
def test_finite_matched_differences_and_supplied_totals_are_as_before(weighting):
    """Controls, true before and after: valid matched input gives the interval around today's estimate of the
    totals of those differences, and supplied totals without differences are read as supplied totals."""
    ck = Checks(f"valid {weighting}")
    clusters = stats.clusters_of(FINITE)
    want = ref.spread(FINITE, weighting)
    t = stats.t_details([], weighting, 0.05, FINITE)
    theta = stats.estimate(clusters, weighting)
    h = stats.t_quantile(0.975, 11) * want["se"]
    ck.eq("matched: basis, state", (t["spread_basis"], t["between_seed_spread"]), ("matched differences", "positive"))
    ck.eq("matched: the estimate is today's, of the differences' totals", t["theta"], theta)
    ck.eq("matched: the interval", t["ci"], [theta - h, theta + h])
    ck.eq("matched: t_interval agrees", stats.t_interval([(123.0, 1)], weighting, 0.05, differences=FINITE),
          ([theta - h, theta + h], want["se"]))
    tot = stats.t_details(clusters, weighting, 0.05)
    want_tot = ref.spread_of_totals(clusters, weighting)
    ck.eq("totals: basis, state, SE", (tot["spread_basis"], tot["between_seed_spread"], tot["se"]),
          ("supplied totals", want_tot["state"], want_tot["se"]))
    bad = stats.t_details([(INF, 1), (0.0, 1)], weighting, 0.05)
    ck.eq("totals that are not finite", (bad["between_seed_spread"], bad["reason"], bad["ci"]),
          ("undetermined", "non-finite supplied total", None))
    s = stats.sizing(clusters, weighting, 0.1, 0.05, 0.8)
    ck.eq("sizing from totals: basis, seeds_run", (s["spread_basis"], s["seeds_run"]), ("supplied totals", 12))
    ck.true("finite", math.isfinite(theta))
    ck.done(8)
