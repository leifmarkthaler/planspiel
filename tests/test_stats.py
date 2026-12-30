"""Paired comparisons (stats.py) and the experiment's analysis section."""

import pytest
from pydantic import ValidationError

import spread_reference as ref
import on_request
from planspiel import core, stats
from planspiel.experiment import Experiment
from planspiel.scenarios import illness_x as engine
from planspiel.scenarios.illness_x_policies import POLICIES


def confirmed_paired(*args, **kw):
    """stats.paired as the prespecified primary contrast of an experiment whose checks passed - what a
    comparison within the tested conditions needs to show its interval and a direction (0.5.5) - with the
    interval that is there on request beside it (`interval_computed`, on_request)."""
    return on_request.paired(*args, **{**on_request.CONFIRMED, **kw})


def confirmed_compare(rows, engine, analysis, agents, **kw):
    return on_request.compare(rows, engine, analysis, agents, **{"checks": on_request.PASSED, **kw})


def confirmed_axis(rows, engine, analysis, **kw):
    return on_request.compare_axis(rows, engine, analysis, **{"checks": on_request.PASSED, **kw})



def _rows(agents, seeds=range(8), worlds=({"patients": 1, "spacing_min": 30, "scan_2_units": 1},
                                          {"patients": 2, "spacing_min": 0, "scan_2_units": 1})):
    rows = []
    for agent in agents:
        for seed in seeds:
            for world in worlds:
                final, _ = core.run(engine.initial_state(seed, **world), POLICIES[agent], engine)
                rows.append(ref.recorded({"method": "original", "ok": True, "agent": agent,
                                          "config": {"seed": seed, **world}, "start": None,
                                          "steps": [{"state": final}]}))   # identified: stats admit recorded rows
    return rows


@pytest.fixture(scope="module")
def rows():
    return _rows(["scan_now", "no_scan"])


def test_an_agent_against_itself_differs_by_nothing(rows):
    c = confirmed_paired(rows, engine, "scan_now", "scan_now", "grade_1")
    assert c["difference"] == 0 and c["interval_computed"] == [0, 0] and c["favours"] is None
    assert c["tested"]["state"] == "outside" and c["ci"] is None       # 8 seeds: fewer than ever tested
    assert c["n"] == c["patients"] == 8 * 3                 # the same patients, paired


def test_the_difference_and_who_it_favours(rows):
    c = confirmed_paired(rows, engine, "no_scan", "scan_now", "grade_1")
    assert c["difference"] > 0 and c["interval_computed"][0] > 0      # no Scan 2: worse grades
    # 8 seeds: below FEW_SEEDS - the direction is reported, no inferential "favours"
    assert c["direction"] == "scan_now" and c["favours"] is None and c["few_seeds"]
    more = _rows(["scan_now", "no_scan"], seeds=range(12))
    assert confirmed_paired(more, engine, "no_scan", "scan_now", "grade_1")["favours"] == "scan_now"   # lower is better
    assert c["difference"] == pytest.approx(c["agent_mean"] - c["reference_mean"], abs=1e-12)


def test_a_time_reached_under_one_agent_only_is_counted_not_compared(rows):
    c = confirmed_paired(rows, engine, "no_scan", "scan_now", "time_to_procedure_b_h")
    assert c["n"] == 0 and c["difference"] is None
    assert c["only_reference"] == c["patients"] and c["only_agent"] == 0


def test_the_bootstrap_resamples_seeds_and_is_reproducible(rows):
    a = confirmed_paired(rows, engine, "no_scan", "scan_now", "decisions")
    b = confirmed_paired(rows, engine, "no_scan", "scan_now", "decisions")
    assert a == b and a["seeds"] == 8
    assert a["interval_computed"][0] <= a["difference"] <= a["interval_computed"][1]


def test_seeds_needed():
    # (z_0.975 + z_0.8) = 2.8016; (2.8016 * 1 / 0.5)^2 = 31.4
    assert stats.seeds_needed(1.0, 0.5) == 32
    assert stats.seeds_needed(1.0, 0.5, power=0.9) == 43
    # a pilot without variation sizes nothing (it used to say 2 - false precision)
    assert stats.seeds_needed(0.0, 0.5) is None and stats.seeds_needed(1.0, None) is None


