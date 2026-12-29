def confirmed_paired(*args, **kw):
    """stats.paired as the prespecified primary contrast of an experiment whose checks passed - what a
    comparison within the tested conditions needs to show its interval and a direction (0.5.5) - with the
    interval that is there on request beside it (`interval_computed`, on_request)."""
    return on_request.paired(*args, **{**on_request.CONFIRMED, **kw})


def confirmed_compare(rows, engine, analysis, agents, **kw):
    return on_request.compare(rows, engine, analysis, agents, **{"checks": on_request.PASSED, **kw})


def confirmed_axis(rows, engine, analysis, **kw):
    return on_request.compare_axis(rows, engine, analysis, **{"checks": on_request.PASSED, **kw})



"""What a reader of a saved result sees when a quantity is unavailable.

The Studio results fragment (studio/templates/_plots.html), the Markdown report and the benchmark report show
each unavailable quantity as unavailable, with its own reason - never as "None", never as a number, and never
as "no complete pair" when there were matched pairs. Everything that is valid beside it is shown as ever:
values, intervals, finite extrema, counts. A legitimate absence (nothing to compare, one seed, a time never
reached) keeps its own sign, and a result saved by an earlier release renders without the newer keys.

The fragment is rendered here with Jinja from saved results, as the application renders it; whole results are
produced by the real analysis and writer from constructed rows, with no submitter and no service.
"""
import asyncio
import copy
import json
import math
import os
import types
from unittest.mock import patch

import jinja2
import pytest

import spread_reference as ref
import on_request
from planspiel import analysis, branch, identity, stats, validation
from planspiel import experiment as x
from planspiel.studio import plots
from spread_reference import Checks, attempt
from test_unavailable_results import (NON_FINITE, REPLICATE, SUM_BEYOND, cost_table, intervention_engine,
                                      intervention_pair, outcome_engine, outcome_rows)

NOT_A_NUMBER = __import__("re").compile(r"(?<![A-Za-z])(nan|inf|None)(?![A-Za-z])")     # as a word of its own
TEMPLATES = os.path.join(os.path.dirname(plots.__file__), "templates")


def draw(summary):
    """The results fragment for a saved summary, rendered as the application does (autoescaping on)."""
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(TEMPLATES), autoescape=True)
    return env.get_template("_plots.html").render(e={"summary": summary}, comparison_sets=plots.comparison_sets,
                                                   outcomes=plots.outcomes, few_seeds=stats.FEW_SEEDS)


def cells(html):
    """The text of every table cell of the fragment, tags removed, whitespace folded."""
    import re
    return [" ".join(re.sub(r"<[^>]+>", " ", c).split()) for c in re.findall(r"<td[^>]*>(.*?)</td>", html, re.S)]


# ---------------------------------------------------------------- descriptive rows

def test_a_descriptive_row_shows_what_is_unavailable_and_keeps_the_rest():
    ck = Checks("descriptive rows")
    table = analysis.outcomes(outcome_rows({"X": {0: [1e308, 1e308], 1: [1.0, 3.0], 2: [2.0, 2.0]},
                                            "Y": {0: [1.0, 2.0], 1: [1.0, 3.0], 2: [2.0, 2.0]}}), outcome_engine())
    html, escaped = attempt(lambda: draw({"outcomes": table}))
    ck.eq("the fragment renders", escaped, None)
    got = cells(html or "")
    ck.true("X cost: the mean and its interval are unavailable, each with its reason; the finite extrema stay",
            f"mean unavailable ({SUM_BEYOND}) interval unavailable ({SUM_BEYOND}) (min 1.0, max 1e+308)" in got, got)
    ck.true("X cost: its counts stay", "6/6" in got, got)
    ck.true("Y cost: as ever", "mean 1.833 [1.5, 2.0] (min 1.0, max 3.0)" in got, got)
    ck.true("X score: as ever", "mean 2.5 [2.5, 2.5] (min 2.0, max 3.0)" in got, got)
    ck.true("X harm: the rate and its interval as ever", "3/6 = 0.5 [0.5, 0.5]" in got, got)
    ck.eq("no 'None' anywhere", (html or "None").count("None"), 0)
    ck.done(7)


