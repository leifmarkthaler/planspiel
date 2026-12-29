"""A new summary says once how the intervals of its outcome table were made - or that there are none.

`experiment.run_experiment` writes `outcome_intervals` into the summary (checks.json), for an ordinary result
and for a preview: the settings of the table's descriptive intervals - subject-weighted, 95 %, 2,000
resamples, seed 0, the generator, the implementation and the library versions - when at least one row has an
interval; null when none has. The comparison's own seed never appears there. A summary written before has no
such entry and is read, reported and drawn exactly as before.

The worlds are constructed and the runner, the run verification and the identity sources are inert stand-ins
(as in tests/test_unavailable_rendering.py): nothing is submitted, no service is asked, no world is run. The
analysis, the writer and the readers are the real ones.
"""
import asyncio
import copy
import json
import os
from unittest.mock import patch

import numpy as np
import pytest
import scipy

import spread_reference as ref
from planspiel import analysis, branch, identity
from planspiel import experiment as x
from planspiel.studio import plots
from spread_reference import Checks, attempt
from test_unavailable_rendering import IDENTITY, reload_strict

BIG = 1e308
SETTINGS = {"method": "percentile bootstrap over seeds",
            "implementation": "percentile bootstrap over seeds (scipy.stats.bootstrap)",
            "generator": "numpy.random.Generator(numpy.random.PCG64)", "bootstrap_seed": 0, "reps": 2000,
            "batch": 500, "alpha": 0.05, "estimand": "patient_weighted",
            "quantile": "SciPy percentile method (linear interpolation between order statistics, Hyndman-Fan type 7)",
            "rounded_to": 4, "numpy": np.__version__, "scipy": scipy.__version__}
ORDINARY = {0: [1.0, 2.0], 1: [2.0, 4.0], 2: [0.0, 1.0]}
OTHER = {0: [2.0, 2.0], 1: [1.0, 4.0], 2: [3.0, 1.0]}
ZERO = {0: [0.0, 0.0], 1: [0.0, 0.0], 2: [0.0, 0.0]}
ONE_SEED = {0: [1.0, 2.0]}
NO_REPLICATE = {0: [BIG, BIG], 1: [BIG, BIG], 2: [BIG, BIG]}
NO_SUM = {0: [BIG, BIG, BIG], 1: [1.0, 1.0, 1.0], 2: [2.0, 2.0, 2.0]}

CASES = {
    # name: ({agent: {seed: [values]}}, metric kind, has an interval per row)
    "two policies with intervals": ({"A": ORDINARY, "B": OTHER}, "grade", [True, True]),
    "intervals of [0, 0]": ({"A": ZERO, "B": ZERO}, "grade", [True, True]),
    "one valid interval among failures": ({"A": NO_REPLICATE, "B": ORDINARY}, "grade", [False, True]),
    "categorical only": ({"A": {0: ["x", "y"], 1: ["x", "x"]}, "B": {0: ["y", "y"], 1: ["x", "z"]}}, "category",
                         [False, False]),
    "fewer than two seeds": ({"A": ONE_SEED, "B": ONE_SEED}, "grade", [False, False]),
    "every interval failed": ({"A": NO_REPLICATE, "B": NO_SUM}, "grade", [False, False]),
}


class Plan:
    """What the writer reads of an experiment."""
    name, description, research_question, authors, tags = "constructed", None, None, [], []
    parameters, fixed_policy_parameters = {}, {}
    continuations = interventions = branching = None
    evidence_timeout_s, max_moments = 1, 30

    def __init__(self, agents, configs, fixed, preview):
        self.agents, self.configs, self.analysis, self.preview = agents, configs, fixed, preview

    def axis_mode(self):
        return bool(self.analysis) and isinstance(self.analysis.compare, x.CompareAxis)

    def axes(self, engine):
        return {}

    def world_configs(self):
        return self.configs

    def agents_or_none(self):
        return self.agents or ["none"]

    def model_copy(self, update=None):
        return Plan(self.agents, self.configs, (update or {}).get("analysis", self.analysis), self.preview)


def engine(kind):
    m = ref.engine(kind)
    m.SCENARIO = {"name": "constructed", "version": "local"}
    return m


def written(folder, data, kind="grade", preview=False, complete=True, seed=None):
    """The summary `run_experiment` returns and writes for constructed worlds {agent: {seed: [values]}}."""
    eng, agents = engine(kind), list(data)
    seeds = sorted({s for by_seed in data.values() for s in by_seed})

    class Offline:
        def __init__(self, *a):
            self.engine, self.rows, self.starts = eng, [], {}

        def world(self, config, agent):
            return agent

        async def guarded(self, job, wid, config, agent, method):
            vals = data[agent].get(config["seed"])
            row = {"ok": complete and vals is not None, "method": method, "config": config, "agent": agent, "id": wid,
                   "steps": [], "runs": [],
                   "start": {"patients": {f"p{i}": {"y": v} for i, v in enumerate(vals or [])}}}
            self.starts[wid] = IDENTITY
            self.rows.append(row)
            return row

    async def verify(ids, **kw):
        assert not ids
        return {}
    fixed = None if kind == "category" else x.Analysis(primary="y", compare=agents,
                                                       **({} if seed is None else {"bootstrap_seed": seed}))
    exp = Plan(agents, [{"seed": s} for s in seeds], fixed, preview)
    with patch.object(x, "Runner", Offline), patch.object(x, "engine_identity", lambda: IDENTITY), \
            patch.object(identity, "scenario_identity", lambda e: {"module": e.__name__}), \
            patch.object(branch, "verify_runs", verify), \
            patch.object(x, "evaluate", lambda *a, **k: {"checks": [], "efficiency": None, "model_agreement": None}):
        return asyncio.run(x.run_experiment(exp, str(folder)))