def test_the_primary_comes_with_its_sizing_and_per_world(rows):
    analysis = {"primary": "grade_1", "compare": ["scan_now", "no_scan"], "minimal_difference": 1.0,
                "alpha": 0.05, "power": 0.8, "_digest": "abc"}
    res = confirmed_compare(rows, engine, analysis, ["scan_now", "no_scan"])
    assert [c["metric"] for c in res["primary"]] == ["grade_1"]
    assert res["primary"][0]["sizing"]["seeds_needed"] >= 2
    assert len(res["primary_by_world"]) == 2
    assert "grade_1" not in {c["metric"] for c in res["exploratory"]}
    assert {c["kind"] for c in res["exploratory"]} <= set(stats.COMPARED)
    text = "\n".join(stats.lines(res, analysis))
    assert "Primary outcome, fixed before the run: grade_1" in text and "Exploratory" in text


@pytest.mark.parametrize("analysis", [
    {"primary": "no_such_measure"},
    {"primary": "end"},                                     # a label is not compared
    {"primary": "grade_1", "compare": ["scan_now", "guess"]},
    {"primary": "grade_1", "compare": ["scan_now"]},
    {"primary": "grade_1", "alpha": 1.5},
])
def test_an_analysis_that_cannot_be_run_is_refused(analysis):
    with pytest.raises(ValidationError):
        Experiment.model_validate({"name": "x", "seeds": [1], "agents": ["scan_now", "no_scan"], "analysis": analysis})


def test_an_analysis_is_accepted():
    e = Experiment.model_validate({"name": "x", "seeds": [1], "agents": ["scan_now", "no_scan"],
                                   "analysis": {"primary": "grade_1", "minimal_difference": 0.5}})
    assert e.analysis.compare == [] and e.analysis.power == 0.8


def test_incomplete_worlds_are_counted_not_silently_dropped():
    from planspiel import stats
    from planspiel.scenarios import illness_x as sc
    from planspiel.scenarios.illness_x_policies import POLICIES
    from planspiel import core
    rows = []
    for seed in range(3):
        for agent in ("scan_now", "no_scan"):
            start = sc.initial_state(seed)
            final, records = core.run(start, POLICIES[agent], sc)
            ok = not (seed == 2 and agent == "no_scan")             # one world did not complete
            rows.append({"id": f"{agent}-{seed}", "method": "original", "ok": ok, "agent": agent,
                         "config": {"seed": seed},              # the id: a recorded row names itself (S12 G6)
                         "start": start, "steps": [{"state": final, "record": records[-1]}]})
    metric = next(k for k, m in sc.METRICS.items() if m["kind"] in stats.COMPARED)
    c = confirmed_paired(rows, sc, "no_scan", "scan_now", metric)
    assert c["incomplete_worlds"] == 1
    assert any("1 incomplete worlds left out" in line
               for line in stats.lines({"primary": [], "exploratory": [c], "primary_by_world": [],
                                        "reference": "scan_now"}, None))


# ---------------------------------------------------------------- the statistical-causal audit, P0 (A)

import math  # noqa: E402
import types  # noqa: E402


def fake_engine():
    m = types.ModuleType("fake")
    m.METRICS = {"y": {"kind": "grade", "better": "lower"}, "t": {"kind": "time", "better": "lower", "unit": "h"}}
    m.outcome = lambda state, pid: dict(state["patients"][pid])
    return m


def fake_rows(values, ok=None):
    """values: {agent: {seed: {pid: {"y": v, ...}}}} -> original rows (one world per seed)."""
    rows = []
    for agent, seeds in values.items():
        for seed, patients in seeds.items():
            final = {"patients": patients}
            rows.append(ref.recorded({"method": "original", "agent": agent, "ok": (ok or {}).get((agent, seed), True),
                                      "config": {"seed": seed}, "start": final, "steps": []}))
    return rows