def test_a_valid_mean_beside_an_unavailable_interval_and_missing_extrema():
    ck = Checks("interval, extrema")
    costs = {s: [8e307 if s < 2 else 0.0] for s in range(12)}
    html = draw({"outcomes": analysis.outcomes(outcome_rows({"X": costs}), outcome_engine())})
    got = cells(html)
    mean = round(math.fsum([8e307, 8e307]) / 12, 3)
    ck.true("the mean stays; its interval is unavailable with the reason",
            f"mean {mean} interval unavailable ({REPLICATE}) (min 0.0, max 8e+307)" in got, got)
    # a table as an earlier version recorded it for a value that is not finite: this version refuses such a value
    # and writes no table; a saved one is drawn as recorded
    saved = cost_table({"A": [3.0, 4.0], "B": [1.0, 2.0]})
    saved[0].update(mean=None, mean_reason="non-finite value", min=None, max=None, extrema_reason="non-finite value",
                    ci95_seeds=None, ci95_reason="non-finite value", n=3, patients=3)
    html = draw({"outcomes": saved})
    got = cells(html)
    ck.true("a value that is not finite: no mean, no interval, no extrema, each with the reason",
            "mean unavailable (non-finite value) interval unavailable (non-finite value) "
            "(min, max unavailable (non-finite value))" in got, got)
    ck.true("the other agent as ever", "mean 1.5 - (min 1.0, max 2.0)" in got, got)
    ck.eq("no 'None' anywhere", html.count("None"), 0)
    ck.done(4)


def test_legitimate_absences_and_earlier_descriptive_rows_keep_their_signs():
    """Controls, true before and after: a measure never reached, fewer than two seeds, a category, and a row
    saved without any of the newer keys."""
    ck = Checks("absences")
    old = [{"agent": "a", "metric": "t", "kind": "time", "n": 0, "patients": 4, "seeds": 0, "mean": None,
            "ci95_seeds": None, "min": None, "max": None},
           {"agent": "b", "metric": "t", "kind": "time", "n": 3, "patients": 4, "seeds": 1, "mean": 2.5,
            "ci95_seeds": None, "min": 1.0, "max": 4.0},
           {"agent": "a", "metric": "c", "kind": "category", "n": 2, "patients": 2, "seeds": 2, "counts": {"x": 2}}]
    got = cells(draw({"outcomes": old}))
    ck.true("never reached", "never reached" in got, got)
    ck.true("one seed: '-' for the interval", "mean 2.5 - (min 1.0, max 4.0)" in got, got)
    ck.true("a category", "x: 2" in got, got)
    ck.done(3)


# ---------------------------------------------------------------- intervention groups

def test_an_intervention_group_is_unavailable_with_its_reason_or_has_nothing_to_compare():
    ck = Checks("interventions")
    eng = intervention_engine()
    bad = analysis.intervention_effects(
        [intervention_pair("a", {"p1": -1e308, "p2": 1.0, "p3": 2.0}, {"p1": 1e308, "p2": 1.5, "p3": 2.0})], eng, "y")
    none = analysis.intervention_effects([intervention_pair("a", {"p1": "low"}, {"p1": "high"})],
                                         intervention_engine("category"), "y")
    html, escaped = attempt(lambda: draw({"interventions": bad + none}))
    ck.eq("the fragment renders", escaped, None)
    got = cells(html or "")
    ck.true("recipients: unavailable with the reason, counts kept",
            f"1/1 observed pairs changed · mean unavailable ({NON_FINITE})" in got, got)
    ck.true("peers: valid, as ever", "1/2 observed pairs changed · mean 0.25 (n = 2)" in got, got)
    ck.true("system: unavailable with the reason", f"2/3 observed pairs changed · mean unavailable ({NON_FINITE})" in got, got)
    ck.true("nothing to compare: '-', and no reason", "1/1 observed pairs changed · mean -" in got, got)
    ck.true("no eligible recipient (no peers in that world): '-'", "0/0 observed pairs changed · mean -" in got, got)
    ck.eq("no 'None' anywhere", (html or "None").count("None"), 0)
    ck.done(7)


