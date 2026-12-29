"""The settings of the outcome table's intervals say something only where an interval was obtained.

`analysis.outcomes_with_settings` - and through it `analysis.analyse` and `experiment.analysis_of`, for an
ordinary result and for a preview - gives the table's interval settings once when at least one row of the
table has a descriptive seed interval, with the library versions of a call that produced one; otherwise it
gives None. Whether an interval was obtained is read from the rows (a pair of finite numbers in `ci95_seeds`,
[0, 0] included), never from the settings or from a version. Rows keep their counts and reasons either way.

What is not claimed: nothing here is written to a saved summary (that is the producer step), nothing is
drawn with other settings than the table's own, and no method becomes eligible by any of it.
"""
import json
import math
import types

import numpy as np
import pytest
import scipy

import spread_reference as ref
from planspiel import analysis
from planspiel import experiment as x
from spread_reference import Checks, attempt

BIG = 1e308
REPLICATE = "bootstrap replicate unavailable"
NO_SUM_REASON = "an intermediate sum exceeds binary64"
# a constructed start producer for worlds without steps: the analysis reads rows of one readable producer
PRODUCER = ref.producer()        # the producer the constructed rows name in their records (spread_reference.recorded)
SETTINGS = {"method": "percentile bootstrap over seeds",
            "implementation": "percentile bootstrap over seeds (scipy.stats.bootstrap)",
            "generator": "numpy.random.Generator(numpy.random.PCG64)", "bootstrap_seed": 0, "reps": 2000,
            "batch": 500, "alpha": 0.05, "estimand": "patient_weighted",
            "quantile": "SciPy percentile method (linear interpolation between order statistics, Hyndman-Fan type 7)",
            "rounded_to": 4, "numpy": np.__version__, "scipy": scipy.__version__}

ORDINARY = {0: [1.0, 2.0], 1: [2.0, 4.0], 2: [0.0, 1.0]}            # three seeds: an interval
ZERO = {0: [0.0, 0.0], 1: [0.0], 2: [0.0, 0.0, 0.0]}                # every value 0: the interval is [0, 0]
ONE_SEED = {0: [1.0, 2.0, 3.0]}                                     # fewer than two seeds: no interval, no reason
NO_SUM = {0: [BIG, BIG, BIG], 1: [1.0], 2: [2.0]}                   # a seed's sum cannot be formed: nothing drawn
NO_REPLICATE = {0: [BIG], 1: [BIG], 2: [BIG]}                       # drawn, and a replicate cannot be computed


def table_rows(by_agent, ok=None):
    """Worlds of any number of agents: {agent: {seed: [values]}}."""
    out = []
    for agent, by_seed in by_agent.items():
        out += [r for r in ref.rows(by_seed, {}, names=(agent, "-"), ok=ok)]
    return out


def identified(rows):
    """(the rows with an id each, their recorded start producers)."""
    rows = [{**r, "id": f"w{i}"} for i, r in enumerate(rows)]
    return rows, {r["id"]: PRODUCER for r in rows}


def obtained(row):
    """Read from a row, as a reader would: a pair of finite numbers."""
    ci = row.get("ci95_seeds")
    return (isinstance(ci, list) and len(ci) == 2
            and all(isinstance(v, float) and math.isfinite(v) for v in ci))