def sizes_1_and_9():
    """Seed 0: one patient, difference 1; seed 1: nine patients, difference 0."""
    a = {0: {"p1": {"y": 1.0}}, 1: {f"p{i}": {"y": 0.0} for i in range(9)}}
    b = {0: {"p1": {"y": 0.0}}, 1: {f"p{i}": {"y": 0.0} for i in range(9)}}
    return fake_rows({"A": a, "B": b})


def test_patient_and_seed_weighted_estimands_differ_with_unequal_clusters():
    """The audit's acceptance case: 0.1 patient-weighted, 0.5 seed-weighted."""
    e, rows = fake_engine(), sizes_1_and_9()
    assert confirmed_paired(rows, e, "A", "B", "y")["difference"] == pytest.approx(0.1)
    sw = confirmed_paired(rows, e, "A", "B", "y", estimand="seed_weighted")
    assert sw["difference"] == pytest.approx(0.5) and sw["estimand"] == "seed_weighted"
    assert stats.estimate([(1.0, 1), (0.0, 9)]) == pytest.approx(0.1)
    assert stats.estimate([(1.0, 1), (0.0, 9)], "seed_weighted") == pytest.approx(0.5)
    with pytest.raises(ValueError):
        stats.estimate([(1.0, 1)], "world_weighted")


def test_sizing_targets_the_reported_estimand():
    clusters = [(1.0, 1), (0.0, 9), (2.0, 4), (1.0, 5)]
    pw = stats.sizing(clusters, "patient_weighted", 0.1, 0.05, 0.8)
    sw = stats.sizing(clusters, "seed_weighted", 0.1, 0.05, 0.8)
    theta = 4 / 19
    u = [(d - theta * n) / (19 / 4) for d, n in clusters]
    m = sum(u) / 4
    assert pw["sd"] == pytest.approx((sum((x - m) ** 2 for x in u) / 3) ** 0.5)
    means = [1.0, 0.0, 0.5, 0.2]
    mm = sum(means) / 4
    assert sw["sd"] == pytest.approx((sum((x - mm) ** 2 for x in means) / 3) ** 0.5)
    assert "ratio estimator" in pw["basis"] and "planning" in pw["method"]


def test_no_variation_in_the_pilot_is_indeterminate_not_two_seeds():
    s = stats.sizing([(0.0, 3), (0.0, 3), (0.0, 3)], "patient_weighted", 0.5, 0.05, 0.8)
    assert s["seeds_needed"] is None and "indeterminate" in s["note"] and not s["enough"]


def test_the_quantile_convention():
    assert stats.quantile([1, 2, 3, 4], 0.5) == 2.5
    assert stats.quantile([1, 2, 3, 4], 0.0) == 1 and stats.quantile([1, 2, 3, 4], 1.0) == 4
    assert stats.quantile(list(range(11)), 0.025) == pytest.approx(0.25)


def test_extreme_alphas_give_nested_intervals():
    clusters = [(float(i % 3), 2) for i in range(12)]
    wide = stats.cluster_bootstrap(clusters, alpha=0.001, reps=2000)
    narrow = stats.cluster_bootstrap(clusters, alpha=0.5, reps=2000)
    assert wide[0] <= narrow[0] <= narrow[1] <= wide[1]
    with pytest.raises(ValueError):
        stats.cluster_bootstrap(clusters, alpha=0.0)


def test_favours_is_decided_at_full_precision_and_labels_follow_alpha():
    """Bounds of order 1e-5 used to be rounded to 0 before the decision."""
    e = fake_engine()
    a = {s: {"p1": {"y": 1e-5 * (1 + s % 3)}} for s in range(12)}
    b = {s: {"p1": {"y": 0.0}} for s in range(12)}
    c = confirmed_paired(fake_rows({"A": a, "B": b}), e, "A", "B", "y", alpha=0.1)
    assert 0 < c["ci"][0] < 5e-5 and c["favours"] == "B"
    res = {"alpha": 0.1, "primary": [], "exploratory": [c], "primary_by_world": [], "reference": "B"}
    text = "\n".join(stats.lines(res, None))
    assert "90 % CI (seeds)" in text and "95 %" not in text