def test_an_earlier_intervention_result_renders_without_the_newer_keys():
    """A control of shape: a saved intervention entry has no reason key; its numbers are shown as saved,
    with the note that an earlier record did not separate missing outcomes from changes."""
    ck = Checks("earlier interventions")
    old = [{"agent": "a", "after_decision": 1, "decider": "all", "action": {"treat": True}, "metric": "y",
            "applied": 2, "worlds": 3, "failed": 1, "not_eligible": 0, "rejected": 0,
            "recipients": {"subjects": 2, "changed": 1, "mean_difference": 0.5},
            "peers": {"subjects": 4, "changed": 0, "mean_difference": 0.0},
            "system": {"subjects": 6, "changed": 1, "mean_difference": 0.1667}}]
    got = cells(draw({"interventions": old}))
    ck.eq("the three groups", [c for c in got if "changed" in c],
          ["1/2 changed (as recorded: missing outcomes not separated) · mean 0.5",
           "0/4 changed (as recorded: missing outcomes not separated) · mean 0.0",
           "1/6 changed (as recorded: missing outcomes not separated) · mean 0.1667"])
    ck.true("its counts", "2/3 · 1 failed" in got, got)
    ck.done(2)


# ---------------------------------------------------------------- comparisons in the fragment

def summary_of(rows, analysis_spec, agents):
    return {"comparisons": confirmed_compare(rows, ref.engine(), analysis_spec, agents), "analysis": analysis_spec}


def test_an_estimate_that_failed_for_matched_pairs_is_never_no_complete_pair():
    """Three matched seeds, every estimate of the measure unavailable: nothing can be drawn, and the fragment
    says why - not that there was no complete pair. A comparison that really has no pair still says so."""
    ck = Checks("all undrawable")
    zero = {s: [0.0] for s in (10, 2, 9)}
    rows = ref.rows(zero, {10: [1e308], 2: [1e308], 9: [-1e308]}, names=("base", "A"))
    html, escaped = attempt(lambda: draw(summary_of(rows, {"compare": ["base", "A"], "primary": "y"}, ["base", "A"])))
    ck.eq("the fragment renders", escaped, None)
    html = html or ""
    ck.eq("'no complete pair' is not said", html.count("no complete pair"), 0)
    ck.true("it says that no estimate could be computed", "could be computed" in html, html[-900:])
    got = cells(html)
    ck.true("the table row: unavailable, with the reason in its notes",
            "unavailable" in got and any(f"estimate unavailable: {SUM_BEYOND}" in c for c in got), got)
    ck.true("its counts stay", "3/3" in got, got)
    ck.eq("no 'None' anywhere", html.count("None"), 0)
    none = draw(summary_of(ref.rows({0: [1.0]}, {1: [1.0]}, names=("base", "A")),
                           {"compare": ["base", "A"], "primary": "y"}, ["base", "A"]))
    ck.eq("no pair at all: said as before", (none.count("no complete pair") >= 1, "could be computed" in none),
          (True, False))
    ck.done(7)