CASES = {
    # name: (rows, engine kind, intervals obtained per row, reasons per row)
    "one policy with an interval": (lambda: table_rows({"A": ORDINARY}), "grade", [True], [None]),
    "an interval of [0, 0]": (lambda: table_rows({"A": ZERO}), "grade", [True], [None]),
    "a rate with an interval": (lambda: table_rows({"A": {0: [True, False], 1: [True], 2: [False, False]}}), "flag",
                                [True], [None]),
    "one valid interval among failures": (lambda: table_rows({"A": NO_SUM, "B": ORDINARY, "C": NO_REPLICATE,
                                                              "D": ONE_SEED}), "grade",
                                          [False, True, False, False], [NO_SUM_REASON, None, REPLICATE, None]),
    "no rows": (lambda: [], "grade", [], []),
    "no complete world": (lambda: table_rows({"A": ORDINARY}, ok={("A", s): False for s in ORDINARY}), "grade", [], []),
    "categorical only": (lambda: table_rows({"A": {0: ["x", "y"], 1: ["x"], 2: ["z"]}}), "category", [False], [None]),
    "fewer than two seeds": (lambda: table_rows({"A": ONE_SEED, "B": ONE_SEED}), "grade", [False, False], [None, None]),
    "every interval failed before a draw": (lambda: table_rows({"A": NO_SUM}), "grade", [False], [NO_SUM_REASON]),
    "every interval failed after a draw": (lambda: table_rows({"A": NO_REPLICATE, "B": NO_REPLICATE}), "grade",
                                           [False, False], [REPLICATE, REPLICATE]),
    "a failure and too few seeds": (lambda: table_rows({"A": NO_REPLICATE, "B": ONE_SEED}), "grade", [False, False],
                                    [REPLICATE, None]),
}


def expected_settings(flags):
    return dict(SETTINGS) if any(flags) else None


@pytest.mark.parametrize("name", list(CASES))
def test_the_settings_are_given_only_where_a_row_has_an_interval(name):
    make, kind, flags, reasons = CASES[name]
    ck = Checks(name)
    got, escaped = attempt(lambda: analysis.outcomes_with_settings(make(), ref.engine(kind)))
    table, settings = got or ([], "nothing returned")
    ck.eq("nothing escapes", escaped, None)
    ck.eq("which rows have an interval, read from the rows", [obtained(r) for r in table], flags)
    ck.eq("the reasons stay on their rows", [r.get("ci95_reason") for r in table], reasons)
    ck.eq("every row keeps its counts", [all(k in r for k in ("n", "seeds", "patients")) for r in table],
          [True] * len(flags))
    ck.eq("the settings: once with an interval, None without", settings, expected_settings(flags))
    ck.eq("the table alone is the same list", attempt(lambda: analysis.outcomes(make(), ref.engine(kind))),
          (table, None))
    ck.eq("strict JSON", attempt(lambda: json.dumps([table, settings], allow_nan=False))[1], None)
    ck.done(7)


def test_the_interval_of_zeros_is_an_interval():
    """[0, 0] is a valid interval: both ends are numbers. A test of presence is not a test of the numbers' truth."""
    table, settings = analysis.outcomes_with_settings(table_rows({"A": ZERO}), ref.engine())
    ck = Checks("zeros")
    ck.eq("the interval", table[0]["ci95_seeds"], [0.0, 0.0])
    ck.true("not falsy as a whole, each end falsy", bool(table[0]["ci95_seeds"]) and not any(table[0]["ci95_seeds"]))
    ck.eq("the settings are given", settings, SETTINGS)
    ck.done(3)


def test_a_version_is_recorded_only_by_a_call_that_gave_an_interval():
    """The helper's `used` mapping: filled by a call that returns an interval, left alone by one that draws and
    fails, by one that cannot draw, and by one with too few seeds."""
    ck = Checks("versions")
    pairs = lambda by_seed: [(v, s) for s, vals in by_seed.items() for v in vals]            # noqa: E731
    for label, data, interval in (("too few seeds", ONE_SEED, False), ("no sum", NO_SUM, False),
                                  ("a failed replicate", NO_REPLICATE, False), ("an interval", ORDINARY, True),
                                  ("zeros", ZERO, True)):
        used = {}
        (ci, reason), escaped = attempt(lambda: analysis.seed_interval_details(pairs(data), used=used))
        ck.eq(f"{label}: interval or not", (escaped, ci is not None), (None, interval))
        ck.eq(f"{label}: versions", used, {"numpy": np.__version__, "scipy": scipy.__version__} if interval else {})
    ck.eq("explicit settings are respected by the helper and are not the table's",
          analysis.seed_interval(pairs(ORDINARY), 500, 0.1) != analysis.seed_interval(pairs(ORDINARY)), True)
    ck.done(11)


class Plan(types.SimpleNamespace):
    """What `analyse` and `analysis_of` read of an experiment; no world, no service."""

    def model_copy(self, update=None):
        return Plan(**{**self.__dict__, **(update or {})})

    def axis_mode(self):                       # as Experiment.axis_mode: only with an analysis by world axis
        return bool(self.analysis) and isinstance(self.analysis.compare, x.CompareAxis)