def test_few_and_degenerate():
    e = fake_engine()
    one = confirmed_paired(fake_rows({"A": {0: {"p1": {"y": 1.0}}}, "B": {0: {"p1": {"y": 0.0}}}}), e, "A", "B", "y")
    assert one["ci"] is None and one["few_seeds"]
    zero = {s: {"p1": {"y": 0.0}} for s in range(12)}
    z = confirmed_paired(fake_rows({"A": zero, "B": zero}), e, "A", "B", "y")
    assert z["ci"] == [0.0, 0.0] and z["degenerate"] and z["favours"] is None and not z["few_seeds"]
    text = "\n".join(stats.lines({"primary": [], "exploratory": [z, one], "primary_by_world": [],
                                  "reference": "B"}, None))
    assert "degenerate interval" in text and "(one seed)" in text


def test_a_non_finite_outcome_is_refused():
    e = fake_engine()
    rows = fake_rows({"A": {0: {"p1": {"y": math.nan}}}, "B": {0: {"p1": {"y": 0.0}}}})
    with pytest.raises(ValueError, match="non-finite"):
        confirmed_paired(rows, e, "A", "B", "y")


def test_a_duplicate_pairing_key_is_an_error_not_an_overwrite():
    e = fake_engine()
    rows = fake_rows({"A": {0: {"p1": {"y": 1.0}}}, "B": {0: {"p1": {"y": 0.0}}}})
    rows.append(dict(rows[0]))
    with pytest.raises(ValueError, match="twice"):
        confirmed_paired(rows, e, "A", "B", "y")


def test_denominators_reconcile():
    """Asymmetric failure, both failed, a world planned but absent, a subject
    present under one agent only."""
    e = fake_engine()
    a = {0: {"p1": {"y": 1.0}, "p2": {"y": 1.0}}, 1: {"p1": {"y": 1.0}}, 2: {"p1": {"y": 1.0}},
         3: {"p1": {"y": 1.0}}}
    b = {0: {"p1": {"y": 0.0}}, 1: {"p1": {"y": 0.0}}, 2: {"p1": {"y": 0.0}}}         # seed 3: no row for B
    rows = fake_rows({"A": a, "B": b}, ok={("A", 1): False, ("A", 2): False, ("B", 2): False})
    c = confirmed_paired(rows, e, "A", "B", "y")
    d = c["denominators"]
    assert d["worlds"] == {"A": {"attempted": 4, "complete": 2}, "B": {"attempted": 3, "complete": 2}}
    assert d["matched_worlds"] == 1 and d["lost_worlds"] == 3 and d["unmatched_subjects"] == 1
    assert c["incomplete_worlds"] == 3 and c["n"] == 1


def test_a_time_comparison_says_it_is_conditional():
    e = fake_engine()
    a = {s: {"p1": {"t": 5.0}, "p2": {"t": 6.0}} for s in range(4)}           # treats both
    b = {s: {"p1": {"t": 4.0}, "p2": {"t": None}} for s in range(4)}          # treats one, faster
    c = confirmed_paired(fake_rows({"A": a, "B": b}), e, "A", "B", "t")
    assert c["conditional"].startswith("among the subjects who reached the event under both sides")
    assert c["reached"] == {"A": 8, "B": 4} and c["n"] == 4
    text = "\n".join(stats.lines({"primary": [], "exploratory": [c], "primary_by_world": [], "reference": "B"},
                                 None))
    assert "conditional: both reached it (A 8, B 4 of 8)" in text


@pytest.mark.parametrize("bad", [{"minimal_difference": 0}, {"minimal_difference": -1},
                                 {"minimal_difference": float("nan")}, {"estimand": "world_weighted"},
                                 {"bootstrap": 10}])
def test_analysis_settings_are_validated(bad):
    with pytest.raises(ValidationError):
        Experiment.model_validate({"name": "x", "seeds": [1], "agents": ["scan_now", "no_scan"],
                                   "analysis": {"primary": "grade_1", **bad}})