def test_an_adjusted_family_shows_the_available_contrast_and_the_unavailable_one():
    ck = Checks("family")
    zero = {s: [0.0] for s in (10, 2, 9)}
    rows = ref.rows(zero, {10: [1e308], 2: [1e308], 9: [-1e308]}, names=("base", "A")) + ref.rows(
        {}, {10: [1.0], 2: [2.0], 9: [4.0]}, names=("-", "C"))
    spec = {"compare": ["base", "A", "C"], "primary": "y", "minimal_difference": 0.5}
    html = draw(summary_of(rows, spec, ["base", "A", "C"]))
    got = cells(html)
    ck.true("C: its estimate", "+2.3333" in got, got)
    ck.true("A: unavailable", "unavailable" in got, got)
    ck.true("the figure is drawn for C", html.count('class="est') >= 1, html.count('class="est'))
    ck.true("each at alpha 0.025 is stated", "0.025" in html)
    ck.eq("no 'None', no 'no complete pair'", (html.count("None"), html.count("no complete pair")), (0, 0))
    ck.done(5)


def test_a_finite_interval_beside_an_unavailable_estimate_is_shown():
    """CONSTRUCTED, not produced by the analysis: I found no data whose point estimate fails while every
    resample succeeds. A saved comparison of that shape shows its interval and the unavailable estimate."""
    ck = Checks("interval beside an unavailable estimate")
    c = confirmed_paired(ref.rows({s: [1.0, 0.0] for s in range(40)}, {s: [0.0, 0.0] for s in range(40)}),
                     ref.engine("truth"), "A", "B", "y")
    c = {**c, "difference": None, "difference_reason": SUM_BEYOND, "direction": None, "favours": None,
         "ci": [0.25, 0.75], "interval_computed": [0.25, 0.75], "zero_width": False, "degenerate": False}
    html = draw({"comparisons": {"reference": "B", "primary": [], "exploratory": [c], "primary_by_world": []}})
    got = cells(html)
    ck.true("the interval is shown", "[0.25, 0.75]" in got, got)
    ck.true("the estimate is unavailable, with its reason", "unavailable" in got and any(SUM_BEYOND in x for x in got))
    line = next(l for l in stats.lines({"primary": [], "exploratory": [c], "primary_by_world": [], "reference": "B"},
                                       None) if l.startswith("| A - B |"))
    ck.true("the report's row says the same", "| unavailable | [0.25, 0.75] |" in line, line)
    ck.done(3)


def test_a_reason_is_escaped():
    ck = Checks("escaping")
    table = [{"agent": "a", "metric": "m", "kind": "grade", "n": 2, "patients": 2, "seeds": 2, "mean": None,
              "mean_reason": "<b>bold</b> & more", "ci95_seeds": None, "ci95_reason": "<i>x</i>", "min": 1, "max": 2}]
    html = draw({"outcomes": table, "interventions": [
        {"agent": "a", "after_decision": 1, "decider": "all", "action": {}, "metric": "m", "applied": 1, "worlds": 1,
         "recipients": {"subjects": 1, "changed": 1, "mean_difference": None, "mean_difference_reason": "<u>y</u>"},
         "peers": {}, "system": {}}]})
    ck.eq("no markup from a reason", [t for t in ("<b>bold</b>", "<i>x</i>", "<u>y</u>") if t in html], [])
    ck.true("the reasons are there, escaped", all(t in html for t in ("&lt;b&gt;bold&lt;/b&gt; &amp; more",
                                                                     "&lt;i&gt;x&lt;/i&gt;", "&lt;u&gt;y&lt;/u&gt;")))
    ck.done(2)


# ---------------------------------------------------------------- whole saved results, written by the real writer

IDENTITY = {"sampling_protocol": 1, "horizon_contract": 2, "simulation_digest": "sha256:" + "a" * 64, "dirty": False,
            "source_digest": "sha256:" + "b" * 64, "commit": None, "gleitzeit": {"version": "constructed"}}


def constructed_engine():
    m = types.ModuleType("constructed")
    m.METRICS = {"y": {"kind": "grade", "better": "higher"}}
    m.SCENARIO = {"name": "constructed", "version": "local"}
    m.outcome = lambda state, pid: dict(state["patients"][pid])
    return m