def obtained(row):
    ci = row.get("ci95_seeds")
    return isinstance(ci, list) and len(ci) == 2 and all(isinstance(v, float) and v == v for v in ci)


@pytest.mark.parametrize("preview", [False, True], ids=["ordinary", "preview"])
@pytest.mark.parametrize("name", list(CASES))
def test_a_new_summary_carries_the_entry_once(tmp_path, name, preview):
    data, kind, flags = CASES[name]
    ck = Checks(f"{name} {'preview' if preview else 'ordinary'}")
    returned, escaped = attempt(lambda: written(tmp_path, data, kind, preview))
    ck.eq("the experiment is analysed and written", escaped, None)
    saved, unreadable = attempt(lambda: reload_strict(os.path.join(tmp_path, "checks.json")))
    saved = saved or {}
    ck.eq("checks.json reloads strictly and is what was returned", (unreadable, saved == returned), (None, True))
    ck.true("the entry is in the saved summary", "outcome_intervals" in saved)
    ck.eq("which rows have an interval", [obtained(r) for r in saved.get("outcomes", [])], flags)
    ck.eq("the entry: the table's settings once, or null", saved.get("outcome_intervals", "absent"),
          dict(SETTINGS) if any(flags) else None)
    ck.eq("it stands beside the table", (list(saved).index("outcome_intervals") - list(saved).index("outcomes"))
          if "outcome_intervals" in saved else None, 1)
    ck.eq("nowhere else in the summary", json.dumps(saved).count('"outcome_intervals"'), 1)
    if preview:
        ck.eq("a preview stays descriptive", (saved.get("comparisons", 0), saved.get("conditions", 0),
                                              saved.get("analysis", 0), saved.get("interventions", 0),
                                              (saved.get("preview") or {}).get("inference")),
              (None, None, None, [], "none - a preview is descriptive only"))
    else:
        ck.eq("an ordinary result has no preview entry", "preview" in saved, False)
    ck.done(8)


@pytest.mark.parametrize("preview", [False, True], ids=["ordinary", "preview"])
@pytest.mark.parametrize("how", ["no complete world", "no world at all"])
def test_a_summary_without_a_table_says_null(tmp_path, how, preview):
    data = {"A": ORDINARY, "B": OTHER} if how == "no complete world" else {"A": {}, "B": {}}
    returned, escaped = attempt(lambda: written(tmp_path, data, "grade", preview, complete=False))
    saved, _ = attempt(lambda: reload_strict(os.path.join(tmp_path, "checks.json")))
    ck = Checks(f"{how} {preview}")
    ck.eq("written", escaped, None)
    ck.eq("no table", (saved or {}).get("outcomes", "absent"), [])
    ck.eq("the entry is null, not absent", (saved or {}).get("outcome_intervals", "absent"), None)
    ck.done(3)


def test_the_comparisons_seed_is_not_the_tables(tmp_path):
    """An experiment whose comparisons use seed 37: its comparison says 37, its table's settings say 0, and
    the table is the same table as with seed 0."""
    for sub in ("a", "b"):
        os.makedirs(tmp_path / sub)
    with_37 = written(tmp_path / "a", {"A": ORDINARY, "B": OTHER}, seed=37)
    with_0 = written(tmp_path / "b", {"A": ORDINARY, "B": OTHER})
    ck = Checks("two seeds")
    ck.eq("the recorded analysis", (with_37["analysis"]["bootstrap_seed"], with_0["analysis"]["bootstrap_seed"]), (37, 0))
    ck.eq("the comparison's inference block", [c["inference"]["bootstrap_seed"] for c in with_37["comparisons"]["primary"]],
          [37])
    ck.eq("the table's settings", with_37.get("outcome_intervals", "absent"), SETTINGS)
    ck.eq("the same table and settings as with seed 0",
          (with_37["outcomes"] == with_0["outcomes"],
           with_37.get("outcome_intervals", "absent") == with_0.get("outcome_intervals", "absent 0")),
          (True, True))
    ck.done(4)


def test_an_earlier_summary_is_read_as_before(tmp_path):
    """Without the entry (a summary written before), with null and with the settings: the report, its outcome
    lines and Studio's outcome plots are the same - the readers neither need the entry nor claim settings for a
    summary that has none."""
    new = written(tmp_path, {"A": ORDINARY, "B": NO_REPLICATE})
    earlier = {k: v for k, v in copy.deepcopy(new).items() if k != "outcome_intervals"}
    null = {**copy.deepcopy(new), "outcome_intervals": None}
    ck = Checks("earlier summary")
    ck.true("the constructed earlier summary lacks only the entry", set(new) - set(earlier) == {"outcome_intervals"})
    report = analysis.markdown(copy.deepcopy(new))
    ck.eq("the report of the earlier summary", analysis.markdown(copy.deepcopy(earlier)) == report, True)
    ck.eq("the report with null", analysis.markdown(null) == report, True)
    ck.eq("Studio's outcome plots", (plots.outcomes(earlier) == plots.outcomes(new), plots.outcomes(null) == plots.outcomes(new)),
          (True, True))
    ck.eq("the report names no generator, library or table seed",
          [w for w in ("PCG64", "scipy", "numpy", "outcome_intervals") if w.lower() in report.lower()], [])
    with open(os.path.join(tmp_path, "summary.md")) as f:
        ck.eq("summary.md as written is that report", f.read() == report, True)
    ck.done(6)