def test_the_estimand_is_in_the_analysis_digest():
    from planspiel.experiment import analysis_spec
    def spec(**kw):
        return analysis_spec(Experiment.model_validate({"name": "x", "seeds": [1], "agents": ["scan_now", "no_scan"],
                                                        "analysis": {"primary": "grade_1", **kw}}))
    assert spec()["estimand"] == "patient_weighted"
    assert spec()["_digest"] != spec(estimand="seed_weighted")["_digest"]


# ---------------------------------------------------------------- the roadmap review: degenerate, bounds

def test_a_degenerate_interval_names_no_winner():
    """Every seed with the same nonzero difference: every resample equal - not evidence."""
    e = fake_engine()
    a = {s: {"p1": {"y": 1.0}} for s in range(12)}
    b = {s: {"p1": {"y": 0.0}} for s in range(12)}
    c = confirmed_paired(fake_rows({"A": a, "B": b}), e, "A", "B", "y")
    assert c["ci"] == [1.0, 1.0] and c["degenerate"] and c["favours"] is None


def flag_engine():
    m = types.ModuleType("flags")
    m.METRICS = {"f": {"kind": "flag", "better": "lower"}}
    m.outcome = lambda state, pid: dict(state["patients"][pid])
    return m


def test_bounds_contain_every_completion_of_the_missing():
    """A's world of seed 1 lost (B's known: 2 patients), B's world of seed 2 lost
    (A's known), a patient's flag missing under A in seed 0, seed 3 lost under both."""
    import itertools
    e = flag_engine()
    a = {0: {"p1": {"f": 1.0}, "p2": {"f": None}}, 1: {"p1": {"f": 0.0}, "p2": {"f": 0.0}},
         2: {"p1": {"f": 1.0}}, 3: {"p1": {"f": 0.0}}}
    b = {0: {"p1": {"f": 0.0}, "p2": {"f": 1.0}}, 1: {"p1": {"f": 1.0}, "p2": {"f": 0.0}},
         2: {"p1": {"f": 0.0}}, 3: {"p1": {"f": 0.0}}}
    ok = {("A", 1): False, ("B", 2): False, ("A", 3): False, ("B", 3): False}
    rows = fake_rows({"A": a, "B": b}, ok=ok)
    bd = stats.bounds(rows, e, "A", "B", "f")
    assert bd["subjects"] == 5 and bd["missing_values"] == 4 and bd["worlds_unknown_size"] == 1
    # every completion of the 4 missing values (0 or 1 each) lies within the bounds
    known = {("0", "p1"): (1, 0)}
    slots = [("0", "p2", None, 1), ("1", "p1", None, 1), ("1", "p2", None, 0), ("2", "p1", 1, None)]
    for fill in itertools.product((0, 1), repeat=4):
        total = sum(x - y for x, y in known.values())
        for (s_, p_, x, y), v in zip(slots, fill):
            total += (v if x is None else x) - (v if y is None else y)
        assert bd["lower"] - 1e-12 <= total / 5 <= bd["upper"] + 1e-12
    c = confirmed_paired(rows, e, "A", "B", "f")
    assert c["bounds"] == bd
    text = "\n".join(stats.lines({"primary": [], "exploratory": [c], "primary_by_world": [], "reference": "B"}, None))
    assert "worst/best case over 4 missing" in text and "1 worlds lost under both" in text


def test_no_bounds_when_nothing_is_missing():
    e = flag_engine()
    a = {s: {"p1": {"f": 1.0}} for s in range(3)}
    b = {s: {"p1": {"f": 0.0}} for s in range(3)}
    assert "bounds" not in confirmed_paired(fake_rows({"A": a, "B": b}), e, "A", "B", "f")


# ---------------------------------------------------------------- alternative intervals (ADEMP)

@pytest.mark.parametrize("df", [1, 2, 3, 4, 5, 9, 29, 99])
@pytest.mark.parametrize("p", [0.6, 0.9, 0.975, 0.995])
def test_t_quantiles_match_scipy(df, p):
    scipy_stats = pytest.importorskip("scipy.stats")
    assert stats.t_quantile(p, df) == pytest.approx(scipy_stats.t.ppf(p, df), rel=1e-9, abs=1e-9)
    assert stats.t_quantile(1 - p, df) == pytest.approx(-stats.t_quantile(p, df))