def saved(tmp_path, values, axis, weighting):
    """checks.json, runs.jsonl and summary.md as experiment.run_experiment writes them, from constructed worlds:
    {label: [value per seed]}. The runner, the run verification and the identity sources are inert stand-ins -
    nothing is submitted and no service is asked; the analysis, the writer and the report are the real ones."""
    eng, names = constructed_engine(), list(values)

    class Offline:
        def __init__(self, *a):
            self.engine, self.rows, self.starts = eng, [], {}

        def world(self, config, agent):
            return agent

        async def guarded(self, job, wid, config, agent, method):
            label = config.get("level", agent)
            row = {"ok": True, "method": method, "config": config, "agent": agent, "id": wid, "steps": [], "runs": [],
                   "start": {"patients": {"p1": {"y": values[label][config["seed"]]}}}}
            self.starts[wid] = IDENTITY
            self.rows.append(row)
            return row

    async def verify(ids, **kw):
        assert not ids
        return {}
    seeds = range(len(values[names[0]]))
    configs = [{"seed": i, "level": k} for i in seeds for k in names] if axis else [{"seed": i} for i in seeds]
    agents = [] if axis else names
    exp = types.SimpleNamespace(
        agents=agents, name="constructed", description=None, research_question=None, authors=[], tags=[],
        parameters={}, fixed_policy_parameters={}, continuations=None, interventions=None, branching=None,
        preview=False, evidence_timeout_s=1, axis_mode=lambda: axis, axes=lambda e: {"level": {}} if axis else {},
        analysis=x.Analysis(primary="y", minimal_difference=0.5, estimand=weighting,
                            compare={"axis": "level", "reference": names[0]} if axis else names),
        world_configs=lambda: configs, agents_or_none=lambda: agents or ["none"])
    with patch.object(x, "Runner", Offline), patch.object(x, "engine_identity", lambda: IDENTITY), \
            patch.object(identity, "scenario_identity", lambda e: {"module": e.__name__}), \
            patch.object(branch, "verify_runs", verify), \
            patch.object(x, "evaluate", lambda *a, **k: {"checks": [], "efficiency": None, "model_agreement": None}):
        returned = asyncio.run(x.run_experiment(exp, str(tmp_path)))
    return returned


def reload_strict(path):
    def refuse(token):
        raise AssertionError(f"a number that is not finite in {os.path.basename(path)}: {token}")
    with open(path) as f:
        return [json.loads(line, parse_constant=refuse) for line in f] if path.endswith(".jsonl") else json.load(
            f, parse_constant=refuse)