def plan(agents, preview=False, axis=None):
    """axis: the reference level of a comparison by world axis (an experiment without agents)."""
    fixed = x.Analysis(primary="y", compare={"axis": "level", "reference": axis}) if axis else None
    return Plan(agents=agents, analysis=fixed, preview=preview)


def axis_rows(by_level):
    """An experiment without agents: one world per seed and level, the agent 'none'."""
    out = []
    for level, by_seed in by_level.items():
        for r in ref.rows(by_seed, {}, names=("none", "-")):
            out.append({**r, "config": {**r["config"], "level": level}})
    return out


@pytest.mark.parametrize("preview", [False, True], ids=["ordinary", "preview"])
@pytest.mark.parametrize("name", list(CASES))
def test_both_paths_to_a_summary_carry_the_same_entry(name, preview):
    """`experiment.analysis_of` is what a summary is built from: the ordinary path and the preview path."""
    make, kind, flags, _ = CASES[name]
    ck = Checks(f"{name} {'preview' if preview else 'ordinary'}")
    rows, starts = identified(make())
    agents = sorted({r["agent"] for r in rows})
    found, escaped = attempt(lambda: x.analysis_of(plan(agents, preview), rows, [], ref.engine(kind), [], starts))
    found = found or {}
    ck.eq("nothing escapes", escaped, None)
    ck.true("the entry is there", "outcome_intervals" in found)
    ck.eq("the entry", found.get("outcome_intervals", "absent"), expected_settings(flags))
    ck.eq("the table beside it", [obtained(r) for r in found.get("outcomes", [])], flags)
    if preview:
        ck.eq("a preview stays descriptive", (found.get("comparisons", 0), found.get("conditions", 0),
                                              found.get("interventions", 0), found.get("analysis", 0)),
              (None, None, [], None))
    else:
        ck.eq("no analysis was fixed: no comparison of one policy is invented", found.get("analysis", 0), None)
    ck.done(5)


@pytest.mark.parametrize("preview", [False, True], ids=["ordinary", "preview"])
def test_an_experiment_without_agents_is_read_by_condition(preview):
    """An ordinary result shows each condition; a preview has no analysis and so pools the worlds of the agent
    "none" - as it does today. Either way the entry follows the rows of the table that was made."""
    ck = Checks("agentless")
    for label, levels, by_condition, pooled in (
            ("intervals", {"low": ORDINARY, "high": ZERO}, [True, True], [True]),
            ("none", {"low": ONE_SEED, "high": NO_REPLICATE}, [False, False], [False]),
            ("one", {"low": NO_SUM, "high": ORDINARY}, [False, True], [False])):
        flags = pooled if preview else by_condition
        rows, starts = identified(axis_rows(levels))
        found, escaped = attempt(lambda: x.analysis_of(plan([], preview, axis="low"), rows, [], ref.engine(), [], starts))
        found = found or {}
        ck.eq(f"{label}: nothing escapes", escaped, None)
        ck.eq(f"{label}: rows", [obtained(r) for r in found.get("outcomes", [])], flags)
        ck.eq(f"{label}: the entry", found.get("outcome_intervals", "absent"), expected_settings(flags))
    ck.done(9)


def test_a_summary_saved_before_keeps_its_reading():
    """An earlier summary has no such entry. The report of a summary is the same text with the entry absent,
    null or given: nothing in the earlier rendering claims settings it was not given."""
    table, settings = analysis.outcomes_with_settings(table_rows({"A": ORDINARY, "B": NO_REPLICATE}), ref.engine())
    ck = Checks("earlier reading")
    lines = analysis.outcome_lines(table)
    ck.true("the table renders", len(lines) > 8)
    text = "\n".join(lines)
    ck.eq("no generator, library or seed is claimed by the table's text",
          [w for w in ("PCG64", "scipy", "numpy", "bootstrap_seed", "seed 0") if w.lower() in text.lower()], [])
    ck.eq("the unavailable interval still has its reason", REPLICATE in text, True)
    ck.done(3)