def test_the_t_interval_by_hand():
    clusters = [(1.0, 2), (3.0, 2), (2.0, 2)]                       # seed means 0.5, 1.5, 1.0
    (lo, hi), se = stats.t_interval(clusters, "seed_weighted", 0.05)
    assert se == pytest.approx(0.5 / 3 ** 0.5)
    assert (lo + hi) / 2 == pytest.approx(1.0) and hi - 1.0 == pytest.approx(4.302652729911275 * se, rel=1e-9)
    assert stats.t_interval([(1.0, 1)], "seed_weighted") is None


def test_bca_equals_percentile_without_bias_or_skew_and_handles_degenerate():
    """Symmetric clusters: z0 ~ 0, a = 0 -> close to the percentile interval."""
    clusters = [(float(v), 1) for v in (-2, -1, 0, 1, 2) * 6]
    dist = stats.bootstrap_distribution(clusters, reps=4000)
    pct = [stats.quantile(dist, 0.025), stats.quantile(dist, 0.975)]
    bca = stats.bca_interval(clusters, dist=dist)
    assert bca == pytest.approx(pct, abs=2 / 30 + 1e-9)          # the distribution moves in steps of 1/30
    assert stats.bca_interval([(1.0, 1)] * 5) == [1.0, 1.0]
    assert stats.bca_interval([(1.0, 1)]) is None


def test_bca_shifts_with_skew():
    """A right-skewed estimate (lognormal clusters): BCa moves the bounds up."""
    import random as _r
    rng = _r.Random(3)
    clusters = [(math.exp(rng.gauss(0, 1.2)), 1) for _ in range(40)]
    dist = stats.bootstrap_distribution(clusters, reps=4000)
    pct = [stats.quantile(dist, 0.025), stats.quantile(dist, 0.975)]
    bca = stats.bca_interval(clusters, dist=dist)
    assert bca[0] >= pct[0] and bca[1] > pct[1]


# ---------------------------------------------------------------- review of bb425dd: bounds without pairs

def test_bounds_are_reported_when_no_complete_pair_remains():
    """Every world of A lost: no pair, no estimate - the bounds are all there is."""
    e = flag_engine()
    a = {0: {"p1": {"f": 1.0}}, 1: {"p1": {"f": 0.0}}}
    b = {0: {"p1": {"f": 0.0}}, 1: {"p1": {"f": 1.0}}}
    rows = fake_rows({"A": a, "B": b}, ok={("A", 0): False, ("A", 1): False})
    c = confirmed_paired(rows, e, "A", "B", "f")
    assert c["difference"] is None and c["ci"] is None
    assert c["bounds"]["subjects"] == 2 and c["bounds"]["missing_values"] == 2
    assert (c["bounds"]["lower"], c["bounds"]["upper"]) == (-0.5, 0.5)       # (0-0)+(-1)..., B known: 0 and 1


def test_bounds_with_disjoint_complete_worlds_and_with_no_subject():
    e = flag_engine()
    a = {0: {"p1": {"f": 1.0}}, 1: {"p1": {"f": 1.0}}}
    b = {0: {"p1": {"f": 0.0}}, 1: {"p1": {"f": 0.0}}}
    disjoint = fake_rows({"A": a, "B": b}, ok={("A", 1): False, ("B", 0): False})
    c = confirmed_paired(disjoint, e, "A", "B", "f")
    assert c["n"] == 0 and c["bounds"]["subjects"] == 2 and c["bounds"]["missing_values"] == 2
    nobody = fake_rows({"A": a, "B": b}, ok={(x, s): False for x in "AB" for s in (0, 1)})
    c = confirmed_paired(nobody, e, "A", "B", "f")
    assert c["bounds"]["subjects"] == 0 and c["bounds"]["lower"] is None and c["bounds"]["worlds_unknown_size"] == 2