@pytest.mark.parametrize("weighting", ref.WEIGHTINGS)
@pytest.mark.parametrize("axis", [False, True], ids=["agents", "axis"])
def test_a_whole_saved_result_is_strict_json_and_readable(tmp_path, axis, weighting):
    """Three conditions over three seeds: A is the reference, B cannot be summed (three values of 1e308), C is
    ordinary - as three agents (a primary family of two contrasts) and as three levels of a world axis. The
    files the writer produces hold no number that is not finite; reloaded, they are what the analysis returned;
    the Markdown report and the Studio fragment say 'unavailable' with the reason and keep C."""
    ck = Checks(f"saved {'axis' if axis else 'agents'} {weighting}")
    returned, escaped = attempt(lambda: saved(tmp_path, {"A": [0.0] * 3, "B": [1e308] * 3, "C": [1.0, 2.0, 4.0]},
                                              axis, weighting))
    ck.eq("the experiment is analysed and written", escaped, None)
    checks, e1 = attempt(lambda: reload_strict(os.path.join(tmp_path, "checks.json")))
    runs, e2 = attempt(lambda: reload_strict(os.path.join(tmp_path, "runs.jsonl")))
    ck.eq("checks.json and runs.jsonl reload with no number that is not finite", (e1, e2), (None, None))
    checks = checks or {}
    ck.eq("the reloaded summary is the returned one, and strict as a whole",
          (checks == returned, attempt(lambda: json.dumps(checks, allow_nan=False))[1]), (True, None))
    comparisons = (checks.get("conditions") or {}).get("strata", [{}])[0] if axis else checks.get("comparisons") or {}
    by = {c["agent"].split("=")[-1]: c for c in comparisons.get("primary", [])}
    b, c = by.get("B", {}), by.get("C", {})
    ck.eq("B: unavailable with its reason, no preference",
          (b.get("difference", 0), b.get("difference_reason"), b.get("favours", 0)), (None, SUM_BEYOND, None))
    ck.eq("C: its estimate, at the family's level", (c.get("difference"), (c.get("inference") or {}).get("alpha")),
          (7 / 3, 0.025))
    means = {t["agent"].split("=")[-1]: t for t in checks.get("outcomes", [])}
    ck.eq("the descriptive means: B unavailable with its reason, C as ever",
          (means.get("B", {}).get("mean", 0), means.get("B", {}).get("mean_reason"), means.get("C", {}).get("mean")),
          (None, SUM_BEYOND, round(7 / 3, 3)))
    with open(os.path.join(tmp_path, "summary.md")) as f:
        report = f.read()
    ck.eq("summary.md is the report of the reloaded summary", report == analysis.markdown(checks), True)
    ck.true("the report: unavailable with the reason, C's estimate, no nan, inf or None",
            f"estimate unavailable: {SUM_BEYOND}" in report and f"mean unavailable ({SUM_BEYOND})" in report
            and "+2.3333" in report and not NOT_A_NUMBER.search(report), NOT_A_NUMBER.findall(report))
    html, e3 = attempt(lambda: draw(checks))
    ck.eq("the Studio fragment renders", e3, None)
    html = html or "None"
    ck.eq("the fragment: no 'None', no 'no complete pair'", (html.count("None"), html.count("no complete pair")), (0, 0))
    got = cells(html)
    ck.true("the fragment: B unavailable with its reasons, C's estimate and mean",
            any(f"estimate unavailable: {SUM_BEYOND}" in t for t in got) and any(
                t.startswith(f"mean unavailable ({SUM_BEYOND})") for t in got) and "+2.3333" in got
            and any(t.startswith("mean 2.333 ") for t in got), got)
    ck.done(11)


def test_a_saved_result_without_the_newer_keys_is_read_as_before(tmp_path):
    """An ordinary whole result with every newer key removed, as an earlier release would have saved it: the
    report and the fragment render it, with the numbers it holds."""
    ck = Checks("earlier whole result")
    saved(tmp_path, {"A": [0.0, 1.0, 0.5], "C": [1.0, 2.0, 4.0]}, False, "patient_weighted")
    checks = reload_strict(os.path.join(tmp_path, "checks.json"))
    new_keys = ("difference_reason", "agent_mean_reason", "reference_mean_reason", "sensitivity_reason", "bootstrap",
                "between_seed_spread", "spread_basis", "spread_reason", "interval_reason")
    old = copy.deepcopy(checks)
    for group in ("primary", "exploratory", "primary_by_world"):
        for c in old["comparisons"][group]:
            for k in new_keys:
                c.pop(k, None)
            for k in ("between_seed_spread", "spread_basis", "spread_reason"):
                (c.get("sizing") or {}).pop(k, None)
    report, e1 = attempt(lambda: analysis.markdown(old))
    html, e2 = attempt(lambda: draw(old))
    ck.eq("both render", (e1, e2), (None, None))
    ck.true("the report holds the estimate and no 'unavailable'", "+1.8333" in (report or "") and "unavailable" not in (report or ""))
    ck.true("the fragment holds the estimate and the mean, no 'unavailable', no 'None'",
            "+1.8333" in cells(html or "") and "unavailable" not in (html or "") and "None" not in (html or "None"))
    ck.done(3)


# ---------------------------------------------------------------- wording: no seed, one seed; a benchmark report