def test_bounds_refuse_non_binary_values():
    e = flag_engine()
    rows = fake_rows({"A": {0: {"p1": {"f": 0.5}}}, "B": {0: {"p1": {"f": None}}}})
    with pytest.raises(ValueError, match="metric f: subject p1 .*a flag is 0, 1 or missing, not 0.5"):
        stats.bounds(rows, e, "A", "B", "f")


# ---------------------------------------------------------------- review of bb425dd: primary family, weak evidence

def _three_agents():
    e = fake_engine()
    vals = {name: {s: {"p1": {"y": float((s * k) % 3)}, "p2": {"y": float((s + k) % 2)}} for s in range(12)}
            for name, k in (("R", 1), ("A", 2), ("B", 3))}
    return e, fake_rows(vals)


def test_a_primary_family_gets_simultaneous_intervals():
    e, rows = _three_agents()
    res = confirmed_compare(rows, e, {"primary": "y", "compare": ["R", "A", "B"], "alpha": 0.05}, ["R", "A", "B"])
    assert res["multiplicity"] == {"family": ["A", "B"], "method": "bonferroni", "alpha_per_contrast": 0.025}
    assert [c["inference"]["alpha"] for c in res["primary"]] == [0.025, 0.025]
    assert all(c["inference"]["alpha"] == 0.05 for c in res["exploratory"] + res["primary_by_world"])
    text = "\n".join(stats.lines(res, {"primary": "y", "_digest": "x"}))
    assert "2 contrast(s), bonferroni - simultaneous intervals, each at 97.5 %" in text
    assert "97.5 % CI (seeds)" in text and "per world configuration (exploratory, unadjusted)" in text
    one = confirmed_compare(rows, e, {"primary": "y", "compare": ["R", "A", "B"], "primary_contrasts": ["B"]},
                        ["R", "A", "B"])
    assert [c["agent"] for c in one["primary"]] == ["B"] and one["primary"][0]["inference"]["alpha"] == 0.05
    assert "A" in {c["agent"] for c in one["exploratory"] if c["metric"] == "y"}


@pytest.mark.parametrize("bad", [{"primary_contrasts": ["scan_now"]}, {"primary_contrasts": ["nobody"]},
                                 {"multiplicity": "none"}])
def test_a_primary_family_is_validated(bad):
    with pytest.raises(ValidationError):
        Experiment.model_validate({"name": "x", "seeds": [1], "agents": ["scan_now", "no_scan", "scan_12h"],
                                   "analysis": {"primary": "grade_1", **bad}})
    Experiment.model_validate({"name": "x", "seeds": [1], "agents": ["scan_now", "no_scan", "scan_12h"],
                               "analysis": {"primary": "grade_1", "multiplicity": "none",
                                            "primary_contrasts": ["no_scan"]}})


def test_zero_width_is_not_called_degenerate():
    """400 seeds, one of them with a difference: at alpha 0.9 the 45 % and 55 %
    quantiles coincide (zero width), but the resamples differ (not degenerate)."""
    e = flag_engine()                       # binary: the percentile interval (zero width is its property)
    a = {s: {"p1": {"f": 1.0 if s == 0 else 0.0}} for s in range(400)}
    b = {s: {"p1": {"f": 0.0}} for s in range(400)}
    c = confirmed_paired(fake_rows({"A": a, "B": b}), e, "A", "B", "f", alpha=0.9)
    assert c["zero_width"] and not c["degenerate"] and c["favours"] is None
    text = "\n".join(stats.lines({"primary": [], "exploratory": [c], "primary_by_world": [], "reference": "B",
                                  "alpha": 0.9}, None))
    assert "zero-width interval (resamples differ" in text and "every resample equal" not in text


# ---------------------------------------------------------------- review of 950d9f2: validated operating conditions

def test_reports_say_when_an_analysis_is_outside_the_validated_conditions():
    e = flag_engine()
    few = fake_rows({"A": {s: {"p1": {"f": 1.0}} for s in range(12)}, "B": {s: {"p1": {"f": 0.0}} for s in range(12)}})
    # what the tests say about 12 seeds comes from the table, per comparison - no general sentence with a threshold
    assert stats.operating_conditions(few, e, "f", ["A", "B"]) == []
    w = confirmed_compare(few, e, {"primary": "f", "compare": ["B", "A"]}, ["B", "A"])["operating_conditions"]
    assert any(x.startswith("12 seeds - binary outcome, percentile interval, patient-weighted, equal world sizes: ")
               and "found inadequate at 12" in x for x in w), w
    # rarity is declared, never read off the outcomes; unequal sizes are the comparison's own condition
    rare = fake_rows({n: {s: {f"p{i}": {"f": 1.0 if (n == "A" and s == 0 and i == 0) else 0.0}
                              for i in range(1 + s % 3)} for s in range(40)} for n in ("A", "B")})
    assert stats.operating_conditions(rare, e, "f", ["A", "B"]) == []
    assert any("declared rare: f" in x for x in stats.operating_conditions(rare, e, "f", ["A", "B"], rare=["f"]))
    c = confirmed_paired(rare, e, "A", "B", "f", rare=True)
    # rare with unequal worlds was never tested together: outside - the estimate, no interval by default
    assert c["tested"]["conditions"]["clusters"] == "unequal" and c["tested"]["state"] == "outside"
    assert c["ci"] is None and c["interval_computed"] is not None
    assert confirmed_paired(rare, e, "A", "B", "f", rare=True, exploratory_intervals=True)["exploratory"]
    shown = confirmed_paired(sizes_1_and_9(), fake_engine(), "A", "B", "y", exploratory_intervals=True)
    assert shown["tested"]["state"] in ("outside", "inadequate")
    res = confirmed_compare(few, e, {"primary": "f", "compare": ["A", "B"]}, ["A", "B"])
    text = "\n".join(stats.lines(res, {"primary": "f", "_digest": "x"}))
    assert "known inadequate here" in text and "- (estimate only)" in text and "conditions.md" in text


def test_within_the_validated_conditions():
    e = flag_engine()
    ok = fake_rows({n: {s: {"p1": {"f": float((s + (n == "A")) % 2)}} for s in range(40)} for n in ("A", "B")})
    assert stats.operating_conditions(ok, e, "f", ["A", "B"]) == []
    res = confirmed_compare(ok, e, {"primary": "f", "compare": ["A", "B"]}, ["A", "B"])
    assert res["primary"][0]["tested"]["state"] == "within" and res["primary"][0]["ci"]
    text = "\n".join(stats.lines(res, {"primary": "f", "_digest": "x"}))
    assert "within empirically tested conditions" in text


def test_a_plain_direct_call_within_the_tested_conditions_shows_the_estimate_only():
    """0.5.5: without the checks of an experiment a comparison is never confirmatory - within the tested
    conditions too. The estimate and the classification are there; no interval, no direction, and the reasons."""
    more = _rows(["scan_now", "no_scan"], seeds=range(12))
    plain = stats.paired(more, engine, "no_scan", "scan_now", "grade_1")
    assert plain["tested"]["state"] == "within" and plain["difference"] > 0
    assert plain["ci"] is None and plain["favours"] is None and "exploratory" not in plain
    assert "interval_computed" not in plain and "sensitivity_ci" not in plain and plain["interval_available"] is True
    assert [r["code"] for r in plain["state"]["reasons"]] == ["not_primary", "no_checks"]
    assert plain["direction"] == "scan_now"                      # the descriptive direction of the estimate
    confirmed = stats.paired(more, engine, "no_scan", "scan_now", "grade_1", primary=True, checks=on_request.passed(more, engine))
    assert confirmed["state"]["state"] == "confirmatory" and confirmed["favours"] == "scan_now"
    assert confirmed["difference"] == plain["difference"] and confirmed["ci"][0] > 0
    res = stats.compare(more, engine, {"primary": "grade_1"}, ["scan_now", "no_scan"])
    assert [r["code"] for r in res["primary"][0]["state"]["reasons"]] == ["no_checks"] and res["primary"][0]["ci"] is None