def test_sizing_says_no_contributing_seed_only_where_there_is_none():
    ck = Checks("sizing wording")
    none = stats.sizing([], "patient_weighted", 0.1, 0.05, 0.8, differences={})
    none_too = stats.sizing([(0.0, 0)], "patient_weighted", 0.1, 0.05, 0.8)
    one = stats.sizing([], "patient_weighted", 0.1, 0.05, 0.8, differences={0: [0.2, 0.3]})
    one_too = stats.sizing([(0.5, 2)], "patient_weighted", 0.1, 0.05, 0.8)
    ck.eq("no contributing seed, from differences", (none["note"], none["seeds_run"], none["seeds_needed"]),
          ("indeterminate: no contributing seed", 0, None))
    ck.eq("no contributing seed, from totals", none_too["note"], "indeterminate: no contributing seed")
    ck.eq("one seed, from differences", one["note"], "indeterminate: one seed - no variance between seeds")
    ck.eq("one seed, from totals", one_too["note"], "indeterminate: one seed - no variance between seeds")
    ck.eq("the state and the reason are the same for both", (none["between_seed_spread"], none["spread_reason"],
                                                             one["between_seed_spread"], one["spread_reason"]),
          ("undetermined", ref.FEW, "undetermined", ref.FEW))
    ck.done(5)


def benchmark(rows):
    return {"phase": "test", "reps": 2, "bootstrap": 50, "threshold": 0.9, "rows": rows, "alpha": 0.05,
            "decision": {"verdict": "-", "percentile_inadequate": [], "alternatives": {}}}


def test_a_benchmark_report_prints_a_missing_bias_as_missing():
    """Two repetitions whose estimate cannot be summed: the row has no bias, no bias MCSE and no RMSE. The report
    renders it with '-' in those cells - no exception and no number in their place - and an ordinary row as ever."""
    ck = Checks("benchmark report")
    spec = {"estimand": "patient_weighted", "methods": ("percentile", "bca", "t"), "negative": False, "seeds": 4,
            "truth": 0.1}
    failing = [(1e308, 1), (1e308, 1), (0.0, 1), (0.0, 1)]
    part = [validation._intervals(failing, spec, 0.05, 50, i) for i in range(2)]
    rows = validation._method_rows("all missing", spec, part, 2, 0.9)
    ck.eq("the rows: no bias, no RMSE, two unavailable estimates",
          [(r["bias"], r["rmse"], r["estimate_failures"]) for r in rows], [(None, None, 2)] * 3)
    text, escaped = attempt(lambda: validation.ademp_report(benchmark(rows)))
    ck.eq("the report renders", escaped, None)
    lines = [l for l in (text or "").splitlines() if l.startswith("| all missing |")]
    ck.eq("one line per method", len(lines), 3)
    ck.true("bias and its MCSE, the empirical SE, the model SE and the RMSE are '-'",
            all(l.split("|")[3:8] == [" +0.1000 ", " - (-) ", " - ", " - " if "| t |" not in l else l.split("|")[6], " - "]
                for l in lines), lines[:1])
    ck.true("no number stands in for them: no 'None', 'nan' or 'inf'",
            not NOT_A_NUMBER.search("\n".join(lines)), lines[:1])
    ordinary = {"setting": "s", "method": "t", "truth": 0.1, "bias": 0.0, "bias_mcse": 0.0, "empirical_se": 0.1,
                "mean_model_se": 0.1, "rmse": 0.1, "coverage": 0.95, "coverage_mcse": 0.01,
                "coverage_unconditional": 0.95, "mean_width": 0.4, "rejection": 0.2, "degenerate": 0.25,
                "zero_width": 0.0, "failures": 0, "adequate": True}
    ck.true("an ordinary row as ever", "| s | t | +0.1000 | +0.0000 (0.0000) | 0.1000 | 0.1000 | 0.1000 | 0.9500 "
            "(0.0100) | 0.9500 | 0.4000 | 0.200 | 0.250 | 0.000 | 0 | yes |" in validation.ademp_report(
                benchmark([ordinary])))
    ck.done(6)
